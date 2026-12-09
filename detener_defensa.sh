#!/usr/bin/env sh
# Apaga El Conejo. Los datos quedan guardados para el próximo ./iniciar_defensa.sh.
# Para borrar todo y empezar de cero: ./detener_defensa.sh --borrar
cd "$(dirname "$0")"
if [ "$1" = "--borrar" ]; then
  docker compose --env-file .env.docker -f compose.yaml -f compose.defensa.yaml --profile correo-prueba down -v && rm -f .env.docker
else
  docker compose --env-file .env.docker -f compose.yaml -f compose.defensa.yaml --profile correo-prueba down
fi
