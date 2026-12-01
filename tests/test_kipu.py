# Ejecuta pruebas de gramática, lexer, parser, semántica, LLVM y JIT.
"""Pruebas automáticas del compilador Kipu (Hito 2).

Ejecutar desde la raíz del repositorio:
    python -m unittest discover -s tests -v

Convención de los archivos .kp de prueba: la primera línea indica el resultado esperado.
    // espera: OK
    // espera: SEM-03@4 SEM-03@5      (código de error @ línea, en orden)
Para las pruebas sintácticas inválidas solo se compara el primer error reportado,
porque ANTLR puede emitir errores adicionales durante la recuperación.
Las pruebas de LLVM (tests/llvm) comparan la salida de la ejecución JIT con el archivo .esperado.
"""
import os
import io
import re
import sys
import unittest

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(RAIZ, "src"))
sys.path.insert(0, os.path.join(RAIZ, "tests"))
sys.path.insert(0, os.path.join(RAIZ, "scripts"))

from antlr4 import CommonTokenStream, InputStream, Token  # noqa: E402

from construcciones import CONSTRUCCIONES  # noqa: E402
from errores import RecolectorErrores  # noqa: E402
from generated.KipuLexer import KipuLexer  # noqa: E402
from generated.KipuParser import KipuParser  # noqa: E402
from kipu import compilar  # noqa: E402
from visitor_semantico import DESCRIPCION_ERRORES  # noqa: E402

DIR_PRUEBAS = os.path.join(RAIZ, "tests")


# Lee los códigos esperados anotados al inicio del caso de prueba.
def esperado(ruta: str) -> list[str]:
    with open(ruta, encoding="utf-8") as f:
        cabecera = f.readline().strip()
    assert cabecera.startswith("// espera:"), f"{ruta} no tiene cabecera '// espera:'"
    valor = cabecera.split(":", 1)[1].split()
    return [] if valor == ["OK"] else valor


# Devuelve los códigos y posiciones de los errores producidos.
def obtenido(res) -> list[str]:
    return [f"{e.codigo}@{e.linea}" for e in res.errores]


# Devuelve rutas de casos de prueba dentro de la carpeta indicada.
def archivos(*partes):
    carpeta = os.path.join(DIR_PRUEBAS, *partes)
    return sorted(os.path.join(carpeta, a) for a in os.listdir(carpeta) if a.endswith(".kp"))


# Analiza el texto y devuelve los nombres de sus tokens.
def tipos_de_token(codigo: str) -> list[str]:
    lexer = KipuLexer(InputStream(codigo))
    lexer.removeErrorListeners()
    return [KipuLexer.symbolicNames[t.type] for t in lexer.getAllTokens()]


# ----------------------------------------------------------------------------
# Agrupa las pruebas de esta fase y compara cada resultado con lo esperado.
class PruebasGramatica(unittest.TestCase):
    # Comprueba este caso y señala un fallo si el resultado difiere del esperado.
    def test_lineamientos_del_curso(self):
        """Kipu.g4 no usa ?, *, +, subreglas, etiquetas ni literales en el parser."""
        from verificar_gramatica import verificar
        self.assertEqual(verificar(os.path.join(RAIZ, "grammar", "Kipu.g4")), [])

    # Comprueba este caso y señala un fallo si el resultado difiere del esperado.
    def test_derivaciones_sin_ambiguedad(self):
        """Los 35 ejemplos se reconocen completos y sin ambigüedad exacta."""
        from derivaciones import analizar, derivacion_izquierda
        from gramatica_bnf import producciones
        prods = producciones()
        for c in CONSTRUCCIONES:
            for ejemplo in c["ejemplos"]:
                with self.subTest(construccion=c["id"], ejemplo=ejemplo):
                    arbol, parser, vig, completo = analizar(ejemplo, c["regla_antlr"])
                    self.assertEqual(vig.errores, [])
                    self.assertEqual(vig.ambiguedades, [])
                    self.assertTrue(completo)
                    for _, prod in derivacion_izquierda(arbol, parser)[1:]:
                        self.assertIn(prod[1], prods[prod[0]])


# Agrupa las pruebas de esta fase y compara cada resultado con lo esperado.
class PruebasLexicas(unittest.TestCase):
    # Comprueba este caso y señala un fallo si el resultado difiere del esperado.
    def test_archivos_lexicos(self):
        for ruta in archivos("lexico"):
            with self.subTest(archivo=os.path.basename(ruta)):
                res = compilar(ruta=ruta, hasta="lexico")
                self.assertEqual(obtenido(res), esperado(ruta), [str(e) for e in res.errores])

    # Comprueba este caso y señala un fallo si el resultado difiere del esperado.
    def test_declaracion_monto(self):
        self.assertEqual(
            tipos_de_token("var s: monto<PEN> = 10.50 PEN;"),
            ["VAR", "ID", "DOS_PUNTOS", "MONTO", "MENOR", "MONEDA", "MAYOR", "ASIG",
             "NUM_DECIMAL", "MONEDA", "PUNTO_COMA"],
        )

    # Comprueba este caso y señala un fallo si el resultado difiere del esperado.
    def test_porcentaje_vs_numero(self):
        self.assertEqual(tipos_de_token("18% 18 18.5 18.5%"),
                         ["LIT_PORCENTAJE", "NUM_ENTERO", "NUM_DECIMAL", "LIT_PORCENTAJE"])

    # Comprueba este caso y señala un fallo si el resultado difiere del esperado.
    def test_palabra_clave_vs_identificador(self):
        self.assertEqual(tipos_de_token("si sino sinoCaso siguiente monto montos año"),
                         ["SI", "SINO", "ID", "ID", "MONTO", "ID", "ID"])

    # Comprueba este caso y señala un fallo si el resultado difiere del esperado.
    def test_operadores_compuestos(self):
        self.assertEqual(tipos_de_token("<= >= == != += -= < > ="),
                         ["MENOR_IGUAL", "MAYOR_IGUAL", "IGUAL", "DIFERENTE", "MAS_ASIG",
                          "MENOS_ASIG", "MENOR", "MAYOR", "ASIG"])

    # Comprueba este caso y señala un fallo si el resultado difiere del esperado.
    def test_comentarios_ignorados(self):
        self.assertEqual(tipos_de_token("a // comentario\nb"), ["ID", "ID"])

    # Comprueba este caso y señala un fallo si el resultado difiere del esperado.
    def test_sin_comentario_de_bloque(self):
        # Por lineamiento se omite el comentario de bloque: /* se reconoce como DIV MULT
        self.assertEqual(tipos_de_token("/* x */"), ["DIV", "MULT", "ID", "MULT", "DIV"])

    # Comprueba este caso y señala un fallo si el resultado difiere del esperado.
    def test_fragments_recursivos(self):
        """ID, números y cadenas se reconocen con fragments recursivos (sin * ni +)."""
        self.assertEqual(tipos_de_token('abc123 1234567 3.14159 "con \\"escape\\""'),
                         ["ID", "NUM_ENTERO", "NUM_DECIMAL", "CADENA"])


# Agrupa las pruebas de esta fase y compara cada resultado con lo esperado.
class PruebasSintacticas(unittest.TestCase):
    # Comprueba este caso y señala un fallo si el resultado difiere del esperado.
    def test_programas_validos(self):
        for ruta in archivos("sintactico", "validos"):
            with self.subTest(archivo=os.path.basename(ruta)):
                res = compilar(ruta=ruta, hasta="sintactico")
                self.assertEqual(obtenido(res), [], [str(e) for e in res.errores])

    # Comprueba este caso y señala un fallo si el resultado difiere del esperado.
    def test_programas_invalidos(self):
        for ruta in archivos("sintactico", "invalidos"):
            with self.subTest(archivo=os.path.basename(ruta)):
                res = compilar(ruta=ruta, hasta="sintactico")
                self.assertTrue(res.errores, "se esperaba al menos un error sintáctico")
                self.assertEqual(obtenido(res)[:1], esperado(ruta), [str(e) for e in res.errores])

    # Comprueba este caso y señala un fallo si el resultado difiere del esperado.
    def test_ejemplos_de_cada_construccion(self):
        """Los 5 ejemplos de cada construcción se reconocen con su regla ANTLR."""
        for c in CONSTRUCCIONES:
            for ejemplo in c["ejemplos"]:
                with self.subTest(construccion=c["id"], ejemplo=ejemplo):
                    lexer = KipuLexer(InputStream(ejemplo))
                    parser = KipuParser(CommonTokenStream(lexer))
                    errores = RecolectorErrores("SIN")
                    parser.removeErrorListeners()
                    parser.addErrorListener(errores)
                    getattr(parser, c["regla_antlr"])()
                    self.assertEqual(errores.errores, [])
                    self.assertEqual(parser.getCurrentToken().type, Token.EOF, "no se consumió toda la entrada")


# Agrupa las pruebas de esta fase y compara cada resultado con lo esperado.
class PruebasSemanticas(unittest.TestCase):
    # Comprueba este caso y señala un fallo si el resultado difiere del esperado.
    def test_programas_validos(self):
        for ruta in archivos("semantico", "validos") + archivos("..", "ejemplos"):
            with self.subTest(archivo=os.path.basename(ruta)):
                res = compilar(ruta=ruta)
                self.assertEqual(obtenido(res), [], [str(e) for e in res.errores])

    # Comprueba este caso y señala un fallo si el resultado difiere del esperado.
    def test_programas_invalidos(self):
        for ruta in archivos("semantico", "invalidos"):
            with self.subTest(archivo=os.path.basename(ruta)):
                res = compilar(ruta=ruta)
                self.assertEqual(obtenido(res), esperado(ruta), [str(e) for e in res.errores])

    # Comprueba este caso y señala un fallo si el resultado difiere del esperado.
    def test_cobertura_de_errores(self):
        """Cada error semántico SEM-01 a SEM-15 tiene al menos dos casos de prueba negativos."""
        conteo = {codigo: 0 for codigo in DESCRIPCION_ERRORES}
        for ruta in archivos("semantico", "invalidos"):
            for marca in esperado(ruta):
                conteo[marca.split("@")[0]] += 1
        faltantes = {c: n for c, n in conteo.items() if n < 2}
        self.assertEqual(faltantes, {}, "códigos con menos de 2 casos")


# Agrupa las pruebas de esta fase y compara cada resultado con lo esperado.
class PruebasLLVM(unittest.TestCase):
    # Comprueba este caso y señala un fallo si el resultado difiere del esperado.
    def test_ir_valido_y_salida_esperada(self):
        """El IR generado pasa el verificador de LLVM y la ejecución JIT produce la salida esperada."""
        from ejecutor import ejecutar, verificar_ir
        rutas = [r for r in archivos("llvm") if os.path.exists(r[:-3] + ".esperado")]
        self.assertGreaterEqual(len(rutas), 6)
        for ruta in rutas:
            with self.subTest(archivo=os.path.basename(ruta)):
                res = compilar(ruta=ruta, hasta="llvm")
                self.assertEqual(obtenido(res), [], [str(e) for e in res.errores])
                verificar_ir(res.ir)
                codigo, salida = ejecutar(res.ir, eco=False)
                with open(ruta[:-3] + ".esperado", encoding="utf-8") as f:
                    self.assertEqual(salida, f.read())
                self.assertEqual(codigo, 0)

    # Comprueba este caso y señala un fallo si el resultado difiere del esperado.
    def test_todos_los_casos_llvm_tienen_salida_esperada(self):
        self.assertTrue(all(os.path.exists(ruta[:-3] + ".esperado") for ruta in archivos("llvm")))

    # Comprueba este caso y señala un fallo si el resultado difiere del esperado.
    def test_ejemplo_detracciones(self):
        from ejecutor import ejecutar
        res = compilar(ruta=os.path.join(RAIZ, "ejemplos", "detracciones.kp"), hasta="llvm")
        self.assertTrue(res.ok, [str(e) for e in res.errores])
        _, salida = ejecutar(res.ir, eco=False)
        self.assertIn("Total cobrado: 2701.12 PEN = 720.30 USD", salida)

    # Comprueba este caso y señala un fallo si el resultado difiere del esperado.
    def test_montos_en_centimos(self):
        res = compilar(codigo="var m: monto<PEN> = 1250.50 PEN;\nmostrar(m);", hasta="llvm")
        self.assertTrue(re.search(r"store i64 125050", res.ir), "el monto debe almacenarse en céntimos (i64)")

    # Comprueba este caso y señala un fallo si el resultado difiere del esperado.
    def test_reglas_retorno_ambos_caminos_y_global(self):
        from ejecutor import ejecutar, verificar_ir
        codigo = '''var base: entero = 10;
regla elegir(x: entero): entero {
    si (x > 0) { retornar x + base; }
    sino { retornar -1; }
}
mostrar(elegir(5), elegir(-5));'''
        res = compilar(codigo=codigo, hasta="llvm")
        self.assertTrue(res.ok, [str(e) for e in res.errores])
        verificar_ir(res.ir)
        self.assertEqual(ejecutar(res.ir, eco=False), (0, "15 -1\n"))

    # Comprueba este caso y señala un fallo si el resultado difiere del esperado.
    def test_leer_y_concatenar_en_jit(self):
        from ejecutor import ejecutar, verificar_ir
        codigo = '''var numero: entero; leer(numero);
var importe: monto<PEN>; leer(importe);
var tasa: porcentaje; leer(tasa);
var activo: booleano; leer(activo);
var nombre: texto; leer(nombre);
mostrar(nombre + ":", numero, importe, tasa, activo);'''
        res = compilar(codigo=codigo, hasta="llvm")
        self.assertTrue(res.ok, [str(e) for e in res.errores])
        verificar_ir(res.ir)
        original = sys.stdin
        try:
            sys.stdin = io.StringIO("7\n12.345\n18%\nverdadero\nIGV\n")
            self.assertEqual(ejecutar(res.ir, eco=False), (0, "IGV: 7 12.35 PEN 18% verdadero\n"))
        finally:
            sys.stdin = original

    # Comprueba este caso y señala un fallo si el resultado difiere del esperado.
    def test_no_genera_llvm_si_hay_error_semantico(self):
        res = compilar(codigo="mostrar(no_declarada);", hasta="llvm")
        self.assertEqual(res.codigos(), ["SEM-01"])
        self.assertIsNone(res.ir)

    # Comprueba este caso y señala un fallo si el resultado difiere del esperado.
    def test_programa_tributario_interactivo(self):
        from ejecutor import ejecutar, verificar_ir
        ruta = os.path.join(RAIZ, "ejemplos", "hito3_tributario.kp")
        res = compilar(ruta=ruta, hasta="llvm")
        self.assertTrue(res.ok, [str(e) for e in res.errores])
        verificar_ir(res.ir)
        original = sys.stdin
        try:
            sys.stdin = io.StringIO("3\n")
            self.assertEqual(ejecutar(res.ir, eco=False),
                             (0, "Total sujeto a detracción: 884.64 PEN\nEquivalente USD: 235.93 USD\n"))
        finally:
            sys.stdin = original

    # Comprueba este caso y señala un fallo si el resultado difiere del esperado.
    def test_entrada_decimal_y_error_controlado(self):
        from ejecutor import ejecutar
        res = compilar(codigo="var x: decimal; leer(x); mostrar(x);", hasta="llvm")
        self.assertTrue(res.ok)
        original = sys.stdin
        try:
            sys.stdin = io.StringIO("2.5\n")
            self.assertEqual(ejecutar(res.ir, eco=False), (0, "2.5\n"))
            sys.stdin = io.StringIO("abc\n")
            with self.assertRaisesRegex(ValueError, "Entrada Kipu inválida"):
                ejecutar(res.ir, eco=False)
        finally:
            sys.stdin = original

    # Comprueba este caso y señala un fallo si el resultado difiere del esperado.
    def test_recursion_y_regla_sin_valor(self):
        from ejecutor import ejecutar
        codigo = '''regla fact(n: entero): entero {
    si (n <= 1) { retornar 1; }
    sino { retornar n * fact(n - 1); }
}
regla aviso() { mostrar("listo"); retornar; }
mostrar(fact(5)); aviso();'''
        res = compilar(codigo=codigo, hasta="llvm")
        self.assertTrue(res.ok, [str(e) for e in res.errores])
        self.assertEqual(ejecutar(res.ir, eco=False), (0, "120\nlisto\n"))

    # Comprueba este caso y señala un fallo si el resultado difiere del esperado.
    def test_regla_local_informa_limite_sin_fallar_el_driver(self):
        codigo = '''si (verdadero) {
    regla local(): entero { retornar 1; }
    mostrar(local());
}'''
        res = compilar(codigo=codigo, hasta="llvm")
        self.assertEqual(res.codigos(), ["SEM-15"])
        self.assertIsNone(res.ir)

    # Comprueba este caso y señala un fallo si el resultado difiere del esperado.
    def test_variable_global_no_colisiona_con_main(self):
        from ejecutor import ejecutar
        res = compilar(codigo="var main: entero = 3; mostrar(main);", hasta="llvm")
        self.assertTrue(res.ok, [str(e) for e in res.errores])
        self.assertEqual(ejecutar(res.ir, eco=False), (0, "3\n"))

    # Comprueba este caso y señala un fallo si el resultado difiere del esperado.
    def test_entrada_rechaza_porcentaje_y_entero_fuera_de_rango(self):
        from ejecutor import ejecutar
        original = sys.stdin
        try:
            for codigo, entrada in [
                ("var p: porcentaje; leer(p);", "100.001%\n"),
                ("var n: entero; leer(n);", "9223372036854775808\n"),
                ("var p: porcentaje; leer(p);", "18%%\n"),
            ]:
                with self.subTest(entrada=entrada):
                    res = compilar(codigo=codigo, hasta="llvm")
                    self.assertTrue(res.ok)
                    sys.stdin = io.StringIO(entrada)
                    with self.assertRaisesRegex(ValueError, "Entrada Kipu inválida"):
                        ejecutar(res.ir, eco=False)
        finally:
            sys.stdin = original


if __name__ == "__main__":
    unittest.main(verbosity=2)
