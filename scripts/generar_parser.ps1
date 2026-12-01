# Regenera el parser de Kipu para Python a partir de grammar/Kipu.g4 (requiere Java 11+)
# Se ejecuta desde la raíz para que las rutas de gramática y salida coincidan.
$raiz = Split-Path -Parent $PSScriptRoot
Set-Location $raiz
java -jar lib/antlr-4.13.2-complete.jar -Dlanguage=Python3 -visitor -o src/generated -Xexact-output-dir grammar/Kipu.g4
# Los archivos en src/generated son salida de ANTLR y no se editan a mano.
if ($?) { Write-Host "Parser generado en src/generated" }
