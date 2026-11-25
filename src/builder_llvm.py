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


class ErrorGeneracion(Exception):
    def __init__(self, nodo, mensaje: str):
        super().__init__(mensaje)
        tok = nodo.start
        self.error = ErrorCompilacion("GEN", "GEN-01", tok.line, tok.column + 1, mensaje)


def tipo_llvm(t):
    return {"entero": I64, "decimal": F64, "porcentaje": I64, "monto": I64,
            "booleano": I1, "texto": I8P}[t.nombre]


class LLVMBuilder:
    def __init__(self, nombre_modulo="kipu"):
        self.modulo = ir.Module(name=nombre_modulo)
        self.variables = {}
        self.cadenas = {}
        self.funciones = {}
        self._declarar_runtime()

    def declarar_regla(self, simbolo):
        retorno = tipo_llvm(simbolo.tipo) if simbolo.tipo is not None else VOID
        parametros = [tipo_llvm(tipo) for tipo in simbolo.parametros]
        self.funciones[id(simbolo)] = ir.Function(
            self.modulo, ir.FunctionType(retorno, parametros), name=simbolo.nombre)

    def tiene_regla(self, simbolo):
        return id(simbolo) in self.funciones

    def iniciar_programa(self):
        funcion = ir.Function(self.modulo, ir.FunctionType(I32, []), name="main")
        self._iniciar_funcion(funcion)

    def iniciar_regla(self, simbolo, parametros):
        funcion = self.funciones[id(simbolo)]
        self._iniciar_funcion(funcion)
        for argumento, parametro in zip(funcion.args, parametros):
            argumento.name = parametro.ID().getText()
            self.declarar_variable(parametro.simbolo)
            self.guardar(parametro.simbolo, argumento)

    def _iniciar_funcion(self, funcion):
        self.funcion_actual = funcion
        entrada = funcion.append_basic_block("entrada")
        cuerpo = funcion.append_basic_block("inicio")
        self.builder = ir.IRBuilder(cuerpo)
        self.builder_entrada = ir.IRBuilder(entrada)
        self.cuerpo = cuerpo

    def terminar_programa(self):
        if not self.terminado():
            self.builder.ret(ir.Constant(I32, 0))
        self.builder_entrada.branch(self.cuerpo)

    def terminar_regla(self, simbolo, nodo):
        if not self.terminado():
            if simbolo.tipo is None:
                self.builder.ret_void()
            else:
                raise ErrorGeneracion(nodo, "La regla no termina con retornar en este camino.")
        self.builder_entrada.branch(self.cuerpo)

    def terminado(self):
        return self.builder.block.is_terminated

    def crear_bloque(self, nombre):
        return self.funcion_actual.append_basic_block(nombre)

    def situarse_en(self, bloque):
        self.builder.position_at_end(bloque)

    def saltar(self, bloque):
        self.builder.branch(bloque)

    def saltar_si(self, condicion, verdadero, falso):
        self.builder.cbranch(condicion, verdadero, falso)

    def sin_salida(self):
        self.builder.unreachable()

    def guardar(self, simbolo, valor):
        self.builder.store(valor, self.variables[id(simbolo)])

    def declarar_variable(self, simbolo):
        self._alloca(simbolo, simbolo.tipo)

    def cargar(self, simbolo, nombre=""):
        return self.builder.load(self.variables[id(simbolo)], name=nombre)

    def valor_inicial(self, tipo):
        return self._cadena("") if tipo.nombre == "texto" else ir.Constant(tipo_llvm(tipo), 0)

    def convertir(self, valor, origen, destino):
        return self._convertir(valor, origen, destino)

    def aritmetica(self, op, izquierda, tipo_izquierda, derecha, tipo_derecha, nodo):
        return self._aritmetica(op, izquierda, tipo_izquierda, derecha, tipo_derecha, nodo)

    def comparar(self, op, izquierda, tipo_izquierda, derecha, tipo_derecha):
        return self._comparacion(op, izquierda, tipo_izquierda, derecha, tipo_derecha)

    def condicion_para(self, simbolo, nombre, hasta, paso):
        actual = self.cargar(simbolo, nombre)
        ascendente = self.builder.icmp_signed(">", paso, ir.Constant(I64, 0))
        return self.builder.select(
            ascendente,
            self.builder.icmp_signed("<=", actual, hasta),
            self.builder.icmp_signed(">=", actual, hasta))

    def avanzar_para(self, simbolo, paso):
        self.guardar(simbolo, self.builder.add(self.cargar(simbolo), paso))

    def retornar(self, valor=None):
        if valor is None:
            self.builder.ret_void()
        else:
            destino = self.funcion_actual.function_type.return_type
            if valor.type != destino:
                valor = self.builder.sitofp(valor, destino)
            self.builder.ret(valor)

    def leer(self, simbolo):
        valor = self.builder.call(self.rt["leer_" + simbolo.tipo.nombre], [])
        if simbolo.tipo.nombre == "booleano":
            valor = self.builder.icmp_signed("!=", valor, ir.Constant(I32, 0))
        self.guardar(simbolo, valor)

    def imprimir_separador(self):
        self.builder.call(self.rt["separador"], [])

    def imprimir_valor(self, valor, tipo):
        if tipo.es_monto:
            self.builder.call(self.rt["monto"], [valor, ir.Constant(I32, MONEDAS[tipo.moneda])])
        elif tipo.nombre == "booleano":
            self.builder.call(self.rt["booleano"], [self.builder.zext(valor, I32)])
        else:
            self.builder.call(self.rt[tipo.nombre], [valor])

    def imprimir_fin_linea(self):
        self.builder.call(self.rt["fin_linea"], [])

    def iniciar_logica(self, operador, primero):
        bloque_izquierdo = self.builder.block
        bloque_derecho = self.crear_bloque(f"{operador}.derecha")
        bloque_final = self.crear_bloque(f"{operador}.fin")
        if operador == "y":
            self.saltar_si(primero, bloque_derecho, bloque_final)
        else:
            self.saltar_si(primero, bloque_final, bloque_derecho)
        self.situarse_en(bloque_derecho)
        return bloque_izquierdo, bloque_final

    def terminar_logica(self, operador, segundo, bloque_izquierdo, bloque_final):
        bloque_derecho = self.builder.block
        self.saltar(bloque_final)
        self.situarse_en(bloque_final)
        resultado = self.builder.phi(I1)
        resultado.add_incoming(ir.Constant(I1, int(operador == "o")), bloque_izquierdo)
        resultado.add_incoming(segundo, bloque_derecho)
        return resultado

    def concatenar(self, izquierda, derecha):
        return self.builder.call(self.rt["texto_concatenar"], [izquierda, derecha])

    def negar(self, valor):
        return self.builder.not_(valor)

    def negativo(self, valor, tipo):
        if tipo == DECIMAL:
            return self.builder.fsub(ir.Constant(F64, 0.0), valor)
        return self.builder.neg(valor)

    def convertir_monto(self, centimos, tasa, tipo_tasa):
        if tipo_tasa == ENTERO:
            return self.builder.mul(centimos, tasa)
        return self._redondear(self.builder.fmul(self.builder.sitofp(centimos, F64), tasa))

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

    def llamar(self, simbolo, valores):
        return self.builder.call(self.funciones[id(simbolo)], valores)

    def _declarar_runtime(self) -> None:
        m = self.modulo
        f = lambda nombre, ret, args: ir.Function(m, ir.FunctionType(ret, args), name=nombre)  # noqa: E731
        self.rt = {
            "entero": f("kipu_imprimir_entero", VOID, [I64]),
            "decimal": f("kipu_imprimir_decimal", VOID, [F64]),
            "monto": f("kipu_imprimir_monto", VOID, [I64, I32]),
            "porcentaje": f("kipu_imprimir_porcentaje", VOID, [I64]),
            "booleano": f("kipu_imprimir_booleano", VOID, [I32]),
            "texto": f("kipu_imprimir_texto", VOID, [I8P]),
            "separador": f("kipu_imprimir_separador", VOID, []),
            "fin_linea": f("kipu_imprimir_fin_linea", VOID, []),
            "texto_igual": f("kipu_texto_igual", I32, [I8P, I8P]),
            "texto_concatenar": f("kipu_texto_concatenar", I8P, [I8P, I8P]),
            "leer_entero": f("kipu_leer_entero", I64, []),
            "leer_decimal": f("kipu_leer_decimal", F64, []),
            "leer_monto": f("kipu_leer_monto", I64, []),
            "leer_porcentaje": f("kipu_leer_porcentaje", I64, []),
            "leer_booleano": f("kipu_leer_booleano", I32, []),
            "leer_texto": f("kipu_leer_texto", I8P, []),
        }
        self.div_redondeo = self._crear_div_redondeo()

    def _crear_div_redondeo(self) -> ir.Function:
        """i64 kipu.div_redondeo(i64 a, i64 b): a / b redondeado half-up (alejándose de cero)."""
        funcion_redondeo = ir.Function(self.modulo, ir.FunctionType(I64, [I64, I64]), name="kipu.div_redondeo")
        funcion_redondeo.linkage = "internal"
        a, b = funcion_redondeo.args
        a.name, b.name = "a", "b"
        bld = ir.IRBuilder(funcion_redondeo.append_basic_block("entrada"))
        cero = ir.Constant(I64, 0)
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

    def _alloca(self, simbolo, tipo: Tipo):
        if simbolo.ambito == "global":
            puntero = ir.GlobalVariable(self.modulo, tipo_llvm(tipo), name=f"kipu.global.{simbolo.nombre}")
            puntero.initializer = ir.Constant(tipo_llvm(tipo), None)
            self.variables[id(simbolo)] = puntero
            return puntero
        ptr = self.builder_entrada.alloca(tipo_llvm(tipo), name=simbolo.nombre)
        self.variables[id(simbolo)] = ptr
        return ptr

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

    def _a_double(self, valor, tipo: Tipo):
        return valor if tipo == DECIMAL else self.builder.sitofp(valor, F64)

    def _redondear(self, valor_f64):
        """Redondeo half-up (alejándose de cero) a i64 sin depender de libm:
        x >= 0 -> trunc(x + 0.5);  x < 0 -> trunc(x - 0.5)."""
        b = self.builder
        negativo = b.fcmp_ordered("<", valor_f64, ir.Constant(F64, 0.0), name="es_negativo")
        medio = b.select(negativo, ir.Constant(F64, -0.5), ir.Constant(F64, 0.5), name="medio")
        return b.fptosi(b.fadd(valor_f64, medio, name="ajustado"), I64, name="redondeado")

    def _convertir(self, valor, origen: Tipo, destino: Tipo):
        if origen == ENTERO and destino == DECIMAL:
            return self.builder.sitofp(valor, F64)
        return valor

    def _comparacion(self, op, a, tipo_izquierda, b, tipo_derecha):
        if tipo_izquierda.es_numerico and tipo_derecha.es_numerico and DECIMAL in (tipo_izquierda, tipo_derecha):
            return self.builder.fcmp_ordered(op, self._a_double(a, tipo_izquierda), self._a_double(b, tipo_derecha), name="cmp")
        if tipo_izquierda.nombre == "texto":
            igual = self.builder.icmp_signed("!=", self.builder.call(self.rt["texto_igual"], [a, b]), ir.Constant(I32, 0))
            return igual if op == "==" else self.builder.not_(igual)
        if tipo_izquierda.nombre == "booleano":
            return self.builder.icmp_unsigned(op, a, b, name="cmp")
        return self.builder.icmp_signed(op, a, b, name="cmp")

    def _aritmetica(self, op, a, tipo_izquierda, b, tipo_derecha, nodo):
        """Devuelve (valor, tipo_resultado) siguiendo las reglas del sistema de tipos."""
        builder_actual = self.builder
        if tipo_izquierda.es_numerico and tipo_derecha.es_numerico:
            if op == "mod":
                return builder_actual.srem(a, b, name="mod"), ENTERO
            if op == "/" or DECIMAL in (tipo_izquierda, tipo_derecha):
                x, y = self._a_double(a, tipo_izquierda), self._a_double(b, tipo_derecha)
                f = {"+": builder_actual.fadd, "-": builder_actual.fsub, "*": builder_actual.fmul, "/": builder_actual.fdiv}[op]
                return f(x, y, name="r"), DECIMAL
            f = {"+": builder_actual.add, "-": builder_actual.sub, "*": builder_actual.mul}[op]
            return f(a, b, name="r"), ENTERO
        escalados = ("monto", "porcentaje")
        if op in ("+", "-") and tipo_izquierda.nombre in escalados and tipo_izquierda == tipo_derecha:
            return (builder_actual.add if op == "+" else builder_actual.sub)(a, b, name="r"), tipo_izquierda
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
        raise ErrorGeneracion(nodo, f"La operación '{op}' entre {tipo_izquierda} y {tipo_derecha} se genera en el Hito 3.")


