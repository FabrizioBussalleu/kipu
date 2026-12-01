// Kipu: lenguaje de dominio específico para reglas tributarias y montos monetarios.
// Teoría de Compiladores (1ACC0218), UPC, ciclo 2026-2. Hito 2 (gramática actualizada).
//
// Forma estándar del curso:
// 1. Todo símbolo especial, operador y palabra reservada es un token con nombre del lexer;
// el parser solo usa nombres de tokens.
// 2. Sin el operador ? : las partes opcionales usan una alternativa vacía (épsilon).
// 3. Sin los operadores * ni + ni subreglas agrupadas: las listas usan recursión y
// alternativa vacía (también en el lexer, con fragments recursivos). La precedencia
// de las expresiones se define por niveles.
// El comentario de bloque se omite; solo existe el comentario de línea.
//
// Generación del parser (Python):
// java -jar lib/antlr-4.13.2-complete.jar -Dlanguage=Python3 -visitor -o src/generated -Xexact-output-dir grammar/Kipu.g4
grammar Kipu;

// ============================================================================
// ANALIZADOR SINTÁCTICO
// ============================================================================
// Estas reglas empiezan en minúscula. El parser recibe tokens del lexer y
// comprueba cómo pueden combinarse para formar un programa completo.

// --- Estructura general -------------------------------------------------------
// Un programa es una secuencia de sentencias; EOF impide ignorar texto al final.
// Cada sentencia puede ser una declaración, operación, control de flujo o bloque.
programa
    // El parser exige consumir el archivo completo, no solo un prefijo válido.
    : listaSentencias EOF
    ;

listaSentencias
    // La alternativa vacía termina la lista recursiva sin usar * ni +.
    : sentencia listaSentencias
    |
    ;

sentencia
    : declaracion
    | asignacion
    | seleccion
    | iteracion
    | regla
    | retorno
    | entradaSalida
    | llamadaSentencia
    | bloque
    ;

bloque
    : LLAVE_IZQ listaSentencias LLAVE_DER
    ;

// --- G1. Declaración de variables y constantes --------------------------------
// var permite asignar más tarde; const exige valor inicial. monto incluye moneda.
declaracion
    : VAR ID DOS_PUNTOS tipo inicializacion PUNTO_COMA
    | CONST ID DOS_PUNTOS tipo ASIG expresion PUNTO_COMA
    ;

inicializacion
    : ASIG expresion
    |
    ;

tipo
    : ENTERO
    | DECIMAL
    | PORCENTAJE
    | BOOLEANO
    | TEXTO
    | MONTO MENOR MONEDA MAYOR
    ;

// --- G2. Asignación -------------------------------------------------------------
// = reemplaza el valor; += y -= usan además el valor anterior de la variable.
asignacion
    : ID opAsignacion expresion PUNTO_COMA
    ;

opAsignacion
    : ASIG
    | MAS_ASIG
    | MENOS_ASIG
    ;

// --- G3. Expresiones (precedencia por niveles, de menor a mayor) ---------------
// Los niveles van de o/y hacia comparaciones y aritmética. Así multiplicar
// se agrupa antes que sumar sin depender de paréntesis adicionales.
expresion
    // Cada nivel inferior tiene mayor prioridad; este nivel combina disyunciones.
    : expresion O conjuncion
    | conjuncion
    ;

conjuncion
    : conjuncion Y negacion
    | negacion
    ;

negacion
    : NO negacion
    | igualdad
    ;

igualdad
    : igualdad IGUAL relacional
    | igualdad DIFERENTE relacional
    | relacional
    ;

relacional
    : relacional MENOR aritmetica
    | relacional MENOR_IGUAL aritmetica
    | relacional MAYOR aritmetica
    | relacional MAYOR_IGUAL aritmetica
    | aritmetica
    ;

aritmetica
    : aritmetica SUMA termino
    | aritmetica RESTA termino
    | termino
    ;

termino
    : termino MULT unario
    | termino DIV unario
    | termino MOD unario
    | unario
    ;

unario
    : RESTA unario
    | primario
    ;

primario
    : PAR_IZQ expresion PAR_DER
    | CONVERTIR PAR_IZQ expresion COMA MONEDA COMA expresion PAR_DER
    | llamada
    | literal
    | ID
    ;

literal
    : numero MONEDA
    | NUM_ENTERO
    | NUM_DECIMAL
    | LIT_PORCENTAJE
    | CADENA
    | VERDADERO
    | FALSO
    ;

numero
    : NUM_ENTERO
    | NUM_DECIMAL
    ;

llamada
    : ID PAR_IZQ argumentos PAR_DER
    ;

argumentos
    : expresion argumentosCola
    |
    ;

argumentosCola
    : COMA expresion argumentosCola
    |
    ;

// --- G4. Sentencias selectivas ------------------------------------------------
// La parte sino puede ser otro si (cadena sino si) o un bloque final.
seleccion
    : SI PAR_IZQ expresion PAR_DER bloque parteSino
    ;

parteSino
    : SINO colaSino
    |
    ;

colaSino
    : seleccion
    | bloque
    ;

// --- G5. Sentencias iterativas --------------------------------------------------
// mientras repite por condición; para recorre desde/hasta y puede recibir paso.
iteracion
    : MIENTRAS PAR_IZQ expresion PAR_DER bloque
    | PARA ID DESDE expresion HASTA expresion pasoOpcional bloque
    ;

pasoOpcional
    : PASO expresion
    |
    ;

// --- G6. Reglas (funciones), retorno y llamadas -------------------------------
// Una regla declara parámetros y tipo de retorno opcionales. La semántica limita
// las reglas al ámbito global y comprueba argumentos y caminos de retorno.
regla
    : REGLA ID PAR_IZQ parametros PAR_DER tipoRetorno bloque
    ;

parametros
    : parametro parametrosCola
    |
    ;

parametrosCola
    : COMA parametro parametrosCola
    |
    ;

parametro
    : ID DOS_PUNTOS tipo
    ;

tipoRetorno
    : DOS_PUNTOS tipo
    |
    ;

retorno
    : RETORNAR valorRetorno PUNTO_COMA
    ;

valorRetorno
    : expresion
    |
    ;

llamadaSentencia
    : llamada PUNTO_COMA
    ;

// --- G7. Entrada y salida --------------------------------------------------------
// mostrar admite varias expresiones; leer recibe el nombre de una variable.
entradaSalida
    : MOSTRAR PAR_IZQ expresion argumentosCola PAR_DER PUNTO_COMA
    | LEER PAR_IZQ ID PAR_DER PUNTO_COMA
    ;

// ============================================================================
// ANALIZADOR LÉXICO
// ============================================================================
// Estas reglas empiezan en mayúscula. El lexer reconoce caracteres como tokens
// con nombre antes de que el parser examine la estructura del programa.

// --- Palabras reservadas (antes que ID para tener prioridad) --------------------
// Se reconocen antes de identificadores para no confundir palabras del lenguaje con nombres.
VAR         : 'var' ;
CONST       : 'const' ;
ENTERO      : 'entero' ;
DECIMAL     : 'decimal' ;
PORCENTAJE  : 'porcentaje' ;
BOOLEANO    : 'booleano' ;
TEXTO       : 'texto' ;
MONTO       : 'monto' ;
MONEDA      : 'PEN'
            | 'USD'
            | 'EUR'
            ;
SI          : 'si' ;
SINO        : 'sino' ;
MIENTRAS    : 'mientras' ;
PARA        : 'para' ;
DESDE       : 'desde' ;
HASTA       : 'hasta' ;
PASO        : 'paso' ;
REGLA       : 'regla' ;
RETORNAR    : 'retornar' ;
MOSTRAR     : 'mostrar' ;
LEER        : 'leer' ;
CONVERTIR   : 'convertir' ;
Y           : 'y' ;
O           : 'o' ;
NO          : 'no' ;
VERDADERO   : 'verdadero' ;
FALSO       : 'falso' ;
MOD         : 'mod' ;

// --- Operadores --------------------------------------------------------------
MAS_ASIG    : '+=' ;
MENOS_ASIG  : '-=' ;
IGUAL       : '==' ;
DIFERENTE   : '!=' ;
MENOR_IGUAL : '<=' ;
MAYOR_IGUAL : '>=' ;
MENOR       : '<' ;
MAYOR       : '>' ;
ASIG        : '=' ;
SUMA        : '+' ;
RESTA       : '-' ;
MULT        : '*' ;
DIV         : '/' ;

// --- Símbolos especiales (delimitadores) ----------------------------------------
PAR_IZQ     : '(' ;
PAR_DER     : ')' ;
LLAVE_IZQ   : '{' ;
LLAVE_DER   : '}' ;
PUNTO_COMA  : ';' ;
COMA        : ',' ;
DOS_PUNTOS  : ':' ;

// --- Literales ----------------------------------------------------------------
// Se distinguen porcentaje, decimal, entero y texto para asignarles tipos.
LIT_PORCENTAJE
            : DIGITOS '%'
            | DIGITOS '.' DIGITOS '%'
            ;
NUM_DECIMAL : DIGITOS '.' DIGITOS ;
NUM_ENTERO  : DIGITOS ;
CADENA      : '"' CADENA_COLA '"' ;

// --- Identificadores ------------------------------------------------------------
// Un ID empieza por letra; su cola puede incluir letras o dígitos.
ID          : LETRA ID_COLA ;

// --- Elementos ignorados -------------------------------------------------------
// Los comentarios de línea y espacios se descartan: no forman sentencias.
COMENTARIO  : '//' COMENTARIO_COLA -> skip ;
ESPACIO     : BLANCO ESPACIO_COLA -> skip ;

// --- Fragments recursivos -----------------------------------------------------
// Describen caracteres repetidos sin usar los operadores de repetición prohibidos.
fragment DIGITOS
            : DIGITO DIGITOS_COLA
            ;
fragment DIGITOS_COLA
            : DIGITO DIGITOS_COLA
            |
            ;
fragment ID_COLA
            : LETRA ID_COLA
            | DIGITO ID_COLA
            |
            ;
fragment CADENA_COLA
            : CARACTER_CADENA CADENA_COLA
            |
            ;
fragment CARACTER_CADENA
            : ~["\\\r\n]
            | '\\' ~[\r\n]
            ;
fragment COMENTARIO_COLA
            : ~[\r\n] COMENTARIO_COLA
            |
            ;
fragment ESPACIO_COLA
            : BLANCO ESPACIO_COLA
            |
            ;
fragment BLANCO : [ \t\r\n] ;
fragment DIGITO : [0-9] ;
fragment LETRA  : [a-zA-Z_áéíóúÁÉÍÓÚñÑ] ;
