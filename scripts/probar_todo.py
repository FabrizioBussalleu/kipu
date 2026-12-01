# Ejecuta todas las pruebas de Kipu desde Windows y muestra un resumen numérico.
import os
import sys
import unittest
from presentar_pruebas import presentar


def main():
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except AttributeError:
        pass
    # La vista detallada usa programas reales; --paso detiene la explicación por grupos.
    paso_a_paso = "--paso" in sys.argv
    casos_aprobados = presentar(paso_a_paso)
    # discover conserva las pruebas anteriores y añade las verificaciones de cobertura.
    raiz = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    carpeta = os.path.join(raiz, "tests")
    pruebas = unittest.defaultTestLoader.discover(carpeta)
    resultado = unittest.TextTestRunner(verbosity=1).run(pruebas)
    fallidas = len(resultado.failures) + len(resultado.errors)
    aprobadas = resultado.testsRun - fallidas - len(resultado.skipped)
    print(f"Resumen: {resultado.testsRun} ejecutadas, {aprobadas} aprobadas, {fallidas} fallidas.")
    if resultado.wasSuccessful() and casos_aprobados:
        return 0
    return 1


if __name__ == "__main__":
    sys.exit(main())
