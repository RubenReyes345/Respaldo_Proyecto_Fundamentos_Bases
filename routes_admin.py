from contextlib import contextmanager
from datetime import date
from decimal import Decimal, InvalidOperation
from functools import wraps
import hashlib
import os
from pathlib import Path
from uuid import uuid4

import psycopg2
from flask import (
    Blueprint,
    current_app,
    flash,
    make_response,
    redirect,
    render_template,
    request,
    send_file,
    session,
    url_for,
)
from psycopg2.extras import RealDictCursor
from werkzeug.security import check_password_hash, generate_password_hash
from werkzeug.utils import secure_filename

from auth_security import validate_password, verify_turnstile
from db import get_connection
from multimedia import extraer_id_youtube, url_embed_youtube, validar_archivo_subido
from student_documents import (
    DOCUMENT_CATEGORIES,
    DOCUMENT_MIME_TYPES,
    private_document_path,
)
from sql_demo import clear_session_preserving_demo


admin_bp = Blueprint("admin", __name__, url_prefix="/admin")

ALLOWED_IMAGE_EXTENSIONS = {"png", "jpg", "jpeg", "webp", "gif"}
ALLOWED_DOC_EXTENSIONS = {"pdf"}
ALLOWED_EXTENSIONS = ALLOWED_IMAGE_EXTENSIONS | ALLOWED_DOC_EXTENSIONS
MAX_FILE_BYTES = 10_000_000


@contextmanager
def _database_cursor():
    connection = get_connection()
    try:
        with connection:
            with connection.cursor(cursor_factory=RealDictCursor) as cursor:
                yield cursor
    finally:
        connection.close()


def _extraer_mensaje_pg(error: psycopg2.Error) -> str:
    diag = getattr(error, "diag", None)
    if diag is not None and diag.message_primary:
        return diag.message_primary
    texto = str(error).strip()
    if texto:
        return texto.splitlines()[0]
    return "Ocurrió un error al procesar la solicitud en PostgreSQL."


def _obtener_admin(cursor, id_admin: int):
    cursor.execute(
        """
        SELECT
            a.id_admin,
            a.id_usuario,
            a.activo,
            a.fecha_registro,
            a.id_institucion,
            u.nombre1,
            u.nombre2,
            u.apellido1,
            u.apellido2,
            u.correo,
            i.nombre AS institucion,
            p.nombre AS pais
        FROM administrador_universidad AS a
        JOIN usuario AS u
          ON u.id_usuario = a.id_usuario
        JOIN institucion AS i
          ON i.id_institucion = a.id_institucion
        JOIN pais AS p
          ON p.id_pais = i.id_pais
        WHERE a.id_admin = %s
          AND a.activo = TRUE
          AND i.activa = TRUE
        """,
        (id_admin,),
    )
    return cursor.fetchone()


def _admin_actual():
    id_admin = session.get("id_admin")
    if not id_admin:
        return None
    try:
        with _database_cursor() as cursor:
            perfil = _obtener_admin(cursor, id_admin)
    except (psycopg2.Error, RuntimeError):
        return None

    if perfil is None:
        session.pop("id_admin", None)
    return perfil


@admin_bp.app_context_processor
def inyectar_admin_actual():
    return {"admin_actual": _admin_actual()}


def _admin_requerido(view_func):
    @wraps(view_func)
    def wrapped(*args, **kwargs):
        admin = _admin_actual()
        if admin is None:
            flash("Inicia sesión como administrador universitario para acceder al panel.", "warning")
            return redirect(url_for("admin.login", next=request.path))
        return view_func(admin, *args, **kwargs)

    return wrapped


def _uploads_dir() -> Path:
    upload_path = Path(current_app.root_path) / "static" / "uploads"
    upload_path.mkdir(parents=True, exist_ok=True)
    return upload_path


def _extension_permitida(filename: str) -> str:
    if "." not in filename:
        return ""
    ext = filename.rsplit(".", 1)[1].lower()
    return ext if ext in ALLOWED_EXTENSIONS else ""


def _guardar_archivo_local(file_storage) -> tuple[str, str, int] | None:
    if not file_storage or not file_storage.filename:
        return None
    original = secure_filename(file_storage.filename)
    ext = _extension_permitida(original)
    if not ext:
        raise ValueError("Formato no permitido. Usa PNG, JPG, JPEG, WEBP, GIF o PDF.")

    content = file_storage.stream.read(MAX_FILE_BYTES + 1)
    if len(content) > MAX_FILE_BYTES:
        raise ValueError("Cada archivo debe pesar como máximo 10 MB.")
    extension, tipo_nombre = validar_archivo_subido(original, content)
    if extension != ext:
        raise ValueError("La extensión del archivo no coincide con su contenido.")

    nombre_unico = f"{uuid4().hex}_{original}"
    destino = _uploads_dir() / nombre_unico
    file_storage.stream.seek(0)
    file_storage.save(destino)
    return f"/static/uploads/{nombre_unico}", tipo_nombre, len(content)


def _eliminar_archivo_local(url_archivo: str) -> bool:
    if not url_archivo or not url_archivo.startswith("/static/uploads/"):
        return True
    nombre = url_archivo.replace("/static/uploads/", "", 1)
    if "/" in nombre or "\\" in nombre:
        return True
    ruta = Path(current_app.root_path) / "static" / "uploads" / nombre
    if ruta.is_file():
        try:
            os.remove(ruta)
        except OSError:
            current_app.logger.exception("No se pudo eliminar el archivo local %s", nombre)
            return False
    return True


def _cargar_catalogos_oportunidad(cursor):
    cursor.execute("SELECT id_nivel, nombre FROM nivel_academico ORDER BY nombre")
    niveles = cursor.fetchall()

    cursor.execute("SELECT id_carrera, nombre FROM carrera ORDER BY nombre")
    carreras = cursor.fetchall()

    cursor.execute("SELECT id_tipo_beca, nombre FROM tipo_beca ORDER BY nombre")
    tipos_beca = cursor.fetchall()

    cursor.execute("SELECT id_modalidad, nombre FROM modalidad_intercambio ORDER BY nombre")
    modalidades = cursor.fetchall()

    cursor.execute(
        """
        SELECT i.id_institucion, i.nombre, p.nombre AS pais
        FROM institucion AS i
        JOIN pais AS p
          ON p.id_pais = i.id_pais
        WHERE i.activa = TRUE
        ORDER BY p.nombre, i.nombre
        """
    )
    instituciones = cursor.fetchall()

    return {
        "niveles": niveles,
        "carreras": carreras,
        "tipos_beca": tipos_beca,
        "modalidades": modalidades,
        "instituciones": instituciones,
    }


def _obtener_oportunidad_admin(cursor, id_oportunidad: int, admin: dict):
    cursor.execute(
        """
        SELECT
            o.id_oportunidad,
            o.id_tipo_oportunidad,
            to2.nombre AS tipo_oportunidad,
            o.titulo,
            o.descripcion,
            o.fecha_limite,
            o.id_institucion_destino,
            o.id_nivel,
            o.id_carrera,
            o.id_admin_publicador,
            b.indice_minimo,
            b.id_tipo_beca,
            inc.id_universidad_origen,
            inc.cupos_disponibles,
            inc.id_modalidad
        FROM oportunidad AS o
        JOIN tipo_oportunidad AS to2
          ON to2.id_tipo_oportunidad = o.id_tipo_oportunidad
        LEFT JOIN beca AS b
          ON b.id_oportunidad = o.id_oportunidad
        LEFT JOIN intercambio AS inc
          ON inc.id_oportunidad = o.id_oportunidad
        WHERE o.id_oportunidad = %s
          AND o.id_admin_publicador = %s
        """,
        (id_oportunidad, admin["id_admin"]),
    )
    return cursor.fetchone()


@admin_bp.route("/login", methods=["GET", "POST"])
def login():
    if _admin_actual() is not None:
        return redirect(url_for("admin.panel"))

    correo_val = ""
    if request.method == "POST":
        correo_val = request.form.get("correo", "").strip().lower()
        password = request.form.get("password", "")

        if not correo_val or not password:
            flash("Ingresa tu correo institucional y contraseña.", "warning")
        else:
            with _database_cursor() as cursor:
                cursor.execute(
                    """
                    SELECT
                        a.id_admin,
                        a.password_hash,
                        a.activo,
                        u.nombre1
                    FROM administrador_universidad AS a
                    JOIN usuario AS u
                      ON u.id_usuario = a.id_usuario
                    JOIN institucion AS i
                      ON i.id_institucion = a.id_institucion
                    WHERE LOWER(u.correo) = %s
                      AND i.activa = TRUE
                    """,
                    (correo_val,),
                )
                row = cursor.fetchone()

            if row is None or not check_password_hash(row["password_hash"], password):
                flash("Correo o contraseña incorrectos.", "danger")
            elif not row["activo"]:
                flash("Esta cuenta de administrador está desactivada.", "danger")
            else:
                clear_session_preserving_demo()
                session["id_admin"] = row["id_admin"]
                flash(f"Bienvenido(a), {row['nombre1']}.", "success")
                next_url = (request.form.get("next") or request.args.get("next") or "").strip()
                if next_url.startswith("/") and not next_url.startswith("//"):
                    return redirect(next_url)
                return redirect(url_for("admin.panel"))

    return render_template("admin_login.html", correo=correo_val, next_url=request.args.get("next", ""))


@admin_bp.route("/registro", methods=["GET", "POST"])
def registro():
    if _admin_actual() is not None:
        return redirect(url_for("admin.panel"))

    form_data = {}
    if request.method == "POST":
        nombre1 = request.form.get("nombre1", "").strip()
        nombre2 = request.form.get("nombre2", "").strip() or None
        apellido1 = request.form.get("apellido1", "").strip()
        apellido2 = request.form.get("apellido2", "").strip() or None
        correo = request.form.get("correo", "").strip().lower()
        id_acceso = request.form.get("id_acceso", "").strip()
        password = request.form.get("password", "")
        confirm_password = request.form.get("confirm_password", "")

        form_data = {
            "nombre1": nombre1,
            "nombre2": nombre2 or "",
            "apellido1": apellido1,
            "apellido2": apellido2 or "",
            "correo": correo,
        }

        errores = []
        if not nombre1 or not apellido1 or not correo:
            errores.append("Completa primer nombre, primer apellido y correo electrónico.")
        password_error = validate_password(password, confirm_password)
        if password_error:
            errores.append(password_error)
        if not id_acceso:
            errores.append("Ingresa el Id_Acceso de invitación enviado por el responsable del sistema.")
        if not verify_turnstile(
            request.form.get("cf-turnstile-response", ""),
            request.remote_addr,
            "admin_register",
        ):
            errores.append("No se pudo verificar el CAPTCHA. Completa el desafío e inténtalo de nuevo.")

        if errores:
            for msg in errores:
                flash(msg, "warning")
        else:
            password_hash = generate_password_hash(password)
            id_acceso_hash = hashlib.sha256(id_acceso.encode("utf-8")).hexdigest()
            admin_reactivado = False
            try:
                with _database_cursor() as cursor:
                    cursor.execute(
                        """
                        SELECT id_invitacion, id_institucion
                        FROM invitacion_administrador
                        WHERE token_hash = %s
                          AND lower(correo) = %s
                          AND usada_en IS NULL
                          AND revocada_en IS NULL
                          AND expira_en > CURRENT_TIMESTAMP
                        FOR UPDATE
                        """,
                        (id_acceso_hash, correo),
                    )
                    invitacion = cursor.fetchone()
                    if invitacion is None:
                        raise ValueError(
                            "El Id_Acceso no es válido para ese correo, ya fue usado o venció."
                        )

                    cursor.execute(
                        """
                        SELECT activa
                        FROM institucion
                        WHERE id_institucion = %s
                        FOR SHARE
                        """,
                        (invitacion["id_institucion"],),
                    )
                    institucion = cursor.fetchone()
                    if institucion is None or not institucion["activa"]:
                        raise ValueError(
                            "La institución está inactiva y no puede registrar administradores."
                        )

                    cursor.execute(
                        """
                        SELECT 1
                        FROM administrador_universidad
                        WHERE id_institucion = %s AND activo = TRUE
                        """,
                        (invitacion["id_institucion"],),
                    )
                    if cursor.fetchone() is not None:
                        raise ValueError(
                            "Esta universidad ya tiene un administrador activo. Contacta al responsable para transferir el acceso."
                        )

                    cursor.execute(
                        """
                        SELECT a.id_admin
                        FROM administrador_universidad AS a
                        JOIN usuario AS u
                          ON u.id_usuario = a.id_usuario
                        WHERE a.id_institucion = %s
                          AND lower(u.correo) = %s
                          AND a.activo = FALSE
                        ORDER BY a.id_admin DESC
                        LIMIT 2
                        FOR UPDATE OF a
                        """,
                        (invitacion["id_institucion"], correo),
                    )
                    administradores_inactivos = cursor.fetchall()
                    if len(administradores_inactivos) > 1:
                        raise ValueError(
                            "Hay varias cuentas inactivas con ese correo en la institución. "
                            "Contacta al superadministrador para resolverlo."
                        )

                    if administradores_inactivos:
                        id_admin = administradores_inactivos[0]["id_admin"]
                        cursor.execute(
                            """
                            UPDATE invitacion_administrador
                            SET usada_en = CURRENT_TIMESTAMP
                            WHERE id_invitacion = %s
                              AND id_institucion = %s
                              AND lower(correo) = %s
                              AND usada_en IS NULL
                              AND revocada_en IS NULL
                              AND expira_en > CURRENT_TIMESTAMP
                            """,
                            (
                                invitacion["id_invitacion"],
                                invitacion["id_institucion"],
                                correo,
                            ),
                        )
                        if cursor.rowcount != 1:
                            raise ValueError(
                                "La invitación dejó de estar vigente. Solicita una nueva."
                            )

                        cursor.execute(
                            """
                            UPDATE administrador_universidad
                            SET password_hash = %s,
                                activo = TRUE,
                                id_invitacion = %s
                            WHERE id_admin = %s
                              AND id_institucion = %s
                              AND activo = FALSE
                            RETURNING id_admin
                            """,
                            (
                                password_hash,
                                invitacion["id_invitacion"],
                                id_admin,
                                invitacion["id_institucion"],
                            ),
                        )
                        admin_row = cursor.fetchone()
                        if admin_row is None:
                            raise ValueError(
                                "La cuenta dejó de estar disponible. Solicita una nueva invitación."
                            )
                        admin_reactivado = True
                    else:
                        cursor.execute(
                            """
                            INSERT INTO usuario (
                                nombre1, nombre2, apellido1, apellido2, correo,
                                id_universidad_de_origen
                            )
                            VALUES (%s, %s, %s, %s, %s, %s)
                            RETURNING id_usuario
                            """,
                            (
                                nombre1,
                                nombre2,
                                apellido1,
                                apellido2,
                                correo,
                                invitacion["id_institucion"],
                            ),
                        )
                        id_usuario = cursor.fetchone()["id_usuario"]
                        cursor.execute(
                            """
                            INSERT INTO administrador_universidad (
                                password_hash, id_usuario, id_institucion, id_invitacion
                            )
                            VALUES (%s, %s, %s, %s)
                            RETURNING id_admin
                            """,
                            (
                                password_hash,
                                id_usuario,
                                invitacion["id_institucion"],
                                invitacion["id_invitacion"],
                            ),
                        )
                        admin_row = cursor.fetchone()

                if admin_row is not None:
                    clear_session_preserving_demo()
                    session["id_admin"] = admin_row["id_admin"]
                if admin_reactivado:
                    flash(
                        "Tu cuenta administrativa anterior fue reactivada con la nueva invitación.",
                        "success",
                    )
                else:
                    flash("Cuenta administrativa registrada correctamente.", "success")
                return redirect(url_for("admin.panel"))
            except ValueError as exc:
                flash(str(exc), "warning")
            except psycopg2.Error as exc:
                if getattr(exc, "pgcode", None) == "23505":
                    flash("Ya existe un usuario con ese correo electrónico.", "danger")
                else:
                    flash(f"No se pudo registrar la cuenta: {_extraer_mensaje_pg(exc)}", "danger")

    return render_template(
        "admin_registro.html",
        form_data=form_data,
        turnstile_site_key=current_app.config["TURNSTILE_SITE_KEY"],
    )


@admin_bp.post("/logout")
def logout():
    session.pop("id_admin", None)
    flash("Sesión administrativa cerrada.", "info")
    return redirect(url_for("becas.listar_becas"))


@admin_bp.get("/")
@_admin_requerido
def panel(admin):
    with _database_cursor() as cursor:
        cursor.execute(
            """
            SELECT
                o.id_oportunidad,
                o.titulo,
                o.fecha_limite,
                to2.nombre AS tipo_oportunidad,
                n.nombre AS nivel_academico,
                id_inst.nombre AS institucion_destino,
                b.indice_minimo,
                tb.nombre AS tipo_beca,
                inc.cupos_disponibles,
                mi.nombre AS modalidad,
                (
                    SELECT m.url_archivo
                    FROM multimedia_oportunidad AS m
                    WHERE m.id_oportunidad = o.id_oportunidad
                      AND m.es_portada = TRUE
                    LIMIT 1
                ) AS imagen_portada,
                COUNT(DISTINCT CASE WHEN LOWER(ei.nombre) <> 'favorito' THEN it.id_interaccion END) AS total_postulaciones
            FROM oportunidad AS o
            JOIN tipo_oportunidad AS to2
              ON to2.id_tipo_oportunidad = o.id_tipo_oportunidad
            JOIN nivel_academico AS n
              ON n.id_nivel = o.id_nivel
            JOIN institucion AS id_inst
              ON id_inst.id_institucion = o.id_institucion_destino
            LEFT JOIN beca AS b
              ON b.id_oportunidad = o.id_oportunidad
            LEFT JOIN tipo_beca AS tb
              ON tb.id_tipo_beca = b.id_tipo_beca
            LEFT JOIN intercambio AS inc
              ON inc.id_oportunidad = o.id_oportunidad
            LEFT JOIN modalidad_intercambio AS mi
              ON mi.id_modalidad = inc.id_modalidad
            LEFT JOIN interaccion AS it
              ON it.id_oportunidad = o.id_oportunidad
            LEFT JOIN estado_interaccion AS ei
              ON ei.id_estado = it.id_estado
            WHERE o.id_admin_publicador = %s
            GROUP BY
                o.id_oportunidad, o.titulo, o.fecha_limite, to2.nombre,
                n.nombre, id_inst.nombre, b.indice_minimo, tb.nombre,
                inc.cupos_disponibles, mi.nombre
            ORDER BY o.id_oportunidad DESC
            """,
            (admin["id_admin"],),
        )
        oportunidades = cursor.fetchall()

        cursor.execute(
            """
            SELECT
                it.id_interaccion,
                it.fecha_accion,
                ei.nombre AS estado_actual,
                o.id_oportunidad,
                o.titulo AS oportunidad_titulo,
                to2.nombre AS tipo_oportunidad,
                u.nombre1,
                u.apellido1,
                u.correo,
                e.indice_academico,
                inst_est.nombre AS universidad_estudiante
            FROM interaccion AS it
            JOIN estado_interaccion AS ei
              ON ei.id_estado = it.id_estado
            JOIN oportunidad AS o
              ON o.id_oportunidad = it.id_oportunidad
            JOIN tipo_oportunidad AS to2
              ON to2.id_tipo_oportunidad = o.id_tipo_oportunidad
            LEFT JOIN intercambio AS inc
              ON inc.id_oportunidad = o.id_oportunidad
            JOIN estudiante AS e
              ON e.id_estudiante = it.id_estudiante
            JOIN usuario AS u
              ON u.id_usuario = e.id_usuario
            JOIN institucion AS inst_est
              ON inst_est.id_institucion = u.id_universidad_de_origen
            WHERE LOWER(ei.nombre) <> 'favorito'
              AND o.id_admin_publicador = %s
            ORDER BY it.fecha_accion DESC
            LIMIT 30
            """,
            (admin["id_admin"],),
        )
        postulaciones = [dict(post) for post in cursor.fetchall()]
        postulaciones_por_id = {
            post["id_interaccion"]: post for post in postulaciones
        }
        for post in postulaciones:
            post["documentos"] = []

        if postulaciones_por_id:
            cursor.execute(
                """
                SELECT ad.id_interaccion, d.id_documento, d.categoria,
                       d.nombre_original
                FROM interaccion_documento AS ad
                JOIN documento_estudiante AS d
                  ON d.id_documento = ad.id_documento
                 AND d.id_estudiante = ad.id_estudiante
                JOIN interaccion AS it
                  ON it.id_interaccion = ad.id_interaccion
                 AND it.id_estudiante = ad.id_estudiante
                JOIN oportunidad AS o
                  ON o.id_oportunidad = it.id_oportunidad
                WHERE ad.id_interaccion = ANY(%s)
                  AND o.id_admin_publicador = %s
                ORDER BY d.categoria, d.nombre_original
                """,
                (list(postulaciones_por_id), admin["id_admin"]),
            )
            for document in cursor.fetchall():
                postulaciones_por_id[document["id_interaccion"]][
                    "documentos"
                ].append(
                    {
                        "id_documento": document["id_documento"],
                        "categoria": DOCUMENT_CATEGORIES[document["categoria"]],
                        "nombre_original": document["nombre_original"],
                    }
                )

        cursor.execute(
            """
            SELECT nombre
            FROM estado_interaccion
            WHERE LOWER(nombre) <> 'favorito'
            ORDER BY id_estado
            """
        )
        estados_revision = [row["nombre"] for row in cursor.fetchall()]

        cursor.execute(
            """
            SELECT id_solicitud_cierre, motivo, fecha_solicitud
            FROM solicitud_cierre_institucion
            WHERE id_institucion = %s
              AND estado = 'pendiente'
            ORDER BY fecha_solicitud DESC
            LIMIT 1
            """,
            (admin["id_institucion"],),
        )
        solicitud_cierre = cursor.fetchone()

    return render_template(
        "admin_panel.html",
        oportunidades=oportunidades,
        postulaciones=postulaciones,
        estados_revision=estados_revision,
        solicitud_cierre=solicitud_cierre,
        documento_categorias=DOCUMENT_CATEGORIES,
    )


@admin_bp.post("/institucion/solicitar-cierre")
@_admin_requerido
def solicitar_cierre_institucion(admin):
    motivo = request.form.get("motivo_cierre", "").strip()
    if len(motivo) < 10:
        flash("Explica el motivo del cierre con al menos 10 caracteres.", "warning")
        return redirect(url_for("admin.panel"))
    if len(motivo) > 1000:
        flash("El motivo del cierre no puede superar 1000 caracteres.", "warning")
        return redirect(url_for("admin.panel"))

    try:
        with _database_cursor() as cursor:
            cursor.execute(
                """
                SELECT institucion.activa, administrador_universidad.activo
                FROM institucion
                JOIN administrador_universidad
                  ON administrador_universidad.id_institucion =
                     institucion.id_institucion
                WHERE institucion.id_institucion = %s
                  AND administrador_universidad.id_admin = %s
                FOR UPDATE OF institucion, administrador_universidad
                """,
                (admin["id_institucion"], admin["id_admin"]),
            )
            acceso = cursor.fetchone()
            if (
                acceso is None
                or not acceso["activa"]
                or not acceso["activo"]
            ):
                raise ValueError(
                    "La institución ya está inactiva o tu cuenta ya no está habilitada."
                )

            cursor.execute(
                """
                SELECT 1
                FROM solicitud_cierre_institucion
                WHERE id_institucion = %s
                  AND estado = 'pendiente'
                """,
                (admin["id_institucion"],),
            )
            if cursor.fetchone() is not None:
                raise ValueError(
                    "Ya hay una solicitud de cierre pendiente para esta institución."
                )

            cursor.execute(
                """
                INSERT INTO solicitud_cierre_institucion (
                    id_institucion, id_admin_solicitante, motivo
                )
                VALUES (%s, %s, %s)
                """,
                (
                    admin["id_institucion"],
                    admin["id_admin"],
                    motivo,
                ),
            )
        flash(
            "La solicitud de cierre quedó pendiente de revisión por el superadministrador.",
            "success",
        )
    except ValueError as exc:
        flash(str(exc), "warning")
    except psycopg2.Error as exc:
        current_app.logger.exception(
            "No se pudo crear una solicitud de cierre de institución."
        )
        if getattr(exc, "pgcode", None) == "23505":
            flash(
                "Ya hay una solicitud de cierre pendiente para esta institución.",
                "warning",
            )
        else:
            flash(
                "No se pudo enviar la solicitud de cierre. Inténtalo de nuevo.",
                "danger",
            )

    return redirect(url_for("admin.panel"))


def _parsear_y_validar_oportunidad(
    form, admin, instituciones, es_edicion=False, tipo_fijo=None
):
    tipo = tipo_fijo if es_edicion else form.get("tipo", "Beca").strip()
    if tipo not in ("Beca", "Intercambio"):
        return None, ["Selecciona un tipo de oportunidad válido (Beca o Intercambio)."]

    es_hondurena = admin["pais"].casefold() == "honduras"
    if es_hondurena and tipo != "Intercambio":
        return None, [
            "Las instituciones de Honduras solo pueden publicar oportunidades de intercambio."
        ]
    if not es_hondurena and tipo == "Intercambio":
        return None, [
            "Solo las instituciones de Honduras pueden publicar intercambios."
        ]

    titulo = form.get("titulo", "").strip()
    descripcion = form.get("descripcion", "").strip() or None
    fecha_raw = form.get("fecha_limite", "").strip()
    nivel_raw = form.get("id_nivel", "").strip()
    carrera_raw = form.get("id_carrera", "").strip()

    errores = []
    if not titulo:
        errores.append("El título es obligatorio.")

    fecha_limite = None
    if fecha_raw:
        try:
            fecha_limite = date.fromisoformat(fecha_raw)
        except ValueError:
            errores.append("La fecha límite no tiene un formato válido (AAAA-MM-DD).")

    try:
        id_nivel = int(nivel_raw)
    except ValueError:
        errores.append("Selecciona un nivel académico válido.")
        id_nivel = 0

    id_carrera = None
    if carrera_raw:
        try:
            id_carrera = int(carrera_raw)
        except ValueError:
            errores.append("La carrera seleccionada no es válida.")

    datos = {
        "tipo": tipo,
        "titulo": titulo,
        "descripcion": descripcion,
        "fecha_limite": fecha_limite,
        "id_nivel": id_nivel,
        "id_carrera": id_carrera,
    }

    if tipo == "Beca":
        indice_raw = form.get("indice_minimo", "").strip()
        tipo_beca_raw = form.get("id_tipo_beca", "").strip()
        try:
            indice_minimo = Decimal(indice_raw)
            if not indice_minimo.is_finite() or not Decimal("70") <= indice_minimo <= Decimal("100"):
                errores.append("El índice mínimo para becas debe estar entre 70 y 100.")
        except InvalidOperation:
            errores.append("Ingresa un índice mínimo numérico válido.")
            indice_minimo = Decimal("70")

        try:
            id_tipo_beca = int(tipo_beca_raw)
        except ValueError:
            errores.append("Selecciona un tipo de beca válido.")
            id_tipo_beca = 0

        datos["id_institucion_destino"] = admin["id_institucion"]
        datos["indice_minimo"] = indice_minimo
        datos["id_tipo_beca"] = id_tipo_beca
    else:
        destino_raw = form.get("id_institucion_destino", "").strip()
        cupos_raw = form.get("cupos_disponibles", "").strip()
        modalidad_raw = form.get("id_modalidad", "").strip()

        try:
            id_institucion_destino = int(destino_raw)
            if id_institucion_destino == admin["id_institucion"]:
                errores.append("La universidad de destino del intercambio debe ser distinta a la de origen.")
            else:
                destino = next(
                    (
                        institucion
                        for institucion in instituciones
                        if institucion["id_institucion"] == id_institucion_destino
                    ),
                    None,
                )
                if destino is None:
                    errores.append("Selecciona una institución de destino válida.")
                elif destino["pais"].casefold() == "honduras":
                    errores.append(
                        "El destino del intercambio debe estar fuera de Honduras."
                    )
        except ValueError:
            errores.append("Selecciona una institución de destino válida.")
            id_institucion_destino = 0

        try:
            cupos = int(cupos_raw)
            if cupos < 0:
                errores.append("Los cupos disponibles no pueden ser negativos.")
        except ValueError:
            errores.append("Ingresa un número entero válido para los cupos disponibles.")
            cupos = 0

        try:
            id_modalidad = int(modalidad_raw)
        except ValueError:
            errores.append("Selecciona una modalidad de intercambio válida.")
            id_modalidad = 0

        datos["id_institucion_destino"] = id_institucion_destino
        datos["id_universidad_origen"] = admin["id_institucion"]
        datos["cupos_disponibles"] = cupos
        datos["id_modalidad"] = id_modalidad

    return datos, errores


@admin_bp.route("/oportunidades/nueva", methods=["GET", "POST"])
@_admin_requerido
def crear_oportunidad(admin):
    with _database_cursor() as cursor:
        catalogos = _cargar_catalogos_oportunidad(cursor)

    if request.method == "POST":
        datos, errores = _parsear_y_validar_oportunidad(
            request.form, admin, catalogos["instituciones"]
        )
        archivo = request.files.get("archivo")
        titulo_archivo = request.form.get("titulo_archivo", "").strip() or None

        if errores:
            for msg in errores:
                flash(msg, "warning")
            return render_template(
                "admin_oportunidad_form.html",
                modo="crear",
                oportunidad=request.form,
                multimedia=[],
                **catalogos,
            )

        archivo_guardado = None
        try:
            if archivo and archivo.filename:
                archivo_guardado = _guardar_archivo_local(archivo)

            with _database_cursor() as cursor:
                cursor.execute(
                    "SELECT id_tipo_oportunidad FROM tipo_oportunidad WHERE nombre = %s",
                    (datos["tipo"],),
                )
                tipo_row = cursor.fetchone()
                if tipo_row is None:
                    raise RuntimeError(f"No existe el tipo de oportunidad '{datos['tipo']}' en la base.")

                cursor.execute(
                    """
                    INSERT INTO oportunidad (
                        id_tipo_oportunidad,
                        titulo,
                        descripcion,
                        fecha_limite,
                        id_institucion_destino,
                        id_nivel,
                        id_carrera,
                        id_admin_publicador
                    )
                    VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
                    RETURNING id_oportunidad
                    """,
                    (
                        tipo_row["id_tipo_oportunidad"],
                        datos["titulo"],
                        datos["descripcion"],
                        datos["fecha_limite"],
                        datos["id_institucion_destino"],
                        datos["id_nivel"],
                        datos["id_carrera"],
                        admin["id_admin"],
                    ),
                )
                id_oportunidad = cursor.fetchone()["id_oportunidad"]

                if datos["tipo"] == "Beca":
                    cursor.execute(
                        """
                        INSERT INTO beca (id_oportunidad, indice_minimo, id_tipo_beca)
                        VALUES (%s, %s, %s)
                        """,
                        (id_oportunidad, datos["indice_minimo"], datos["id_tipo_beca"]),
                    )
                else:
                    cursor.execute(
                        """
                        INSERT INTO intercambio (
                            id_oportunidad,
                            id_universidad_origen,
                            cupos_disponibles,
                            id_modalidad
                        )
                        VALUES (%s, %s, %s, %s)
                        """,
                        (
                            id_oportunidad,
                            datos["id_universidad_origen"],
                            datos["cupos_disponibles"],
                            datos["id_modalidad"],
                        ),
                    )

                if archivo_guardado is not None:
                    url_archivo, tipo_mult, tamano_bytes = archivo_guardado
                    cursor.execute(
                        "SELECT id_tipo_multimedia FROM tipo_multimedia WHERE nombre = %s",
                        (tipo_mult,),
                    )
                    tm_row = cursor.fetchone()
                    if tm_row is not None:
                        cursor.execute(
                            """
                            INSERT INTO multimedia_oportunidad (
                                id_oportunidad,
                                id_tipo_multimedia,
                                url_archivo,
                                titulo_descriptivo,
                                es_portada,
                                tamano_bytes
                            )
                            VALUES (%s, %s, %s, %s, %s, %s)
                            """,
                            (
                                id_oportunidad,
                                tm_row["id_tipo_multimedia"],
                                url_archivo,
                                titulo_archivo or datos["titulo"],
                                tipo_mult == "Imagen",
                                tamano_bytes,
                            ),
                        )

            flash("Oportunidad publicada correctamente.", "success")
            return redirect(url_for("admin.editar_oportunidad", id_oportunidad=id_oportunidad))

        except ValueError as exc:
            flash(str(exc), "warning")
        except (psycopg2.Error, RuntimeError) as exc:
            if archivo_guardado is not None and not _eliminar_archivo_local(archivo_guardado[0]):
                flash("No se pudo limpiar el archivo temporal; revisa el registro de la aplicación.", "warning")
            msg = _extraer_mensaje_pg(exc) if isinstance(exc, psycopg2.Error) else str(exc)
            flash(f"No se pudo guardar la oportunidad: {msg}", "danger")

    return render_template(
        "admin_oportunidad_form.html",
        modo="crear",
        oportunidad={},
        multimedia=[],
        **catalogos,
    )


@admin_bp.route("/oportunidades/<int:id_oportunidad>/editar", methods=["GET", "POST"])
@_admin_requerido
def editar_oportunidad(admin, id_oportunidad: int):
    with _database_cursor() as cursor:
        oportunidad = _obtener_oportunidad_admin(cursor, id_oportunidad, admin)
        if oportunidad is None:
            flash("Oportunidad no encontrada o sin permisos para administrarla.", "danger")
            return redirect(url_for("admin.panel"))
        catalogos = _cargar_catalogos_oportunidad(cursor)

    if request.method == "POST":
        datos, errores = _parsear_y_validar_oportunidad(
            request.form,
            admin,
            catalogos["instituciones"],
            es_edicion=True,
            tipo_fijo=oportunidad["tipo_oportunidad"],
        )
        if errores:
            for msg in errores:
                flash(msg, "warning")
        else:
            try:
                with _database_cursor() as cursor:
                    cursor.execute(
                        """
                        UPDATE oportunidad
                        SET titulo = %s,
                            descripcion = %s,
                            fecha_limite = %s,
                            id_institucion_destino = %s,
                            id_nivel = %s,
                            id_carrera = %s
                        WHERE id_oportunidad = %s
                        """,
                        (
                            datos["titulo"],
                            datos["descripcion"],
                            datos["fecha_limite"],
                            datos["id_institucion_destino"],
                            datos["id_nivel"],
                            datos["id_carrera"],
                            id_oportunidad,
                        ),
                    )
                    if datos["tipo"] == "Beca":
                        cursor.execute(
                            """
                            UPDATE beca
                            SET indice_minimo = %s,
                                id_tipo_beca = %s
                            WHERE id_oportunidad = %s
                            """,
                            (datos["indice_minimo"], datos["id_tipo_beca"], id_oportunidad),
                        )
                    else:
                        cursor.execute(
                            """
                            UPDATE intercambio
                            SET cupos_disponibles = %s,
                                id_modalidad = %s
                            WHERE id_oportunidad = %s
                            """,
                            (datos["cupos_disponibles"], datos["id_modalidad"], id_oportunidad),
                        )

                flash("Oportunidad actualizada correctamente.", "success")
                return redirect(url_for("admin.editar_oportunidad", id_oportunidad=id_oportunidad))
            except psycopg2.Error as exc:
                flash(f"No se pudo actualizar: {_extraer_mensaje_pg(exc)}", "danger")

    with _database_cursor() as cursor:
        oportunidad = _obtener_oportunidad_admin(cursor, id_oportunidad, admin)
        cursor.execute(
            """
            SELECT
                m.id_multimedia,
                m.url_archivo,
                m.titulo_descriptivo,
                m.es_portada,
                m.fecha_subida,
                m.tamano_bytes,
                tm.nombre AS tipo_multimedia
            FROM multimedia_oportunidad AS m
            JOIN tipo_multimedia AS tm
              ON tm.id_tipo_multimedia = m.id_tipo_multimedia
            WHERE m.id_oportunidad = %s
            ORDER BY m.es_portada DESC, m.fecha_subida DESC
            """,
            (id_oportunidad,),
        )
        multimedia = cursor.fetchall()
        for item in multimedia:
            item["youtube_video_id"] = (
                extraer_id_youtube(item["url_archivo"])
                if item["tipo_multimedia"] == "Video"
                else None
            )

    return render_template(
        "admin_oportunidad_form.html",
        modo="editar",
        oportunidad=oportunidad,
        multimedia=multimedia,
        image_count=sum(item["tipo_multimedia"] == "Imagen" for item in multimedia),
        youtube_count=sum(item["tipo_multimedia"] == "Video" for item in multimedia),
        upload_bytes=sum(item["tamano_bytes"] for item in multimedia),
        **catalogos,
    )


@admin_bp.post("/oportunidades/<int:id_oportunidad>/eliminar")
@_admin_requerido
def eliminar_oportunidad(admin, id_oportunidad: int):
    try:
        with _database_cursor() as cursor:
            oportunidad = _obtener_oportunidad_admin(cursor, id_oportunidad, admin)
            if oportunidad is None:
                flash("Oportunidad no encontrada o sin permisos.", "danger")
                return redirect(url_for("admin.panel"))

            cursor.execute(
                "SELECT url_archivo FROM multimedia_oportunidad WHERE id_oportunidad = %s",
                (id_oportunidad,),
            )
            archivos = [row["url_archivo"] for row in cursor.fetchall()]

            cursor.execute("DELETE FROM oportunidad WHERE id_oportunidad = %s", (id_oportunidad,))

        fallo_limpieza = False
        for url_archivo in archivos:
            if not _eliminar_archivo_local(url_archivo):
                fallo_limpieza = True
        flash("Oportunidad eliminada.", "info")
        if fallo_limpieza:
            flash("No se pudieron eliminar todos los archivos locales; revisa el registro de la aplicación.", "warning")
    except psycopg2.Error as exc:
        flash(f"No se pudo eliminar la oportunidad: {_extraer_mensaje_pg(exc)}", "danger")

    return redirect(url_for("admin.panel"))


@admin_bp.post("/oportunidades/<int:id_oportunidad>/multimedia")
@_admin_requerido
def subir_multimedia(admin, id_oportunidad: int):
    archivo = request.files.get("archivo")
    titulo_descriptivo = request.form.get("titulo_descriptivo", "").strip() or None
    es_portada = request.form.get("es_portada") == "1"

    if not archivo or not archivo.filename:
        flash("Selecciona una imagen o PDF para subir.", "warning")
        return redirect(url_for("admin.editar_oportunidad", id_oportunidad=id_oportunidad))

    archivo_guardado = None
    try:
        with _database_cursor() as cursor:
            oportunidad = _obtener_oportunidad_admin(cursor, id_oportunidad, admin)
            if oportunidad is None:
                flash("Oportunidad no encontrada o sin permisos.", "danger")
                return redirect(url_for("admin.panel"))

            archivo_guardado = _guardar_archivo_local(archivo)
            url_archivo, tipo_mult, tamano_bytes = archivo_guardado

            cursor.execute(
                "SELECT id_tipo_multimedia FROM tipo_multimedia WHERE nombre = %s",
                (tipo_mult,),
            )
            tm_row = cursor.fetchone()
            if tm_row is None:
                raise RuntimeError(f"Tipo multimedia '{tipo_mult}' no encontrado en catálogo.")

            marcar_portada = es_portada and tipo_mult == "Imagen"
            if marcar_portada:
                cursor.execute(
                    """
                    UPDATE multimedia_oportunidad
                    SET es_portada = FALSE
                    WHERE id_oportunidad = %s
                      AND es_portada = TRUE
                    """,
                    (id_oportunidad,),
                )

            cursor.execute(
                """
                INSERT INTO multimedia_oportunidad (
                    id_oportunidad,
                    id_tipo_multimedia,
                    url_archivo,
                    titulo_descriptivo,
                    es_portada,
                    tamano_bytes
                )
                VALUES (%s, %s, %s, %s, %s, %s)
                """,
                (
                    id_oportunidad,
                    tm_row["id_tipo_multimedia"],
                    url_archivo,
                    titulo_descriptivo or oportunidad["titulo"],
                    marcar_portada,
                    tamano_bytes,
                ),
            )
        flash("Archivo subido correctamente.", "success")
    except ValueError as exc:
        flash(str(exc), "warning")
    except (psycopg2.Error, RuntimeError) as exc:
        if archivo_guardado is not None and not _eliminar_archivo_local(archivo_guardado[0]):
            flash("No se pudo limpiar el archivo temporal; revisa el registro de la aplicación.", "warning")
        msg = _extraer_mensaje_pg(exc) if isinstance(exc, psycopg2.Error) else str(exc)
        flash(f"No se pudo subir el archivo: {msg}", "danger")

    return redirect(url_for("admin.editar_oportunidad", id_oportunidad=id_oportunidad))


@admin_bp.post("/oportunidades/<int:id_oportunidad>/videos")
@_admin_requerido
def agregar_video_youtube(admin, id_oportunidad: int):
    video_url = request.form.get("url_video", "").strip()
    titulo = request.form.get("titulo_video", "").strip() or None
    video_id = extraer_id_youtube(video_url)
    if video_id is None:
        flash("Ingresa un enlace válido de YouTube (video, Shorts o enlace corto).", "warning")
        return redirect(url_for("admin.editar_oportunidad", id_oportunidad=id_oportunidad))

    try:
        with _database_cursor() as cursor:
            oportunidad = _obtener_oportunidad_admin(cursor, id_oportunidad, admin)
            if oportunidad is None:
                flash("Oportunidad no encontrada o sin permisos.", "danger")
                return redirect(url_for("admin.panel"))

            cursor.execute(
                "SELECT id_tipo_multimedia FROM tipo_multimedia WHERE nombre = 'Video'"
            )
            tipo_video = cursor.fetchone()
            if tipo_video is None:
                raise RuntimeError("No existe el tipo multimedia 'Video' en el catálogo.")

            cursor.execute(
                """
                INSERT INTO multimedia_oportunidad (
                    id_oportunidad, id_tipo_multimedia, url_archivo,
                    titulo_descriptivo, es_portada, tamano_bytes
                )
                VALUES (%s, %s, %s, %s, FALSE, 0)
                """,
                (
                    id_oportunidad,
                    tipo_video["id_tipo_multimedia"],
                    url_embed_youtube(video_id),
                    titulo or oportunidad["titulo"],
                ),
            )
        flash("Video de YouTube agregado.", "success")
    except psycopg2.Error as exc:
        flash(f"No se pudo agregar el video: {_extraer_mensaje_pg(exc)}", "danger")
    except RuntimeError as exc:
        flash(str(exc), "danger")

    return redirect(url_for("admin.editar_oportunidad", id_oportunidad=id_oportunidad))


@admin_bp.post("/multimedia/<int:id_multimedia>/portada")
@_admin_requerido
def marcar_portada(admin, id_multimedia: int):
    with _database_cursor() as cursor:
        cursor.execute(
            """
            SELECT m.id_oportunidad, tm.nombre AS tipo_multimedia
            FROM multimedia_oportunidad AS m
            JOIN tipo_multimedia AS tm
              ON tm.id_tipo_multimedia = m.id_tipo_multimedia
            WHERE m.id_multimedia = %s
            """,
            (id_multimedia,),
        )
        item = cursor.fetchone()
        if item is None:
            flash("Archivo multimedia no encontrado.", "danger")
            return redirect(url_for("admin.panel"))

        id_oportunidad = item["id_oportunidad"]
        if _obtener_oportunidad_admin(cursor, id_oportunidad, admin) is None:
            flash("No tienes permisos sobre esta oportunidad.", "danger")
            return redirect(url_for("admin.panel"))

        if item["tipo_multimedia"] != "Imagen":
            flash("Solo una imagen puede marcarse como portada.", "warning")
            return redirect(url_for("admin.editar_oportunidad", id_oportunidad=id_oportunidad))

        cursor.execute(
            """
            UPDATE multimedia_oportunidad
            SET es_portada = FALSE
            WHERE id_oportunidad = %s
              AND es_portada = TRUE
            """,
            (id_oportunidad,),
        )
        cursor.execute(
            "UPDATE multimedia_oportunidad SET es_portada = TRUE WHERE id_multimedia = %s",
            (id_multimedia,),
        )

    flash("Imagen de portada actualizada.", "success")
    return redirect(url_for("admin.editar_oportunidad", id_oportunidad=id_oportunidad))


@admin_bp.post("/multimedia/<int:id_multimedia>/eliminar")
@_admin_requerido
def eliminar_multimedia(admin, id_multimedia: int):
    with _database_cursor() as cursor:
        cursor.execute(
            "SELECT id_oportunidad, url_archivo FROM multimedia_oportunidad WHERE id_multimedia = %s",
            (id_multimedia,),
        )
        item = cursor.fetchone()
        if item is None:
            flash("Archivo multimedia no encontrado.", "danger")
            return redirect(url_for("admin.panel"))

        id_oportunidad = item["id_oportunidad"]
        if _obtener_oportunidad_admin(cursor, id_oportunidad, admin) is None:
            flash("No tienes permisos sobre esta oportunidad.", "danger")
            return redirect(url_for("admin.panel"))

        cursor.execute("DELETE FROM multimedia_oportunidad WHERE id_multimedia = %s", (id_multimedia,))

    archivo_eliminado = _eliminar_archivo_local(item["url_archivo"])
    flash("Archivo eliminado.", "info")
    if not archivo_eliminado:
        flash("No se pudo eliminar el archivo local; revisa el registro de la aplicación.", "warning")
    return redirect(url_for("admin.editar_oportunidad", id_oportunidad=id_oportunidad))


@admin_bp.post("/interacciones/<int:id_interaccion>/estado")
@_admin_requerido
def actualizar_estado_postulacion(admin, id_interaccion: int):
    nuevo_estado = request.form.get("estado", "").strip()
    if not nuevo_estado or nuevo_estado.lower() == "favorito":
        flash("Selecciona un estado de revisión válido.", "warning")
        return redirect(url_for("admin.panel"))
    try:
        with _database_cursor() as cursor:
            cursor.execute(
                """
                SELECT it.id_oportunidad
                FROM interaccion AS it
                WHERE it.id_interaccion = %s
                """,
                (id_interaccion,),
            )
            interaccion = cursor.fetchone()
            if interaccion is None or _obtener_oportunidad_admin(cursor, interaccion["id_oportunidad"], admin) is None:
                flash("Postulación no encontrada o sin permisos.", "danger")
                return redirect(url_for("admin.panel"))

            cursor.execute(
                "SELECT id_estado FROM estado_interaccion WHERE nombre = %s",
                (nuevo_estado,),
            )
            estado_row = cursor.fetchone()
            if estado_row is None:
                flash("El estado seleccionado no existe en el catálogo.", "danger")
                return redirect(url_for("admin.panel"))

            cursor.execute(
                """
                UPDATE interaccion
                SET id_estado = %s,
                    fecha_accion = CURRENT_TIMESTAMP
                WHERE id_interaccion = %s
                """,
                (estado_row["id_estado"], id_interaccion),
            )
        flash(f"Estado de postulación actualizado a '{nuevo_estado}'.", "success")
    except psycopg2.Error as exc:
        flash(f"No se pudo cambiar el estado: {_extraer_mensaje_pg(exc)}", "danger")

    return redirect(url_for("admin.panel"))


@admin_bp.get("/interacciones/<int:id_interaccion>/documentos/<int:id_documento>")
@_admin_requerido
def descargar_documento_postulacion(admin, id_interaccion: int, id_documento: int):
    with _database_cursor() as cursor:
        cursor.execute(
            """
            SELECT d.nombre_original, d.nombre_archivo
            FROM interaccion_documento AS ad
            JOIN documento_estudiante AS d
              ON d.id_documento = ad.id_documento
             AND d.id_estudiante = ad.id_estudiante
            JOIN interaccion AS it
              ON it.id_interaccion = ad.id_interaccion
             AND it.id_estudiante = ad.id_estudiante
            JOIN oportunidad AS o
              ON o.id_oportunidad = it.id_oportunidad
            WHERE ad.id_interaccion = %s
              AND d.id_documento = %s
              AND o.id_admin_publicador = %s
            """,
            (id_interaccion, id_documento, admin["id_admin"]),
        )
        document = cursor.fetchone()
    if document is None:
        return "Documento no encontrado.", 404

    path = private_document_path(document["nombre_archivo"])
    if path is None or not path.is_file():
        return "Documento no encontrado.", 404

    extension = document["nombre_archivo"].rsplit(".", 1)[-1]
    response = make_response(
        send_file(
            path,
            mimetype=DOCUMENT_MIME_TYPES[extension],
            as_attachment=True,
            download_name=document["nombre_original"],
        )
    )
    response.headers["Cache-Control"] = "private, no-store"
    response.headers["X-Content-Type-Options"] = "nosniff"
    return response
