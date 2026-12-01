# Presenta fuentes, entradas, resultados y diagnósticos reales de cada grupo.
# La comparación se hace con las expectativas de las pruebas, no con salidas inventadas.
import io
import os
import subprocess
import sys
import tempfile

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(RAIZ, "src"))
sys.path.insert(0, os.path.join(RAIZ, "scripts"))
sys.path.insert(0, os.path.join(RAIZ, "tests"))
from kipu import compilar
from ejecutor import ejecutar, verificar_ir
from construcciones import CONSTRUCCIONES
from derivaciones import analizar, derivacion_izquierda
from gramatica_bnf import producciones
from verificar_gramatica import verificar


def pausa(paso_a_paso):
    # Recibe el modo; solo espera ENTER y limpia entre grupos en la vista guiada.
    if paso_a_paso:
        input("\nPresione ENTER para continuar al siguiente grupo...")
        os.system("cls")


def fuente(ruta):
    # Lee un archivo Kipu o .esperado en UTF-8 y devuelve su texto completo.
    with open(ruta, encoding="utf-8") as archivo:
        return archivo.read()


def mostrar_grupo(titulo):
    # Recibe el nombre de la etapa y abre visualmente sus casos.
    print("\n" + "=" * 44)
    print("       VALIDACIÓN DEL COMPILADOR KIPU")
    print("=" * 44)
    print(f"GRUPO: {titulo}")


def mostrar(nombre, funciones, codigo, entrada, esperado, obtenido, etapa, aprobado,
            grupo, diagnosticos="", rechazado="", programa_valido=False):
    # Recibe los datos de un caso ya ejecutado y devuelve si fue aprobado.
    # Un programa rechazado puede aprobar la prueba cuando coincide el diagnóstico.
    print("\n" + "=" * 44)
    print(f"GRUPO: {grupo}")
    print(f"Prueba: {nombre}")
    print(f"Objetivo: {funciones}")
    print("\n" + "-" * 44)
    print("CÓDIGO FUENTE")
    print("-" * 44 + "\n")
    for numero, linea in enumerate(codigo.splitlines(), 1):
        print(f"{numero:>3} | {linea}")
    if entrada is not None:
        print("\n" + "-" * 44)
        print("DATOS DE ENTRADA")
        print("-" * 44 + "\n")
        for numero, linea in enumerate(entrada.splitlines(), 1):
            print(f"{numero:>3} | {linea}")
    print("\n" + "-" * 44)
    print(f"ETAPA EVALUADA: {etapa}")
    print("-" * 44)
    if diagnosticos:
        print(f"Errores esperados: {len(esperado.split())}")
        print(f"Errores detectados: {len(diagnosticos.splitlines())}")
    print(f"\nRESULTADO ESPERADO\n{esperado}")
    print(f"RESULTADO OBTENIDO\n{obtenido}")
    if diagnosticos:
        print("-" * 44)
        print("DIAGNÓSTICOS DEL COMPILADOR")
        print("-" * 44)
        print(diagnosticos)
    if not aprobado:
        # Presenta cada línea diferente para ubicar el fallo sin ocultar la salida real.
        print("-" * 44)
        print("DIFERENCIAS ENTRE ESPERADO Y OBTENIDO")
        lineas_esperadas = esperado.splitlines()
        lineas_obtenidas = obtenido.splitlines()
        for indice in range(max(len(lineas_esperadas), len(lineas_obtenidas))):
            linea_esperada = lineas_esperadas[indice] if indice < len(lineas_esperadas) else "<sin línea>"
            linea_obtenida = lineas_obtenidas[indice] if indice < len(lineas_obtenidas) else "<sin línea>"
            if linea_esperada != linea_obtenida:
                print(f"Línea {indice + 1}: esperado {linea_esperada!r}; obtenido {linea_obtenida!r}")
    print("=" * 44)
    print("RESULTADO: PRUEBA APROBADA" if aprobado else "RESULTADO: PRUEBA FALLIDA")
    if rechazado and aprobado:
        print(f"{rechazado.capitalize()} rechazada correctamente.")
    elif programa_valido and aprobado:
        print("Programa válido y resultado esperado.")
    elif aprobado:
        print("Resultado esperado confirmado.")
    print("=" * 44)
    return aprobado


def caso_error(ruta, etapa, funciones, grupo):
    # Compila el caso negativo, compara código y línea con su cabecera especial.
    # El texto completo del diagnóstico se presenta tal como lo produjo Kipu.
    codigo = fuente(ruta)
    esperado = codigo.splitlines()[0].split(":", 1)[1].split()
    resultado = compilar(ruta=ruta, hasta=etapa)
    marcas = [f"{error.codigo}@{error.linea}" for error in resultado.errores]
    diagnosticos = "\n".join(str(error) for error in resultado.errores)
    if etapa == "sintactico":
        aprobado = bool(marcas) and marcas[0] == esperado[0]
    else:
        aprobado = marcas == esperado
    return mostrar(os.path.basename(ruta), funciones, codigo, None,
                   " ".join(esperado), " ".join(marcas), etapa.upper(), aprobado,
                   grupo, diagnosticos, rechazado="compilación")


def presentar(paso_a_paso=False):
    # Recorre los grupos y devuelve True solo si todos los casos mostrados coinciden.
    # Cada programa LLVM se verifica y se ejecuta con entradas conocidas.
    aprobadas = 0
    fallidas = 0

    grupos = [
        ("LÉXICO", "lexico/05_simbolos_invalidos.kp", "símbolos inválidos y ubicación"),
        ("SINTÁCTICO", "sintactico/invalidos/01_falta_punto_coma.kp", "estructura de declaración"),
    ]
    for titulo, archivo, funciones in grupos:
        mostrar_grupo(titulo)
        ruta = os.path.join(RAIZ, "tests", *archivo.split("/"))
        etapa = {"LÉXICO": "lexico", "SINTÁCTICO": "sintactico", "SEMÁNTICO": "semantico"}[titulo]
        if caso_error(ruta, etapa, funciones, titulo):
            aprobadas += 1
        else:
            fallidas += 1
        pausa(paso_a_paso)

    mostrar_grupo("SEMÁNTICO: 15 DIAGNÓSTICOS")
    carpeta = os.path.join(RAIZ, "tests", "semantico", "invalidos")
    for nombre in sorted(os.listdir(carpeta)):
        if nombre.endswith(".kp"):
            if caso_error(os.path.join(carpeta, nombre), "semantico", "tipos, ámbitos y reglas",
                          "SEMÁNTICO: 15 DIAGNÓSTICOS"):
                aprobadas += 1
            else:
                fallidas += 1
    pausa(paso_a_paso)

    mostrar_grupo("GRAMÁTICA Y DERIVACIONES")
    incumplimientos = verificar(os.path.join(RAIZ, "grammar", "Kipu.g4"))
    reglas = producciones()
    cantidad = 0
    for construccion in CONSTRUCCIONES:
        # Cada derivación debe usar producciones permitidas por la BNF del proyecto.
        for indice in construccion["derivar"]:
            ejemplo = construccion["ejemplos"][indice]
            arbol, parser, vigilante, completo = analizar(ejemplo, construccion["regla_antlr"])
            if vigilante.errores or vigilante.ambiguedades or not completo:
                continue
            pasos = derivacion_izquierda(arbol, parser)
            if all(produccion[1] in reglas[produccion[0]] for _, produccion in pasos[1:]):
                cantidad += 1
    obtenido = f"{cantidad} derivaciones válidas; {len(incumplimientos)} incumplimientos L1-L6"
    if mostrar("Forma estándar de Kipu", "gramática L1-L6 y derivaciones más a la izquierda",
               CONSTRUCCIONES[0]["ejemplos"][0], None,
               "28 derivaciones válidas; 0 incumplimientos L1-L6", obtenido,
               "SINTÁCTICO / GRAMÁTICA", cantidad == 28 and not incumplimientos,
               "GRAMÁTICA Y DERIVACIONES"):
        aprobadas += 1
    else:
        fallidas += 1
    pausa(paso_a_paso)

    mostrar_grupo("PROGRAMAS LLVM: OPERADORES Y CONSTRUCCIONES")
    carpeta_llvm = os.path.join(RAIZ, "tests", "llvm")
    funciones_llvm = {
        "01_aritmetica.kp": "variables, asignaciones y aritmética",
        "02_montos_y_redondeo.kp": "montos, porcentajes y redondeo",
        "03_control_de_flujo.kp": "condicionales y ciclos",
        "04_logica_y_textos.kp": "lógica, comparaciones y textos",
        "05_conversion.kp": "conversiones monetarias",
        "06_reglas.kp": "reglas globales, parámetros y retornos",
    }
    for nombre in sorted(os.listdir(carpeta_llvm)):
        if not nombre.endswith(".kp"):
            continue
        ruta_llvm = os.path.join(carpeta_llvm, nombre)
        resultado_llvm = compilar(ruta=ruta_llvm, hasta="llvm")
        esperado_llvm = fuente(ruta_llvm[:-3] + ".esperado")
        salida_llvm = ""
        codigo_llvm = 1
        if resultado_llvm.ir is not None and not resultado_llvm.errores:
            verificar_ir(resultado_llvm.ir)
            codigo_llvm, salida_llvm = ejecutar(resultado_llvm.ir, eco=False)
        else:
            salida_llvm = "\n".join(str(error) for error in resultado_llvm.errores)
        if mostrar(nombre, funciones_llvm[nombre],
                   fuente(ruta_llvm), None, esperado_llvm, salida_llvm,
                   "LLVM / JIT", codigo_llvm == 0 and salida_llvm == esperado_llvm,
                   "PROGRAMAS LLVM: OPERADORES Y CONSTRUCCIONES", programa_valido=True):
            aprobadas += 1
        else:
            fallidas += 1
    pausa(paso_a_paso)

    mostrar_grupo("GENERACIÓN LLVM Y EJECUCIÓN JIT")
    ruta = os.path.join(RAIZ, "tests", "integral_tributario.kp")
    codigo = fuente(ruta)
    entrada = "Ana\n2\n0.5\nverdadero\n"
    esperado = (
        "============================================\n"
        "        SISTEMA DE FACTURACION KIPU\n"
        "============================================\n\n"
        "Cliente:\n\nValor por pedido: 25.05 PEN\n\n"
        "Cantidad de pedidos:\n\nTasa de cambio a USD:\n\n"
        "Cuenta activa (verdadero/falso):\n\n"
        "--------------------------------------------\n"
        "           RESULTADO TRIBUTARIO\n"
        "--------------------------------------------\n\n"
        "Cliente: Ana\nCantidad de pedidos: 2\nValor por pedido: 25.05 PEN\n\n"
        "Subtotal:          50.10 PEN\nIGV (18%):         9.02 PEN\n"
        "Gestion:           2.00 PEN\n\n--------------------------------------------\n"
        "Estado: Aprobado\nTotal PEN:         61.12 PEN\n"
        "Total USD:         30.56 USD\nTotal EUR:         15.28 EUR\n"
        "--------------------------------------------\n\nCONTROL INTERNO\n\n"
        "Revisados: 2\nPares: 1\nPromedio: 1.0\nTasa IGV: 18%\nActivo: verdadero\n\n"
        "============================================\n")
    resultado = compilar(ruta=ruta, hasta="llvm")
    salida = ""
    codigo_salida = 1
    if resultado.ir is not None and not resultado.errores:
        verificar_ir(resultado.ir)
        entrada_original = sys.stdin
        try:
            sys.stdin = io.StringIO(entrada)
            codigo_salida, salida = ejecutar(resultado.ir, eco=False)
        finally:
            sys.stdin = entrada_original
    aprobado = codigo_salida == 0 and salida == esperado
    if mostrar("Facturación integral", "tipos, ámbitos, ciclos, reglas, IR válido, redondeo y JIT",
               codigo, entrada, esperado, salida, "LLVM / JIT", aprobado,
               "GENERACIÓN LLVM Y EJECUCIÓN JIT", programa_valido=True):
        aprobadas += 1
    else:
        fallidas += 1
    pausa(paso_a_paso)

    mostrar_grupo("PROGRAMAS FINANCIEROS INTERACTIVOS")
    calculadora = os.path.join(RAIZ, "ejemplos", "calculadora_financiera.kp")
    ahorro = os.path.join(RAIZ, "ejemplos", "ahorro_mensual.kp")
    borde = "============================================\n"
    seccion = "--------------------------------------------\n"
    menu = (borde + "        CALCULADORA FINANCIERA KIPU\n" + borde + "\n"
            "1. Calcular interes simple\n2. Convertir monedas\n"
            "3. Calcular descuento\n4. Salir\n\nSeleccione una opcion:\n\n")
    entrada_calculadora = "1\n1000\n10%\n2\n2\n1\n100\n0.25\n3\n100\n10%\n4\n"
    esperado_calculadora = (
        menu + seccion + "             INTERES SIMPLE\n" + seccion + "\n"
        "Capital en PEN:\n\nTasa por periodo (0 a 100%):\n\nCantidad de periodos:\n\n"
        + seccion + "RESULTADO\n" + seccion + "\n"
        "Capital inicial:     1000.00 PEN\nInteres simple:      200.00 PEN\n"
        "Capital mas interes: 1200.00 PEN\n\n" + borde + "\n"
        + menu + seccion + "          CONVERSION DE MONEDAS\n" + seccion + "\n"
        "1. Convertir PEN a USD\n2. Convertir USD a PEN\n\n"
        "Seleccione la direccion:\n\nImporte en PEN:\n\n"
        "Tasa de cambio (USD por cada PEN):\n\n"
        + seccion + "RESULTADO\n" + seccion + "\n"
        "Importe original:    100.00 PEN\nTasa de cambio:      0.25\n"
        "Equivalente:         25.00 USD\n\n" + borde + "\n"
        + menu + seccion + "           CALCULO DE DESCUENTO\n" + seccion + "\n"
        "Precio en PEN:\n\nDescuento (0 a 100%):\n\n"
        + seccion + "RESULTADO\n" + seccion + "\n"
        "Precio original:     100.00 PEN\nDescuento aplicado:  10%\n"
        "Ahorro:              10.00 PEN\nPrecio final:        90.00 PEN\n\n" + borde + "\n"
        + menu + seccion + "Fin de la calculadora.\n" + borde)
    entrada_ahorro = "100\n10\n10%\n2\n"
    esperado_ahorro = (
        borde + "         SIMULADOR DE AHORRO KIPU\n" + borde + "\n"
        + seccion + "ENTRADA DE DATOS\n" + seccion + "\n"
        "Saldo inicial en PEN:\n\nAporte mensual en PEN:\n\n"
        "Tasa de interes mensual (porcentaje de 0 a 100):\n\n"
        "Cantidad de meses (0 a 36):\n\n"
        + seccion + "EVOLUCION DEL AHORRO\n" + seccion + "\n"
        "Mes 1 | Saldo: 120.00 PEN\nMes 2 | Saldo: 142.00 PEN\n\n"
        + seccion + "RESUMEN FINAL\n" + seccion + "\n"
        "Saldo inicial:      100.00 PEN\nTotal aportado:     20.00 PEN\n"
        "Intereses generados: 22.00 PEN\nSaldo final:        142.00 PEN\n\n"
        + borde)
    for ruta_programa, entrada_programa, esperado_programa, funciones in (
        # Se conservan las entradas reales para explicar cada pantalla interactiva.
        (calculadora, entrada_calculadora, esperado_calculadora,
         "menú Kipu, interés, conversión, descuento y operaciones repetidas"),
        (ahorro, entrada_ahorro, esperado_ahorro,
         "ciclo, recursividad, interés antes del aporte y redondeo"),
    ):
        resultado_programa = compilar(ruta=ruta_programa, hasta="llvm")
        salida_programa = "\n".join(str(error) for error in resultado_programa.errores)
        codigo_programa = 1
        if resultado_programa.ir is not None and not resultado_programa.errores:
            verificar_ir(resultado_programa.ir)
            entrada_original = sys.stdin
            try:
                sys.stdin = io.StringIO(entrada_programa)
                codigo_programa, salida_programa = ejecutar(resultado_programa.ir, eco=False)
            finally:
                sys.stdin = entrada_original
        if mostrar(os.path.basename(ruta_programa), funciones, fuente(ruta_programa),
                   entrada_programa, esperado_programa, salida_programa, "LLVM / JIT",
                   codigo_programa == 0 and salida_programa == esperado_programa,
                   "PROGRAMAS FINANCIEROS INTERACTIVOS", programa_valido=True):
            aprobadas += 1
        else:
            fallidas += 1
    pausa(paso_a_paso)

    mostrar_grupo("ENTRADAS INVÁLIDAS DURANTE JIT")
    entrada = "Ana\nabc\nxyz\nquizas\n"
    with tempfile.TemporaryDirectory() as carpeta:
        ir = os.path.join(carpeta, "programa.ll")
        proceso = subprocess.run(
            [sys.executable, os.path.join(RAIZ, "src", "kipu.py"), ruta,
             "--llvm", ir, "--ejecutar"],
            input=entrada, text=True, encoding="utf-8", capture_output=True, check=False)
    esperado = "Error para 'abc' (entero), 'xyz' (decimal) y 'quizas' (booleano); salida distinta de cero."
    obtenido = proceso.stderr.strip()
    aprobado = (proceso.returncode != 0 and
                "Valor 'abc': se esperaba entero" in obtenido and
                "Valor 'xyz': se esperaba decimal" in obtenido and
                "Valor 'quizas': se esperaba booleano" in obtenido and
                "RESULTADO TRIBUTARIO" not in proceso.stdout)
    if mostrar("Entradas inválidas", "validación de datos y ausencia de resultados provisionales",
               codigo, entrada, esperado, obtenido, "JIT / ENTRADA", aprobado,
               "ENTRADAS INVÁLIDAS DURANTE JIT", rechazado="ejecución"):
        aprobadas += 1
    else:
        fallidas += 1
    print("\n" + "=" * 44)
    print("RESUMEN DE CASOS DETALLADOS")
    print("=" * 44)
    print(f"Casos aprobados: {aprobadas}")
    print(f"Casos fallidos:  {fallidas}")
    print("Cobertura mostrada: léxico, sintaxis, SEM-01 a SEM-15, L1-L6, 28 derivaciones, LLVM, JIT y entrada.")
    print("Incluye el menú financiero, el ahorro mensual, el sistema tributario y sus resultados reales.")
    print("Las pruebas automáticas verifican además operadores, tipos, ámbitos, ciclos y casos límite.")
    return fallidas == 0
