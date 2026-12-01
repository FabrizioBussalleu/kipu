# Representa los tipos Kipu y convierte montos y porcentajes a enteros escalados.
"""Tipos y escalas del lenguaje Kipu, independientes del árbol sintáctico."""
from dataclasses import dataclass
from decimal import Decimal, ROUND_HALF_UP


@dataclass(frozen=True)
# Representa un tipo Kipu; dataclass aporta igualdad por valor e inmutabilidad.
class Tipo:
    nombre: str
    moneda: str | None = None

    # Devuelve una representación legible de este objeto.
    def __str__(self):
        return f"monto<{self.moneda}>" if self.nombre == "monto" else self.nombre

    @property
    # Indica si el tipo admite aritmética numérica común.
    def es_numerico(self):
        return self.nombre in ("entero", "decimal")

    @property
    # Indica si el tipo representa dinero con moneda.
    def es_monto(self):
        return self.nombre == "monto"


ENTERO = Tipo("entero")
DECIMAL = Tipo("decimal")
PORCENTAJE = Tipo("porcentaje")
BOOLEANO = Tipo("booleano")
TEXTO = Tipo("texto")
ESCALA_MONTO = 100
ESCALA_PORCENTAJE = 10000


# Crea y devuelve el tipo monto para la moneda indicada.
def monto(moneda):
    return Tipo("monto", moneda)


# Recibe Decimal y escala; devuelve un entero redondeado sin usar float.
def a_escala(valor: Decimal, escala: int) -> int:
    return int((valor * escala).quantize(Decimal(1), rounding=ROUND_HALF_UP))
