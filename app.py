import os
import secrets

from flask import Flask, current_app, make_response, render_template, session
from flask_wtf.csrf import CSRFError, CSRFProtect
from werkzeug.exceptions import RequestEntityTooLarge

from routes_admin import admin_bp
from routes_becas import becas_bp
from routes_estudiante import estudiante_bp
from routes_intercambios import intercambios_bp
from routes_superadmin import superadmin_bp
from password_reset import password_reset_bp
from sql_demo import SQL_DEMO_OPERATIONS

csrf = CSRFProtect()


def create_app(test_config=None):
    app = Flask(__name__)
    environment = os.getenv("APP_ENV", "development").lower()
    secret_key = os.getenv("SECRET_KEY")
    if environment == "production" and not secret_key:
        raise RuntimeError("SECRET_KEY debe configurarse antes de iniciar en producción.")

    app.config.update(
        SECRET_KEY=secret_key or secrets.token_hex(32),
        DEBUG=os.getenv("FLASK_DEBUG", "").lower() == "true",
        SESSION_COOKIE_HTTPONLY=True,
        SESSION_COOKIE_SAMESITE="Lax",
        SESSION_COOKIE_SECURE=environment == "production",
        PUBLIC_BASE_URL=os.getenv("PUBLIC_BASE_URL", ""),
        MAX_CONTENT_LENGTH=51_000_000,
        TURNSTILE_SITE_KEY=os.getenv("TURNSTILE_SITE_KEY", ""),
        SQL_DEMO_ENABLED=environment != "production",
    )
    if test_config:
        app.config.update(test_config)

    csrf.init_app(app)
    app.register_blueprint(becas_bp)
    app.register_blueprint(intercambios_bp)
    app.register_blueprint(estudiante_bp)
    app.register_blueprint(admin_bp)
    app.register_blueprint(superadmin_bp)
    app.register_blueprint(password_reset_bp)

    @app.context_processor
    def inject_sql_demo_context():
        demo_mode = bool(
            current_app.config["SQL_DEMO_ENABLED"]
            and session.get("modo_demostrativo")
        )
        return {
            "modo_demostrativo": demo_mode,
            "sql_demo_enabled": bool(current_app.config["SQL_DEMO_ENABLED"]),
            "sql_demo_catalog": SQL_DEMO_OPERATIONS if demo_mode else [],
        }

    @app.errorhandler(CSRFError)
    def handle_csrf_error(error):
        return make_response(
            f"Solicitud rechazada: {error.description}. Recarga la página e inténtalo de nuevo.",
            400,
        )

    @app.errorhandler(RequestEntityTooLarge)
    def handle_upload_too_large(error):
        return make_response(
            "La solicitud supera el tamaño máximo permitido. La cuota de documentos "
            "es de 50 MB por estudiante.",
            413,
        )

    @app.after_request
    def add_security_headers(response):
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
        response.headers.setdefault("X-Frame-Options", "SAMEORIGIN")
        return response

    @app.get("/")
    def inicio():
        return render_template("inicio.html")

    return app


app = create_app()


if __name__ == "__main__":
    app.run(debug=app.config["DEBUG"])
