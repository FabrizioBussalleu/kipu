# Convierte las peticiones de LLVMVisitor en LLVM IR, un código intermedio verificable.
"""Construcción de funciones e instrucciones LLVM para el Visitor de Kipu."""
from decimal import Decimal

from llvmlite import ir

from errores import ErrorCompilacion
from tipos_kipu import Tipo, ENTERO, DECIMAL, ESCALA_MONTO, ESCALA_PORCENTAJE, a_escala

I1, I8, I32, I64 = ir.IntType(1), ir.IntType(8), ir.IntType(32), ir.IntType(64)
F64 = ir.DoubleType()
I8P = I8.as_pointer()
VOID = ir.VoidType()
MONEDAS = {"PEN": 0, "USD": 1, "EUR": 2}


# Añade posición y código GEN-01 a un fallo de generación LLVM.
class ErrorGeneracion(Exception):
    # Recibe nodo y mensaje y guarda GEN-01 con la ubicación del código Kipu.
    def __init__(self, nodo, mensaje: str):
        super().__init__(mensaje)
        tok = nodo.start
        self.error = ErrorCompilacion("GEN", "GEN-01", tok.line, tok.column + 1, mensaje)


# Recibe un Tipo Kipu y devuelve su representación LLVM: i64, double, i1 o puntero.
# Montos y porcentajes usan enteros escalados; sus unidades se explican en tipos_kipu.py.
def tipo_llvm(t):
    return {"entero": I64, "decimal": F64, "porcentaje": I64, "monto": I64,
            "booleano": I1, "texto": I8P}[t.nombre]


# Mantiene un módulo LLVM y los constructores IRBuilder que insertan instrucciones.
# El Visitor decide qué construcción Kipu encontró; esta clase emite las operaciones.
class LLVMBuilder:
    # Recibe un nombre de módulo y prepara mapas de variables, textos y reglas.
    def __init__(self, nombre_modulo="kipu"):
        # El módulo reúne funciones, constantes y declaraciones externas del programa.
        self.modulo = ir.Module(name=nombre_modulo)
        self.variables = {}
        self.cadenas = {}
        self.funciones = {}
        self._declarar_runtime()

    # Recibe un símbolo de regla y declara nombre, retorno y tipos de parámetros.
    # Registrar la firma antes del cuerpo permite llamadas entre reglas y recursividad.
    def declarar_regla(self, simbolo):
        if simbolo.tipo is None:
            retorno = VOID
        else:
            retorno = tipo_llvm(simbolo.tipo)
        parametros = [tipo_llvm(tipo) for tipo in simbolo.parametros]
        self.funciones[id(simbolo)] = ir.Function(
            self.modulo, ir.FunctionType(retorno, parametros), name=simbolo.nombre)

    # Indica si la firma de esta regla ya fue registrada.
    def tiene_regla(self, simbolo):
        return id(simbolo) in self.funciones

    # Crea main(), punto de entrada del programa, sin parámetros y con retorno entero.
    def iniciar_programa(self):
        funcion = ir.Function(self.modulo, ir.FunctionType(I32, []), name="main")
        self._iniciar_funcion(funcion)

    # Abre la función declarada y copia cada argumento a una variable del parámetro.
    # Devuelve el control al Visitor, que recorrerá las sentencias de su cuerpo.
    def iniciar_regla(self, simbolo, parametros):
        funcion = self.funciones[id(simbolo)]
        self._iniciar_funcion(funcion)
        for argumento, (nombre, simbolo_parametro) in zip(funcion.args, parametros):
            argumento.name = nombre
            self.declarar_variable(simbolo_parametro)
            self.guardar(simbolo_parametro, argumento)

    # Un bloque básico es una secuencia de instrucciones con una sola salida.
    # Hay un IRBuilder para reservas en entrada y otro para el cuerpo ejecutable.
    def _iniciar_funcion(self, funcion):
        self.funcion_actual = funcion
        # Las reservas locales van en entrada; el código normal se emite en inicio.
        entrada = funcion.append_basic_block("entrada")
        cuerpo = funcion.append_basic_block("inicio")
        self.builder = ir.IRBuilder(cuerpo)
        self.builder_entrada = ir.IRBuilder(entrada)
        self.cuerpo = cuerpo

    # Añade retorno cero si falta y conecta entrada con cuerpo.
    def terminar_programa(self):
        if not self.terminado():
            self.builder.ret(ir.Constant(I32, 0))
        self.builder_entrada.branch(self.cuerpo)

    # Cierra la función y exige retorno cuando la regla declara un valor.
    def terminar_regla(self, simbolo, nodo):
        if not self.terminado():
            if simbolo.tipo is None:
                self.builder.ret_void()
            else:
                raise ErrorGeneracion(nodo, "La regla no termina con retornar en este camino.")
        self.builder_entrada.branch(self.cuerpo)

    # Indica si el bloque actual ya tiene una instrucción de salida.
    def terminado(self):
        return self.builder.block.is_terminated

    # Añade un bloque a la función actual y lo devuelve.
    def crear_bloque(self, nombre):
        return self.funcion_actual.append_basic_block(nombre)

    # Mueve IRBuilder al bloque donde irán las próximas instrucciones.
    def situarse_en(self, bloque):
        self.builder.position_at_end(bloque)

    # branch continúa siempre en el bloque recibido, por ejemplo al volver a un ciclo.
    def saltar(self, bloque):
        self.builder.branch(bloque)

    # cbranch recibe una condición i1 y dos destinos: verdadero y falso.
    def saltar_si(self, condicion, verdadero, falso):
        self.builder.cbranch(condicion, verdadero, falso)

    # Marca como inalcanzable un bloque sin continuación válida.
    def sin_salida(self):
        self.builder.unreachable()

    # store recibe un símbolo y un valor; escribe ese valor en su dirección de memoria.
    def guardar(self, simbolo, valor):
        self.builder.store(valor, self.variables[id(simbolo)])

    # Reserva espacio para el símbolo; _alloca decide si será global o local.
    def declarar_variable(self, simbolo):
        self._alloca(simbolo, simbolo.tipo)

    # load recibe el símbolo y devuelve el valor guardado en su dirección.
    def cargar(self, simbolo, nombre=""):
        return self.builder.load(self.variables[id(simbolo)], name=nombre)

    # Devuelve el valor inicial según el tipo declarado.
    def valor_inicial(self, tipo):
        if tipo.nombre == "texto":
            return self._cadena("")
        return ir.Constant(tipo_llvm(tipo), 0)

    # select elige entre dos comparaciones sin crear nuevos bloques: el paso positivo
    # usa <= y el negativo >=. El paso cero impide entrar en el ciclo.
    def condicion_para(self, simbolo, nombre, hasta, paso):
        actual = self.cargar(simbolo, nombre)
        ascendente = self.builder.icmp_signed(">", paso, ir.Constant(I64, 0))
        # Un paso cero no avanza: el ciclo realiza cero iteraciones.
        limite = self.builder.select(
            ascendente,
            self.builder.icmp_signed("<=", actual, hasta),
            self.builder.icmp_signed(">=", actual, hasta))
        paso_valido = self.builder.icmp_signed("!=", paso, ir.Constant(I64, 0))
        return self.builder.and_(paso_valido, limite)

    # Incrementa el contador del ciclo con el paso indicado.
    def avanzar_para(self, simbolo, paso):
        self.guardar(simbolo, self.builder.add(self.cargar(simbolo), paso))

    # ret termina la función; si declara retorno decimal, convierte antes el entero.
    def retornar(self, valor=None):
        if valor is None:
            self.builder.ret_void()
        else:
            destino = self.funcion_actual.function_type.return_type
            if valor.type != destino:
                valor = self.builder.sitofp(valor, destino)
            self.builder.ret(valor)

    # Llama al runtime de entrada y guarda el valor convertido.
    def leer(self, simbolo):
        valor = self.builder.call(self.rt["leer_" + simbolo.tipo.nombre], [])
        if simbolo.tipo.nombre == "booleano":
            valor = self.builder.icmp_signed("!=", valor, ir.Constant(I32, 0))
        self.guardar(simbolo, valor)

    # Solicita al runtime un espacio entre valores de una misma llamada mostrar.
    def imprimir_separador(self):
        self.builder.call(self.rt["separador"], [])

    # Recibe valor y tipo; llama a la función de impresión que conoce su formato.
    def imprimir_valor(self, valor, tipo):
        if tipo.es_monto:
            self.builder.call(self.rt["monto"], [valor, ir.Constant(I32, MONEDAS[tipo.moneda])])
        elif tipo.nombre == "booleano":
            self.builder.call(self.rt["booleano"], [self.builder.zext(valor, I32)])
        else:
            self.builder.call(self.rt[tipo.nombre], [valor])

    # Termina una llamada mostrar con un salto de línea del runtime.
    def imprimir_fin_linea(self):
        self.builder.call(self.rt["fin_linea"], [])

    # Recibe y/o y el primer booleano; crea los bloques del lado derecho y del final.
    # Devuelve ambos bloques necesarios para unir el resultado sin evaluar de más.
    def iniciar_logica(self, operador, primero):
        # Solo se visita la derecha si el valor izquierdo no determina el resultado.
        bloque_izquierdo = self.builder.block
        bloque_derecho = self.crear_bloque(f"{operador}.derecha")
        bloque_final = self.crear_bloque(f"{operador}.fin")
        if operador == "y":
            self.saltar_si(primero, bloque_derecho, bloque_final)
        else:
            self.saltar_si(primero, bloque_final, bloque_derecho)
        self.situarse_en(bloque_derecho)
        return bloque_izquierdo, bloque_final

    # phi recibe un valor por cada camino y selecciona el que llevó al bloque final.
    # Es necesario porque y/o puede omitir por completo el operando derecho.
    def terminar_logica(self, operador, segundo, bloque_izquierdo, bloque_final):
        bloque_derecho = self.builder.block
        self.saltar(bloque_final)
        self.situarse_en(bloque_final)
        # phi toma el valor asociado al bloque desde el que se llegó al final.
        resultado = self.builder.phi(I1)
        resultado.add_incoming(ir.Constant(I1, int(operador == "o")), bloque_izquierdo)
        resultado.add_incoming(segundo, bloque_derecho)
        return resultado

    # Llama al runtime para unir dos textos y devuelve su dirección.
    def concatenar(self, izquierda, derecha):
        return self.builder.call(self.rt["texto_concatenar"], [izquierda, derecha])

    # Invierte un valor booleano LLVM.
    def negar(self, valor):
        return self.builder.not_(valor)

    # Cambia el signo usando instrucción entera o decimal según el tipo.
    def negativo(self, valor, tipo):
        if tipo == DECIMAL:
            return self.builder.fsub(ir.Constant(F64, 0.0), valor)
        return self.builder.neg(valor)

    # Recibe céntimos y tasa; multiplica directamente si la tasa es entera.
    # Si es decimal, vuelve a entero con redondeo antes de devolver el monto.
    def convertir_monto(self, centimos, tasa, tipo_tasa):
        if tipo_tasa == ENTERO:
            return self.builder.mul(centimos, tasa)
        return self._redondear(self.builder.fmul(self.builder.sitofp(centimos, F64), tasa))

    # Crea una constante LLVM o una cadena a partir de un literal Kipu.
    def literal(self, valor, tipo):
        if tipo == "monto":
            return ir.Constant(I64, a_escala(Decimal(valor), ESCALA_MONTO))
        if tipo == "entero":
            return ir.Constant(I64, int(valor))
        if tipo == "decimal":
            return ir.Constant(F64, float(valor))
        if tipo == "porcentaje":
            return ir.Constant(I64, a_escala(Decimal(valor[:-1]), ESCALA_PORCENTAJE // 100))
        if tipo == "texto":
            return self._cadena(valor)
        return ir.Constant(I1, int(valor))

    # Recibe el símbolo de una regla y los argumentos LLVM; devuelve el valor de call.
    def llamar(self, simbolo, valores):
        return self.builder.call(self.funciones[id(simbolo)], valores)

    # Declara una función externa con nombre, retorno y tipos de parámetros.
    def declarar_funcion_runtime(self, nombre, retorno, argumentos):
        tipo_funcion = ir.FunctionType(retorno, argumentos)
        return ir.Function(self.modulo, tipo_funcion, name=nombre)

    # Declara las firmas de lectura, impresión y textos que el IR llamará por nombre.
    # El JIT las enlaza a Python; un ejecutable nativo opcional usaría el runtime C.
    def _declarar_runtime(self) -> None:
        self.rt = {
            "entero": self.declarar_funcion_runtime("kipu_imprimir_entero", VOID, [I64]),
            "decimal": self.declarar_funcion_runtime("kipu_imprimir_decimal", VOID, [F64]),
            "monto": self.declarar_funcion_runtime("kipu_imprimir_monto", VOID, [I64, I32]),
            "porcentaje": self.declarar_funcion_runtime("kipu_imprimir_porcentaje", VOID, [I64]),
            "booleano": self.declarar_funcion_runtime("kipu_imprimir_booleano", VOID, [I32]),
            "texto": self.declarar_funcion_runtime("kipu_imprimir_texto", VOID, [I8P]),
            "separador": self.declarar_funcion_runtime("kipu_imprimir_separador", VOID, []),
            "fin_linea": self.declarar_funcion_runtime("kipu_imprimir_fin_linea", VOID, []),
            "texto_igual": self.declarar_funcion_runtime("kipu_texto_igual", I32, [I8P, I8P]),
            "texto_concatenar": self.declarar_funcion_runtime("kipu_texto_concatenar", I8P, [I8P, I8P]),
            "leer_entero": self.declarar_funcion_runtime("kipu_leer_entero", I64, []),
            "leer_decimal": self.declarar_funcion_runtime("kipu_leer_decimal", F64, []),
            "leer_monto": self.declarar_funcion_runtime("kipu_leer_monto", I64, []),
            "leer_porcentaje": self.declarar_funcion_runtime("kipu_leer_porcentaje", I64, []),
            "leer_booleano": self.declarar_funcion_runtime("kipu_leer_booleano", I32, []),
            "leer_texto": self.declarar_funcion_runtime("kipu_leer_texto", I8P, []),
        }
        self.div_redondeo = self._crear_div_redondeo()

    # Crea una función LLVM interna para redondear divisiones de céntimos y porcentajes.
    # El cociente se ajusta si el resto alcanza al menos la mitad del divisor.
    def _crear_div_redondeo(self) -> ir.Function:
        """i64 kipu.div_redondeo(i64 a, i64 b): a / b redondeado half-up (alejándose de cero)."""
        funcion_redondeo = ir.Function(self.modulo, ir.FunctionType(I64, [I64, I64]), name="kipu.div_redondeo")
        funcion_redondeo.linkage = "internal"
        a, b = funcion_redondeo.args
        a.name, b.name = "a", "b"
        bld = ir.IRBuilder(funcion_redondeo.append_basic_block("entrada"))
        cero = ir.Constant(I64, 0)
        # select escoge valores según una condición sin bifurcar el bloque.
        # Aquí obtiene valores absolutos y el signo del ajuste al cociente.
        q = bld.sdiv(a, b, name="cociente")
        r = bld.srem(a, b, name="resto")
        r2 = bld.mul(r, ir.Constant(I64, 2), name="resto_x2")
        abs_r2 = bld.select(bld.icmp_signed("<", r2, cero), bld.neg(r2), r2, name="abs_resto_x2")
        abs_b = bld.select(bld.icmp_signed("<", b, cero), bld.neg(b), b, name="abs_divisor")
        ajustar = bld.icmp_signed(">=", abs_r2, abs_b, name="ajustar")
        negativo = bld.xor(bld.icmp_signed("<", a, cero), bld.icmp_signed("<", b, cero), name="signo_negativo")
        signo = bld.select(negativo, ir.Constant(I64, -1), ir.Constant(I64, 1), name="signo")
        bld.ret(bld.add(q, bld.select(ajustar, signo, cero), name="resultado"))
        return funcion_redondeo

    # alloca reserva una variable local en el bloque entrada de la función.
    # Las globales pertenecen al módulo; ambos casos guardan su dirección por símbolo.
    def _alloca(self, simbolo, tipo: Tipo):
        # Los símbolos se identifican por identidad: dos ámbitos pueden usar el mismo nombre.
        if simbolo.ambito == "global":
            puntero = ir.GlobalVariable(self.modulo, tipo_llvm(tipo), name=f"kipu.global.{simbolo.nombre}")
            puntero.initializer = ir.Constant(tipo_llvm(tipo), None)
            self.variables[id(simbolo)] = puntero
            return puntero
        ptr = self.builder_entrada.alloca(tipo_llvm(tipo), name=simbolo.nombre)
        self.variables[id(simbolo)] = ptr
        return ptr

    # Conserva una cadena UTF-8 terminada en cero como constante del módulo.
    # Devuelve un puntero i8* para que las funciones de impresión puedan leerla.
    def _cadena(self, texto: str):
        if texto not in self.cadenas:
            datos = bytearray(texto.encode("utf-8")) + b"\x00"
            tipo = ir.ArrayType(I8, len(datos))
            g = ir.GlobalVariable(self.modulo, tipo, name=f".cadena.{len(self.cadenas)}")
            g.global_constant = True
            g.linkage = "private"
            g.initializer = ir.Constant(tipo, datos)
            self.cadenas[texto] = g
        return self.builder.bitcast(self.cadenas[texto], I8P)

    # Convierte un entero LLVM a decimal si la operación lo necesita.
    def _a_double(self, valor, tipo: Tipo):
        if tipo == DECIMAL:
            return valor
        return self.builder.sitofp(valor, F64)

    # Recibe un valor decimal y devuelve i64 redondeado para guardar céntimos exactos.
    def _redondear(self, valor_f64):
        """Redondeo half-up (alejándose de cero) a i64 sin depender de libm:
        x >= 0 -> trunc(x + 0.5);  x < 0 -> trunc(x - 0.5)."""
        b = self.builder
        # Sumar o restar 0.5 antes de truncar conserva la política de redondeo.
        negativo = b.fcmp_ordered("<", valor_f64, ir.Constant(F64, 0.0), name="es_negativo")
        medio = b.select(negativo, ir.Constant(F64, -0.5), ir.Constant(F64, 0.5), name="medio")
        return b.fptosi(b.fadd(valor_f64, medio, name="ajustado"), I64, name="redondeado")

    # Convierte un entero a decimal cuando el tipo de destino lo requiere.
    def convertir(self, valor, origen: Tipo, destino: Tipo):
        if origen == ENTERO and destino == DECIMAL:
            return self.builder.sitofp(valor, F64)
        return valor

    # Recibe operador, valores y tipos; devuelve un booleano LLVM.
    # Los textos necesitan una llamada al runtime; números usan comparaciones LLVM.
    def comparar(self, op, a, tipo_izquierda, b, tipo_derecha):
        if tipo_izquierda.es_numerico and tipo_derecha.es_numerico and DECIMAL in (tipo_izquierda, tipo_derecha):
            return self.builder.fcmp_ordered(op, self._a_double(a, tipo_izquierda), self._a_double(b, tipo_derecha), name="cmp")
        if tipo_izquierda.nombre == "texto":
            igual = self.builder.icmp_signed("!=", self.builder.call(self.rt["texto_igual"], [a, b]), ir.Constant(I32, 0))
            if op == "==":
                return igual
            return self.builder.not_(igual)
        if tipo_izquierda.nombre == "booleano":
            return self.builder.icmp_unsigned(op, a, b, name="cmp")
        return self.builder.icmp_signed(op, a, b, name="cmp")

    # Recibe operador, valores, tipos y nodo de origen; devuelve valor y tipo resultante.
    # El nodo sirve para informar GEN-01 si una operación no puede generarse.
    def aritmetica(self, op, a, tipo_izquierda, b, tipo_derecha, nodo):
        """Devuelve (valor, tipo_resultado) siguiendo las reglas del sistema de tipos."""
        builder_actual = self.builder
        if tipo_izquierda.es_numerico and tipo_derecha.es_numerico:
            if op == "mod":
                return builder_actual.srem(a, b, name="mod"), ENTERO
            if op == "/" or DECIMAL in (tipo_izquierda, tipo_derecha):
                x, y = self._a_double(a, tipo_izquierda), self._a_double(b, tipo_derecha)
                if op == "+":
                    resultado = builder_actual.fadd(x, y, name="r")
                elif op == "-":
                    resultado = builder_actual.fsub(x, y, name="r")
                elif op == "*":
                    resultado = builder_actual.fmul(x, y, name="r")
                else:
                    resultado = builder_actual.fdiv(x, y, name="r")
                return resultado, DECIMAL
            if op == "+":
                resultado = builder_actual.add(a, b, name="r")
            elif op == "-":
                resultado = builder_actual.sub(a, b, name="r")
            else:
                resultado = builder_actual.mul(a, b, name="r")
            return resultado, ENTERO
        # Montos y porcentajes se guardan como enteros escalados para evitar pérdida de céntimos.
        escalados = ("monto", "porcentaje")
        if op in ("+", "-") and tipo_izquierda.nombre in escalados and tipo_izquierda == tipo_derecha:
            if op == "+":
                resultado = builder_actual.add(a, b, name="r")
            else:
                resultado = builder_actual.sub(a, b, name="r")
            return resultado, tipo_izquierda
        if op == "*":
            # normalizar: el operando escalado (monto/porcentaje) a la izquierda
            if tipo_derecha.nombre == "monto" or (tipo_derecha.nombre == "porcentaje" and tipo_izquierda.nombre != "monto"):
                a, tipo_izquierda, b, tipo_derecha = b, tipo_derecha, a, tipo_izquierda
            if tipo_derecha == ENTERO:
                return builder_actual.mul(a, b, name="r"), tipo_izquierda
            if tipo_derecha == DECIMAL:
                return self._redondear(builder_actual.fmul(builder_actual.sitofp(a, F64), b)), tipo_izquierda
            if tipo_derecha.nombre == "porcentaje":
                prod = builder_actual.mul(a, b, name="prod")
                return builder_actual.call(self.div_redondeo, [prod, ir.Constant(I64, ESCALA_PORCENTAJE)], name="r"), tipo_izquierda
        if op == "/" and tipo_izquierda.nombre in escalados:
            if tipo_derecha == ENTERO:
                return builder_actual.call(self.div_redondeo, [a, b], name="r"), tipo_izquierda
            if tipo_derecha == DECIMAL:
                return self._redondear(builder_actual.fdiv(builder_actual.sitofp(a, F64), b)), tipo_izquierda
            if tipo_derecha == tipo_izquierda:
                return builder_actual.fdiv(builder_actual.sitofp(a, F64), builder_actual.sitofp(b, F64), name="r"), DECIMAL
        raise ErrorGeneracion(nodo, f"No se puede generar la operación '{op}' entre {tipo_izquierda} y {tipo_derecha}.")


