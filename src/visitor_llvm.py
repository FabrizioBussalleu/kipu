# Recorre el árbol validado y solicita al Builder las instrucciones LLVM necesarias.
"""Recorrido del árbol ANTLR para generar LLVM mediante LLVMBuilder."""
from generated.KipuVisitor import KipuVisitor
from builder_llvm import LLVMBuilder, ErrorGeneracion


# ANTLR llama a cada visit según la regla sintáctica encontrada.
# Esta clase decide qué significa cada construcción Kipu; LLVMBuilder crea el IR.
# Separarlas permite leer el recorrido del lenguaje sin mezclar instrucciones LLVM.
class LLVMVisitor(KipuVisitor):
    # Recibe el nombre del módulo y crea el Builder que mantendrá el estado LLVM.
    def __init__(self, nombre_modulo="kipu"):
        # El Visitor interpreta ANTLR; solo LLVMBuilder crea instrucciones LLVM.
        self.llvm = LLVMBuilder(nombre_modulo)

    # Recibe una lista ANTLR y visita sus sentencias hasta un retorno o salida final.
    def _sentencias_ctx(self, lista):
        while lista.sentencia() is not None:
            if not self.llvm.terminado():
                self.visit(lista.sentencia())
            lista = lista.listaSentencias()

    # Extrae los contextos de argumentos de la lista recursiva ANTLR.
    def _argumentos(self, ctx):
        resultado = []
        if ctx.expresion() is not None:
            resultado.append(ctx.expresion())
            cola = ctx.argumentosCola()
            while cola.expresion() is not None:
                resultado.append(cola.expresion())
                cola = cola.argumentosCola()
        return resultado

    # Extrae los contextos de parámetros de la lista recursiva ANTLR.
    def _parametros(self, ctx):
        resultado = []
        if ctx.parametro() is not None:
            resultado.append(ctx.parametro())
            cola = ctx.parametrosCola()
            while cola.parametro() is not None:
                resultado.append(cola.parametro())
                cola = cola.parametrosCola()
        return resultado

    # Recibe el programa y devuelve el módulo LLVM completo.
    # Declara firmas, genera main y después los cuerpos; esto permite recursividad.
    def visitPrograma(self, ctx):
        # Primero se registran las firmas: así una regla puede llamar a otra aún no visitada.
        lista = ctx.listaSentencias()
        while lista.sentencia() is not None:
            regla = lista.sentencia().regla()
            if regla is not None:
                self.llvm.declarar_regla(regla.simbolo)
            lista = lista.listaSentencias()

        self.llvm.iniciar_programa()
        lista = ctx.listaSentencias()
        while lista.sentencia() is not None:
            sentencia = lista.sentencia()
            if sentencia.regla() is None and not self.llvm.terminado():
                self.visit(sentencia)
            lista = lista.listaSentencias()
        self.llvm.terminar_programa()

        lista = ctx.listaSentencias()
        while lista.sentencia() is not None:
            regla = lista.sentencia().regla()
            if regla is not None:
                self.visit(regla)
            lista = lista.listaSentencias()
        return self.llvm.modulo

    # La sentencia contiene una construcción concreta; devuelve el valor de visitar ese hijo.
    def visitSentencia(self, ctx):
        return self.visit(ctx.getChild(0))

    # Recibe el bloque y genera sus sentencias en el bloque básico LLVM activo.
    def visitBloque(self, ctx):
        self._sentencias_ctx(ctx.listaSentencias())

    # Usa el símbolo anotado por el análisis semántico para reservar y guardar la variable.
    # Si no hay inicializador, el Builder aporta el cero o texto vacío apropiado.
    def visitDeclaracion(self, ctx):
        simbolo = ctx.simbolo
        self.llvm.declarar_variable(simbolo)
        if ctx.CONST():
            expresion = ctx.expresion()
        else:
            expresion = ctx.inicializacion().expresion()
        if expresion is not None:
            valor = self.llvm.convertir(self.visit(expresion), expresion.tipo_kipu, simbolo.tipo)
        else:
            valor = self.llvm.valor_inicial(simbolo.tipo)
        self.llvm.guardar(simbolo, valor)

    # Obtiene el valor derecho y lo guarda; += y -= cargan antes el valor anterior.
    def visitAsignacion(self, ctx):
        simbolo = ctx.simbolo
        expresion = ctx.expresion()
        valor = self.visit(expresion)
        tipo_valor = expresion.tipo_kipu
        operador = ctx.opAsignacion().getText()
        if operador in ("+=", "-="):
            actual = self.llvm.cargar(simbolo, simbolo.nombre)
            valor, tipo_valor = self.llvm.aritmetica(
                operador[0], actual, simbolo.tipo, valor, tipo_valor, ctx)
        self.llvm.guardar(simbolo, self.llvm.convertir(valor, tipo_valor, simbolo.tipo))

    # Pide un bloque verdadero y otro siguiente por condición si/sino si.
    # Los caminos que continúan terminan unidos en el bloque final.
    def visitSeleccion(self, ctx):
        # Cada condición envía la ejecución a su bloque entonces o a la siguiente rama.
        fin = self.llvm.crear_bloque("si.fin")
        actual = ctx
        hay_salida = False
        while True:
            entonces = self.llvm.crear_bloque("si.entonces")
            siguiente = self.llvm.crear_bloque("si.siguiente")
            condicion = self.visit(actual.expresion())
            self.llvm.saltar_si(condicion, entonces, siguiente)
            self.llvm.situarse_en(entonces)
            self.visit(actual.bloque())
            if not self.llvm.terminado():
                self.llvm.saltar(fin)
                hay_salida = True
            self.llvm.situarse_en(siguiente)
            parte = actual.parteSino()
            if parte.SINO() is None:
                break
            cola = parte.colaSino()
            if cola.bloque() is not None:
                self.visit(cola.bloque())
                break
            actual = cola.seleccion()
        if not self.llvm.terminado():
            self.llvm.saltar(fin)
            hay_salida = True
        self.llvm.situarse_en(fin)
        if not hay_salida:
            self.llvm.sin_salida()

    # Pide bloques de condición, cuerpo y salida para repetir o abandonar el ciclo.
    # En para, el Builder compara el contador según el signo del paso.
    def visitIteracion(self, ctx):
        # Condición, cuerpo y salida son bloques separados para repetir o abandonar el ciclo.
        if ctx.MIENTRAS():
            condicion = self.llvm.crear_bloque("mientras.cond")
            cuerpo = self.llvm.crear_bloque("mientras.cuerpo")
            fin = self.llvm.crear_bloque("mientras.fin")
            self.llvm.saltar(condicion)
            self.llvm.situarse_en(condicion)
            self.llvm.saltar_si(self.visit(ctx.expresion(0)), cuerpo, fin)
            self.llvm.situarse_en(cuerpo)
            self.visit(ctx.bloque())
            if not self.llvm.terminado():
                self.llvm.saltar(condicion)
            self.llvm.situarse_en(fin)
            return
        self.llvm.declarar_variable(ctx.simbolo)
        self.llvm.guardar(ctx.simbolo, self.visit(ctx.expresion(0)))
        hasta = self.visit(ctx.expresion(1))
        paso_ctx = ctx.pasoOpcional().expresion()
        if paso_ctx is None:
            paso = self.llvm.literal(1, "entero")
        else:
            paso = self.visit(paso_ctx)
        condicion = self.llvm.crear_bloque("para.cond")
        cuerpo = self.llvm.crear_bloque("para.cuerpo")
        fin = self.llvm.crear_bloque("para.fin")
        self.llvm.saltar(condicion)
        self.llvm.situarse_en(condicion)
        continuar = self.llvm.condicion_para(ctx.simbolo, ctx.ID().getText(), hasta, paso)
        self.llvm.saltar_si(continuar, cuerpo, fin)
        self.llvm.situarse_en(cuerpo)
        self.visit(ctx.bloque())
        if not self.llvm.terminado():
            self.llvm.avanzar_para(ctx.simbolo, paso)
            self.llvm.saltar(condicion)
        self.llvm.situarse_en(fin)

    # Recibe la regla global y extrae nombres y símbolos de sus parámetros.
    # El Builder usa estos datos para reservar variables y generar el cuerpo LLVM.
    def visitRegla(self, ctx):
        if not self.llvm.tiene_regla(ctx.simbolo):
            raise ErrorGeneracion(ctx, "Las reglas locales todavía no se generan en LLVM; declare la regla en el ámbito global.")
        parametros = []
        for parametro in self._parametros(ctx.parametros()):
            parametros.append((parametro.ID().getText(), parametro.simbolo))
        self.llvm.iniciar_regla(ctx.simbolo, parametros)
        self.visit(ctx.bloque())
        self.llvm.terminar_regla(ctx.simbolo, ctx)

    # Entrega al Builder el valor de retorno, o None cuando la regla no devuelve valor.
    def visitRetorno(self, ctx):
        expresion = ctx.valorRetorno().expresion()
        if expresion is None:
            self.llvm.retornar()
        else:
            self.llvm.retornar(self.visit(expresion))

    # Visita una llamada usada como sentencia; su valor puede descartarse.
    def visitLlamadaSentencia(self, ctx):
        return self.visit(ctx.llamada())

    # leer pide una llamada al runtime; mostrar entrega cada valor con su tipo Kipu.
    def visitEntradaSalida(self, ctx):
        if ctx.LEER():
            self.llvm.leer(ctx.simbolo)
            return
        argumentos = [ctx.expresion()]
        cola = ctx.argumentosCola()
        while cola.expresion() is not None:
            argumentos.append(cola.expresion())
            cola = cola.argumentosCola()
        for indice, argumento in enumerate(argumentos):
            if indice:
                self.llvm.imprimir_separador()
            self.llvm.imprimir_valor(self.visit(argumento), argumento.tipo_kipu)
        self.llvm.imprimir_fin_linea()

    # Este nivel procesa o; _binaria_ctx devuelve el booleano LLVM resultante.
    def visitExpresion(self, ctx):
        return self._binaria_ctx(ctx)

    # Este nivel procesa y y devuelve el booleano con cortocircuito.
    def visitConjuncion(self, ctx):
        return self._binaria_ctx(ctx)

    # Este nivel procesa == y !=; devuelve un valor LLVM i1.
    def visitIgualdad(self, ctx):
        return self._binaria_ctx(ctx)

    # Este nivel procesa <, <=, > y >=; devuelve un valor LLVM i1.
    def visitRelacional(self, ctx):
        return self._binaria_ctx(ctx)

    # Este nivel procesa suma y resta y devuelve su resultado LLVM.
    def visitAritmetica(self, ctx):
        return self._binaria_ctx(ctx)

    # Este nivel procesa multiplicación, división y mod antes que suma y resta.
    def visitTermino(self, ctx):
        return self._binaria_ctx(ctx)

    # Recibe una expresión ANTLR y devuelve su valor LLVM.
    # Usa tipo_kipu, anotado por VisitorSemantico, para elegir la operación correcta.
    def _binaria_ctx(self, ctx):
        if ctx.getChildCount() == 1:
            return self.visit(ctx.getChild(0))
        izquierda = ctx.getChild(0)
        derecha = ctx.getChild(2)
        operador = ctx.getChild(1).getText()
        if operador in ("y", "o"):
            # El lado derecho solo se visita en el bloque que realmente lo necesita.
            primero = self.visit(izquierda)
            bloque_izquierdo, bloque_final = self.llvm.iniciar_logica(operador, primero)
            segundo = self.visit(derecha)
            return self.llvm.terminar_logica(operador, segundo, bloque_izquierdo, bloque_final)
        valor_izquierdo = self.visit(izquierda)
        valor_derecho = self.visit(derecha)
        tipo_izquierdo = izquierda.tipo_kipu
        tipo_derecho = derecha.tipo_kipu
        if operador in ("==", "!=", "<", "<=", ">", ">="):
            return self.llvm.comparar(operador, valor_izquierdo, tipo_izquierdo, valor_derecho, tipo_derecho)
        if operador == "+" and tipo_izquierdo.nombre == tipo_derecho.nombre == "texto":
            return self.llvm.concatenar(valor_izquierdo, valor_derecho)
        valor, _ = self.llvm.aritmetica(
            operador, valor_izquierdo, tipo_izquierdo, valor_derecho, tipo_derecho, ctx)
        return valor

    # Si hay no, invierte el booleano del hijo; en otro caso devuelve su valor.
    def visitNegacion(self, ctx):
        if ctx.NO():
            return self.llvm.negar(self.visit(ctx.negacion()))
        return self.visit(ctx.igualdad())

    # Si hay signo menos, pide la negación numérica según el tipo del hijo.
    def visitUnario(self, ctx):
        if ctx.RESTA():
            return self.llvm.negativo(self.visit(ctx.unario()), ctx.unario().tipo_kipu)
        return self.visit(ctx.primario())

    # Resuelve conversión, paréntesis, llamada, literal o carga de variable.
    def visitPrimario(self, ctx):
        if ctx.CONVERTIR():
            centimos = self.visit(ctx.expresion(0))
            tasa = self.visit(ctx.expresion(1))
            return self.llvm.convertir_monto(centimos, tasa, ctx.expresion(1).tipo_kipu)
        if ctx.PAR_IZQ():
            return self.visit(ctx.expresion(0))
        if ctx.llamada():
            return self.visit(ctx.llamada())
        if ctx.literal():
            return self.visit(ctx.literal())
        return self.llvm.cargar(ctx.simbolo, ctx.ID().getText())

    # Convierte el texto de un literal en una constante LLVM del tipo reconocido.
    def visitLiteral(self, ctx):
        if ctx.numero():
            return self.llvm.literal(ctx.numero().getText(), "monto")
        if ctx.NUM_ENTERO():
            return self.llvm.literal(ctx.NUM_ENTERO().getText(), "entero")
        if ctx.NUM_DECIMAL():
            return self.llvm.literal(ctx.NUM_DECIMAL().getText(), "decimal")
        if ctx.LIT_PORCENTAJE():
            return self.llvm.literal(ctx.LIT_PORCENTAJE().getText(), "porcentaje")
        if ctx.CADENA():
            texto = ctx.CADENA().getText()[1:-1]
            for viejo, nuevo in (("\\n", "\n"), ("\\t", "\t"), ('\\"', '"'), ("\\\\", "\\")):
                texto = texto.replace(viejo, nuevo)
            return self.llvm.literal(texto, "texto")
        return self.llvm.literal(ctx.VERDADERO() is not None, "booleano")

    # Resuelve los argumentos en orden y devuelve el resultado LLVM de la regla llamada.
    def visitLlamada(self, ctx):
        if not self.llvm.tiene_regla(ctx.simbolo):
            raise ErrorGeneracion(ctx, "La llamada a una regla local todavía no se genera en LLVM.")
        valores = []
        for argumento, esperado in zip(self._argumentos(ctx.argumentos()), ctx.simbolo.parametros):
            valor = self.visit(argumento)
            valores.append(self.llvm.convertir(valor, argumento.tipo_kipu, esperado))
        return self.llvm.llamar(ctx.simbolo, valores)
