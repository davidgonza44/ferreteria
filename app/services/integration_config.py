"""Configuración de proveedores externos (correo, WhatsApp, SMS, Google Drive e inicio con Google).

Cada dato se guarda en app_settings con la clave ``integration.<proveedor>.<campo>``. Lo guardado desde la pantalla
manda; si un dato nunca se guardó, rige la variable de entorno del servidor (así una instalación existente sigue igual).
Las claves secretas se guardan cifradas (crypto_service) y ninguna función pública las devuelve: la pantalla solo sabe
si hay una guardada.
"""
import ipaddress
import re
from datetime import datetime, timezone

from flask import current_app

from app.extensions import db
from app.models.app_setting import AppSetting
from app.services import crypto_service
from app.services.exceptions import ApiError, ValidationError

EMAIL, WHATSAPP, SMS, GOOGLE_DRIVE, GOOGLE_LOGIN = "email", "whatsapp", "sms", "google_drive", "google_login"
_SECURITY = ("starttls", "ssl", "none")
_HOST = re.compile(r"^(?=.{1,253}$)[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?(?:\.[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?)*$")
_EMAIL = re.compile(r"^[^@\s]{1,64}@[^@\s]{1,190}\.[^@\s]{2,}$")
_PHONE = re.compile(r"^\+[1-9]\d{7,14}$")


def _text(label, max_length, pattern=None, hint=""):
    def validate(value):
        value = ("" if value is None else str(value)).strip()
        if len(value) > max_length:
            raise ValidationError(f"{label}: máximo {max_length} caracteres.")
        if value and pattern is not None and not pattern.match(value):
            raise ValidationError(f"{label}: formato no válido{hint}.")
        return value
    return validate


def _host(value):
    value = ("" if value is None else str(value)).strip()
    if not value:
        return value
    try:
        ipaddress.ip_address(value)
        return value
    except ValueError:
        pass
    if not _HOST.match(value):
        raise ValidationError("Servidor: escriba un nombre como smtp.gmail.com o una dirección IP, sin http:// ni espacios.")
    return value


def _port(value):
    try:
        number = int(value)
    except (TypeError, ValueError):
        raise ValidationError("Puerto: debe ser un número entre 1 y 65535.")
    if not 1 <= number <= 65535:
        raise ValidationError("Puerto: debe ser un número entre 1 y 65535.")
    return number


def _bool(value):
    if isinstance(value, bool):
        return value
    raise ValidationError("Activar: debe ser verdadero o falso.")


def _choice(label, options):
    def validate(value):
        if value not in options:
            raise ValidationError(f"{label}: valor no permitido.")
        return value
    return validate


def _url(value):
    value = ("" if value is None else str(value)).strip()
    if value and not re.match(r"^https?://[^\s]{3,500}$", value):
        raise ValidationError("Dirección de retorno: debe empezar con http:// o https://.")
    return value


def _env_security():
    config = current_app.config
    return "ssl" if config.get("MAIL_USE_SSL") else "starttls" if config.get("MAIL_USE_TLS") else "none"


# campo -> (etiqueta, validador, secreto, variable de entorno o función que da el valor del servidor)
PROVIDERS = {
    EMAIL: {
        "label": "Correo electrónico (SMTP)",
        "used_in": "Código de acceso sin contraseña, enlace de recuperación y alertas por correo",
        "fields": {
            "enabled": ("Activar", _bool, False, "MAIL_ENABLED"),
            "server": ("Servidor", _host, False, "MAIL_SERVER"),
            "port": ("Puerto", _port, False, "MAIL_PORT"),
            "security": ("Seguridad", _choice("Seguridad", _SECURITY), False, _env_security),
            "username": ("Usuario", _text("Usuario", 255), False, "MAIL_USERNAME"),
            "password": ("Contraseña", _text("Contraseña", 255), True, "MAIL_PASSWORD"),
            "sender": ("Correo remitente", _text("Correo remitente", 254, _EMAIL, " (ejemplo: avisos@empresa.com)"), False,
                       "MAIL_DEFAULT_SENDER"),
            "sender_name": ("Nombre del remitente", _text("Nombre del remitente", 100), False, "MAIL_FROM_NAME"),
        },
        "required": ("server", "port", "sender"),
    },
    WHATSAPP: {
        "label": "WhatsApp (Meta Cloud API)",
        "used_in": "Alertas por WhatsApp",
        "fields": {
            "enabled": ("Activar", _bool, False, "WHATSAPP_ENABLED"),
            "phone_number_id": ("ID del número", _text("ID del número", 32, re.compile(r"^\d{5,32}$"), " (solo dígitos)"),
                                False, "WHATSAPP_PHONE_NUMBER_ID"),
            "access_token": ("Token de acceso", _text("Token de acceso", 1024), True, "WHATSAPP_ACCESS_TOKEN"),
            "api_version": ("Versión de la API", _text("Versión de la API", 10, re.compile(r"^v\d{1,3}\.\d{1,2}$"),
                                                       " (ejemplo: v20.0)"), False, "WHATSAPP_API_VERSION"),
        },
        "required": ("phone_number_id", "access_token", "api_version"),
    },
    SMS: {
        "label": "SMS (Twilio)",
        "used_in": "Alertas por SMS",
        "fields": {
            "enabled": ("Activar", _bool, False, "SMS_ENABLED"),
            "account_sid": ("Account SID", _text("Account SID", 34, re.compile(r"^AC[0-9a-fA-F]{32}$"),
                                                 " (empieza con AC y tiene 34 caracteres)"), False, "SMS_ACCOUNT_SID"),
            "auth_token": ("Auth token", _text("Auth token", 128), True, "SMS_AUTH_TOKEN"),
            "from_number": ("Número remitente", _text("Número remitente", 16, _PHONE, " (ejemplo: +584121234567)"), False,
                            "SMS_FROM_NUMBER"),
        },
        "required": ("account_sid", "auth_token", "from_number"),
    },
    GOOGLE_DRIVE: {
        "label": "Google Drive (copia de respaldos)",
        "used_in": "Copia de los respaldos en Google Drive",
        "fields": {
            "client_id": ("ID de cliente", _text("ID de cliente", 255), False, "GOOGLE_DRIVE_CLIENT_ID"),
            "client_secret": ("Clave de cliente", _text("Clave de cliente", 255), True, "GOOGLE_DRIVE_CLIENT_SECRET"),
            "redirect_uri": ("Dirección de retorno", _url, False, "GOOGLE_DRIVE_REDIRECT_URI"),
        },
        "required": ("client_id", "client_secret", "redirect_uri"),
    },
    GOOGLE_LOGIN: {
        "label": "Inicio de sesión con Google",
        "used_in": "Botón «Continuar con Google» de la pantalla de ingreso (solo para cuentas ya creadas)",
        "fields": {
            "client_id": ("ID de cliente", _text("ID de cliente", 255), False, "GOOGLE_CLIENT_ID"),
            "client_secret": ("Clave de cliente", _text("Clave de cliente", 255), True, "GOOGLE_CLIENT_SECRET"),
            "redirect_uri": ("Dirección de retorno", _url, False, "GOOGLE_REDIRECT_URI"),
        },
        "required": ("client_id", "client_secret", "redirect_uri"),
    },
}
# Dirección de retorno que el proveedor de Google debe tener registrada, según la dirección del sistema.
_CALLBACKS = {GOOGLE_DRIVE: "/api/settings/backups/drive/callback", GOOGLE_LOGIN: "/api/auth/google/callback"}


def _key(provider: str, field: str) -> str:
    return f"integration.{provider}.{field}"


def _provider(provider: str) -> dict:
    if provider not in PROVIDERS:
        raise ApiError("Integración no encontrada.", status_code=404)
    return PROVIDERS[provider]


def _table_ready() -> bool:
    from app.services import settings_service

    return settings_service.is_available()


def _stored(provider: str) -> dict:
    """Filas guardadas del proveedor: {campo: valor_json}. Los secretos siguen cifrados."""
    if not _table_ready():
        return {}
    prefix = f"integration.{provider}."
    rows = AppSetting.query.filter(AppSetting.setting_key.like(prefix + "%")).all()
    return {row.setting_key[len(prefix):]: row.value_json for row in rows}


def _server_value(source):
    return source() if callable(source) else current_app.config.get(source)


def effective(provider: str) -> dict:
    """Valores vigentes, secretos incluidos y descifrados. Solo para uso interno: nunca se devuelve por la API."""
    spec, stored = _provider(provider), _stored(provider)
    values = {}
    for field, (_label, validate, secret, source) in spec["fields"].items():
        if field in stored:
            raw = stored[field]
            values[field] = crypto_service.decrypt(raw["encrypted"]) if secret and isinstance(raw, dict) else raw
        else:
            server = _server_value(source)
            values[field] = bool(server) if field == "enabled" else ("" if server is None else server)
    if provider in _CALLBACKS and not values.get("redirect_uri"):
        values["redirect_uri"] = default_redirect(provider)
    return values


def default_redirect(provider: str) -> str:
    return current_app.config.get("APP_BASE_URL", "").rstrip("/") + _CALLBACKS[provider]


def missing(provider: str, values: dict | None = None) -> list[str]:
    """Etiquetas de los datos obligatorios que faltan (sin valores)."""
    spec = _provider(provider)
    values = effective(provider) if values is None else values
    names = [spec["fields"][field][0] for field in spec["required"] if values.get(field) in ("", None)]
    if provider == EMAIL and bool(values.get("username")) != bool(values.get("password")):
        names.append("Usuario y contraseña (los dos o ninguno)")
    return names


def is_active(provider: str) -> bool:
    """Completo y, si el proveedor tiene interruptor, activado."""
    values = effective(provider)
    if "enabled" in PROVIDERS[provider]["fields"] and not values.get("enabled"):
        return False
    return not missing(provider, values)


def public(provider: str) -> dict:
    """Lo que la pantalla puede ver: valores no secretos, si hay secreto guardado y de dónde sale cada dato."""
    spec, stored, values = _provider(provider), _stored(provider), effective(provider)
    fields = {}
    for field, (label, _validate, secret, source) in spec["fields"].items():
        origin = "sistema" if field in stored else ("servidor" if _server_value(source) not in ("", None, False) else "")
        fields[field] = {"label": label, "secret": secret, "origin": origin,
                         **({"saved": bool(values.get(field))} if secret else {"value": values.get(field)})}
    test = stored.get("last_test") if isinstance(stored.get("last_test"), dict) else None
    return {"provider": provider, "label": spec["label"], "used_in": spec["used_in"], "fields": fields,
            "has_switch": "enabled" in spec["fields"], "enabled": bool(values.get("enabled", True)),
            "missing": missing(provider, values), "active": is_active(provider), "last_test": test,
            "redirect_default": default_redirect(provider) if provider in _CALLBACKS else None}


def public_all() -> list[dict]:
    return [public(provider) for provider in PROVIDERS]


def update(provider: str, data: dict, user) -> dict:
    """Valida y guarda. Un secreto vacío conserva el guardado. Activar exige los datos completos."""
    spec = _provider(provider)
    if not isinstance(data, dict) or not data:
        raise ValidationError("Envíe al menos un dato de la integración.")
    unknown = sorted(set(data) - set(spec["fields"]))
    if unknown:
        raise ValidationError(f"Dato no reconocido: {', '.join(unknown)}.")
    if not _table_ready():
        raise ApiError("La tabla de configuración no existe. Ejecute scripts/migrate_app_settings.py.", status_code=503)
    normalized = {}
    for field, value in data.items():
        _label, validate, secret, _source = spec["fields"][field]
        clean = validate(value)
        if secret and clean == "":
            continue  # vacío = conservar la clave guardada
        normalized[field] = clean
    current = effective(provider)
    merged = {**current, **normalized}
    # La última prueba vale mientras no cambien los datos de conexión; activar o desactivar no la invalida.
    connection_changed = any(field != "enabled" and (spec["fields"][field][2] or current.get(field) != value)
                             for field, value in normalized.items())
    if merged.get("enabled") and missing(provider, merged):
        raise ValidationError("Para activarla complete: " + ", ".join(missing(provider, merged)) + ".")
    now = datetime.now(timezone.utc)
    for field, value in normalized.items():
        secret = spec["fields"][field][2]
        row = db.session.get(AppSetting, _key(provider, field)) or AppSetting(setting_key=_key(provider, field))
        row.value_json = {"encrypted": crypto_service.encrypt(value)} if secret else value
        row.updated_at, row.updated_by_user_id = now, user.id
        db.session.add(row)
    if connection_changed:
        _forget_test(provider)
    db.session.commit()
    _notify(f"{spec['label']}: configuración guardada", user)
    return public(provider)


def clear_secret(provider: str, user) -> dict:
    """Borra las claves secretas guardadas en el sistema (vuelve a regir la del servidor, si existe)."""
    spec = _provider(provider)
    if not _table_ready():
        raise ApiError("La tabla de configuración no existe. Ejecute scripts/migrate_app_settings.py.", status_code=503)
    keys = [_key(provider, field) for field, item in spec["fields"].items() if item[2]]
    AppSetting.query.filter(AppSetting.setting_key.in_(keys)).delete(synchronize_session=False)
    values = effective(provider)
    if values.get("enabled") and missing(provider, values):  # sin clave no puede quedar activa
        row = db.session.get(AppSetting, _key(provider, "enabled")) or AppSetting(setting_key=_key(provider, "enabled"))
        row.value_json, row.updated_at, row.updated_by_user_id = False, datetime.now(timezone.utc), user.id
        db.session.add(row)
    _forget_test(provider)
    db.session.commit()
    _notify(f"{spec['label']}: clave borrada", user)
    return public(provider)


def record_test(provider: str, ok: bool, detail: str) -> dict:
    result = {"ok": ok, "detail": detail[:300], "at": datetime.now(timezone.utc).isoformat()}
    if _table_ready():
        row = db.session.get(AppSetting, _key(provider, "last_test")) or AppSetting(setting_key=_key(provider, "last_test"))
        row.value_json, row.updated_at = result, datetime.now(timezone.utc)
        db.session.add(row)
        db.session.commit()
    return result


def _forget_test(provider: str) -> None:
    row = db.session.get(AppSetting, _key(provider, "last_test"))
    if row is not None:
        db.session.delete(row)


def _notify(title: str, user) -> None:
    from app.services import notification_service

    notification_service.maintenance_event(title, f"Cambio hecho por {user.username}.")
