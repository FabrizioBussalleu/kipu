# Verifica y ejecuta el IR mediante JIT: compila en memoria al iniciar el programa.
# llvmlite.binding controla LLVM y ctypes permite que el IR llame a funciones Python.
"""Ejecución JIT del LLVM IR generado para Kipu, usando llvmlite (MCJIT).

Provee el runtime de salida (kipu_imprimir_*) como funciones de Python expuestas por ctypes,
de modo que el mismo IR funciona en Windows, Linux y macOS sin depender de printf.
Para un ejecutable nativo opcional se usa runtime/kipu_runtime.c.
"""
from __future__ import annotations

import ctypes
import math
import sys
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP

import llvmlite.binding as llvm

MONEDAS = ["PEN", "USD", "EUR"]
_inicializado = False


# Prepara el procesador y ensamblador locales una sola vez para las ejecuciones JIT.
def _inicializar() -> None:
    global _inicializado
    if _inicializado:
        return
    try:                       # llvmlite < 0.45 requiere initialize(); en versiones nuevas ya no existe
        llvm.initialize()
    except Exception:          # noqa: BLE001
        pass
    llvm.initialize_native_target()
    llvm.initialize_native_asmprinter()
    _inicializado = True


# --- formato de valores (idéntico al de runtime/kipu_runtime.c) ----------------------
# Recibe un valor y devuelve el texto con el formato visible de Kipu.
def formato_monto(centimos: int, moneda: int) -> str:
    if centimos < 0:
        signo = "-"
    else:
        signo = ""
    c = abs(centimos)
    return f"{signo}{c // 100}.{c % 100:02d} {MONEDAS[moneda]}"


# Recibe un valor y devuelve el texto con el formato visible de Kipu.
def formato_porcentaje(valor: int) -> str:
    if valor < 0:
        signo = "-"
    else:
        signo = ""
    v = abs(valor)                       # fracción x 10^4: 1800 -> 18%, 1250 -> 12.5%
    entero, resto = divmod(v, 100)
    if resto == 0:
        return f"{signo}{entero}%"
    return f"{signo}{entero}.{resto:02d}".rstrip("0") + "%"


# Recibe un valor y devuelve el texto con el formato visible de Kipu.
def formato_decimal(x: float) -> str:
    s = f"{x:.6f}".rstrip("0")
    if s.endswith("."):
        return s + "0"
    return s


# El IR llama a funciones con nombres kipu_*; esta clase aporta sus versiones Python.
# Los callbacks de ctypes exponen direcciones invocables por LLVM y deben seguir vivos.
class Runtime:
    """Implementa las funciones kipu_imprimir_* y acumula la salida."""

    # eco decide si se imprime al usuario; salida conserva el texto para las pruebas.
    # errores_entrada registra todos los valores inválidos antes de terminar el JIT.
    def __init__(self, eco: bool = True):
        self.salida: list[str] = []
        self.eco = eco
        self._cadenas = []
        self.errores_entrada = []
        self._mostrado = 0
        # Cada firma declara el tipo de argumentos y retorno que LLVM espera.
        funciones_runtime = {
            "kipu_imprimir_entero": (ctypes.CFUNCTYPE(None, ctypes.c_int64), self.imprimir_entero),
            "kipu_imprimir_decimal": (ctypes.CFUNCTYPE(None, ctypes.c_double), self.imprimir_decimal),
            "kipu_imprimir_monto": (ctypes.CFUNCTYPE(None, ctypes.c_int64, ctypes.c_int32), self.imprimir_monto),
            "kipu_imprimir_porcentaje": (ctypes.CFUNCTYPE(None, ctypes.c_int64), self.imprimir_porcentaje),
            "kipu_imprimir_booleano": (ctypes.CFUNCTYPE(None, ctypes.c_int32), self.imprimir_booleano),
            "kipu_imprimir_texto": (ctypes.CFUNCTYPE(None, ctypes.c_char_p), self.imprimir_texto),
            "kipu_imprimir_separador": (ctypes.CFUNCTYPE(None), self.imprimir_separador),
            "kipu_imprimir_fin_linea": (ctypes.CFUNCTYPE(None), self.imprimir_fin_linea),
            "kipu_texto_igual": (ctypes.CFUNCTYPE(ctypes.c_int32, ctypes.c_char_p, ctypes.c_char_p), self.textos_iguales),
            "kipu_texto_concatenar": (ctypes.CFUNCTYPE(ctypes.c_void_p, ctypes.c_char_p, ctypes.c_char_p), self.concatenar_textos),
            "kipu_leer_entero": (ctypes.CFUNCTYPE(ctypes.c_int64), self.leer_entero),
            "kipu_leer_decimal": (ctypes.CFUNCTYPE(ctypes.c_double), self.leer_decimal),
            "kipu_leer_monto": (ctypes.CFUNCTYPE(ctypes.c_int64), self.leer_monto),
            "kipu_leer_porcentaje": (ctypes.CFUNCTYPE(ctypes.c_int64), self.leer_porcentaje),
            "kipu_leer_booleano": (ctypes.CFUNCTYPE(ctypes.c_int32), self.leer_booleano),
            "kipu_leer_texto": (ctypes.CFUNCTYPE(ctypes.c_void_p), self.leer_texto),
        }
        # add_symbol une cada nombre declarado en el IR con la dirección del callback.
        # _refs evita que Python libere el callback mientras el código JIT lo usa.
        self._refs = []                   # mantiene vivos los callbacks
        for nombre, (prototipo, funcion) in funciones_runtime.items():
            callback = prototipo(funcion)
            self._refs.append(callback)
            llvm.add_symbol(nombre, ctypes.cast(callback, ctypes.c_void_p).value)

    # Recibe un i64 del IR y añade sus dígitos decimales a la salida pendiente.
    def imprimir_entero(self, valor):
        self._w(str(valor))

    # Recibe un double y lo formatea sin ceros finales innecesarios.
    def imprimir_decimal(self, valor):
        self._w(formato_decimal(valor))

    # Recibe céntimos y código de moneda; muestra dos decimales y PEN/USD/EUR.
    def imprimir_monto(self, centimos, moneda):
        self._w(formato_monto(centimos, moneda))

    # Recibe el porcentaje escalado y lo convierte al texto visible con %.
    def imprimir_porcentaje(self, valor):
        self._w(formato_porcentaje(valor))

    # Recibe 0 o 1 de LLVM y añade falso o verdadero, respectivamente.
    def imprimir_booleano(self, valor):
        if valor:
            self._w("verdadero")
        else:
            self._w("falso")

    # Recibe bytes UTF-8 del programa JIT y añade su texto decodificado.
    def imprimir_texto(self, texto):
        self._w(texto.decode("utf-8"))

    # Inserta un espacio entre argumentos de mostrar, sin terminar la línea.
    def imprimir_separador(self):
        self._w(" ")

    # Termina una llamada mostrar añadiendo el salto de línea pendiente.
    def imprimir_fin_linea(self):
        self._w("\n")

    # Devuelve 1 si los dos textos recibidos son iguales y 0 si difieren.
    def textos_iguales(self, izquierda, derecha):
        return int(izquierda == derecha)

    # Une dos buffers y conserva el resultado para que LLVM pueda usarlo.
    def concatenar_textos(self, izquierda, derecha):
        return self._guardar_cadena(izquierda + derecha)

    # Lee un valor de entrada y devuelve su representación para el programa JIT.
    def leer_entero(self):
        return self._leer(self._entero, 0, "entero")

    # Lee un valor de entrada y devuelve su representación para el programa JIT.
    def leer_decimal(self):
        return self._leer(self._decimal, 0.0, "decimal")

    # Lee un valor de entrada y devuelve su representación para el programa JIT.
    def leer_monto(self):
        return self._leer(self._monto, 0, "monto")

    # Lee un valor de entrada y devuelve su representación para el programa JIT.
    def leer_porcentaje(self):
        return self._leer(self._porcentaje, 0, "porcentaje")

    # Lee un valor de entrada y devuelve su representación para el programa JIT.
    def leer_booleano(self):
        return self._leer(self._booleano, 0, "booleano")

    # Lee un valor de entrada y devuelve su representación para el programa JIT.
    def leer_texto(self):
        texto = self._leer(str, "", "texto")
        return self._guardar_cadena(texto.encode("utf-8"))

    # Acumula todo texto producido por mostrar; no lo imprime de inmediato.
    def _w(self, texto: str) -> None:
        self.salida.append(texto)

    # Imprime únicamente el texto nuevo cuando eco está activo; _mostrado evita repetirlo.
    def mostrar_salida(self):
        # Antes de leer aparecen los mensajes que piden datos al usuario.
        if self.eco:
            sys.stdout.write("".join(self.salida[self._mostrado:]))
            sys.stdout.flush()
            self._mostrado = len(self.salida)

    # Conserva el buffer para que su dirección siga válida durante la ejecución JIT.
    def _guardar_cadena(self, datos: bytes) -> int:
        # El buffer debe vivir hasta que termine main; LLVM conserva su dirección.
        buffer = ctypes.create_string_buffer(datos)
        self._cadenas.append(buffer)
        return ctypes.addressof(buffer)

    @staticmethod
    # Usa Decimal y ROUND_HALF_UP para convertir texto decimal a una unidad entera exacta.
    def _escalar(texto: str, escala: int) -> int:
        valor = int((Decimal(texto) * escala).quantize(Decimal(1), rounding=ROUND_HALF_UP))
        if not -(2**63) <= valor < 2**63:
            raise ValueError("Valor fuera del rango de i64.")
        return valor

    @staticmethod
    # Convierte texto a entero y comprueba el rango de 64 bits.
    def _entero(texto: str) -> int:
        valor = int(texto)
        if not -(2**63) <= valor < 2**63:
            raise ValueError("Entero fuera del rango de i64.")
        return valor

    # Convierte texto monetario a céntimos mediante Decimal.
    def _monto(self, texto: str) -> int:
        return self._escalar(texto, 100)

    @staticmethod
    # Convierte texto a decimal finito para la entrada JIT.
    def _decimal(texto: str) -> float:
        valor = float(texto)
        if not math.isfinite(valor):
            raise ValueError("Se esperaba un decimal finito.")
        return valor

    # Valida el rango porcentual y devuelve su valor escalado.
    def _porcentaje(self, texto: str) -> int:
        limpio = texto.strip()
        if limpio.endswith("%"):
            limpio = limpio[:-1]
        valor = Decimal(limpio)
        if not Decimal(0) <= valor <= Decimal(100):
            raise ValueError("Porcentaje fuera de 0 a 100.")
        return self._escalar(str(valor), 100)

    @staticmethod
    # Convierte verdadero/falso a 1/0 para LLVM.
    def _booleano(texto: str) -> int:
        valor = texto.strip().lower()
        if valor not in ("verdadero", "falso"):
            raise ValueError("Se esperaba 'verdadero' o 'falso'.")
        return int(valor == "verdadero")

    # Recibe conversor, valor provisional y nombre del tipo; devuelve el dato convertido.
    # Si falla, registra valor y tipo y usa el provisional para alcanzar otras lecturas.
    def _leer(self, convertir, defecto, tipo_esperado):
        if self.errores_entrada:
            # Tras un error, los cálculos con valores provisionales no se presentan como válidos.
            # Un pedido genérico permite completar las lecturas que faltan.
            if self.eco:
                print(f"Ingrese un valor de tipo {tipo_esperado}:")
        else:
            self.mostrar_salida()
        try:
            valor = input()
            return convertir(valor)
        except (ValueError, OverflowError, InvalidOperation, EOFError) as exc:
            if isinstance(exc, EOFError):
                valor = "<fin de entrada>"
            self.errores_entrada.append(
                f"Valor {valor!r}: se esperaba {tipo_esperado}. {exc}")
            return defecto

    @property
    # Devuelve la salida acumulada como una sola cadena.
    def texto(self) -> str:
        return "".join(self.salida)


# Recibe IR textual, lo analiza y pide a LLVM verificar tipos, bloques y saltos.
# Devuelve el módulo comprobado; un IR inválido no debe llegar a MCJIT.
def verificar_ir(codigo_ir: str):
    _inicializar()
    modulo = llvm.parse_assembly(codigo_ir)
    modulo.verify()
    return modulo


# Recibe IR y eco; devuelve el código que retornó main y el texto de salida.
# MCJIT compila el módulo en memoria y permite llamar a main mediante ctypes.
def ejecutar(codigo_ir: str, eco: bool = True) -> tuple[int, str]:
    """Compila el IR con MCJIT, ejecuta main() y devuelve (código de salida, salida estándar)."""
    _inicializar()
    runtime = Runtime(eco=eco)
    modulo = verificar_ir(codigo_ir)
    triple = llvm.get_process_triple()
    if sys.platform.startswith("win") and not triple.endswith("-elf"):
        triple += "-elf"          # MCJIT en Windows trabaja con objetos ELF en memoria
    modulo.triple = triple
    destino = llvm.Target.from_triple(triple).create_target_machine()
    # MCJIT compila el IR en memoria y obtiene la dirección de main sin crear un EXE.
    # CFUNCTYPE convierte esa dirección en una función llamable desde Python.
    with llvm.create_mcjit_compiler(modulo, destino) as motor:
        motor.finalize_object()
        motor.run_static_constructors()
        direccion = motor.get_function_address("main")
        main = ctypes.CFUNCTYPE(ctypes.c_int32)(direccion)
        codigo = main()
    if runtime.errores_entrada:
        # No se libera la salida provisional: el driver informa todos los errores y sale con 1.
        detalles = "\n".join(runtime.errores_entrada)
        raise ValueError(f"Entrada Kipu inválida:\n{detalles}")
    runtime.mostrar_salida()
    return codigo, runtime.texto
