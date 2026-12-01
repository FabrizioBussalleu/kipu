# Presenta casos reales de Kipu por etapas para explicarlos durante la sustentación.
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
    if paso_a_paso:
        input("\nPresione ENTER para continuar al siguiente grupo...")
        os.system("cls")


def fuente(ruta):
    with open(ruta, encoding="utf-8") as archivo:
        return archivo.read()


def mostrar(nombre, funciones, codigo, entrada, esperado, obtenido, etapa, aprobado):
    print(f"\nPRUEBA: {nombre}")
    print(f"FUNCIONALIDADES: {funciones}")
    print("CÓDIGO FUENTE:")
    print(codigo)
    if entrada is not None:
        print(f"DATOS DE ENTRADA: {entrada!r}")
    print(f"ETAPA: {etapa}")
    print(f"ESPERADO:\n{esperado}")
    print(f"OBTENIDO:\n{obtenido}")
    print("ESTADO: APROBADA" if aprobado else "ESTADO: FALLIDA")
    return aprobado


def caso_error(ruta, etapa, funciones):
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
                   " ".join(esperado), f"{' '.join(marcas)}\n{diagnosticos}",
                   etapa.upper(), aprobado)


def presentar(paso_a_paso=False):
    aprobadas = 0
    fallidas = 0

    grupos = [
        ("LÉXICO", "lexico/05_simbolos_invalidos.kp", "símbolos inválidos y ubicación"),
        ("SINTÁCTICO", "sintactico/invalidos/01_falta_punto_coma.kp", "estructura de declaración"),
    ]
    for titulo, archivo, funciones in grupos:
        print(f"\n=== {titulo} ===")
        ruta = os.path.join(RAIZ, "tests", *archivo.split("/"))
        etapa = {"LÉXICO": "lexico", "SINTÁCTICO": "sintactico", "SEMÁNTICO": "semantico"}[titulo]
        if caso_error(ruta, etapa, funciones):
            aprobadas += 1
        else:
            fallidas += 1
        pausa(paso_a_paso)

    print("\n=== SEMÁNTICO: 15 DIAGNÓSTICOS ===")
    carpeta = os.path.join(RAIZ, "tests", "semantico", "invalidos")
    for nombre in sorted(os.listdir(carpeta)):
        if nombre.endswith(".kp"):
            if caso_error(os.path.join(carpeta, nombre), "semantico", "tipos, ámbitos y reglas"):
                aprobadas += 1
            else:
                fallidas += 1
    pausa(paso_a_paso)

    print("\n=== GRAMÁTICA Y DERIVACIONES ===")
    incumplimientos = verificar(os.path.join(RAIZ, "grammar", "Kipu.g4"))
    reglas = producciones()
    cantidad = 0
    for construccion in CONSTRUCCIONES:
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
               "SINTÁCTICO / GRAMÁTICA", cantidad == 28 and not incumplimientos):
        aprobadas += 1
    else:
        fallidas += 1
    pausa(paso_a_paso)

    print("\n=== PROGRAMAS LLVM: OPERADORES Y CONSTRUCCIONES ===")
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
                   "LLVM / JIT", codigo_llvm == 0 and salida_llvm == esperado_llvm):
            aprobadas += 1
        else:
            fallidas += 1
    pausa(paso_a_paso)

    print("\n=== GENERACIÓN LLVM Y EJECUCIÓN JIT ===")
    ruta = os.path.join(RAIZ, "tests", "integral_tributario.kp")
    codigo = fuente(ruta)
    entrada = "Ana\n2\n0.5\nverdadero\n"
    esperado = ("SISTEMA DE FACTURACION KIPU\nCliente:\nCantidad de pedidos:\n"
                "Tasa de cambio a USD:\nCuenta activa (verdadero/falso):\n"
                "RESULTADO TRIBUTARIO\nSubtotal: 50.10 PEN IGV: 9.02 PEN Gestion: 2.00 PEN\n"
                "Cliente: Ana aprobado 61.12 PEN 30.56 USD 15.28 EUR\nCONTROL INTERNO\n"
                "Revisados: 2 Pares: 1 Promedio: 1.0 Tasa IGV: 18% Activo: verdadero\n")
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
               codigo, entrada, esperado, salida, "LLVM / JIT", aprobado):
        aprobadas += 1
    else:
        fallidas += 1
    pausa(paso_a_paso)

    print("\n=== PROGRAMAS FINANCIEROS INTERACTIVOS ===")
    calculadora = os.path.join(RAIZ, "ejemplos", "calculadora_financiera.kp")
    ahorro = os.path.join(RAIZ, "ejemplos", "ahorro_mensual.kp")
    menu = ("CALCULADORA FINANCIERA KIPU\n"
            "1. Interes simple  2. Convertir monedas  3. Descuento  4. Salir\n"
            "Elija una opcion:\n")
    entrada_calculadora = "1\n1000\n10%\n2\n2\n1\n100\n0.25\n3\n100\n10%\n4\n"
    esperado_calculadora = (
        menu + "Capital en PEN:\nTasa por periodo (porcentaje de 0 a 100):\n"
        "Cantidad de periodos:\nInteres simple: 200.00 PEN\nCapital mas interes: 1200.00 PEN\n"
        + menu + "Direccion: 1 PEN a USD; 2 USD a PEN:\nImporte en PEN:\n"
        "Tasa: USD recibidos por 1 PEN:\nEquivalente: 25.00 USD\n"
        + menu + "Precio en PEN:\nDescuento (porcentaje de 0 a 100):\n"
        "Ahorro: 10.00 PEN\nPrecio final: 90.00 PEN\n"
        + menu + "Fin de la calculadora.\n")
    entrada_ahorro = "100\n10\n10%\n2\n"
    esperado_ahorro = (
        "SIMULADOR DE AHORRO MENSUAL KIPU\nSaldo inicial en PEN:\n"
        "Aporte mensual en PEN:\nTasa de interes mensual (porcentaje de 0 a 100):\n"
        "Cantidad de meses (0 a 36):\nSaldo inicial: 100.00 PEN\n"
        "Mes 1 saldo: 120.00 PEN\nMes 2 saldo: 142.00 PEN\n"
        "Total aportado durante los meses: 20.00 PEN\n"
        "Intereses acumulados: 22.00 PEN\nSaldo final: 142.00 PEN\n")
    for ruta_programa, entrada_programa, esperado_programa, funciones in (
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
                   codigo_programa == 0 and salida_programa == esperado_programa):
            aprobadas += 1
        else:
            fallidas += 1
    pausa(paso_a_paso)

    print("\n=== ENTRADAS INVÁLIDAS DURANTE JIT ===")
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
               codigo, entrada, esperado, obtenido, "JIT / ENTRADA", aprobado):
        aprobadas += 1
    else:
        fallidas += 1
    print(f"\nResumen de casos mostrados: {aprobadas} aprobados, {fallidas} fallidos.")
    print("Cobertura mostrada: léxico, sintaxis, SEM-01 a SEM-15, L1-L6, 28 derivaciones, LLVM, JIT y entrada.")
    print("Incluye el menú financiero, el ahorro mensual, el sistema tributario y sus resultados reales.")
    print("Las pruebas automáticas verifican además operadores, tipos, ámbitos, ciclos y casos límite.")
    return fallidas == 0
