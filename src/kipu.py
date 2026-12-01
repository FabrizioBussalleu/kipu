# Punto de entrada del compilador: recibe un archivo Kipu y coordina sus cuatro fases.
"""Driver del compilador Kipu.

Uso:
    python src/kipu.py <archivo.kp> [opciones]

Opciones de inspección:  --tokens  --arbol  --simbolos
Opciones de fase:        --solo-lexico  --solo-sintactico
Back end (LLVM):         --llvm [salida.ll]   genera LLVM IR (por defecto junto al fuente)
                         --ejecutar          genera el IR y lo ejecuta con el JIT de LLVM

Fases: léxico (ANTLR) -> sintáctico (ANTLR) -> Visitor semántico -> Visitor LLVM.
Código de salida: 0 sin errores, 1 con errores, 2 si el archivo no existe.
"""
import argparse
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from antlr4 import CommonTokenStream, FileStream, InputStream, Token  # noqa: E402
from antlr4.tree.Tree import TerminalNode  # noqa: E402

from errores import ErrorCompilacion, RecolectorErrores  # noqa: E402
from generated.KipuLexer import KipuLexer  # noqa: E402
from generated.KipuParser import KipuParser  # noqa: E402
from visitor_semantico import VisitorSemantico  # noqa: E402

VERSION = "0.3.0"
FASES = [("LEX", "Análisis léxico"), ("SIN", "Análisis sintáctico"), ("SEM", "Análisis semántico"),
         ("GEN", "Generación LLVM IR")]


# Conserva tokens, árbol, símbolos, IR y diagnósticos producidos durante la compilación.
# Una fase posterior usa los resultados de la anterior cuando no hay errores bloqueantes.
class ResultadoCompilacion:
    # Inicia vacíos los resultados que las fases irán completando.
    def __init__(self):
        self.tokens = []
        self.arbol = None
        self.parser = None
        self.semantico = None
        self.ir = None
        self.errores: list[ErrorCompilacion] = []

    @property
    # Indica si la compilación terminó sin errores.
    def ok(self) -> bool:
        return not self.errores

    # Devuelve los códigos de todos los errores encontrados.
    def codigos(self) -> list[str]:
        return [e.codigo for e in self.errores]


# Recibe texto Kipu o una ruta y el nombre de la última fase solicitada.
# Devuelve ResultadoCompilacion con los productos disponibles y todos los errores hallados.
def compilar(codigo: str | None = None, ruta: str | None = None, hasta: str = "semantico") -> ResultadoCompilacion:
    """Ejecuta las fases del compilador. `hasta`: 'lexico', 'sintactico', 'semantico' o 'llvm'."""
    res = ResultadoCompilacion()
    entrada = FileStream(ruta, encoding="utf-8") if ruta else InputStream(codigo)

    # El lexer convierte caracteres en tokens (palabras, números y símbolos).
    # Su listener recoge errores sin imprimirlos todavía; el flujo alimenta al parser.
    lexer = KipuLexer(entrada)
    err_lex = RecolectorErrores("LEX")
    lexer.removeErrorListeners()
    lexer.addErrorListener(err_lex)
    flujo = CommonTokenStream(lexer)
    flujo.fill()
    res.tokens = [t for t in flujo.tokens if t.type != Token.EOF]
    res.errores.extend(err_lex.errores)
    if hasta == "lexico":
        return res

    # El parser comprueba cómo se ordenan los tokens y construye el árbol sintáctico.
    # Se solicita la fase aunque haya errores léxicos; después se detiene el avance.
    parser = KipuParser(flujo)
    err_sin = RecolectorErrores("SIN")
    parser.removeErrorListeners()
    parser.addErrorListener(err_sin)
    res.arbol = parser.programa()
    res.parser = parser
    res.errores.extend(err_sin.errores)
    if hasta == "sintactico" or res.errores:
        return res

    # El Visitor semántico recorre el árbol, resuelve nombres y anota tipos y símbolos.
    # Si hay errores, el generador LLVM no recibe un árbol inválido.
    sem = VisitorSemantico()
    sem.visit(res.arbol)
    res.semantico = sem
    res.errores.extend(sem.errores)
    if hasta == "semantico" or res.errores:
        return res

    # El Visitor LLVM usa esas anotaciones para pedir instrucciones al Builder.
    # IR es la representación intermedia que LLVM verifica antes de ejecutarla.
    from visitor_llvm import ErrorGeneracion, LLVMVisitor
    nombre = os.path.splitext(os.path.basename(ruta))[0] if ruta else "kipu"
    try:
        generador = LLVMVisitor(nombre)
        res.ir = str(generador.visit(res.arbol))
        from ejecutor import verificar_ir
        verificar_ir(res.ir)
    except ErrorGeneracion as exc:
        res.errores.append(exc.error)
    except RuntimeError as exc:
        res.ir = None
        res.errores.append(ErrorCompilacion("GEN", "GEN-01", 1, 1, f"LLVM IR inválido: {exc}"))
    return res


# ----------------------------------------------------------------------------
# Presentación de resultados
# ----------------------------------------------------------------------------
# Recibe el resultado léxico y muestra token, posición y lexema para inspección.
def imprimir_tokens(res: ResultadoCompilacion) -> None:
    nombres = KipuLexer.symbolicNames
    print(f"{'#':>4}  {'Lín:Col':<9} {'Token':<16} Lexema")
    print("-" * 52)
    for i, t in enumerate(res.tokens, 1):
        print(f"{i:>4}  {f'{t.line}:{t.column + 1}':<9} {nombres[t.type]:<16} {t.text}")


# Recorre el árbol de ANTLR y lo dibuja con ramas; ayuda a explicar el parser.
def imprimir_arbol(nodo, parser, prefijo: str = "", ultimo: bool = True, raiz: bool = True) -> None:
    conector = "" if raiz else ("└── " if ultimo else "├── ")
    if isinstance(nodo, TerminalNode):
        tok = nodo.getSymbol()
        etiqueta = "EOF" if tok.type == Token.EOF else f"{KipuLexer.symbolicNames[tok.type]} '{tok.text}'"
    else:
        etiqueta = parser.ruleNames[nodo.getRuleIndex()]
        if nodo.getChildCount() == 0:
            etiqueta += "  (ε)"
    print(prefijo + conector + etiqueta)
    if isinstance(nodo, TerminalNode):
        return
    hijos = list(nodo.getChildren()) if nodo.getChildCount() else []
    nuevo_prefijo = prefijo + ("" if raiz else ("    " if ultimo else "│   "))
    for i, hijo in enumerate(hijos):
        imprimir_arbol(hijo, parser, nuevo_prefijo, i == len(hijos) - 1, False)


# Recorre todos los ámbitos y muestra qué símbolo, tipo y posición guarda cada uno.
def imprimir_simbolos(res: ResultadoCompilacion) -> None:
    print(f"{'Ámbito':<26} {'Nombre':<18} {'Categoría':<11} {'Línea':<6} Tipo")
    print("-" * 90)
    for ambito in res.semantico.tabla.todos:
        for s in ambito.simbolos.values():
            tipo = str(s.tipo) if s.tipo is not None else "(sin retorno)"
            if s.categoria == "regla":
                tipo = f"({', '.join(map(str, s.parametros))}) -> {tipo}"
            print(f"{ambito.nombre:<26} {s.nombre:<18} {s.categoria:<11} {s.linea:<6} {tipo}")


# Recibe los argumentos de consola, selecciona la fase y devuelve un código de salida.
# El resultado permite mostrar fases completadas, diagnósticos y, si se pidió, ejecutar.
def main(argv=None) -> int:
    for flujo in (sys.stdout, sys.stderr):
        try:
            flujo.reconfigure(encoding="utf-8", errors="replace")
        except AttributeError:
            pass

    ap = argparse.ArgumentParser(prog="kipu", description="Compilador del lenguaje Kipu")
    ap.add_argument("archivo", help="programa fuente .kp")
    ap.add_argument("--tokens", action="store_true", help="muestra la tabla de tokens")
    ap.add_argument("--arbol", action="store_true", help="muestra el árbol sintáctico")
    ap.add_argument("--simbolos", action="store_true", help="muestra la tabla de símbolos")
    ap.add_argument("--solo-lexico", action="store_true", help="ejecuta solo el análisis léxico")
    ap.add_argument("--solo-sintactico", action="store_true", help="ejecuta hasta el análisis sintáctico")
    ap.add_argument("--llvm", nargs="?", const="", metavar="SALIDA.ll", help="genera LLVM IR")
    ap.add_argument("--ejecutar", action="store_true", help="genera LLVM IR y lo ejecuta (JIT)")
    args = ap.parse_args(argv)

    if not os.path.isfile(args.archivo):
        print(f"Error: no existe el archivo '{args.archivo}'.", file=sys.stderr)
        return 2

    if args.solo_lexico:
        hasta = "lexico"
    elif args.solo_sintactico:
        hasta = "sintactico"
    elif args.llvm is not None or args.ejecutar:
        hasta = "llvm"
    else:
        hasta = "semantico"
    res = compilar(ruta=args.archivo, hasta=hasta)

    # Una fase omitida no informa OK: los errores previos impiden confiar en ella.
    print(f"Kipu {VERSION}  |  {args.archivo}")
    limite = {"lexico": 1, "sintactico": 2, "semantico": 3, "llvm": 4}[hasta]
    bloqueado = False
    for i, (fase, nombre) in enumerate(FASES[:limite], 1):
        n = sum(1 for e in res.errores if e.fase == fase)
        if bloqueado:
            estado = "OMITIDO (errores en fases previas)"
        elif n:
            estado = f"{n} error(es)"
        else:
            estado = "OK" + (f" ({len(res.tokens)} tokens)" if fase == "LEX" else "")
        print(f"  [{i}/{limite}] {nombre:<20} {estado}")
        if n:
            bloqueado = True

    if args.tokens:
        print()
        imprimir_tokens(res)
    if args.arbol and res.arbol is not None:
        print()
        imprimir_arbol(res.arbol, res.parser)
    if args.simbolos and res.semantico is not None:
        print()
        imprimir_simbolos(res)

    if res.ir is not None:
        # Guarda el IR como texto .ll para inspección o una compilación nativa opcional.
        destino = args.llvm or os.path.splitext(args.archivo)[0] + ".ll"
        with open(destino, "w", encoding="utf-8") as f:
            f.write(res.ir)
        print(f"\nLLVM IR escrito en {destino}")
        if args.ejecutar:
            # El JIT compila y ejecuta el IR en memoria; un error de lectura retorna 1.
            from ejecutor import ejecutar
            print("\n--- Ejecución (JIT LLVM) ---")
            sys.stdout.flush()
            try:
                codigo, _ = ejecutar(res.ir)
            except ValueError as exc:
                print(f"Error de entrada: {exc}", file=sys.stderr)
                return 1
            print(f"--- Fin (código de salida {codigo}) ---")

    print()
    if res.ok:
        print("Resultado: programa válido, sin errores.")
        return 0
    for e in res.errores:
        print(e)
    print(f"\nResultado: {len(res.errores)} error(es) encontrados.")
    return 1


if __name__ == "__main__":
    sys.exit(main())
