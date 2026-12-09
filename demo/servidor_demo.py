"""Servidor de demostración para la defensa: SQLite temporal con datos_demo.py.

Nunca lee .env ni toca MySQL/MariaDB. Cada arranque crea una base nueva con datos ficticios
y la borra al cerrar. Usuarios: demo_seed.PEOPLE; contraseñas de prueba: e2e/fixtures/users.json.

Uso:  python demo/servidor_demo.py        (abre http://127.0.0.1:5000)
"""
import logging
import os
import sqlite3
import sys
import time
from pathlib import Path

from sqlalchemy.engine import Engine
from sqlalchemy.event import listens_for

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(ROOT / "e2e" / "harness"))
sys.path.insert(0, str(ROOT / "videos" / "captura"))
sys.path.insert(0, str(HERE))

import server  # noqa: E402  (arnés E2E: SQLite temporal y usuarios de prueba)
from datos_demo import seed  # noqa: E402
from demo_seed import PEOPLE  # noqa: E402

server.seed = seed


@listens_for(Engine, "connect")
def _sqlite_rapida(connection, _record):
    """Base desechable: no espera al disco en cada commit (la carga tarda segundos, no minutos) y usa WAL
    para que el cálculo del pronóstico en segundo plano lea mientras las pantallas escriben."""
    if isinstance(connection, sqlite3.Connection):
        connection.execute("PRAGMA synchronous=OFF")
        connection.execute("PRAGMA journal_mode=WAL")


PAGINAS_PREDICTIVAS = ("/predictive/demand", "/predictive/replenishment", "/predictive/critical",
                    "/predictive/trends", "/predictive/accuracy")


def precalcular(app):
    """Deja calculados los pronósticos antes de abrir la demo, para no mostrar «Calculando…» en la defensa."""
    cliente = app.test_client()
    cliente.post("/api/auth/login", json={"identifier": PEOPLE["admin"][1], "password": server.USERS["admin"]["password"]})
    inicio = time.monotonic()
    pendientes = list(PAGINAS_PREDICTIVAS)
    while pendientes and time.monotonic() - inicio < 1800:
        pendientes = [p for p in pendientes if "Calculando pronóstico" in cliente.get(p).get_data(as_text=True)]
        if pendientes:
            print(f"  Calculando pronósticos... {int(time.monotonic() - inicio)} s", flush=True)
            time.sleep(15)
    # El detalle de cada producto (ventana lateral del pronóstico) se calcula aparte: también se deja listo.
    with app.app_context():
        from app.models import Product
        ids = [p.id for p in Product.query.filter_by(approval_status="approved", is_active=True).all()]
    while ids and time.monotonic() - inicio < 2700:
        ids = [i for i in ids if cliente.get(f"/api/predictions/products/{i}/detail").get_json().get("computation_status") in ("pending", "running", "busy")]
        if ids:
            print(f"  Calculando detalle por producto... faltan {len(ids)}", flush=True)
            time.sleep(10)
    cliente.post("/api/auth/logout")


if __name__ == "__main__":
    port = int(os.environ.get("PORT", "5000"))
    print("Preparando datos de demostración (tarda unos 3 minutos)...", flush=True)
    application = server.make_app()
    print("Calculando pronósticos (ARIMA, Random Forest y métodos base; tarda unos minutos)...", flush=True)
    if os.environ.get("SKIP_DEMO_PRECALC") != "1":
        precalcular(application)
    logging.getLogger("werkzeug").setLevel(logging.WARNING)
    print(f"\nDemo lista en http://127.0.0.1:{port}", flush=True)
    for role, spec in server.USERS.items():
        if not role.startswith("_"):
            print(f"  {role:<11} usuario: {PEOPLE[role][1]:<10} contraseña: {spec['password']}", flush=True)
    application.run(host="0.0.0.0", port=port, debug=False, use_reloader=False, threaded=True)
