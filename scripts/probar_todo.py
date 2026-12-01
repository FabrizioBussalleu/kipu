# Ejecuta la presentación detallada y luego la suite unittest completa en Windows.
import os
import sys
import unittest
from presentar_pruebas import presentar


def main():
    # Devuelve cero solo cuando pasan tanto los casos detallados como unittest.
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except AttributeError:
        pass
    # La vista detallada usa programas reales; --paso detiene la explicación por grupos.
    paso_a_paso = "--paso" in sys.argv
    casos_aprobados = presentar(paso_a_paso)
    # discover encuentra todas las clases de tests sin enumerarlas manualmente.
    raiz = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    carpeta = os.path.join(raiz, "tests")
    pruebas = unittest.defaultTestLoader.discover(carpeta)
    resultado = unittest.TextTestRunner(verbosity=1).run(pruebas)
    fallidas = len(resultado.failures) + len(resultado.errors)
    aprobadas = resultado.testsRun - fallidas - len(resultado.skipped)
    print("\n" + "=" * 44)
    print("         RESUMEN DE VALIDACIÓN KIPU")
    print("=" * 44 + "\n")
    print(f"Pruebas ejecutadas: {resultado.testsRun:>5}")
    print(f"Pruebas aprobadas:  {aprobadas:>5}")
    print(f"Pruebas fallidas:   {fallidas:>5}")
    print("Vista detallada:    APROBADA" if casos_aprobados else "Vista detallada:    FALLIDA")
    print()
    if resultado.wasSuccessful() and casos_aprobados:
        print("RESULTADO GENERAL: TODAS LAS PRUEBAS APROBADAS")
    else:
        print("RESULTADO GENERAL: HAY PRUEBAS FALLIDAS")
    print("\n" + "=" * 44)
    if resultado.wasSuccessful() and casos_aprobados:
        return 0
    return 1


if __name__ == "__main__":
    sys.exit(main())
