# Apaga El Conejo. Los datos quedan guardados para el próximo iniciar_defensa.ps1.
# Para borrar todo y empezar de cero: .\detener_defensa.ps1 -Borrar
param([switch]$Borrar)
Set-Location -LiteralPath $PSScriptRoot
$compose = @('compose', '--env-file', '.env.docker', '-f', 'compose.yaml', '-f', 'compose.defensa.yaml', '--profile', 'correo-prueba')
if ($Borrar) { & docker @compose down -v; Remove-Item -LiteralPath '.env.docker' -ErrorAction SilentlyContinue }
else { & docker @compose down }
