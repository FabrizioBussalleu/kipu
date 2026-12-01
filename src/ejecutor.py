"""Ejecución JIT del LLVM IR generado para Kipu, usando llvmlite (MCJIT).

Provee el runtime de salida (kipu_imprimir_*) como funciones de Python expuestas por ctypes,
de modo que el mismo IR funciona en Windows, Linux y macOS sin depender de printf.
Para un ejecutable nativo se usa runtime/kipu_runtime.c (Hito 3).
"""
from __future__ import annotations

import ctypes
import math
import sys
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP

import llvmlite.binding as llvm

MONEDAS = ["PEN", "USD", "EUR"]
_inicializado = False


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
def formato_monto(centimos: int, moneda: int) -> str:
    if centimos < 0:
        signo = "-"
    else:
        signo = ""
    c = abs(centimos)
    return f"{signo}{c // 100}.{c % 100:02d} {MONEDAS[moneda]}"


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


def formato_decimal(x: float) -> str:
    s = f"{x:.6f}".rstrip("0")
    if s.endswith("."):
        return s + "0"
    return s


class Runtime:
    """Implementa las funciones kipu_imprimir_* y acumula la salida."""

    def __init__(self, eco: bool = True):
        self.salida: list[str] = []
        self.eco = eco
        self._cadenas = []
        self.error_entrada = None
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
        self._refs = []                   # mantiene vivos los callbacks
        for nombre, (prototipo, funcion) in funciones_runtime.items():
            callback = prototipo(funcion)
            self._refs.append(callback)
            llvm.add_symbol(nombre, ctypes.cast(callback, ctypes.c_void_p).value)

    def imprimir_entero(self, valor):
        self._w(str(valor))

    def imprimir_decimal(self, valor):
        self._w(formato_decimal(valor))

    def imprimir_monto(self, centimos, moneda):
        self._w(formato_monto(centimos, moneda))

    def imprimir_porcentaje(self, valor):
        self._w(formato_porcentaje(valor))

    def imprimir_booleano(self, valor):
        if valor:
            self._w("verdadero")
        else:
            self._w("falso")

    def imprimir_texto(self, texto):
        self._w(texto.decode("utf-8"))

    def imprimir_separador(self):
        self._w(" ")

    def imprimir_fin_linea(self):
        self._w("\n")

    def textos_iguales(self, izquierda, derecha):
        return int(izquierda == derecha)

    def concatenar_textos(self, izquierda, derecha):
        return self._guardar_cadena(izquierda + derecha)

    def leer_entero(self):
        return self._leer(self._entero, 0)

    def leer_decimal(self):
        return self._leer(self._decimal, 0.0)

    def leer_monto(self):
        return self._leer(self._monto, 0)

    def leer_porcentaje(self):
        return self._leer(self._porcentaje, 0)

    def leer_booleano(self):
        return self._leer(self._booleano, 0)

    def leer_texto(self):
        texto = self._leer(str, "")
        return self._guardar_cadena(texto.encode("utf-8"))

    def _w(self, texto: str) -> None:
        self.salida.append(texto)
        if self.eco:
            sys.stdout.write(texto)

    def _guardar_cadena(self, datos: bytes) -> int:
        buffer = ctypes.create_string_buffer(datos)
        self._cadenas.append(buffer)
        return ctypes.addressof(buffer)

    @staticmethod
    def _escalar(texto: str, escala: int) -> int:
        valor = int((Decimal(texto) * escala).quantize(Decimal(1), rounding=ROUND_HALF_UP))
        if not -(2**63) <= valor < 2**63:
            raise ValueError("Valor fuera del rango de i64.")
        return valor

    @staticmethod
    def _entero(texto: str) -> int:
        valor = int(texto)
        if not -(2**63) <= valor < 2**63:
            raise ValueError("Entero fuera del rango de i64.")
        return valor

    def _monto(self, texto: str) -> int:
        return self._escalar(texto, 100)

    @staticmethod
    def _decimal(texto: str) -> float:
        valor = float(texto)
        if not math.isfinite(valor):
            raise ValueError("Se esperaba un decimal finito.")
        return valor

    def _porcentaje(self, texto: str) -> int:
        limpio = texto.strip()
        if limpio.endswith("%"):
            limpio = limpio[:-1]
        valor = Decimal(limpio)
        if not Decimal(0) <= valor <= Decimal(100):
            raise ValueError("Porcentaje fuera de 0 a 100.")
        return self._escalar(str(valor), 100)

    @staticmethod
    def _booleano(texto: str) -> int:
        valor = texto.strip().lower()
        if valor not in ("verdadero", "falso"):
            raise ValueError("Se esperaba 'verdadero' o 'falso'.")
        return int(valor == "verdadero")

    def _leer(self, convertir, defecto):
        try:
            return convertir(input())
        except (ValueError, OverflowError, InvalidOperation, EOFError) as exc:
            self.error_entrada = str(exc)
            return defecto

    @property
    def texto(self) -> str:
        return "".join(self.salida)


def verificar_ir(codigo_ir: str):
    _inicializar()
    modulo = llvm.parse_assembly(codigo_ir)
    modulo.verify()
    return modulo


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
    with llvm.create_mcjit_compiler(modulo, destino) as motor:
        motor.finalize_object()
        motor.run_static_constructors()
        direccion = motor.get_function_address("main")
        main = ctypes.CFUNCTYPE(ctypes.c_int32)(direccion)
        codigo = main()
    if runtime.error_entrada is not None:
        raise ValueError(f"Entrada Kipu inválida: {runtime.error_entrada}")
    return codigo, runtime.texto
