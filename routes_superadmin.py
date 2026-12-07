from contextlib import contextmanager
from functools import wraps
import hashlib
import re
import secrets
from pathlib import Path
from urllib.parse import urlparse
from uuid import uuid4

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
    send_file,
)
from psycopg2.extras import RealDictCursor
from werkzeug.security import check_password_hash
from werkzeug.utils import secure_filename

from auth_security import verify_turnstile
from db import get_connection
from multimedia import validar_archivo_subido
from sql_demo import clear_session_preserving_demo


superadmin_bp = Blueprint("superadmin", __name__)
MAX_AUTHORIZATION_FILE_BYTES = 10_000_000
EMAIL_PATTERN = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
PRIVATE_FILENAME_PATTERN = re.compile(r"^[a-f0-9]{32}\.pdf$")


@contextmanager
def _database_cursor():
    connection = get_connection()
    try:
        with connection:
            with connection.cursor(cursor_factory=RealDictCursor) as cursor:
                yield cursor
    finally:
        connection.close()


def _superadmin_actual():
    id_superadmin = session.get("id_superadmin")
    if not id_superadmin:
        return None
    try:
        with _database_cursor() as cursor:
            cursor.execute(
                """
                SELECT id_superadmin, correo
                FROM superadministrador
                WHERE id_superadmin = %s AND activo = TRUE
                """,
                (id_superadmin,),
            )
            superadmin = cursor.fetchone()
    except (psycopg2.Error, RuntimeError):
        current_app.logger.exception(
            "No se pudo verificar la sesión de superadministrador."
        )
        return None
    if superadmin is None:
        session.pop("id_superadmin", None)
    return superadmin


def _superadmin_requerido(view_func):
    @wraps(view_func)
    def wrapped(*args, **kwargs):
        superadmin = _superadmin_actual()
        if superadmin is None:
            flash("Inicia sesión como superadministrador para continuar.", "warning")
            return redirect(url_for("superadmin.login", next=request.path))
        return view_func(superadmin, *args, **kwargs)

    return wrapped


def _private_documents_dir() -> Path:
    return Path(current_app.instance_path) / "private" / "institution_requests"


def _private_document_path(filename: str | None) -> Path | None:
    if not filename or not PRIVATE_FILENAME_PATTERN.fullmatch(filename):
        return None
    return _private_documents_dir() / filename


def _delete_private_document(filename: str | None) -> bool:
    path = _private_document_path(filename)
    if path is None:
        return True
    try:
        if not path.is_file():
            return True
        path.unlink()
    except OSError:
        current_app.logger.exception(
            "No se pudo eliminar el documento privado de una solicitud de institución."
        )
        return False
    return True


def _load_countries():
    with _database_cursor() as cursor:
        cursor.execute("SELECT id_pais, nombre FROM pais ORDER BY nombre")
        return cursor.fetchall()


def _load_requests():
    with _database_cursor() as cursor:
        cursor.execute(
            """
            SELECT
                s.id_solicitud,
                s.nombre_institucion,
                p.nombre AS pais,
                s.sitio_web,
                s.nombre_contacto,
                s.cargo_contacto,
                s.correo_contacto,
                s.telefono_contacto,
                s.motivo,
                s.estado,
                s.fecha_solicitud,
                s.id_institucion_creada,
                i.activa,
                s.notas_revision,
                s.archivo_autorizacion IS NOT NULL AS tiene_documento
            FROM solicitud_institucion AS s
            JOIN pais AS p
              ON p.id_pais = s.id_pais
            LEFT JOIN institucion AS i
              ON i.id_institucion = s.id_institucion_creada
            ORDER BY
                CASE WHEN s.estado = 'pendiente' THEN 0 ELSE 1 END,
                s.fecha_solicitud DESC
            """
        )
        return cursor.fetchall()


def _load_closure_requests():
    with _database_cursor() as cursor:
        cursor.execute(
            """
            SELECT
                s.id_solicitud_cierre,
                s.id_institucion,
                i.nombre AS nombre_institucion,
                p.nombre AS pais,
                s.id_admin_solicitante,
                u.nombre1,
                u.apellido1,
                u.correo,
                s.motivo,
                s.estado,
                s.fecha_solicitud,
                s.fecha_revision,
                s.notas_revision,
                i.activa
            FROM solicitud_cierre_institucion AS s
            JOIN institucion AS i
              ON i.id_institucion = s.id_institucion
            JOIN pais AS p
              ON p.id_pais = i.id_pais
            JOIN administrador_universidad AS a
              ON a.id_admin = s.id_admin_solicitante
            JOIN usuario AS u
              ON u.id_usuario = a.id_usuario
            ORDER BY
                CASE WHEN s.estado = 'pendiente' THEN 0 ELSE 1 END,
                s.fecha_solicitud DESC
            """
        )
        return cursor.fetchall()


def _render_requests(superadmin, invitation_code: str | None = None):
    response = make_response(
        render_template(
            "superadmin_solicitudes.html",
            solicitudes=_load_requests(),
            solicitudes_cierre=_load_closure_requests(),
            superadmin=superadmin,
            invitation_code=invitation_code,
            modo_demostrativo=bool(
                current_app.config["SQL_DEMO_ENABLED"]
                and session.get("modo_demostrativo")
            ),
        )
    )
    response.headers["Cache-Control"] = "no-store"
    return response


def _valid_official_website(value: str) -> bool:
    try:
        parsed = urlparse(value)
        port = parsed.port
    except ValueError:
        return False
    return (
        parsed.scheme == "https"
        and bool(parsed.hostname)
        and parsed.username is None
        and parsed.password is None
        and port is None
    )


@superadmin_bp.route("/solicitar-institucion", methods=["GET", "POST"])
def solicitar_institucion():
    form_data = {}
    errores_por_campo = {}
    if request.method == "POST":
        nombre = request.form.get("nombre_institucion", "").strip()
        id_pais_raw = request.form.get("id_pais", "").strip()
        sitio_web = request.form.get("sitio_web", "").strip()
        nombre1 = request.form.get("nombre1", "").strip()
        nombre2 = request.form.get("nombre2", "").strip()
        apellido1 = request.form.get("apellido1", "").strip()
        apellido2 = request.form.get("apellido2", "").strip()
        nombre_contacto = " ".join(
            parte for parte in (nombre1, nombre2, apellido1, apellido2) if parte
        )
        cargo_contacto = request.form.get("cargo_contacto", "").strip()
        correo = request.form.get("correo_contacto", "").strip().lower()
        telefono = request.form.get("telefono_contacto", "").strip() or None
        motivo = request.form.get("motivo", "").strip()
        documento = request.files.get("documento_autorizacion")
        form_data = {
            "nombre_institucion": nombre,
            "id_pais": id_pais_raw,
            "sitio_web": sitio_web,
            "nombre1": nombre1,
            "nombre2": nombre2,
            "apellido1": apellido1,
            "apellido2": apellido2,
            "cargo_contacto": cargo_contacto,
            "correo_contacto": correo,
            "telefono_contacto": telefono or "",
            "motivo": motivo,
        }

        errores = []

        def agregar_error(campo, mensaje):
            errores.append(mensaje)
            if campo is not None:
                errores_por_campo.setdefault(campo, []).append(mensaje)

        if not nombre or len(nombre) > 200:
            agregar_error(
                "nombre_institucion",
                "Indica el nombre de la institución (máximo 200 caracteres).",
            )
        try:
            id_pais = int(id_pais_raw)
            if id_pais < 1:
                raise ValueError
        except ValueError:
            id_pais = None
            agregar_error("id_pais", "Selecciona un país válido.")
        if not _valid_official_website(sitio_web) or len(sitio_web) > 255:
            agregar_error(
                "sitio_web",
                "La dirección debe ser una URL válida que comience con https:// "
                "(por ejemplo, https://www.universidad.edu).",
            )
        for campo, valor, etiqueta, requerido in (
            ("nombre1", nombre1, "el primer nombre", True),
            ("nombre2", nombre2, "el segundo nombre", False),
            ("apellido1", apellido1, "el primer apellido", True),
            ("apellido2", apellido2, "el segundo apellido", False),
        ):
            if requerido and not valor:
                agregar_error(campo, f"Indica {etiqueta} del representante.")
            elif len(valor) > 50:
                agregar_error(campo, f"{etiqueta.capitalize()} no puede superar 50 caracteres.")
        if nombre_contacto and len(nombre_contacto) > 100:
            agregar_error(
                "nombre_contacto",
                "El nombre completo del representante no puede superar 100 caracteres.",
            )
        if not cargo_contacto or len(cargo_contacto) > 100:
            agregar_error(
                "cargo_contacto",
                "Indica el cargo del contacto (máximo 100 caracteres).",
            )
        if not EMAIL_PATTERN.fullmatch(correo) or len(correo) > 120:
            agregar_error("correo_contacto", "Indica un correo electrónico válido.")
        if telefono and len(telefono) > 40:
            agregar_error(
                "telefono_contacto",
                "El teléfono no puede superar 40 caracteres.",
            )
        if not motivo or len(motivo) > 1000:
            agregar_error(
                "motivo",
                "Describe el motivo de la solicitud (máximo 1000 caracteres).",
            )
        if not documento or not documento.filename:
            agregar_error(
                "documento_autorizacion",
                "Adjunta la carta de autorización en formato PDF.",
            )

        contenido_documento = b""
        if documento and documento.filename:
            nombre_original = secure_filename(documento.filename)
            contenido_documento = documento.stream.read(
                MAX_AUTHORIZATION_FILE_BYTES + 1
            )
            if len(contenido_documento) > MAX_AUTHORIZATION_FILE_BYTES:
                agregar_error(
                    "documento_autorizacion",
                    "La carta PDF debe pesar como máximo 10 MB.",
                )
            else:
                try:
                    extension, tipo = validar_archivo_subido(
                        nombre_original, contenido_documento
                    )
                    if extension != "pdf" or tipo != "PDF":
                        agregar_error(
                            "documento_autorizacion",
                            "La carta debe ser un archivo PDF válido.",
                        )
                except ValueError:
                    agregar_error(
                        "documento_autorizacion",
                        "La carta debe ser un archivo PDF válido.",
                    )

        if not errores and not verify_turnstile(
            request.form.get("cf-turnstile-response", ""),
            request.remote_addr,
            "institution_request",
        ):
            agregar_error(
                None,
                "No se pudo verificar el CAPTCHA. Completa el desafío e inténtalo de nuevo.",
            )

        if errores:
            for mensaje in errores:
                flash(mensaje, "warning")
        else:
            private_filename = f"{uuid4().hex}.pdf"
            private_path = _private_document_path(private_filename)
            if private_path is None:
                raise RuntimeError("No se pudo crear una ruta privada para el documento.")

            try:
                with _database_cursor() as cursor:
                    cursor.execute(
                        "SELECT 1 FROM pais WHERE id_pais = %s",
                        (id_pais,),
                    )
                    if cursor.fetchone() is None:
                        raise ValueError("El país seleccionado ya no está disponible.")
                    cursor.execute(
                        """
                        SELECT 1
                        FROM institucion
                        WHERE id_pais = %s
                          AND lower(nombre) = lower(%s)
                          AND activa = TRUE
                        """,
                        (id_pais, nombre),
                    )
                    if cursor.fetchone() is not None:
                        raise ValueError(
                            "Ya existe una institución con ese nombre y país."
                        )

                    private_path.parent.mkdir(parents=True, exist_ok=True)
                    private_path.write_bytes(contenido_documento)
                    cursor.execute(
                        """
                        INSERT INTO solicitud_institucion (
                            nombre_institucion, id_pais, sitio_web,
                            nombre_contacto, cargo_contacto, correo_contacto,
                            telefono_contacto, motivo, archivo_autorizacion
                        )
                        VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)
                        """,
                        (
                            nombre,
                            id_pais,
                            sitio_web,
                            nombre_contacto,
                            cargo_contacto,
                            correo,
                            telefono,
                            motivo,
                            private_filename,
                        ),
                    )
                flash(
                    "Solicitud enviada. El equipo verificará la autorización antes de registrar la institución.",
                    "success",
                )
                return redirect(url_for("superadmin.solicitar_institucion"))
            except ValueError as exc:
                _delete_private_document(private_filename)
                flash(str(exc), "warning")
            except OSError:
                _delete_private_document(private_filename)
                current_app.logger.exception(
                    "No se pudo guardar el documento de una solicitud de institución."
                )
                flash("No se pudo guardar el documento. Inténtalo de nuevo.", "danger")
            except psycopg2.Error as exc:
                _delete_private_document(private_filename)
                current_app.logger.exception(
                    "No se pudo registrar una solicitud de institución."
                )
                if getattr(exc, "pgcode", None) == "23505":
                    flash(
                        "Ya existe una solicitud pendiente para esa institución y país.",
                        "warning",
                    )
                else:
                    flash("No se pudo registrar la solicitud. Inténtalo de nuevo.", "danger")

    return render_template(
        "solicitar_institucion.html",
        form_data=form_data,
        errores_por_campo=errores_por_campo,
        paises=_load_countries(),
        turnstile_site_key=current_app.config["TURNSTILE_SITE_KEY"],
    )


@superadmin_bp.route("/superadmin/login", methods=["GET", "POST"])
def login():
    if _superadmin_actual() is not None:
        return redirect(url_for("superadmin.solicitudes"))

    correo = ""
    if request.method == "POST":
        correo = request.form.get("correo", "").strip().lower()
        password = request.form.get("password", "")
        with _database_cursor() as cursor:
            cursor.execute(
                """
                SELECT id_superadmin, password_hash, activo
                FROM superadministrador
                WHERE lower(correo) = %s
                """,
                (correo,),
            )
            row = cursor.fetchone()

        if (
            row is None
            or not row["activo"]
            or not check_password_hash(row["password_hash"], password)
        ):
            flash("Correo o contraseña incorrectos.", "danger")
        else:
            clear_session_preserving_demo()
            session["id_superadmin"] = row["id_superadmin"]
            next_url = (request.form.get("next") or request.args.get("next") or "").strip()
            if next_url.startswith("/") and not next_url.startswith("//"):
                return redirect(next_url)
            return redirect(url_for("superadmin.solicitudes"))

    return render_template(
        "superadmin_login.html",
        correo=correo,
        next_url=request.args.get("next", ""),
    )


@superadmin_bp.post("/superadmin/logout")
@_superadmin_requerido
def logout(superadmin):
    clear_session_preserving_demo()
    flash(f"Sesión de {superadmin['correo']} cerrada.", "info")
    return redirect(url_for("becas.listar_becas"))


@superadmin_bp.post("/superadmin/modo-demostrativo")
@_superadmin_requerido
def alternar_modo_demostrativo(superadmin):
    if not current_app.config["SQL_DEMO_ENABLED"]:
        abort(404)
    session["modo_demostrativo"] = not session.get(
        "modo_demostrativo", False
    )
    estado = "activado" if session["modo_demostrativo"] else "desactivado"
    flash(f"Modo demostrativo {estado}.", "info")
    return redirect(url_for("superadmin.solicitudes"))


@superadmin_bp.get("/superadmin/solicitudes")
@_superadmin_requerido
def solicitudes(superadmin):
    return _render_requests(superadmin)


@superadmin_bp.get("/superadmin/solicitudes/<int:id_solicitud>/documento")
@_superadmin_requerido
def descargar_documento(superadmin, id_solicitud: int):
    with _database_cursor() as cursor:
        cursor.execute(
            """
            SELECT archivo_autorizacion
            FROM solicitud_institucion
            WHERE id_solicitud = %s AND estado = 'pendiente'
            """,
            (id_solicitud,),
        )
        solicitud = cursor.fetchone()
        if solicitud is None:
            abort(404)

        path = _private_document_path(solicitud["archivo_autorizacion"])
        if path is None or not path.is_file():
            abort(404)

        cursor.execute(
            """
            INSERT INTO auditoria_solicitud_institucion (
                id_solicitud, id_superadmin, evento
            )
            VALUES (%s, %s, 'documento_descargado')
            """,
            (id_solicitud, superadmin["id_superadmin"]),
        )

    response = make_response(
        send_file(
            path,
            mimetype="application/pdf",
            as_attachment=True,
            download_name=f"autorizacion-solicitud-{id_solicitud}.pdf",
        )
    )
    response.headers["Cache-Control"] = "private, no-store"
    response.headers["X-Content-Type-Options"] = "nosniff"
    return response


@superadmin_bp.post("/superadmin/solicitudes/<int:id_solicitud>/decision")
@_superadmin_requerido
def decidir_solicitud(superadmin, id_solicitud: int):
    decision = request.form.get("decision", "").strip()
    fuente_verificacion = request.form.get("fuente_verificacion", "").strip()
    notas = request.form.get("notas_revision", "").strip() or None
    if decision not in {"aprobada", "rechazada"}:
        flash("Selecciona una decisión válida.", "warning")
        return redirect(url_for("superadmin.solicitudes"))
    if len(notas or "") > 1000:
        flash("Las notas no pueden superar 1000 caracteres.", "warning")
        return redirect(url_for("superadmin.solicitudes"))
    if decision == "aprobada" and (
        not fuente_verificacion or len(fuente_verificacion) > 500
    ):
        flash(
            "Indica el canal oficial independiente usado para verificar la autorización.",
            "warning",
        )
        return redirect(url_for("superadmin.solicitudes"))

    invitation_code = None
    filename = None
    try:
        with _database_cursor() as cursor:
            cursor.execute(
                """
                SELECT
                    id_solicitud,
                    nombre_institucion,
                    id_pais,
                    correo_contacto,
                    archivo_autorizacion,
                    estado
                FROM solicitud_institucion
                WHERE id_solicitud = %s
                FOR UPDATE
                """,
                (id_solicitud,),
            )
            solicitud = cursor.fetchone()
            if solicitud is None or solicitud["estado"] != "pendiente":
                raise ValueError("La solicitud ya fue revisada o no existe.")
            filename = solicitud["archivo_autorizacion"]

            id_institucion = None
            if decision == "aprobada":
                cursor.execute(
                    """
                    SELECT 1
                    FROM auditoria_solicitud_institucion
                    WHERE id_solicitud = %s
                      AND id_superadmin = %s
                      AND evento = 'documento_descargado'
                    LIMIT 1
                    """,
                    (id_solicitud, superadmin["id_superadmin"]),
                )
                if cursor.fetchone() is None:
                    raise ValueError(
                        "Descarga y revisa la carta antes de aprobar la solicitud."
                    )

                cursor.execute(
                    """
                    SELECT id_institucion, activa
                    FROM institucion
                    WHERE id_pais = %s
                      AND lower(nombre) = lower(%s)
                    """,
                    (solicitud["id_pais"], solicitud["nombre_institucion"]),
                )
                institucion_existente = cursor.fetchone()
                if institucion_existente is not None:
                    if institucion_existente["activa"]:
                        raise ValueError(
                            "Ya existe una institución activa con ese nombre y país."
                        )
                    id_institucion = institucion_existente["id_institucion"]
                    cursor.execute(
                        """
                        UPDATE institucion
                        SET activa = TRUE
                        WHERE id_institucion = %s
                        """,
                        (id_institucion,),
                    )
                else:
                    cursor.execute(
                        """
                        INSERT INTO institucion (nombre, id_pais)
                        VALUES (%s, %s)
                        RETURNING id_institucion
                        """,
                        (solicitud["nombre_institucion"], solicitud["id_pais"]),
                    )
                    id_institucion = cursor.fetchone()["id_institucion"]

                invitation_code = secrets.token_urlsafe(32)
                token_hash = hashlib.sha256(
                    invitation_code.encode("utf-8")
                ).hexdigest()
                cursor.execute(
                    """
                    INSERT INTO invitacion_administrador (
                        id_institucion, correo, token_hash, expira_en
                    )
                    VALUES (
                        %s, %s, %s, CURRENT_TIMESTAMP + INTERVAL '7 days'
                    )
                    """,
                    (
                        id_institucion,
                        solicitud["correo_contacto"],
                        token_hash,
                    ),
                )

            cursor.execute(
                """
                UPDATE solicitud_institucion
                SET estado = %s,
                    archivo_autorizacion = NULL,
                    id_superadmin_revisor = %s,
                    fecha_revision = CURRENT_TIMESTAMP,
                    id_institucion_creada = %s,
                    notas_revision = %s
                WHERE id_solicitud = %s
                """,
                (
                    decision,
                    superadmin["id_superadmin"],
                    id_institucion,
                    notas,
                    id_solicitud,
                ),
            )
            detalle = (
                f"Fuente de verificación: {fuente_verificacion}. "
                f"Notas: {notas or 'Sin notas adicionales.'}"
                if decision == "aprobada"
                else (notas or "Sin notas adicionales.")
            )
            cursor.execute(
                """
                INSERT INTO auditoria_solicitud_institucion (
                    id_solicitud, id_superadmin, evento, detalle
                )
                VALUES (%s, %s, %s, %s)
                """,
                (
                    id_solicitud,
                    superadmin["id_superadmin"],
                    decision,
                    detalle[:1000],
                ),
            )
    except ValueError as exc:
        flash(str(exc), "warning")
        return redirect(url_for("superadmin.solicitudes"))
    except psycopg2.Error:
        current_app.logger.exception(
            "No se pudo resolver una solicitud de institución."
        )
        flash("No se pudo guardar la decisión. Inténtalo de nuevo.", "danger")
        return redirect(url_for("superadmin.solicitudes"))

    documento_eliminado = _delete_private_document(filename)
    if not documento_eliminado:
        flash(
            "La decisión se guardó, pero el PDF privado no se pudo eliminar; revisa el registro de la aplicación.",
            "warning",
        )
    if decision == "aprobada":
        return _render_requests(superadmin, invitation_code=invitation_code)

    flash("Solicitud rechazada y documento eliminado.", "info")
    return redirect(url_for("superadmin.solicitudes"))


@superadmin_bp.post("/superadmin/cierres/<int:id_solicitud>/decision")
@_superadmin_requerido
def decidir_cierre_institucion(superadmin, id_solicitud: int):
    decision = request.form.get("decision", "").strip()
    notas = request.form.get("notas_revision", "").strip() or None
    if decision not in {"aprobada", "rechazada"}:
        flash("Selecciona una decisión válida para la solicitud de cierre.", "warning")
        return redirect(url_for("superadmin.solicitudes"))
    if len(notas or "") > 1000:
        flash("Las notas no pueden superar 1000 caracteres.", "warning")
        return redirect(url_for("superadmin.solicitudes"))

    try:
        with _database_cursor() as cursor:
            cursor.execute(
                """
                SELECT id_institucion, estado
                FROM solicitud_cierre_institucion
                WHERE id_solicitud_cierre = %s
                FOR UPDATE
                """,
                (id_solicitud,),
            )
            solicitud = cursor.fetchone()
            if solicitud is None or solicitud["estado"] != "pendiente":
                raise ValueError(
                    "La solicitud de cierre ya fue revisada o no existe."
                )

            cursor.execute(
                """
                SELECT activa
                FROM institucion
                WHERE id_institucion = %s
                FOR UPDATE
                """,
                (solicitud["id_institucion"],),
            )
            if cursor.fetchone() is None:
                raise ValueError("La institución asociada ya no existe.")

            if decision == "aprobada":
                cursor.execute(
                    """
                    UPDATE institucion
                    SET activa = FALSE
                    WHERE id_institucion = %s
                    """,
                    (solicitud["id_institucion"],),
                )
                cursor.execute(
                    """
                    UPDATE administrador_universidad
                    SET activo = FALSE
                    WHERE id_institucion = %s
                      AND activo = TRUE
                    """,
                    (solicitud["id_institucion"],),
                )
                cursor.execute(
                    """
                    UPDATE invitacion_administrador
                    SET revocada_en = CURRENT_TIMESTAMP
                    WHERE id_institucion = %s
                      AND usada_en IS NULL
                      AND revocada_en IS NULL
                    """,
                    (solicitud["id_institucion"],),
                )

            cursor.execute(
                """
                UPDATE solicitud_cierre_institucion
                SET estado = %s,
                    id_superadmin_revisor = %s,
                    fecha_revision = CURRENT_TIMESTAMP,
                    notas_revision = %s
                WHERE id_solicitud_cierre = %s
                  AND estado = 'pendiente'
                """,
                (
                    decision,
                    superadmin["id_superadmin"],
                    notas,
                    id_solicitud,
                ),
            )
    except ValueError as exc:
        flash(str(exc), "warning")
        return redirect(url_for("superadmin.solicitudes"))
    except psycopg2.Error:
        current_app.logger.exception(
            "No se pudo resolver una solicitud de cierre de institución."
        )
        flash("No se pudo guardar la decisión. Inténtalo de nuevo.", "danger")
        return redirect(url_for("superadmin.solicitudes"))

    if decision == "aprobada":
        flash(
            "Cierre aprobado: se desactivaron la institución y sus accesos. "
            "Se conservaron sus registros históricos.",
            "success",
        )
    else:
        flash("Solicitud de cierre rechazada; la institución permanece activa.", "info")
    return redirect(url_for("superadmin.solicitudes"))
