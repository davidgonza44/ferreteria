"""Servicio de correo saliente (SMTP), reutilizable por todo el sistema.

Usos actuales: recuperación de contraseña y login passwordless.
Usos futuros: avisos del sistema (stock bajo, reportes, etc.).

Seguridad:
- La configuración sale de Configuración › Integraciones (integration_config);
  lo que no se guardó ahí se toma de las variables de entorno. No hay
  credenciales en el código.
- La conexión usa STARTTLS o SSL con ssl.create_default_context(), que
  mantiene activa la verificación de certificados.
- Los logs enmascaran el destinatario y nunca incluyen MAIL_PASSWORD ni el
  cuerpo del mensaje (que puede contener tokens).
"""
import logging
import smtplib
import ssl
from email.message import EmailMessage
from email.utils import formataddr

from flask import render_template

from app.services.exceptions import ApiError

logger = logging.getLogger(__name__)

_SMTP_TIMEOUT_SECONDS = 20


class EmailError(ApiError):
    """Fallo controlado del envío de correo (configuración o SMTP)."""

    status_code = 500


def is_enabled() -> bool:
    """True si el correo está activado y con sus datos completos (Configuración › Integraciones)."""
    from app.services import integration_config

    return integration_config.is_active(integration_config.EMAIL)


def mask_email(email: str) -> str:
    """Enmascara un correo para logs: 'admin@x.com' -> 'a***@x.com'."""
    local, _, domain = (email or "").partition("@")
    if not local or not domain:
        return "***"
    return f"{local[0]}***@{domain}"


def send_email(to: str, subject: str, html_body: str, text_body: str | None = None) -> None:
    """Envía un correo por SMTP. Levanta EmailError ante cualquier fallo.

    El remitente se muestra con nombre: 'Ferretería El Conejo <correo>'.
    """
    from app.services import integration_config

    config = integration_config.effective(integration_config.EMAIL)
    if not config.get("enabled"):
        raise EmailError("El envío de correo está desactivado (Configuración › Integraciones › Correo).")
    deliver(config, to, subject, html_body, text_body)


def deliver(config: dict, to: str, subject: str, html_body: str, text_body: str | None = None) -> None:
    """Envía con los datos dados, esté o no activado el correo (lo usa también «Probar» de Integraciones)."""
    from app.services import integration_config

    faltan = integration_config.missing(integration_config.EMAIL, config)
    if faltan:
        raise EmailError("Configuración de correo incompleta: falta " + ", ".join(faltan) + ".")

    message = EmailMessage()
    message["From"] = formataddr((config.get("sender_name") or "", config["sender"]))
    message["To"] = to
    message["Subject"] = subject
    message.set_content(text_body or "Este correo requiere un cliente compatible con HTML.")
    message.add_alternative(html_body, subtype="html")

    server, port, security = config["server"], int(config["port"]), config.get("security") or "starttls"
    # Contexto por defecto: verificación de certificados SSL activa.
    context = ssl.create_default_context()

    try:
        if security == "ssl":
            with smtplib.SMTP_SSL(server, port, timeout=_SMTP_TIMEOUT_SECONDS, context=context) as smtp:
                if config.get("username"):
                    smtp.login(config["username"], config["password"])
                smtp.send_message(message)
        else:
            with smtplib.SMTP(server, port, timeout=_SMTP_TIMEOUT_SECONDS) as smtp:
                if security == "starttls":
                    smtp.starttls(context=context)
                if config.get("username"):  # un servidor interno o de prueba puede no pedir usuario
                    smtp.login(config["username"], config["password"])
                smtp.send_message(message)
    except smtplib.SMTPAuthenticationError as exc:
        logger.warning("Autenticación SMTP rechazada (código %s).", exc.smtp_code)
        raise EmailError(
            "El servidor de correo rechazó el usuario o la contraseña. Para Gmail use una "
            "contraseña de aplicación, no la contraseña normal de la cuenta."
        ) from exc
    except (smtplib.SMTPException, OSError) as exc:
        logger.warning(
            "Fallo SMTP enviando a %s: %s", mask_email(to), type(exc).__name__
        )
        raise EmailError(
            "No fue posible enviar el correo. Revise el servidor, el puerto, la seguridad "
            "elegida y la conexión a internet."
        ) from exc

    logger.info("Correo enviado a %s (asunto: %s).", mask_email(to), subject)


def send_template_email(to: str, subject: str, template: str, **context) -> None:
    """Renderiza app/templates/emails/<template>.html y .txt y envía el correo."""
    from app.services import integration_config

    context.setdefault(
        "app_name", integration_config.effective(integration_config.EMAIL).get("sender_name") or "Ferretería El Conejo"
    )
    html_body = render_template(f"emails/{template}.html", **context)
    text_body = render_template(f"emails/{template}.txt", **context)
    send_email(to, subject, html_body, text_body=text_body)
