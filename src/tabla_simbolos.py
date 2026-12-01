# Organiza las declaraciones que el Visitor semántico necesita para resolver cada nombre.
"""Símbolos y ámbitos del análisis semántico de Kipu."""
from dataclasses import dataclass, field
from tipos_kipu import Tipo


# Un símbolo representa una variable, constante, parámetro, contador o regla declarada.
# dataclass crea el constructor; eq=False conserva la identidad de cada declaración,
# incluso si otra declaración tiene el mismo nombre y tipo en un ámbito distinto.
@dataclass(eq=False)
class Simbolo:
    # La posición permite señalar la declaración original en un diagnóstico.
    # parametros contiene los tipos esperados cuando el símbolo es una regla.
    nombre: str
    categoria: str
    tipo: Tipo | None
    linea: int
    columna: int
    parametros: list = field(default_factory=list)
    ambito: str = ""


# Cada ámbito tiene su propio diccionario de nombres y una referencia al padre.
# Así, una variable local puede ocultar otra externa sin cambiar su registro.
@dataclass
class Ambito:
    nombre: str
    padre: "Ambito | None"
    simbolos: dict = field(default_factory=dict)

    # Recibe un nombre y devuelve su símbolo local, o None si no existe aquí.
    # El Visitor usa esta búsqueda para impedir dos declaraciones en el mismo bloque.
    def buscar_local(self, nombre):
        return self.simbolos.get(nombre)

    # Recibe un nombre y devuelve la declaración visible más cercana, o None.
    # Si no está en el bloque actual, sube por los padres hasta llegar al global.
    def buscar(self, nombre):
        ambito = self
        while ambito is not None:
            if nombre in ambito.simbolos:
                return ambito.simbolos[nombre]
            ambito = ambito.padre
        return None


# Mantiene el ámbito desde el que el Visitor está analizando el programa.
class TablaSimbolos:
    # Comienza en el ámbito global y conserva todos los ámbitos para inspección.
    def __init__(self):
        self.global_ = Ambito("global", None)
        self.actual = self.global_
        self.todos = [self.global_]

    # Recibe el nombre descriptivo de un bloque, ciclo o regla y lo abre como hijo.
    # Las declaraciones nuevas se guardarán aquí hasta que se cierre el ámbito.
    def abrir(self, nombre):
        self.actual = Ambito(nombre, self.actual)
        self.todos.append(self.actual)

    # Recupera el padre al terminar el bloque; sus símbolos locales dejan de ser visibles.
    def cerrar(self):
        self.actual = self.actual.padre
