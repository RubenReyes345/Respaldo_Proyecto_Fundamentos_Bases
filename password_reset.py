from contextlib import contextmanager
from email.message import EmailMessage
import hashlib
import os
import secrets
import smtplib
import ssl
from urllib.parse import urlparse

import psycopg2
from flask import (
    Blueprint,
    abort,
    current_app,
    flash,
    make_response,
    redirect,
    render_template,
    request,
    session,
    url_for,
)
from psycopg2.extras import RealDictCursor
from werkzeug.security import generate_password_hash

from auth_security import validate_password, verify_turnstile
from db import get_connection
from sql_demo import clear_session_preserving_demo


password_reset_bp = Blueprint("password_reset", __name__)
RESET_TOKEN_TTL_MINUTES = 30

ACCOUNT_TYPES = {
    "estudiante": {
        "label": "estudiante",
        "id_column": "id_estudiante",
        "login_endpoint": "estudiante.registro",
        "lookup_sql": """
            SELECT e.id_estudiante AS id_cuenta, u.correo
            FROM estudiante AS e
            JOIN usuario AS u ON u.id_usuario = e.id_usuario
            WHERE lower(u.correo) = %s
            LIMIT 1
        """,
        "update_password_sql": """
            UPDATE estudiante
            SET password_hash = %s
            WHERE id_estudiante = %s
        """,
    },
    "administrador": {
        "label": "administrador institucional",
        "id_column": "id_admin",
        "login_endpoint": "admin.login",
        "lookup_sql": """
            SELECT a.id_admin AS id_cuenta, u.correo
            FROM administrador_universidad AS a
            JOIN usuario AS u ON u.id_usuario = a.id_usuario
            JOIN institucion AS i ON i.id_institucion = a.id_institucion
            WHERE lower(u.correo) = %s
              AND a.activo = TRUE
              AND i.activa = TRUE
            LIMIT 1
        """,
        "update_password_sql": """
            UPDATE administrador_universidad AS a
            SET password_hash = %s
            FROM institucion AS i
            WHERE a.id_admin = %s
              AND a.id_institucion = i.id_institucion
              AND a.activo = TRUE
              AND i.activa = TRUE
        """,
    },
    "superadministrador": {
        "label": "superadministrador",
        "id_column": "id_superadmin",
        "login_endpoint": "superadmin.login",
        "lookup_sql": """
            SELECT id_superadmin AS id_cuenta, correo
            FROM superadministrador
            WHERE lower(correo) = %s
              AND activo = TRUE
            LIMIT 1
        """,
        "update_password_sql": """
            UPDATE superadministrador
            SET password_hash = %s
            WHERE id_superadmin = %s
              AND activo = TRUE
        """,
    },
}


@contextmanager
def _database_cursor():
    connection = get_connection()
    try:
        with connection:
            with connection.cursor(cursor_factory=RealDictCursor) as cursor:
                yield cursor
    finally:
        connection.close()


def _send_reset_email(recipient: str, reset_link: str, account_label: str) -> None:
    smtp_host = os.getenv("SMTP_HOST", "").strip()
    smtp_user = os.getenv("SMTP_USER", "").strip()
    smtp_password = os.getenv("SMTP_PASSWORD", "")
    sender = os.getenv("SMTP_FROM", "").strip() or smtp_user
    public_base_url = current_app.config.get("PUBLIC_BASE_URL", "").strip()

    if not all((smtp_host, smtp_user, smtp_password, sender, public_base_url)):
        raise RuntimeError(
            "La recuperación requiere SMTP_HOST, SMTP_USER, SMTP_PASSWORD "
            "y PUBLIC_BASE_URL."
        )

    parsed_base_url = urlparse(public_base_url)
    if (
        parsed_base_url.scheme not in {"http", "https"}
        or not parsed_base_url.netloc
        or parsed_base_url.username
        or parsed_base_url.password
        or parsed_base_url.query
        or parsed_base_url.fragment
    ):
        raise RuntimeError("PUBLIC_BASE_URL debe ser una URL HTTP(S) válida.")
    if current_app.config["SESSION_COOKIE_SECURE"] and parsed_base_url.scheme != "https":
        raise RuntimeError("PUBLIC_BASE_URL debe usar HTTPS en producción.")

    message = EmailMessage()
    message["Subject"] = "Restablecimiento de contraseña - Campus Global"
    message["From"] = sender
    message["To"] = recipient
    message.set_content(
        f"Se solicitó restablecer la contraseña de tu cuenta de {account_label} "
        "en Campus Global.\n\n"
        f"Abre este enlace dentro de los próximos {RESET_TOKEN_TTL_MINUTES} minutos:\n"
        f"{reset_link}\n\n"
        "Si no solicitaste este cambio, ignora este mensaje. Tu contraseña "
        "actual seguirá funcionando."
    )

    port_value = os.getenv("SMTP_PORT", "587").strip()
    try:
        smtp_port = int(port_value)
    except ValueError as exc:
        raise RuntimeError("SMTP_PORT debe ser un número válido.") from exc
    if not 1 <= smtp_port <= 65535:
        raise RuntimeError("SMTP_PORT está fuera del rango permitido.")

    with smtplib.SMTP(smtp_host, smtp_port, timeout=10) as smtp:
        smtp.ehlo()
        smtp.starttls(context=ssl.create_default_context())
        smtp.ehlo()
        smtp.login(smtp_user, smtp_password)
        smtp.send_message(message)


def _reset_url(token: str) -> str:
    public_base_url = current_app.config["PUBLIC_BASE_URL"].rstrip("/")
    if not public_base_url:
        raise RuntimeError("PUBLIC_BASE_URL no está configurado.")
    return public_base_url + url_for("password_reset.restablecer", token=token)


def _valid_reset(cursor, token_hash: str, lock: bool = False):
    query = """
        SELECT id_recuperacion, tipo_cuenta, id_estudiante, id_admin, id_superadmin
        FROM token_recuperacion_contrasena
        WHERE token_hash = %s
          AND usada_en IS NULL
          AND expira_en > CURRENT_TIMESTAMP
    """
    if lock:
        query += " FOR UPDATE"
    cursor.execute(query, (token_hash,))
    return cursor.fetchone()


@password_reset_bp.route("/recuperar-contrasena/<tipo_cuenta>", methods=["GET", "POST"])
def solicitar(tipo_cuenta):
    account = ACCOUNT_TYPES.get(tipo_cuenta)
    if account is None:
        abort(404)

    correo = ""
    if request.method == "POST":
        correo = request.form.get("correo", "").strip().lower()
        if not correo:
            flash("Ingresa el correo asociado a tu cuenta.", "warning")
        elif not verify_turnstile(
            request.form.get("cf-turnstile-response", ""),
            request.remote_addr,
            "password_reset",
        ):
            flash(
                "No se pudo verificar el CAPTCHA. Completa el desafío e inténtalo de nuevo.",
                "warning",
            )
        else:
            try:
                with _database_cursor() as cursor:
                    cursor.execute(account["lookup_sql"], (correo,))
                    account_row = cursor.fetchone()
                    if account_row is not None:
                        token = secrets.token_urlsafe(32)
                        token_hash = hashlib.sha256(token.encode("utf-8")).hexdigest()
                        reset_link = _reset_url(token)
                        id_column = account["id_column"]
                        cursor.execute(
                            f"""
                            UPDATE token_recuperacion_contrasena
                            SET usada_en = CURRENT_TIMESTAMP
                            WHERE tipo_cuenta = %s
                              AND {id_column} = %s
                              AND usada_en IS NULL
                            """,
                            (tipo_cuenta, account_row["id_cuenta"]),
                        )
                        cursor.execute(
                            f"""
                            INSERT INTO token_recuperacion_contrasena (
                                token_hash, tipo_cuenta, {id_column}, expira_en
                            )
                            VALUES (
                                %s, %s, %s,
                                CURRENT_TIMESTAMP + (%s * INTERVAL '1 minute')
                            )
                            """,
                            (
                                token_hash,
                                tipo_cuenta,
                                account_row["id_cuenta"],
                                RESET_TOKEN_TTL_MINUTES,
                            ),
                        )
                        _send_reset_email(
                            account_row["correo"],
                            reset_link,
                            account["label"],
                        )
                flash(
                    "Si existe una cuenta activa asociada a ese correo, recibirás "
                    "instrucciones para restablecer la contraseña.",
                    "info",
                )
                return redirect(
                    url_for("password_reset.solicitar", tipo_cuenta=tipo_cuenta)
                )
            except (psycopg2.Error, OSError, RuntimeError, smtplib.SMTPException):
                current_app.logger.exception(
                    "No se pudo procesar una solicitud de recuperación de contraseña."
                )
                flash(
                    "Si existe una cuenta activa asociada a ese correo, recibirás "
                    "instrucciones para restablecer la contraseña.",
                    "info",
                )
                return redirect(
                    url_for("password_reset.solicitar", tipo_cuenta=tipo_cuenta)
                )

    return render_template(
        "password_reset_request.html",
        tipo_cuenta=tipo_cuenta,
        account_label=account["label"],
        correo=correo,
        turnstile_site_key=current_app.config["TURNSTILE_SITE_KEY"],
    )


@password_reset_bp.route("/restablecer-contrasena/<token>", methods=["GET", "POST"])
def restablecer(token):
    token_hash = hashlib.sha256(token.encode("utf-8")).hexdigest()
    token_valido = False
    password_error = None

    if request.method == "POST":
        password = request.form.get("password", "")
        confirm_password = request.form.get("confirm_password", "")
        password_error = validate_password(password, confirm_password)

    with _database_cursor() as cursor:
        reset_row = _valid_reset(
            cursor,
            token_hash,
            lock=request.method == "POST" and password_error is None,
        )
        token_valido = reset_row is not None

        if token_valido and request.method == "POST" and password_error is None:
            account = ACCOUNT_TYPES[reset_row["tipo_cuenta"]]
            id_column = account["id_column"]
            account_id = reset_row[id_column]
            cursor.execute(
                account["update_password_sql"],
                (generate_password_hash(password), account_id),
            )
            if cursor.rowcount != 1:
                cursor.execute(
                    """
                    UPDATE token_recuperacion_contrasena
                    SET usada_en = CURRENT_TIMESTAMP
                    WHERE id_recuperacion = %s
                    """,
                    (reset_row["id_recuperacion"],),
                )
                token_valido = False
            else:
                cursor.execute(
                    f"""
                    UPDATE token_recuperacion_contrasena
                    SET usada_en = CURRENT_TIMESTAMP
                    WHERE tipo_cuenta = %s
                      AND {id_column} = %s
                      AND usada_en IS NULL
                    """,
                    (reset_row["tipo_cuenta"], account_id),
                )

    if request.method == "POST":
        if not token_valido:
            flash(
                "El enlace de recuperación no es válido, venció o la cuenta está inactiva. "
                "Solicita uno nuevo.",
                "danger",
            )
        elif password_error:
            flash(password_error, "warning")
        else:
            clear_session_preserving_demo()
            flash(
                "Contraseña restablecida correctamente. Inicia sesión con la nueva contraseña.",
                "success",
            )
            return redirect(url_for(ACCOUNT_TYPES[reset_row["tipo_cuenta"]]["login_endpoint"]))

    response = make_response(
        render_template(
            "password_reset_form.html",
            token=token,
            token_valido=token_valido,
        ),
        200 if token_valido else 400,
    )
    response.headers["Cache-Control"] = "no-store"
    response.headers["Referrer-Policy"] = "no-referrer"
    return response
