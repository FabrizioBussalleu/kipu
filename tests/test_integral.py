# Reúne pruebas integrales de tokens, programas tributarios, diagnósticos y derivaciones.
import io
import os
import subprocess
import sys
import tempfile
import unittest
from antlr4 import InputStream

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(RAIZ, "src"))
sys.path.insert(0, os.path.join(RAIZ, "scripts"))
sys.path.insert(0, os.path.join(RAIZ, "tests"))

from construcciones import CONSTRUCCIONES
from derivaciones import analizar, derivacion_izquierda
from ejecutor import ejecutar, verificar_ir
from gramatica_bnf import producciones
from kipu import compilar
from generated.KipuLexer import KipuLexer
from verificar_gramatica import verificar


def casos(carpeta):
    # Devuelve los programas de una categoría de pruebas en orden estable.
    ruta = os.path.join(RAIZ, "tests", carpeta)
    return [os.path.join(ruta, nombre) for nombre in sorted(os.listdir(ruta)) if nombre.endswith(".kp")]


def diagnosticos_esperados(ruta):
    # La primera línea de cada caso contiene código y línea esperados.
    with open(ruta, encoding="utf-8") as archivo:
        cabecera = archivo.readline().strip()
    return cabecera.split(":", 1)[1].split()


class PruebasIntegrales(unittest.TestCase):
    # El lexer debe reconocer al menos una muestra de cada categoría con nombre.
    # La igualdad de conjuntos detecta tanto faltantes como categorías inesperadas.
    def test_categorias_de_tokens(self):
        # Una muestra de cada palabra, operador, delimitador y literal del lexer.
        fuente = ("var const entero decimal porcentaje booleano texto monto PEN USD EUR "
                  "si sino mientras para desde hasta paso regla retornar mostrar leer "
                  "convertir y o no verdadero falso mod "
                  "+= -= == != <= >= < > = + - * / ( ) { } ; , : "
                  "18% 2.5 7 \"hola\" nombre // comentario\n")
        lexer = KipuLexer(InputStream(fuente))
        nombres = {KipuLexer.symbolicNames[token.type] for token in lexer.getAllTokens()}
        esperados = {
            "VAR", "CONST", "ENTERO", "DECIMAL", "PORCENTAJE", "BOOLEANO",
            "TEXTO", "MONTO", "MONEDA", "SI", "SINO", "MIENTRAS", "PARA",
            "DESDE", "HASTA", "PASO", "REGLA", "RETORNAR", "MOSTRAR", "LEER",
            "CONVERTIR", "Y", "O", "NO", "VERDADERO", "FALSO", "MOD",
            "MAS_ASIG", "MENOS_ASIG", "IGUAL", "DIFERENTE", "MENOR_IGUAL",
            "MAYOR_IGUAL", "MENOR", "MAYOR", "ASIG", "SUMA", "RESTA", "MULT",
            "DIV", "PAR_IZQ", "PAR_DER", "LLAVE_IZQ", "LLAVE_DER", "PUNTO_COMA",
            "COMA", "DOS_PUNTOS", "LIT_PORCENTAJE", "NUM_DECIMAL", "NUM_ENTERO",
            "CADENA", "ID",
        }
        self.assertEqual(nombres, esperados)

    def test_varias_entradas_invalidas_sin_resultados_provisionales(self):
        # Tres datos mal escritos deben aparecer en un diagnóstico conjunto.
        # El código no cero y la ausencia del resultado evitan validar cálculos provisionales.
        ruta = os.path.join(RAIZ, "tests", "integral_tributario.kp")
        compilador = os.path.join(RAIZ, "src", "kipu.py")
        with tempfile.TemporaryDirectory() as carpeta:
            ir = os.path.join(carpeta, "programa.ll")
            proceso = subprocess.run(
                [sys.executable, compilador, ruta, "--llvm", ir, "--ejecutar"],
                input="Ana\nabc\nxyz\nquizas\n", text=True, capture_output=True, check=False)
        self.assertNotEqual(proceso.returncode, 0)
        self.assertIn("Valor 'abc': se esperaba entero", proceso.stderr)
        self.assertIn("Valor 'xyz': se esperaba decimal", proceso.stderr)
        self.assertIn("Valor 'quizas': se esperaba booleano", proceso.stderr)
        self.assertNotIn("RESULTADO TRIBUTARIO", proceso.stdout)
        self.assertNotIn("CONTROL INTERNO", proceso.stdout)

    # Compila una vez y compara la salida completa de cinco estados de facturación.
    # Incluye cuenta inactiva, cero pedidos y tasas cero y positiva.
    def test_facturacion_completa(self):
        ruta = os.path.join(RAIZ, "tests", "integral_tributario.kp")
        resultado = compilar(ruta=ruta, hasta="llvm")
        self.assertEqual(resultado.errores, [])
        self.assertIsNotNone(resultado.ir)
        verificar_ir(resultado.ir)

        # Resultados calculados con céntimos: 2 pedidos = 50.10 + 9.02 + 2.00.
        # Tres pedidos = 75.15 + 13.53 + 3.00; convertir multiplica y redondea.
        cabecera = (
            "============================================\n"
            "        SISTEMA DE FACTURACION KIPU\n"
            "============================================\n\n"
            "Cliente:\n\nValor por pedido: 25.05 PEN\n\n"
            "Cantidad de pedidos:\n\nTasa de cambio a USD:\n\n"
            "Cuenta activa (verdadero/falso):\n\n"
            "--------------------------------------------\n"
            "           RESULTADO TRIBUTARIO\n"
            "--------------------------------------------\n\n")
        escenarios = [
            ("Ana\n2\n0.5\nverdadero\n",
             "Cliente: Ana\nCantidad de pedidos: 2\nValor por pedido: 25.05 PEN\n\n"
             "Subtotal:          50.10 PEN\nIGV (18%):         9.02 PEN\n"
             "Gestion:           2.00 PEN\n\n--------------------------------------------\n"
             "Estado: Aprobado\nTotal PEN:         61.12 PEN\n"
             "Total USD:         30.56 USD\nTotal EUR:         15.28 EUR\n"
             "--------------------------------------------\n\nCONTROL INTERNO\n\n"
             "Revisados: 2\nPares: 1\nPromedio: 1.0\nTasa IGV: 18%\nActivo: verdadero\n\n"
             "============================================\n"),
            ("Luis\n0\n0.5\nverdadero\n",
             "Cliente: Luis\nCantidad de pedidos: 0\nValor por pedido: 25.05 PEN\n\n"
             "Subtotal:          0.00 PEN\nIGV (18%):         0.00 PEN\n"
             "Gestion:           0.00 PEN\n\n--------------------------------------------\n"
             "Estado: Sin cobro\nTotal PEN:         0.00 PEN\n"
             "--------------------------------------------\n\nCONTROL INTERNO\n\n"
             "Revisados: 0\nPares: 0\nPromedio: 0.0\nTasa IGV: 18%\nActivo: verdadero\n\n"
             "============================================\n"),
            ("Sol\n3\n0.0\nfalso\n",
             "Cliente: Sol\nCantidad de pedidos: 3\nValor por pedido: 25.05 PEN\n\n"
             "Subtotal:          75.15 PEN\nIGV (18%):         13.53 PEN\n"
             "Gestion:           3.00 PEN\n\n--------------------------------------------\n"
             "Estado: Sin cobro\nTotal PEN:         91.68 PEN\n"
             "--------------------------------------------\n\nCONTROL INTERNO\n\n"
             "Revisados: 3\nPares: 1\nPromedio: 1.5\nTasa IGV: 18%\nActivo: falso\n\n"
             "============================================\n"),
            ("Eva\n3\n0.0\nverdadero\n",
             "Cliente: Eva\nCantidad de pedidos: 3\nValor por pedido: 25.05 PEN\n\n"
             "Subtotal:          75.15 PEN\nIGV (18%):         13.53 PEN\n"
             "Gestion:           3.00 PEN\n\n--------------------------------------------\n"
             "Estado: Sin cobro\nTotal PEN:         91.68 PEN\n"
             "--------------------------------------------\n\nCONTROL INTERNO\n\n"
             "Revisados: 3\nPares: 1\nPromedio: 1.5\nTasa IGV: 18%\nActivo: verdadero\n\n"
             "============================================\n"),
            ("Noe\n3\n0.25\nverdadero\n",
             "Cliente: Noe\nCantidad de pedidos: 3\nValor por pedido: 25.05 PEN\n\n"
             "Subtotal:          75.15 PEN\nIGV (18%):         13.53 PEN\n"
             "Gestion:           3.00 PEN\n\n--------------------------------------------\n"
             "Estado: Aprobado\nTotal PEN:         91.68 PEN\n"
             "Total USD:         22.92 USD\nTotal EUR:         22.92 EUR\n"
             "--------------------------------------------\n\nCONTROL INTERNO\n\n"
             "Revisados: 3\nPares: 1\nPromedio: 1.5\nTasa IGV: 18%\nActivo: verdadero\n\n"
             "============================================\n"),
        ]
        entrada_original = sys.stdin
        try:
            for entrada, salida_esperada in escenarios:
                with self.subTest(entrada=entrada.splitlines()[0]):
                    sys.stdin = io.StringIO(entrada)
                    codigo, salida = ejecutar(resultado.ir, eco=False)
                    self.assertEqual(codigo, 0)
                    self.assertEqual(salida, cabecera + salida_esperada)
        finally:
            sys.stdin = entrada_original

    # Los casos inválidos van separados para que un error no oculte otro diagnóstico.
    def test_errores_lexicos(self):
        for ruta in casos("lexico"):
            esperado = diagnosticos_esperados(ruta)
            if esperado == ["OK"]:
                continue
            with self.subTest(archivo=os.path.basename(ruta)):
                resultado = compilar(ruta=ruta, hasta="lexico")
                obtenido = [f"{error.codigo}@{error.linea}" for error in resultado.errores]
                self.assertEqual(obtenido, esperado)

    def test_errores_sintacticos(self):
        for ruta in casos(os.path.join("sintactico", "invalidos")):
            with self.subTest(archivo=os.path.basename(ruta)):
                resultado = compilar(ruta=ruta, hasta="sintactico")
                esperado = diagnosticos_esperados(ruta)
                obtenido = [f"{error.codigo}@{error.linea}" for error in resultado.errores]
                self.assertEqual(obtenido[0], esperado[0])

    def test_todos_los_errores_semanticos(self):
        encontrados = set()
        for ruta in casos(os.path.join("semantico", "invalidos")):
            with self.subTest(archivo=os.path.basename(ruta)):
                resultado = compilar(ruta=ruta, hasta="semantico")
                esperado = diagnosticos_esperados(ruta)
                obtenido = [f"{error.codigo}@{error.linea}" for error in resultado.errores]
                self.assertEqual(obtenido, esperado)
                for error in resultado.errores:
                    encontrados.add(error.codigo)
        self.assertEqual(encontrados, {f"SEM-{numero:02d}" for numero in range(1, 16)})

    def test_regla_local_informa_limitacion(self):
        codigo = "si (verdadero) { regla local(): entero { retornar 1; } mostrar(local()); }"
        resultado = compilar(codigo=codigo, hasta="llvm")
        self.assertEqual(resultado.codigos(), ["SEM-15"])
        self.assertIsNone(resultado.ir)

    def test_pasos_positivos_negativos_y_cero(self):
        # El paso positivo y negativo recorren límites distintos; cero no debe iterar.
        # También se prueba un cero calculado en ejecución, no solo un literal.
        escenarios = [
            ("1", "1", "3", "6\n"),
            ("-1", "3", "1", "6\n"),
            ("0", "1", "3", "0\n"),
            ("2 - 2", "1", "3", "0\n"),
        ]
        for paso, inicio, fin, esperado in escenarios:
            with self.subTest(paso=paso):
                codigo = (f"var incremento: entero = {paso}; var suma: entero = 0; "
                          f"para indice desde {inicio} hasta {fin} paso incremento {{ suma += indice; }} "
                          "mostrar(suma);")
                resultado = compilar(codigo=codigo, hasta="llvm")
                self.assertEqual(resultado.errores, [])
                verificar_ir(resultado.ir)
                self.assertEqual(ejecutar(resultado.ir, eco=False), (0, esperado))

    def test_gramatica_y_28_derivaciones(self):
        # L1-L6 no deben tener infracciones y las 28 derivaciones deben seguir la BNF.
        self.assertEqual(verificar(os.path.join(RAIZ, "grammar", "Kipu.g4")), [])
        reglas = producciones()
        cantidad = 0
        for construccion in CONSTRUCCIONES:
            for indice in construccion["derivar"]:
                ejemplo = construccion["ejemplos"][indice]
                arbol, parser, vigilante, completo = analizar(ejemplo, construccion["regla_antlr"])
                self.assertEqual(vigilante.errores, [])
                self.assertEqual(vigilante.ambiguedades, [])
                self.assertTrue(completo)
                for _, produccion in derivacion_izquierda(arbol, parser)[1:]:
                    self.assertIn(produccion[1], reglas[produccion[0]])
                cantidad += 1
        self.assertEqual(cantidad, 28)
