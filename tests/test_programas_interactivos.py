# Comprueba los dos programas interactivos con entradas y resultados verificables.
import io
import os
import subprocess
import sys
import tempfile
import unittest
from decimal import Decimal, ROUND_HALF_UP

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(RAIZ, "src"))
from ejecutor import ejecutar, verificar_ir
from kipu import compilar

CALCULADORA = os.path.join(RAIZ, "ejemplos", "calculadora_financiera.kp")
AHORRO = os.path.join(RAIZ, "ejemplos", "ahorro_mensual.kp")


def ejecutar_con_entrada(ir, entrada):
    # El JIT recibe las mismas líneas que escribiría una persona en el menú.
    anterior = sys.stdin
    try:
        sys.stdin = io.StringIO(entrada)
        return ejecutar(ir, eco=False)
    finally:
        sys.stdin = anterior


class PruebasProgramasInteractivos(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.ir = {}
        for ruta in (CALCULADORA, AHORRO):
            resultado = compilar(ruta=ruta, hasta="llvm")
            if resultado.errores:
                raise AssertionError([str(error) for error in resultado.errores])
            verificar_ir(resultado.ir)
            cls.ir[ruta] = resultado.ir

    def test_calculadora_operaciones_repetidas_y_salida(self):
        entrada = "1\n1000\n10%\n2\n2\n1\n100\n0.25\n2\n2\n10\n4\n3\n100\n10%\n99\n4\n"
        codigo, salida = ejecutar_con_entrada(self.ir[CALCULADORA], entrada)
        self.assertEqual(codigo, 0)
        self.assertEqual(salida.count("CALCULADORA FINANCIERA KIPU"), 6)
        for resultado in ("Interes simple:      200.00 PEN", "Capital mas interes: 1200.00 PEN",
                          "Equivalente:         25.00 USD", "Equivalente:         40.00 PEN",
                          "Ahorro:              10.00 PEN", "Precio final:        90.00 PEN",
                          "Opcion inexistente", "Fin de la calculadora."):
            self.assertIn(resultado, salida)

    def test_calculadora_valores_financieros_invalidos(self):
        entrada = "1\n-10\n10%\n-2\n2\n1\n-100\n0.25\n2\n2\n10\n0\n3\n-100\n10%\n4\n"
        codigo, salida = ejecutar_con_entrada(self.ir[CALCULADORA], entrada)
        self.assertEqual(codigo, 0)
        self.assertIn("capital y los periodos no pueden ser negativos", salida)
        self.assertEqual(salida.count("la tasa debe ser positiva"), 2)
        self.assertIn("el precio no puede ser negativo", salida)
        self.assertNotIn("Precio final:", salida)

    def test_calculadora_direccion_inexistente_y_periodo_cero(self):
        codigo, salida = ejecutar_con_entrada(self.ir[CALCULADORA], "2\n3\n1\n100\n10%\n0\n4\n")
        self.assertEqual(codigo, 0)
        self.assertIn("Direccion inexistente", salida)
        self.assertIn("Interes simple:      0.00 PEN", salida)

    def test_calculadora_porcentaje_fuera_de_rango(self):
        with self.assertRaisesRegex(ValueError, "se esperaba porcentaje"):
            ejecutar_con_entrada(self.ir[CALCULADORA], "3\n100\n101%\n4\n")

    def test_interes_simple_redondea_una_vez(self):
        # 0.05 x 3 x 50% = 0.075; el redondeo final debe ser 0.08 PEN.
        codigo, salida = ejecutar_con_entrada(self.ir[CALCULADORA], "1\n0.05\n50%\n3\n4\n")
        self.assertEqual(codigo, 0)
        self.assertIn("Interes simple:      0.08 PEN", salida)
        self.assertIn("Capital mas interes: 0.13 PEN", salida)

    def test_calculadora_tipo_incorrecto_termina_con_error(self):
        # Verifica el código de salida del proceso completo, no solo la excepción del JIT.
        with tempfile.TemporaryDirectory() as carpeta:
            proceso = subprocess.run(
                [sys.executable, os.path.join(RAIZ, "src", "kipu.py"), CALCULADORA,
                 "--llvm", os.path.join(carpeta, "programa.ll"), "--ejecutar"],
                input="1\nabc\n10%\n2\n4\n", text=True, encoding="utf-8",
                capture_output=True, check=False)
        self.assertNotEqual(proceso.returncode, 0)
        self.assertIn("Valor 'abc': se esperaba monto", proceso.stderr)
        self.assertNotIn("Interes simple:", proceso.stdout)

    def test_ahorro_resultados_calculados_independientemente(self):
        inicial = Decimal("100.00")
        aporte = Decimal("10.00")
        tasa = Decimal("0.10")
        saldo = inicial
        esperados = []
        for mes in range(1, 3):
            interes = (saldo * tasa).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
            saldo = saldo + interes + aporte
            esperados.append(f"Mes {mes} | Saldo: {saldo:.2f} PEN")
        codigo, salida = ejecutar_con_entrada(self.ir[AHORRO], "100\n10\n10%\n2\n")
        self.assertEqual(codigo, 0)
        self.assertIn("Saldo inicial:      100.00 PEN", salida)
        for linea in esperados:
            self.assertIn(linea, salida)
        self.assertIn("Total aportado:     20.00 PEN", salida)
        self.assertIn("Intereses generados: 22.00 PEN", salida)
        self.assertIn("Saldo final:        142.00 PEN", salida)

    def test_ahorro_cero_meses_y_limites(self):
        codigo, salida = ejecutar_con_entrada(self.ir[AHORRO], "100\n10\n10%\n0\n")
        self.assertEqual(codigo, 0)
        self.assertIn("Saldo final:        100.00 PEN", salida)
        self.assertNotIn("Mes 1 | Saldo:", salida)
        for entrada in ("-1\n10\n10%\n2\n", "100\n-1\n10%\n2\n",
                        "100\n10\n10%\n-1\n", "100\n10\n10%\n37\n"):
            with self.subTest(entrada=entrada):
                _, salida = ejecutar_con_entrada(self.ir[AHORRO], entrada)
                self.assertIn("Error: saldo y aporte no negativos; meses entre 0 y 36.", salida)
                self.assertNotIn("Saldo final:", salida)

    def test_ahorro_tipos_incorrectos(self):
        for entrada, tipo in (("100\nabc\n10%\n2\n", "monto"),
                              ("100\n10\n101%\n2\n", "porcentaje"),
                              ("100\n10\n10%\nabc\n", "entero")):
            with self.subTest(tipo=tipo):
                with self.assertRaisesRegex(ValueError, "se esperaba " + tipo):
                    ejecutar_con_entrada(self.ir[AHORRO], entrada)
