# Ejecuta todas las pruebas de Kipu desde Windows y muestra un resumen numérico.
import os
import sys
import unittest


def main():
    # discover incluye las 29 pruebas previas y las integrales de test_integral.py.
    raiz = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    carpeta = os.path.join(raiz, "tests")
    pruebas = unittest.defaultTestLoader.discover(carpeta)
    resultado = unittest.TextTestRunner(verbosity=1).run(pruebas)
    fallidas = len(resultado.failures) + len(resultado.errors)
    aprobadas = resultado.testsRun - fallidas - len(resultado.skipped)
    print(f"Resumen: {resultado.testsRun} ejecutadas, {aprobadas} aprobadas, {fallidas} fallidas.")
    if resultado.wasSuccessful():
        return 0
    return 1


if __name__ == "__main__":
    sys.exit(main())
