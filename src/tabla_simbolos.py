# Guarda declaraciones por ámbito para resolver nombres durante el análisis semántico.
"""Símbolos y ámbitos del análisis semántico de Kipu."""
from dataclasses import dataclass, field
from tipos_kipu import Tipo


@dataclass(eq=False)
# Describe una declaración; dataclass guarda sus datos sin escribir un constructor manual.
class Simbolo:
    nombre: str
    categoria: str
    tipo: Tipo | None
    linea: int
    columna: int
    parametros: list = field(default_factory=list)
    ambito: str = ""


@dataclass
# Agrupa símbolos locales y apunta al ámbito padre para resolver nombres.
class Ambito:
    nombre: str
    padre: "Ambito | None"
    simbolos: dict = field(default_factory=dict)

    # Busca solo en el ámbito actual para detectar redeclaraciones.
    def buscar_local(self, nombre):
        return self.simbolos.get(nombre)

    # Busca un nombre en el ámbito actual y luego en sus ámbitos padres.
    def buscar(self, nombre):
        ambito = self
        while ambito is not None:
            if nombre in ambito.simbolos:
                return ambito.simbolos[nombre]
            ambito = ambito.padre
        return None


# Controla el ámbito actual y permite abrir y cerrar bloques y reglas.
class TablaSimbolos:
    # Prepara el estado que usará esta instancia durante su fase.
    def __init__(self):
        self.global_ = Ambito("global", None)
        self.actual = self.global_
        self.todos = [self.global_]

    # Crea un ámbito hijo para un bloque, ciclo o regla.
    def abrir(self, nombre):
        self.actual = Ambito(nombre, self.actual)
        self.todos.append(self.actual)

    # Vuelve al ámbito padre cuando termina un bloque.
    def cerrar(self):
        self.actual = self.actual.padre
