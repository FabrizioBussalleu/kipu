# Menú de demostración del compilador Kipu para Windows PowerShell.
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


def mostrar_fuente(ruta):
    # Muestra el ejemplo inválido para relacionar cada diagnóstico con su línea.
    print(f"\nCódigo fuente: {ruta}")
    with open(ruta, encoding="utf-8") as archivo:
        print(archivo.read())


def compilar(ruta, opcion=None):
    # El proceso hijo usa el mismo Python del entorno virtual que ejecuta este menú.
    sys.stdout.flush()
    comando = [sys.executable, COMPILADOR, ruta]
    if opcion == "ejecutar":
        # La salida LLVM temporal evita dejar archivos .ll entre demostraciones.
        with tempfile.TemporaryDirectory() as carpeta:
            comando.extend(["--llvm", os.path.join(carpeta, "programa.ll"), "--ejecutar"])
            return subprocess.run(comando, cwd=RAIZ, check=False).returncode
    if opcion is not None:
        comando.append(opcion)
    return subprocess.run(comando, cwd=RAIZ, check=False).returncode


def mostrar_menu():
    # Las mismas opciones se presentan después de cada ejecución.
    print("\n=== DEMOSTRACIÓN DEL COMPILADOR KIPU ===")
    print("\nPROGRAMAS INTERACTIVOS")
    print("1. Sistema de facturación tributaria")
    print("2. Calculadora financiera")
    print("3. Simulador de ahorro mensual")
    print("\nDEMOSTRACIÓN DE ERRORES")
    print("4. Error léxico")
    print("5. Error sintáctico")
    print("6. Error semántico")
    print("\nVALIDACIÓN DEL COMPILADOR")
    print("7. Pruebas completas paso a paso")
    print("8. Ejecutar todas las pruebas sin pausas")
    print("\nOTRAS OPCIONES")
    print("9. Compilar archivo personalizado")
    print("10. Salir")


def main():
    # La entrada de Kipu queda conectada a la consola para que se escriba a mano.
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

        if opcion == "10":
            print("Fin de la demostración.")
            return 0

        # Se limpia solo antes de empezar; la salida y las solicitudes de datos permanecen visibles.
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
            mostrar_fuente(LEXICO)
            compilar(LEXICO, "--solo-lexico")
        elif opcion == "5":
            mostrar_fuente(SINTACTICO)
            compilar(SINTACTICO, "--solo-sintactico")
        elif opcion == "6":
            mostrar_fuente(SEMANTICO)
            compilar(SEMANTICO)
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
            print("Opción incorrecta. Elija un número del 1 al 10.")

        try:
            input("\nPresione ENTER para regresar al menú principal...")
        except EOFError:
            print("\nFin de la demostración.")
            return 0
        os.system("cls")


if __name__ == "__main__":
    sys.exit(main())
