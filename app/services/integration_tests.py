"""«Probar» de Configuración › Integraciones: envía un mensaje de prueba con los datos guardados y deja el resultado.

Se puede probar antes de activar el proveedor. Nunca devuelve credenciales; el detalle de un fallo es el mensaje del
servicio (sin secretos).
"""
import re
from datetime import datetime

from app.services import email_service, integration_config, notification_providers
from app.services.exceptions import ValidationError

_EMAIL = re.compile(r"^[^@\s]{1,64}@[^@\s]{1,190}\.[^@\s]{2,}$")
_PHONE = re.compile(r"^\+[1-9]\d{7,14}$")
_NO_TEST = {
    integration_config.GOOGLE_DRIVE: "Google Drive se prueba al conectarlo en Configuración › Respaldo › Conectar.",
    integration_config.GOOGLE_LOGIN: "El inicio con Google se prueba con «Continuar con Google» en la pantalla de ingreso.",
}


def run(provider: str, to) -> dict:
    values = integration_config.effective(provider)  # 404 si el proveedor no existe
    if provider in _NO_TEST:
        raise ValidationError(_NO_TEST[provider])
    to = ("" if to is None else str(to)).strip()
    if provider == integration_config.EMAIL and not _EMAIL.match(to):
        raise ValidationError("Escriba el correo que recibirá la prueba.")
    if provider != integration_config.EMAIL and not _PHONE.match(to):
        raise ValidationError("Escriba el teléfono que recibirá la prueba con código de país, por ejemplo +584121234567.")
    missing = integration_config.missing(provider, values)
    if missing:
        raise ValidationError("Antes de probar complete: " + ", ".join(missing) + ".")
    stamp = datetime.now().strftime("%d/%m/%Y %H:%M")
    text = f"Mensaje de prueba de Ferretería El Conejo ({stamp}). Si lo recibió, la configuración funciona."
    try:
        if provider == integration_config.EMAIL:
            email_service.deliver(values, to, "Prueba de correo — Ferretería El Conejo", f"<p>{text}</p>", text_body=text)
            detail = f"Correo de prueba enviado a {email_service.mask_email(to)}."
        elif provider == integration_config.WHATSAPP:
            detail = notification_providers._send_whatsapp(to, text) + "."
        else:
            detail = notification_providers._send_sms(to, text) + "."
    except (email_service.EmailError, notification_providers.ProviderError) as exc:
        return integration_config.record_test(provider, False, exc.message)
    return integration_config.record_test(provider, True, detail)
