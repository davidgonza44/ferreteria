"""Login con Google mediante OpenID Connect (Authlib).

Google solo se usa para autenticar la identidad del usuario (scopes mínimos:
openid, email, profile). No se accede a Gmail, Drive ni otros servicios y no
se persisten los tokens de Google.
"""


from app.extensions import db, oauth
from app.models import AuthIdentity, User
from app.models.auth_identity import PROVIDER_GOOGLE
from app.services import auth_flow_service, login_event_service
from app.services.exceptions import ApiError, ValidationError


GOOGLE_DISCOVERY_URL = "https://accounts.google.com/.well-known/openid-configuration"


def register_oauth_client(app) -> None:
    """Registra el cliente 'google' en Authlib (se llama desde create_app)."""
    oauth.register(
        name="google",
        client_id=app.config.get("GOOGLE_CLIENT_ID"),
        client_secret=app.config.get("GOOGLE_CLIENT_SECRET"),
        server_metadata_url=GOOGLE_DISCOVERY_URL,
        client_kwargs={"scope": "openid email profile"},
    )


def _config() -> dict:
    from app.services import integration_config

    return integration_config.effective(integration_config.GOOGLE_LOGIN)


def ensure_configured() -> dict:
    """Error claro si faltan las credenciales; si están, las pone en el cliente OAuth y las devuelve."""
    from app.services import integration_config

    missing = integration_config.missing(integration_config.GOOGLE_LOGIN)
    if missing:
        raise ApiError("Inicio de sesión con Google no configurado. Complete en Configuración › Integraciones: "
                       f"{', '.join(missing)}.", status_code=503)
    values = _config()
    oauth.google.client_id, oauth.google.client_secret = values["client_id"], values["client_secret"]
    return values


def login_from_userinfo(userinfo: dict) -> tuple[User, str, dict]:
    """Resuelve el usuario a partir del userinfo OIDC validado y cierra el login.

    Devuelve (usuario, acción, resultado) donde acción es 'login' o 'linked' y
    resultado es el de auth_flow_service (sesión abierta o desafío 2FA pendiente).
    """
    sub = userinfo.get("sub")
    email = (userinfo.get("email") or "").strip().lower()
    if not sub or not email:
        raise ValidationError("Google no devolvió la información mínima (sub y email).")
    if userinfo.get("email_verified") is not True:
        raise ValidationError("Google debe verificar el correo electrónico antes de iniciar sesión.", status_code=401)

    # Caso 1: la identidad de Google ya existe -> iniciar sesión directa.
    identity = AuthIdentity.query.filter_by(
        provider=PROVIDER_GOOGLE, provider_user_id=str(sub)
    ).first()
    if identity is not None:
        user = identity.user
        action = "login"
    else:
        user = User.query.filter(db.func.lower(User.email) == email).first()
        if user is not None:
            # A locally edited address is not proof of ownership and cannot link
            # a different Google subject to an existing account automatically.
            other_google = AuthIdentity.query.filter_by(user_id=user.id, provider=PROVIDER_GOOGLE).first()
            if other_google is not None:
                raise ValidationError("Esta cuenta ya tiene una identidad Google vinculada. Use su método habitual de acceso.", status_code=403)
            if not user.email_verified:
                raise ValidationError("Inicie sesión con su método habitual y verifique el correo de la cuenta antes de vincular Google.", status_code=403)
            # Caso 2: usuario existente por email -> vincular identidad Google.
            action = "linked"
        else:
            # Sin alta automática: la cuenta la crea el administrador (RF-01, Cuadro 20 de la tesis).
            raise ValidationError("No hay una cuenta con este correo. Solicite su usuario al administrador del sistema.",
                                  status_code=403)

        db.session.add(
            AuthIdentity(
                user_id=user.id,
                provider=PROVIDER_GOOGLE,
                provider_user_id=str(sub),
                email=email,
            )
        )

    if not user.is_active:
        db.session.rollback()
        login_event_service.record(email, False, reason="inactive", user=user, provider="google")
        raise ValidationError(
            "El usuario está inactivo. Contacte al administrador.", status_code=401
        )

    # Google verifica el email; se refleja en el usuario local.
    if userinfo.get("email_verified") and email == user.email.lower() and not user.email_verified:
        user.email_verified = True

    db.session.commit()
    return user, action, auth_flow_service.finish_login(user, "google", email)
