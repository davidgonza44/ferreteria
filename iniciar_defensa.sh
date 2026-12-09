#!/usr/bin/env sh
# Arranca El Conejo para la defensa con Docker: MariaDB, datos ficticios y pronósticos listos.
# Requisito único: Docker (Docker Desktop en Windows/macOS). Uso: ./iniciar_defensa.sh [--correo-prueba]
#   --correo-prueba  también levanta un buzón de prueba local (http://localhost:8025) para mostrar el envío de correos.
set -e
cd "$(dirname "$0")"
COMPOSE="docker compose --env-file .env.docker -f compose.yaml -f compose.defensa.yaml"
CORREO_PRUEBA=0
for arg in "$@"; do
  case "$arg" in
    --correo-prueba) CORREO_PRUEBA=1 ;;
    *) echo "Opción desconocida: $arg (use --correo-prueba)"; exit 2 ;;
  esac
done
[ "$CORREO_PRUEBA" = 1 ] && COMPOSE="$COMPOSE --profile correo-prueba"

echo "1/4 Construyendo la imagen (la primera vez tarda varios minutos)..."
docker build -q -t conejo-portable:local . >/dev/null

if [ ! -e .env.docker ]; then
  echo "2/4 Generando claves privadas de este equipo (.env.docker)..."
  docker rm -f conejo-envgen-disposable >/dev/null 2>&1 || true
  docker create --name conejo-envgen-disposable --network none --workdir /tmp -e PYTHONPATH=/app \
    conejo-portable:local python -m docker_support.make_env disposable >/dev/null
  docker start -a conejo-envgen-disposable
  docker cp conejo-envgen-disposable:/tmp/.env.docker .env.docker
  docker rm conejo-envgen-disposable >/dev/null
  chmod 600 .env.docker
else
  echo "2/4 Se reutiliza .env.docker (la base y los datos de la vez anterior)."
fi

echo "3/4 Levantando base de datos, datos de la defensa y sistema..."
$COMPOSE up -d
echo "4/4 Calculando pronósticos (solo la primera vez, unos minutos)..."
# Muestra el avance hasta que termina el cálculo (la segunda vez es inmediato).
while [ "$($COMPOSE ps -a --format '{{.State}}' calentar)" != "exited" ]; do
  sleep 10
  linea=$($COMPOSE logs --tail 1 --no-log-prefix calentar 2>/dev/null)
  [ -n "$linea" ] || linea=$($COMPOSE logs --tail 1 --no-log-prefix datos 2>/dev/null)
  echo "$linea"
done
test "$($COMPOSE ps -a --format '{{.ExitCode}}' calentar)" = "0" || { echo "Falló el cálculo; revise: $COMPOSE logs"; exit 1; }

cat <<'FIN'

Listo: abra http://localhost:5000
  Administrador   arivas     E2e-Admin-Prueba-2026!
  Inventario      lmendoza   E2e-Inventario-2026!
  Asistente       cperez     E2e-Asistente-2026!
  Vendedor        jherrera   E2e-Vendedor-2026!
  Soporte técnico psalas     E2e-Soporte-TI-2026!
Apagar: ./detener_defensa.sh  (los datos se conservan)
FIN
if [ "$CORREO_PRUEBA" = 1 ]; then
  echo "Buzón de prueba: http://localhost:8025"
  echo "  En Configuración › Integraciones › Correo pulse «Usar buzón de prueba», marque Activar, Guardar y Probar."
fi
