"""Datos de la defensa sobre la MariaDB del contenedor (entorno «disposable»).

    python -m docker_support.defensa datos     carga usuarios y datos ficticios (una sola vez)
    python -m docker_support.defensa calentar  deja calculados los pronósticos en la app ya levantada

Usa la misma carga que demo/servidor_demo.py (demo/datos_demo.py): catálogo, histórico 2025 importado,
notas de entrega de 2026 y compras en todos sus estados. No crea ventas: la tesis las deja fuera.
"""
import http.cookiejar
import json
import sys
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
USUARIOS = json.loads((ROOT / "e2e" / "fixtures" / "users.json").read_text(encoding="utf-8"))
ROLES = ("admin", "inventario", "asistente", "vendedor", "soporte_ti")
APP = "http://app:5000"
PAGINAS = ("/predictive/demand", "/predictive/replenishment", "/predictive/critical",
           "/predictive/trends", "/predictive/accuracy")


def datos():
    from docker_support.bootstrap import verify_installation
    from docker_support.guard import wait_database
    wait_database()
    verify_installation()
    sys.path[:0] = [str(ROOT / "demo"), str(ROOT / "videos" / "captura")]
    from app import create_app
    from app.extensions import db
    from app.models import User
    from datos_demo import seed
    from demo_seed import PEOPLE, vincular_notas_de_clientes

    app = create_app()
    with app.app_context():
        if User.query.filter_by(username=PEOPLE["admin"][1]).first():
            print("Datos de la defensa ya cargados: no se repiten.", flush=True)
            vinculadas = vincular_notas_de_clientes()
            db.session.commit()
            print("Notas enlazadas a sus clientes:", vinculadas, flush=True)
            # Una demo cargada antes de esta versión también recibe sus ajustes y cierres por revisar.
            from datos_demo import pendientes_de_revision
            users = {role: User.query.filter(User.username.in_((PEOPLE[role][1], USUARIOS[role]["username"]))).first() for role in ROLES}
            with app.test_request_context():
                print("Pendientes de revisión agregados:", pendientes_de_revision(users), flush=True)
            return
        users = {}
        for role in ROLES:
            spec = USUARIOS[role]
            user = User(name=spec["name"], username=spec["username"], email=spec["email"], role=role)
            user.set_password(spec["password"])
            db.session.add(user)
            users[role] = user
        db.session.commit()
        print("Cargando datos ficticios de la defensa (unos minutos)...", flush=True)
        with app.test_request_context():
            print("Datos cargados:", seed(users), flush=True)


def _cliente(usuario, clave):
    opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))
    cuerpo = json.dumps({"identifier": usuario, "password": clave}).encode()
    opener.open(urllib.request.Request(APP + "/api/auth/login", data=cuerpo,
                                       headers={"Content-Type": "application/json"}), timeout=60)
    return opener


def _leer(opener, ruta):
    with opener.open(APP + ruta, timeout=300) as respuesta:
        return respuesta.read().decode("utf-8")


def calentar():
    sys.path.insert(0, str(ROOT / "videos" / "captura"))
    from demo_seed import PEOPLE
    opener = _cliente(PEOPLE["admin"][1], USUARIOS["admin"]["password"])
    inicio = time.monotonic()
    pendientes = list(PAGINAS)
    while pendientes and time.monotonic() - inicio < 2700:
        pendientes = [p for p in pendientes if "Calculando pronóstico" in _leer(opener, p)]
        if pendientes:
            print(f"Calculando pronósticos... {int(time.monotonic() - inicio)} s", flush=True)
            time.sleep(15)
    ids = [p["id"] for p in json.loads(_leer(opener, "/api/products?per_page=100")).get("items", [])
           if p.get("approval_status") == "approved" and p.get("is_active")]
    while ids and time.monotonic() - inicio < 2700:
        ids = [i for i in ids if json.loads(_leer(opener, f"/api/predictions/products/{i}/detail"))
               .get("computation_status") in ("pending", "running", "busy")]
        if ids:
            print(f"Calculando detalle por producto... faltan {len(ids)}", flush=True)
            time.sleep(10)
    print("Pronósticos listos.", flush=True)


if __name__ == "__main__":
    {"datos": datos, "calentar": calentar}[sys.argv[1]]()
