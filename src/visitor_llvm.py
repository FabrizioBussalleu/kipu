# Recorre el árbol validado por VisitorSemantico y pide a LLVMBuilder cada operación LLVM.
"""Recorrido del árbol ANTLR para generar LLVM mediante LLVMBuilder."""
from generated.KipuVisitor import KipuVisitor
from builder_llvm import LLVMBuilder, ErrorGeneracion


# Recorre los nodos ANTLR y entrega al Builder los valores y tipos ya analizados.
class LLVMVisitor(KipuVisitor):
    # Prepara el estado que usará esta instancia durante su fase.
    def __init__(self, nombre_modulo="kipu"):
        # El Visitor interpreta ANTLR; solo LLVMBuilder crea instrucciones LLVM.
        self.llvm = LLVMBuilder(nombre_modulo)

    # Visita las sentencias mientras el bloque LLVM admita más instrucciones.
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

    # Recorre el programa; registra reglas antes de generar el código de cada sentencia.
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

    # Recibe el contexto de sentencia, recorre sus hijos y solicita al Builder el valor LLVM cuando corresponde.
    def visitSentencia(self, ctx):
        return self.visit(ctx.getChild(0))

    # Recibe el contexto de bloque, recorre sus hijos y solicita al Builder el valor LLVM cuando corresponde.
    def visitBloque(self, ctx):
        self._sentencias_ctx(ctx.listaSentencias())

    # Recibe el contexto de declaracion, recorre sus hijos y solicita al Builder el valor LLVM cuando corresponde.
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

    # Recibe el contexto de asignacion, recorre sus hijos y solicita al Builder el valor LLVM cuando corresponde.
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

    # Recorre condiciones y ramas; solicita bloques y saltos al Builder.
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

    # Recorre mientras/para y conecta condición, cuerpo y salida mediante bloques.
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

    # Obtiene los parámetros ANTLR de una regla global y entrega datos simples al Builder.
    def visitRegla(self, ctx):
        if not self.llvm.tiene_regla(ctx.simbolo):
            raise ErrorGeneracion(ctx, "Las reglas locales todavía no se generan en LLVM; declare la regla en el ámbito global.")
        parametros = []
        for parametro in self._parametros(ctx.parametros()):
            parametros.append((parametro.ID().getText(), parametro.simbolo))
        self.llvm.iniciar_regla(ctx.simbolo, parametros)
        self.visit(ctx.bloque())
        self.llvm.terminar_regla(ctx.simbolo, ctx)

    # Recibe el contexto de retorno, recorre sus hijos y solicita al Builder el valor LLVM cuando corresponde.
    def visitRetorno(self, ctx):
        expresion = ctx.valorRetorno().expresion()
        if expresion is None:
            self.llvm.retornar()
        else:
            self.llvm.retornar(self.visit(expresion))

    # Recibe el contexto de llamadasentencia, recorre sus hijos y solicita al Builder el valor LLVM cuando corresponde.
    def visitLlamadaSentencia(self, ctx):
        return self.visit(ctx.llamada())

    # Recibe el contexto de entradasalida, recorre sus hijos y solicita al Builder el valor LLVM cuando corresponde.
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

    # Recibe el contexto de expresion, recorre sus hijos y solicita al Builder el valor LLVM cuando corresponde.
    def visitExpresion(self, ctx):
        return self._binaria_ctx(ctx)

    # Recibe el contexto de conjuncion, recorre sus hijos y solicita al Builder el valor LLVM cuando corresponde.
    def visitConjuncion(self, ctx):
        return self._binaria_ctx(ctx)

    # Recibe el contexto de igualdad, recorre sus hijos y solicita al Builder el valor LLVM cuando corresponde.
    def visitIgualdad(self, ctx):
        return self._binaria_ctx(ctx)

    # Recibe el contexto de relacional, recorre sus hijos y solicita al Builder el valor LLVM cuando corresponde.
    def visitRelacional(self, ctx):
        return self._binaria_ctx(ctx)

    # Recibe el contexto de aritmetica, recorre sus hijos y solicita al Builder el valor LLVM cuando corresponde.
    def visitAritmetica(self, ctx):
        return self._binaria_ctx(ctx)

    # Recibe el contexto de termino, recorre sus hijos y solicita al Builder el valor LLVM cuando corresponde.
    def visitTermino(self, ctx):
        return self._binaria_ctx(ctx)

    # Visita operandos y solicita al Builder la operación LLVM correspondiente.
    def _binaria_ctx(self, ctx):
        if ctx.getChildCount() == 1:
            return self.visit(ctx.getChild(0))
        izquierda = ctx.getChild(0)
        derecha = ctx.getChild(2)
        operador = ctx.getChild(1).getText()
        if operador in ("y", "o"):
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

    # Recibe el contexto de negacion, recorre sus hijos y solicita al Builder el valor LLVM cuando corresponde.
    def visitNegacion(self, ctx):
        if ctx.NO():
            return self.llvm.negar(self.visit(ctx.negacion()))
        return self.visit(ctx.igualdad())

    # Recibe el contexto de unario, recorre sus hijos y solicita al Builder el valor LLVM cuando corresponde.
    def visitUnario(self, ctx):
        if ctx.RESTA():
            return self.llvm.negativo(self.visit(ctx.unario()), ctx.unario().tipo_kipu)
        return self.visit(ctx.primario())

    # Recibe el contexto de primario, recorre sus hijos y solicita al Builder el valor LLVM cuando corresponde.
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

    # Recibe el contexto de literal, recorre sus hijos y solicita al Builder el valor LLVM cuando corresponde.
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

    # Recibe el contexto de llamada, recorre sus hijos y solicita al Builder el valor LLVM cuando corresponde.
    def visitLlamada(self, ctx):
        if not self.llvm.tiene_regla(ctx.simbolo):
            raise ErrorGeneracion(ctx, "La llamada a una regla local todavía no se genera en LLVM.")
        valores = []
        for argumento, esperado in zip(self._argumentos(ctx.argumentos()), ctx.simbolo.parametros):
            valor = self.visit(argumento)
            valores.append(self.llvm.convertir(valor, argumento.tipo_kipu, esperado))
        return self.llvm.llamar(ctx.simbolo, valores)
