"""Validadores de datos de contacto compartidos por clientes, proveedores, perfil y usuarios.

Cada función recibe el valor tal como llega en el JSON y devuelve el valor normalizado,
o ``None`` cuando viene vacío y no es obligatorio. Un valor inválido lanza ValidationError
con el mismo mensaje en todas las pantallas.
"""
import re

from app.services.exceptions import ValidationError

RIF_MESSAGE = "El RIF debe tener el formato J-12345678-9 o V-12345678 (letra V, E, J, P o G)."
PHONE_MESSAGE = (
    "El teléfono solo admite dígitos, espacios, paréntesis, guiones y un + inicial (p. ej. 0414-1234567)."
)
EMAIL_MESSAGE = "El correo electrónico no tiene un formato válido."

# Con dígito verificador separado: J-12345678-9, J 12345678 9.
_RIF_WITH_CHECK = re.compile(r"([VEJPG])-?(\d{6,9})-(\d)")
# Sin separadores: J123456789 -> el último dígito es el verificador.
_RIF_COMPACT = re.compile(r"([VEJPG])(\d{7,10})")
# Cédula con letra y sin dígito verificador: V-15123456.
_RIF_NO_CHECK = re.compile(r"([VEJPG])-(\d{6,9})")
PHONE_RE = re.compile(r"\+?[0-9][0-9 ()\-.]{6,29}")
_EMAIL_RE = re.compile(r"[^@\s]+@[^@\s]+\.[^@\s]+")


def _clean(value, label: str, required: bool) -> str | None:
    if value is None:
        value = ""
    if not isinstance(value, str):
        raise ValidationError(f"{label} debe ser texto.")
    value = value.strip()
    if not value:
        if required:
            raise ValidationError(f"{label} es obligatorio.")
        return None
    return value


def rif(value, required: bool = False) -> str | None:
    """``j123456789`` / ``J-12345678-9`` / ``J 12345678 9`` -> ``J-12345678-9``; ``v-15123456`` -> ``V-15123456``.

    Se valida el formato; el dígito de control aún no se verifica.
    """
    value = _clean(value, "El RIF", required)
    if value is None:
        return None
    compact = re.sub(r"\s+", "-", value.replace(".", "")).upper()
    match = _RIF_WITH_CHECK.fullmatch(compact)
    if match:
        letter, digits, check = match.groups()
        return f"{letter}-{digits}-{check}"
    match = _RIF_COMPACT.fullmatch(compact)
    if match:
        letter, digits = match.groups()
        return f"{letter}-{digits[:-1]}-{digits[-1]}"
    match = _RIF_NO_CHECK.fullmatch(compact)
    if match:
        letter, digits = match.groups()
        return f"{letter}-{digits}"
    raise ValidationError(RIF_MESSAGE)


def phone(value, required: bool = False) -> str | None:
    value = _clean(value, "El teléfono", required)
    if value is not None and not PHONE_RE.fullmatch(value):
        raise ValidationError(PHONE_MESSAGE)
    return value


def email(value, required: bool = False) -> str | None:
    value = _clean(value, "El correo electrónico", required)
    if value is None:
        return None
    value = value.lower()
    if not _EMAIL_RE.fullmatch(value):
        raise ValidationError(EMAIL_MESSAGE)
    return value
