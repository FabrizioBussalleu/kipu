# Define los tipos de Kipu y las escalas usadas para conservar céntimos y porcentajes.
"""Tipos y escalas del lenguaje Kipu, independientes del árbol sintáctico."""
from dataclasses import dataclass
from decimal import Decimal, ROUND_HALF_UP


# dataclass genera constructor e igualdad por contenido: dos monto<PEN> son el mismo tipo.
# frozen evita cambiar la moneda de un tipo después del análisis semántico.
@dataclass(frozen=True)
class Tipo:
    nombre: str
    moneda: str | None = None

    # Devuelve el nombre del tipo; en montos incluye la moneda para los diagnósticos.
    def __str__(self):
        return f"monto<{self.moneda}>" if self.nombre == "monto" else self.nombre

    @property
    # Indica si entero o decimal pueden participar en la aritmética numérica común.
    def es_numerico(self):
        return self.nombre in ("entero", "decimal")

    @property
    # Distingue el dinero de los demás números para exigir monedas compatibles.
    def es_monto(self):
        return self.nombre == "monto"


ENTERO = Tipo("entero")
DECIMAL = Tipo("decimal")
PORCENTAJE = Tipo("porcentaje")
BOOLEANO = Tipo("booleano")
TEXTO = Tipo("texto")
ESCALA_MONTO = 100
ESCALA_PORCENTAJE = 10000


# Recibe PEN, USD o EUR y devuelve un Tipo monto de esa moneda.
def monto(moneda):
    return Tipo("monto", moneda)


# Recibe un Decimal y la escala (100 para céntimos o la del porcentaje).
# Devuelve un entero con redondeo half-up; evita que float altere un céntimo.
def a_escala(valor: Decimal, escala: int) -> int:
    return int((valor * escala).quantize(Decimal(1), rounding=ROUND_HALF_UP))
