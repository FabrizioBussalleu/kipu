# Menú externo de sustentación: inicia programas Kipu y presenta errores y pruebas.
# Los cálculos y menús internos de los ejemplos siguen implementados en Kipu.
import os
import subprocess
import sys
import tempfile


RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
COMPILADOR = os.path.join(RAIZ, "src", "kipu.py")
PRUEBAS = os.path.join(RAIZ, "scripts", "probar_todo.py")
INTEGRAL = os.path.join(RAIZ, "tests", "integral_tributario.kp")
CALCULADORA = os.path.join(RAIZ, "ejemplos", "calculadora_financiera.kp")
AHORRO = os.path.join(RAIZ, "ejemplos", "ahorro_mensual.kp")
LEXICO = os.path.join(RAIZ, "tests", "lexico", "05_simbolos_invalidos.kp")
SINTACTICO = os.path.join(RAIZ, "tests", "sintactico", "invalidos", "01_falta_punto_coma.kp")
SEMANTICO = os.path.join(RAIZ, "tests", "semantico", "invalidos", "03_monedas_incompatibles.kp")
sys.path.insert(0, os.path.join(RAIZ, "src"))
from kipu import compilar as analizar


def mostrar_error(ruta, titulo):
    # Recibe archivo y tipo de demostración; compila hasta LLVM y muestra su rechazo.
    # Usa errores y resultados reales para no atribuir una etapa que no se ejecutó.
    resultado = analizar(ruta=ruta, hasta="llvm")
    print("=" * 44)
    print(f"DEMOSTRACIÓN DE ERROR {titulo}")
    print("=" * 44)
    print(f"\nArchivo: {os.path.basename(ruta)}")
    print("\n" + "-" * 44)
    print("CÓDIGO FUENTE")
    print("-" * 44 + "\n")
    with open(ruta, encoding="utf-8") as archivo:
        for numero, linea in enumerate(archivo, 1):
            print(f"{numero:>3} | {linea.rstrip()}")
    print("\n" + "-" * 44)
    print("ETAPAS DE COMPILACIÓN")
    print("-" * 44 + "\n")
    fases = (
        # El parser puede ejecutarse incluso tras un error léxico; el árbol lo confirma.
        ("LEX", "Análisis léxico", True),
        ("SIN", "Análisis sintáctico", resultado.arbol is not None),
        ("SEM", "Análisis semántico", resultado.semantico is not None),
        ("GEN", "Generación LLVM IR", resultado.ir is not None),
    )
    for codigo, nombre, ejecutada in fases:
        cantidad = sum(error.fase == codigo for error in resultado.errores)
        if cantidad:
            print(f"[ERROR]   {nombre}: {cantidad} error(es)")
        elif ejecutada:
            print(f"[OK]      {nombre}")
        else:
            print(f"[OMITIDO] {nombre}")
    print("\n" + "-" * 44)
    print("ERRORES DETECTADOS")
    print("-" * 44 + "\n")
    for numero, error in enumerate(resultado.errores, 1):
        print(f"Error {numero} - {error.codigo}")
        print(f"Línea: {error.linea} | Columna: {error.columna}")
        print(str(error) + "\n")
    print("=" * 44)
    if resultado.errores:
        print("RESULTADO: COMPILACIÓN RECHAZADA")
    else:
        print("RESULTADO: COMPILACIÓN ACEPTADA")
    print(f"Total de errores: {len(resultado.errores)}")
    print("=" * 44)


def compilar(ruta, opcion=None):
    # Recibe ruta y modo; devuelve el código de salida del proceso Kipu.
    # Usa el mismo intérprete para conservar dependencias del entorno virtual.
    sys.stdout.flush()
    comando = [sys.executable, COMPILADOR, ruta]
    if opcion == "ejecutar":
        # Un directorio temporal contiene el .ll; desaparece al terminar la ejecución.
        with tempfile.TemporaryDirectory() as carpeta:
            comando.extend(["--llvm", os.path.join(carpeta, "programa.ll"), "--ejecutar"])
            return subprocess.run(comando, cwd=RAIZ, check=False).returncode
    if opcion is not None:
        comando.append(opcion)
    return subprocess.run(comando, cwd=RAIZ, check=False).returncode


def mostrar_menu():
    # Presenta las opciones externas; al volver del programa se dibuja de nuevo.
    print("=" * 44)
    print("              COMPILADOR KIPU")
    print("=" * 44)
    print("\nPROGRAMAS INTERACTIVOS\n")
    print("  1. Sistema de facturación tributaria")
    print("  2. Calculadora financiera")
    print("  3. Simulador de ahorro mensual")
    print("\nDEMOSTRACIÓN DE ERRORES")
    print("\n  4. Error léxico")
    print("  5. Error sintáctico")
    print("  6. Error semántico")
    print("\nVALIDACIÓN DEL COMPILADOR\n")
    print("  7. Pruebas completas paso a paso")
    print("  8. Ejecutar todas las pruebas sin pausas")
    print("\nOTRAS OPCIONES\n")
    print("  9. Compilar archivo personalizado")
    print("  0. Salir")
    print("\n" + "=" * 44)


def main():
    # Conserva stdin para que cada leer de Kipu reciba lo escrito en PowerShell.
    # Devuelve cero al salir del menú; los procesos hijos muestran sus diagnósticos.
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except AttributeError:
        pass
    os.system("cls")
    while True:
        mostrar_menu()
        try:
            opcion = input("Seleccione una opción: ").strip()
        except EOFError:
            print("\nFin de la demostración.")
            return 0

        if opcion == "0":
            print("Fin de la demostración.")
            return 0

        # Limpia entre demostraciones, nunca durante una lectura de datos de Kipu.
        os.system("cls")
        if opcion == "1":
            print("\nIngrese los datos solicitados por el programa.")
            compilar(INTEGRAL, "ejecutar")
        elif opcion == "2":
            print("\nIngrese los datos solicitados por la calculadora.")
            compilar(CALCULADORA, "ejecutar")
        elif opcion == "3":
            print("\nIngrese los datos solicitados por el simulador.")
            compilar(AHORRO, "ejecutar")
        elif opcion == "4":
            mostrar_error(LEXICO, "LÉXICO")
        elif opcion == "5":
            mostrar_error(SINTACTICO, "SINTÁCTICO")
        elif opcion == "6":
            mostrar_error(SEMANTICO, "SEMÁNTICO")
        elif opcion == "7":
            sys.stdout.flush()
            subprocess.run([sys.executable, PRUEBAS, "--paso"], cwd=RAIZ, check=False)
        elif opcion == "8":
            sys.stdout.flush()
            subprocess.run([sys.executable, PRUEBAS], cwd=RAIZ, check=False)
        elif opcion == "9":
            try:
                ruta = input("Ruta del archivo .kp: ").strip().strip('"')
            except EOFError:
                print("\nNo se recibió una ruta.")
                ruta = ""
            if ruta and (not ruta.lower().endswith(".kp") or not os.path.isfile(ruta)):
                print("Indique la ruta de un archivo .kp existente.")
            elif ruta:
                print("Ingrese los datos que solicite el programa, si corresponde.")
                compilar(os.path.abspath(ruta), "ejecutar")
            else:
                print("No se indicó un archivo para ejecutar.")
        else:
            print("=" * 44)
            print("OPCIÓN INCORRECTA. Elija un número del 0 al 9.")
            print("=" * 44)

        try:
            input("\nPresione ENTER para regresar al menú principal...")
        except EOFError:
            print("\nFin de la demostración.")
            return 0
        os.system("cls")


if __name__ == "__main__":
    sys.exit(main())
