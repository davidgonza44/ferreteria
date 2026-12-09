# Arranca El Conejo para la defensa con Docker: MariaDB, datos ficticios y pronósticos listos.
# Requisito único: Docker Desktop abierto. Uso (PowerShell, en la carpeta del proyecto):
#   powershell -ExecutionPolicy Bypass -File .\iniciar_defensa.ps1 [-CorreoPrueba]
#   -CorreoPrueba  también levanta un buzón de prueba local (http://localhost:8025) para mostrar el envío de correos.
param([switch]$CorreoPrueba)
$ErrorActionPreference = 'Stop'
Set-Location -LiteralPath $PSScriptRoot
$compose = @('compose', '--env-file', '.env.docker', '-f', 'compose.yaml', '-f', 'compose.defensa.yaml')
if ($CorreoPrueba) { $compose += @('--profile', 'correo-prueba') }
function Run { & docker @args; if ($LASTEXITCODE -ne 0) { throw "Falló: docker $args" } }

Write-Host '1/4 Construyendo la imagen (la primera vez tarda varios minutos)...'
Run build -q -t conejo-portable:local . | Out-Null

if (-not (Test-Path -LiteralPath '.env.docker')) {
    Write-Host '2/4 Generando claves privadas de este equipo (.env.docker)...'
    # En PowerShell 5.1, borrar un contenedor inexistente interrumpe el script.
    $envgen = Run ps -aq --filter 'name=^/conejo-envgen-disposable$'
    if ($envgen) { Run rm -f $envgen | Out-Null }
    Run create --name conejo-envgen-disposable --network none --workdir /tmp -e PYTHONPATH=/app conejo-portable:local python -m docker_support.make_env disposable | Out-Null
    Run start -a conejo-envgen-disposable
    Run cp conejo-envgen-disposable:/tmp/.env.docker .env.docker
    Run rm conejo-envgen-disposable | Out-Null
} else {
    Write-Host '2/4 Se reutiliza .env.docker (la base y los datos de la vez anterior).'
}

Write-Host '3/4 Levantando base de datos, datos de la defensa y sistema...'
Run @compose up -d
Write-Host '4/4 Calculando pronósticos (solo la primera vez, unos minutos)...'
# Muestra el avance hasta que termina el cálculo (la segunda vez es inmediato).
while ("$(& docker @compose ps -a --format '{{.State}}' calentar)".Trim() -ne 'exited') {
    Start-Sleep -Seconds 10
    $linea = & docker @compose logs --tail 1 --no-log-prefix calentar 2>$null
    if (-not $linea) { $linea = & docker @compose logs --tail 1 --no-log-prefix datos 2>$null }
    $linea | Select-Object -Last 1
}
$codigo = (& docker @compose ps -a --format '{{.ExitCode}}' calentar)
if ("$codigo".Trim() -ne '0') { throw 'Falló el cálculo de pronósticos; revise: docker compose logs' }

Write-Host ''
Write-Host 'Listo: abra http://localhost:5000'
Write-Host '  Administrador   arivas     E2e-Admin-Prueba-2026!'
Write-Host '  Inventario      lmendoza   E2e-Inventario-2026!'
Write-Host '  Asistente       cperez     E2e-Asistente-2026!'
Write-Host '  Vendedor        jherrera   E2e-Vendedor-2026!'
Write-Host '  Soporte técnico psalas     E2e-Soporte-TI-2026!'
Write-Host 'Apagar: .\detener_defensa.ps1   (los datos se conservan)'
if ($CorreoPrueba) {
    Write-Host 'Buzón de prueba: http://localhost:8025'
    Write-Host '  En Configuración › Integraciones › Correo pulse «Usar buzón de prueba», marque Activar, Guardar y Probar.'
}
Start-Process 'http://localhost:5000'
