from contextlib import contextmanager
from decimal import Decimal, InvalidOperation
from werkzeug.security import (generate_password_hash, check_password_hash)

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
from auth_security import validate_password, verify_turnstile
from db import get_connection
from student_documents import (
    DOCUMENT_CATEGORIES,
    DOCUMENT_MIME_TYPES,
    DOCUMENT_UPLOAD_FIELDS,
    MAX_STUDENT_DOCUMENT_BYTES,
    delete_student_document_files,
    prepare_student_documents,
    private_document_path,
    store_student_documents,
)
from sql_demo import clear_session_preserving_demo


estudiante_bp = Blueprint("estudiante", __name__)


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


def _safe_next_url(fallback_endpoint: str) -> str:
    next_url = (request.form.get("next") or request.args.get("next") or "").strip()
    if next_url.startswith("/") and not next_url.startswith("//"):
        return next_url
    return url_for(fallback_endpoint)


def _obtener_perfil_estudiante(cursor, id_estudiante: int):
    cursor.execute(
        """
        SELECT
            e.id_estudiante,
            e.id_usuario,
            e.id_carrera,
            e.id_nivel,
            e.indice_academico,
            u.nombre1,
            u.nombre2,
            u.apellido1,
            u.apellido2,
            u.correo,
            u.id_universidad_de_origen,
            i.nombre AS universidad_origen,
            c.nombre AS carrera,
            n.nombre AS nivel_academico
        FROM estudiante AS e
        JOIN usuario AS u
          ON u.id_usuario = e.id_usuario
        JOIN institucion AS i
          ON i.id_institucion = u.id_universidad_de_origen
        JOIN carrera AS c
          ON c.id_carrera = e.id_carrera
        JOIN nivel_academico AS n
          ON n.id_nivel = e.id_nivel
        WHERE e.id_estudiante = %s
        """,
        (id_estudiante,),
    )
    return cursor.fetchone()


def _cargar_catalogos_registro(cursor):
    cursor.execute(
        """
        SELECT i.id_institucion, i.nombre
        FROM institucion AS i
        JOIN pais AS p
          ON p.id_pais = i.id_pais
        WHERE p.nombre = 'Honduras'
          AND i.activa = TRUE
        ORDER BY i.nombre
        """
    )
    universidades = cursor.fetchall()

    cursor.execute("SELECT id_carrera, nombre FROM carrera ORDER BY nombre")
    carreras = cursor.fetchall()

    cursor.execute("SELECT id_nivel, nombre FROM nivel_academico ORDER BY nombre")
    niveles = cursor.fetchall()

    cursor.execute(
        """
        SELECT
            e.id_estudiante,
            u.nombre1,
            u.apellido1,
            u.correo,
            i.nombre AS universidad_origen,
            c.nombre AS carrera,
            n.nombre AS nivel_academico,
            e.indice_academico
        FROM estudiante AS e
        JOIN usuario AS u
          ON u.id_usuario = e.id_usuario
        JOIN institucion AS i
          ON i.id_institucion = u.id_universidad_de_origen
        JOIN carrera AS c
          ON c.id_carrera = e.id_carrera
        JOIN nivel_academico AS n
          ON n.id_nivel = e.id_nivel
        ORDER BY u.nombre1, u.apellido1
        """
    )
    estudiantes = cursor.fetchall()

    return universidades, carreras, niveles, estudiantes


@estudiante_bp.app_context_processor
def inyectar_estudiante_actual():
    id_estudiante = session.get("id_estudiante")
    if not id_estudiante:
        return {"estudiante_actual": None}

    try:
        with _database_cursor() as cursor:
            perfil = _obtener_perfil_estudiante(cursor, id_estudiante)
    except (psycopg2.Error, RuntimeError):
        return {"estudiante_actual": None}

    if perfil is None:
        session.pop("id_estudiante", None)
    return {"estudiante_actual": perfil}


@estudiante_bp.route("/registro", methods=["GET", "POST"])
def registro():
    form_data = {}

    if request.method == "POST":
        nombre1 = request.form.get("nombre1", "").strip()
        nombre2 = request.form.get("nombre2", "").strip() or None
        apellido1 = request.form.get("apellido1", "").strip()
        apellido2 = request.form.get("apellido2", "").strip() or None
        correo = request.form.get("correo", "").strip().lower()
        universidad_raw = request.form.get("universidad", "").strip()
        carrera_raw = request.form.get("carrera", "").strip()
        nivel_raw = request.form.get("nivel", "").strip()
        indice_raw = request.form.get("indice", "").strip()
        password = request.form.get("password", "")

        form_data = {
            "nombre1": nombre1,
            "nombre2": nombre2 or "",
            "apellido1": apellido1,
            "apellido2": apellido2 or "",
            "correo": correo,
            "universidad": universidad_raw,
            "carrera": carrera_raw,
            "nivel": nivel_raw,
            "indice": indice_raw,
        }

        errores = []
        if not nombre1 or not apellido1 or not correo:
            errores.append("Completa primer nombre, primer apellido y correo electrónico.")
        password_error = validate_password(password)
        if password_error:
            errores.append(password_error)
        if not verify_turnstile(
            request.form.get("cf-turnstile-response", ""),
            request.remote_addr,
            "student_register",
        ):
            errores.append("No se pudo verificar el CAPTCHA. Completa el desafío e inténtalo de nuevo.")

        prepared_documents = []
        if not errores:
            uploads = [
                (category, upload)
                for category, field_name in DOCUMENT_UPLOAD_FIELDS
                for upload in request.files.getlist(field_name)
            ]
            try:
                prepared_documents = prepare_student_documents(uploads)
            except ValueError as exc:
                errores.append(str(exc))

        try:
            id_universidad = int(universidad_raw)
            id_carrera = int(carrera_raw)
            id_nivel = int(nivel_raw)
        except ValueError:
            errores.append("Selecciona una universidad, carrera y nivel académico válidos.")
            id_universidad = id_carrera = id_nivel = 0

        try:
            indice = Decimal(indice_raw)
            if not indice.is_finite() or not Decimal("0") <= indice <= Decimal("100"):
                errores.append("El índice académico debe estar entre 0 y 100.")
        except InvalidOperation:
            errores.append("Ingresa un índice académico numérico válido.")
            indice = Decimal("0")

        if errores:
            for mensaje in errores:
                flash(mensaje, "warning")
        else:
            stored_filenames = []
            try:
                with _database_cursor() as cursor:
                    password_hash = generate_password_hash(password)
                    cursor.execute(
                        """
                        SELECT registrar_estudiante(
                           %s, %s, %s, %s, %s,
                           %s, %s, %s, %s, %s
                        )AS id_usuario
                        """,
                        (
                            nombre1,
                            nombre2,
                            apellido1,
                            apellido2,
                            correo,
                            id_universidad,
                            id_carrera,
                            id_nivel,
                            indice,
                            password_hash,
                        ),
                    )
                    id_usuario = cursor.fetchone()["id_usuario"]

                    cursor.execute(
                        "SELECT id_estudiante FROM estudiante WHERE id_usuario = %s",
                        (id_usuario,),
                    )
                    estudiante_row = cursor.fetchone()
                    if estudiante_row is None:
                        raise RuntimeError(
                            "No se pudo recuperar el perfil recién creado."
                        )

                    stored_filenames = store_student_documents(prepared_documents)
                    cursor.executemany(
                        """
                        INSERT INTO documento_estudiante (
                            id_estudiante, categoria, nombre_original,
                            nombre_archivo, tamano_bytes
                        )
                        VALUES (%s, %s, %s, %s, %s)
                        """,
                        [
                            (
                                estudiante_row["id_estudiante"],
                                document["categoria"],
                                document["nombre_original"],
                                document["nombre_archivo"],
                                document["tamano_bytes"],
                            )
                            for document in prepared_documents
                        ],
                    )

                if estudiante_row is not None:
                    clear_session_preserving_demo()
                    session["id_estudiante"] = estudiante_row["id_estudiante"]

                flash(
                    f"¡Bienvenido(a), {nombre1}! Tu perfil de estudiante fue registrado y tu sesión está activa.",
                    "success",
                )
                return redirect(url_for("estudiante.mi_panel"))

            except psycopg2.Error as exc:
                delete_student_document_files(stored_filenames)
                if getattr(exc, "pgcode", None) == "23505":
                    flash(
                        "Ya existe un usuario registrado con ese correo electrónico. Puedes iniciar sesión con él.",
                        "danger",
                    )
                else:
                    flash(f"No se pudo completar el registro: {_extraer_mensaje_pg(exc)}", "danger")
            except (OSError, RuntimeError, ValueError):
                delete_student_document_files(stored_filenames)
                current_app.logger.exception(
                    "No se pudieron guardar los documentos opcionales del registro."
                )
                flash(
                    "No se pudo completar el registro con los documentos seleccionados. Inténtalo nuevamente.",
                    "danger",
                )

    with _database_cursor() as cursor:
        universidades, carreras, niveles, estudiantes = _cargar_catalogos_registro(cursor)

    return render_template(
        "registro_estudiante.html",
        universidades=universidades,
        carreras=carreras,
        niveles=niveles,
        estudiantes=estudiantes,
        form_data=form_data,
        next_url=request.args.get("next", ""),
        turnstile_site_key=current_app.config["TURNSTILE_SITE_KEY"],
        documento_categorias=DOCUMENT_CATEGORIES,
    )


@estudiante_bp.post("/estudiante/login")
def iniciar_sesion():

    correo = request.form.get("correo", "").strip().lower()
    password = request.form.get("password", "")

    perfil = None

    with _database_cursor() as cursor:

        if correo:

            cursor.execute(
                """
                SELECT
                    e.id_estudiante,
                    e.password_hash
                FROM estudiante AS e
                JOIN usuario AS u
                    ON u.id_usuario = e.id_usuario
                WHERE lower(u.correo) = %s
                """,
                (correo,),
            )

            row = cursor.fetchone()

            if row is not None:

                if not row["password_hash"] or not check_password_hash(
                    row["password_hash"], password
                ):
                    flash(
                        "Correo o contraseña incorrectos.",
                        "danger"
                    )
                    return redirect(
                        url_for("estudiante.registro")
                    )

                perfil = _obtener_perfil_estudiante(
                    cursor,
                    row["id_estudiante"]
                )

    if perfil is None:

        flash(
            "Correo o contraseña incorrectos.",
            "danger"
        )

        return redirect(
            url_for("estudiante.registro")
        )

    clear_session_preserving_demo()
    session["id_estudiante"] = perfil["id_estudiante"]

    flash(
        f"Sesión iniciada como {perfil['nombre1']} "
        f"{perfil['apellido1']} "
        f"(Índice: {perfil['indice_academico']}%).",
        "success",
    )

    return redirect(
        _safe_next_url("estudiante.mi_panel")
    )

@estudiante_bp.post("/estudiante/salir")
def cerrar_sesion():
    session.pop("id_estudiante", None)
    flash("Has cerrado tu sesión de estudiante.", "info")
    return redirect(url_for("estudiante.registro"))


@estudiante_bp.post("/interaccion")
def registrar_interaccion():
    id_estudiante = session.get("id_estudiante")
    if not id_estudiante:
        flash(
            "Debes iniciar sesión o registrar tu perfil de estudiante antes de guardar favoritos o postularte.",
            "warning",
        )
        next_url = request.form.get("next", "").strip()
        if next_url.startswith("/") and not next_url.startswith("//"):
            return redirect(url_for("estudiante.registro", next=next_url))
        return redirect(url_for("estudiante.registro"))

    id_oportunidad_raw = request.form.get("id_oportunidad", "").strip()
    accion = request.form.get("accion", "").strip().lower()
    estado_nombre = request.form.get("estado", "").strip()

    try:
        id_oportunidad = int(id_oportunidad_raw)
        if id_oportunidad <= 0:
            raise ValueError
    except ValueError:
        flash("La oportunidad seleccionada no es válida.", "danger")
        return redirect(_safe_next_url("estudiante.mi_panel"))

    destino = _safe_next_url("estudiante.mi_panel")

    if accion == "eliminar":
        try:
            with _database_cursor() as cursor:
                cursor.execute(
                    """
                    DELETE FROM interaccion
                    WHERE id_estudiante = %s
                      AND id_oportunidad = %s
                    """,
                    (id_estudiante, id_oportunidad),
                )
            flash("Se eliminó la interacción de tu panel.", "info")
        except psycopg2.Error as exc:
            flash(f"Error de PostgreSQL: {_extraer_mensaje_pg(exc)}", "danger")
        return redirect(destino)

    if estado_nombre.lower() not in {"favorito", "postulado"}:
        flash("El estado de interacción solicitado no es válido.", "warning")
        return redirect(destino)

    selected_document_ids = []
    certificate_document_id = None
    if estado_nombre.lower() == "postulado":
        try:
            selected_document_ids = [
                int(raw_id) for raw_id in request.form.getlist("documento_ids")
            ]
            if any(document_id <= 0 for document_id in selected_document_ids):
                raise ValueError
            if len(selected_document_ids) != len(set(selected_document_ids)):
                raise ValueError
            certificate_value = request.form.get("certificado_notas_id", "").strip()
            if certificate_value:
                certificate_document_id = int(certificate_value)
                if certificate_document_id <= 0:
                    raise ValueError
        except ValueError:
            flash("La selección de documentos no es válida.", "warning")
            return redirect(destino)

    try:
        with _database_cursor() as cursor:
            cursor.execute(
                """
                SELECT id_estado, nombre
                FROM estado_interaccion
                WHERE lower(nombre) = lower(%s)
                """,
                (estado_nombre,),
            )
            estado_row = cursor.fetchone()
            if estado_row is None:
                flash(
                    f"No existe el estado '{estado_nombre}' en el catálogo estado_interaccion.",
                    "danger",
                )
                return redirect(destino)

            cursor.execute(
                """
                SELECT tipo.nombre AS tipo_oportunidad
                FROM oportunidad AS o
                JOIN tipo_oportunidad AS tipo
                  ON tipo.id_tipo_oportunidad = o.id_tipo_oportunidad
                WHERE o.id_oportunidad = %s
                """,
                (id_oportunidad,),
            )
            opportunity_row = cursor.fetchone()
            if opportunity_row is None:
                flash("La oportunidad seleccionada ya no está disponible.", "warning")
                return redirect(destino)

            is_scholarship = opportunity_row["tipo_oportunidad"].lower() == "beca"
            if is_scholarship and certificate_document_id is None:
                flash(
                    "Para postularte a una beca debes seleccionar un certificado "
                    "de notas de la categoría «Certificados y cartas».",
                    "warning",
                )
                return redirect(destino)

            if (
                certificate_document_id is not None
                and certificate_document_id not in selected_document_ids
            ):
                selected_document_ids.append(certificate_document_id)

            if selected_document_ids:
                cursor.execute(
                    """
                    SELECT id_documento, categoria
                    FROM documento_estudiante
                    WHERE id_estudiante = %s
                      AND id_documento = ANY(%s)
                    FOR SHARE
                    """,
                    (id_estudiante, selected_document_ids),
                )
                documents_by_id = {
                    row["id_documento"]: row for row in cursor.fetchall()
                }
                owned_document_ids = set(documents_by_id)
                if owned_document_ids != set(selected_document_ids):
                    flash(
                        "Solo puedes adjuntar documentos guardados en tu perfil.",
                        "warning",
                    )
                    return redirect(destino)
                if is_scholarship and documents_by_id[
                    certificate_document_id
                ]["categoria"] != "certificados_cartas":
                    flash(
                        "Selecciona un documento de la categoría "
                        "«Certificados y cartas» como certificado de notas.",
                        "warning",
                    )
                    return redirect(destino)

            cursor.execute(
                """
                INSERT INTO interaccion (id_estudiante, id_oportunidad, id_estado)
                VALUES (%s, %s, %s)
                ON CONFLICT (id_estudiante, id_oportunidad)
                DO UPDATE SET
                    id_estado = EXCLUDED.id_estado,
                    fecha_accion = CURRENT_TIMESTAMP
                RETURNING id_interaccion
                """,
                (id_estudiante, id_oportunidad, estado_row["id_estado"]),
            )
            interaction_id = cursor.fetchone()["id_interaccion"]

            cursor.execute(
                "DELETE FROM interaccion_documento WHERE id_interaccion = %s",
                (interaction_id,),
            )
            if estado_row["nombre"].lower() == "postulado" and selected_document_ids:
                cursor.executemany(
                    """
                    INSERT INTO interaccion_documento (
                        id_interaccion, id_documento, id_estudiante
                    )
                    VALUES (%s, %s, %s)
                    """,
                    [
                        (interaction_id, document_id, id_estudiante)
                        for document_id in selected_document_ids
                    ],
                )

        if estado_row["nombre"].lower() == "postulado":
            flash("¡Postulación registrada correctamente!", "success")
        else:
            flash("Oportunidad guardada en tus favoritos.", "success")

    except psycopg2.Error as exc:
        flash(
            f"Validación de PostgreSQL rechazada: {_extraer_mensaje_pg(exc)}",
            "danger",
        )

    return redirect(destino)


@estudiante_bp.post("/estudiante/documentos")
def cargar_documentos():
    id_estudiante = session.get("id_estudiante")
    if not id_estudiante:
        flash("Inicia sesión como estudiante para administrar tus documentos.", "warning")
        return redirect(url_for("estudiante.registro"))

    categoria = request.form.get("categoria", "").strip()
    if categoria not in DOCUMENT_CATEGORIES:
        flash("Selecciona una categoría de documento válida.", "warning")
        return redirect(url_for("estudiante.mi_panel"))

    stored_filenames = []
    try:
        documents = prepare_student_documents(
            [(categoria, upload) for upload in request.files.getlist("documentos")]
        )
        if not documents:
            raise ValueError("Selecciona al menos un archivo para subir.")

        bytes_to_store = sum(document["tamano_bytes"] for document in documents)
        with _database_cursor() as cursor:
            cursor.execute(
                "SELECT id_estudiante FROM estudiante WHERE id_estudiante = %s FOR UPDATE",
                (id_estudiante,),
            )
            if cursor.fetchone() is None:
                session.pop("id_estudiante", None)
                flash("Tu perfil de estudiante ya no está disponible.", "warning")
                return redirect(url_for("estudiante.registro"))

            cursor.execute(
                """
                SELECT COALESCE(SUM(tamano_bytes), 0) AS bytes_usados
                FROM documento_estudiante
                WHERE id_estudiante = %s
                """,
                (id_estudiante,),
            )
            bytes_used = cursor.fetchone()["bytes_usados"]
            if bytes_used + bytes_to_store > MAX_STUDENT_DOCUMENT_BYTES:
                raise ValueError(
                    "La cuota es de 50 MB por estudiante. Libera espacio antes de subir estos archivos."
                )

            stored_filenames = store_student_documents(documents)
            cursor.executemany(
                """
                INSERT INTO documento_estudiante (
                    id_estudiante, categoria, nombre_original,
                    nombre_archivo, tamano_bytes
                )
                VALUES (%s, %s, %s, %s, %s)
                """,
                [
                    (
                        id_estudiante,
                        document["categoria"],
                        document["nombre_original"],
                        document["nombre_archivo"],
                        document["tamano_bytes"],
                    )
                    for document in documents
                ],
            )
        flash("Tus documentos se guardaron correctamente.", "success")
    except ValueError as exc:
        delete_student_document_files(stored_filenames)
        flash(str(exc), "warning")
    except psycopg2.Error as exc:
        delete_student_document_files(stored_filenames)
        flash(f"No se pudieron guardar los documentos: {_extraer_mensaje_pg(exc)}", "danger")
    except OSError:
        delete_student_document_files(stored_filenames)
        current_app.logger.exception("No se pudieron guardar los documentos privados.")
        flash("No se pudieron guardar los documentos. Inténtalo nuevamente.", "danger")

    return redirect(url_for("estudiante.mi_panel"))


@estudiante_bp.get("/estudiante/documentos/<int:id_documento>")
def descargar_documento_estudiante(id_documento: int):
    id_estudiante = session.get("id_estudiante")
    if not id_estudiante:
        flash("Inicia sesión como estudiante para acceder a tus documentos.", "warning")
        return redirect(url_for("estudiante.registro"))

    with _database_cursor() as cursor:
        cursor.execute(
            """
            SELECT nombre_original, nombre_archivo
            FROM documento_estudiante
            WHERE id_documento = %s AND id_estudiante = %s
            """,
            (id_documento, id_estudiante),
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


@estudiante_bp.post("/estudiante/documentos/<int:id_documento>/eliminar")
def eliminar_documento_estudiante(id_documento: int):
    id_estudiante = session.get("id_estudiante")
    if not id_estudiante:
        flash("Inicia sesión como estudiante para administrar tus documentos.", "warning")
        return redirect(url_for("estudiante.registro"))

    with _database_cursor() as cursor:
        cursor.execute(
            """
            SELECT d.nombre_archivo,
                   EXISTS (
                       SELECT 1
                       FROM interaccion_documento AS ad
                       WHERE ad.id_documento = d.id_documento
                   ) AS adjunto_a_postulacion
            FROM documento_estudiante AS d
            WHERE d.id_documento = %s AND d.id_estudiante = %s
            FOR UPDATE
            """,
            (id_documento, id_estudiante),
        )
        document = cursor.fetchone()
        if document is None:
            flash("No se encontró el documento.", "warning")
            return redirect(url_for("estudiante.mi_panel"))
        if document["adjunto_a_postulacion"]:
            flash(
                "Este documento está adjunto a una postulación. Retíralo de esa postulación antes de eliminarlo.",
                "warning",
            )
            return redirect(url_for("estudiante.mi_panel"))

        cursor.execute(
            "DELETE FROM documento_estudiante WHERE id_documento = %s",
            (id_documento,),
        )

    if not delete_student_document_files([document["nombre_archivo"]]):
        flash(
            "El registro se eliminó, pero no se pudo retirar el archivo privado. Se registró el problema.",
            "warning",
        )
    else:
        flash("Documento eliminado.", "info")
    return redirect(url_for("estudiante.mi_panel"))


@estudiante_bp.get("/mi-panel")
def mi_panel():
    id_estudiante = session.get("id_estudiante")
    if not id_estudiante:
        flash("Inicia sesión o regístrate para ver tu panel de estudiante.", "warning")
        return redirect(url_for("estudiante.registro"))

    with _database_cursor() as cursor:
        perfil = _obtener_perfil_estudiante(cursor, id_estudiante)
        if perfil is None:
            session.pop("id_estudiante", None)
            flash("Tu sesión ya no es válida. Vuelve a iniciar sesión.", "warning")
            return redirect(url_for("estudiante.registro"))

        cursor.execute(
            """
            SELECT
                inter.id_interaccion,
                inter.id_oportunidad,
                inter.fecha_accion,
                est_int.nombre AS estado,
                o.titulo,
                o.fecha_limite,
                tipo_op.nombre AS tipo_oportunidad,
                dest.nombre AS institucion_destino,
                p_dest.nombre AS pais_destino,
                n.nombre AS nivel_academico,
                b.indice_minimo,
                tb.nombre AS tipo_beca,
                orig.nombre AS universidad_origen,
                inc.cupos_disponibles,
                mod_inc.nombre AS modalidad
            FROM interaccion AS inter
            JOIN estado_interaccion AS est_int
              ON est_int.id_estado = inter.id_estado
            JOIN oportunidad AS o
              ON o.id_oportunidad = inter.id_oportunidad
            JOIN tipo_oportunidad AS tipo_op
              ON tipo_op.id_tipo_oportunidad = o.id_tipo_oportunidad
            JOIN institucion AS dest
              ON dest.id_institucion = o.id_institucion_destino
            JOIN pais AS p_dest
              ON p_dest.id_pais = dest.id_pais
            JOIN nivel_academico AS n
              ON n.id_nivel = o.id_nivel
            LEFT JOIN beca AS b
              ON b.id_oportunidad = o.id_oportunidad
            LEFT JOIN tipo_beca AS tb
              ON tb.id_tipo_beca = b.id_tipo_beca
            LEFT JOIN intercambio AS inc
              ON inc.id_oportunidad = o.id_oportunidad
            LEFT JOIN institucion AS orig
              ON orig.id_institucion = inc.id_universidad_origen
            LEFT JOIN modalidad_intercambio AS mod_inc
              ON mod_inc.id_modalidad = inc.id_modalidad
            WHERE inter.id_estudiante = %s
            ORDER BY inter.fecha_accion DESC, o.titulo
            """,
            (id_estudiante,),
        )
        interacciones = cursor.fetchall()

        cursor.execute(
            """
            SELECT d.id_documento, d.categoria, d.nombre_original,
                   d.nombre_archivo, d.tamano_bytes, d.fecha_subida,
                   EXISTS (
                       SELECT 1
                       FROM interaccion_documento AS ad
                       WHERE ad.id_documento = d.id_documento
                   ) AS adjunto_a_postulacion
            FROM documento_estudiante AS d
            WHERE d.id_estudiante = %s
            ORDER BY d.categoria, d.fecha_subida DESC, d.id_documento DESC
            """,
            (id_estudiante,),
        )
        documentos_estudiante = cursor.fetchall()
        bytes_documentos_usados = sum(
            document["tamano_bytes"] for document in documentos_estudiante
        )

        estados_por_oportunidad = {
            item["id_oportunidad"]: item["estado"] for item in interacciones
        }
        favoritos = [
            item for item in interacciones if item["estado"].lower() == "favorito"
        ]
        postulaciones = [
            item for item in interacciones if item["estado"].lower() != "favorito"
        ]

        cursor.execute(
            """
            SELECT *
            FROM vw_becas_disponibles
            WHERE indice_minimo <= %s
            ORDER BY
                CASE WHEN id_nivel = %s THEN 0 ELSE 1 END,
                fecha_limite ASC NULLS LAST,
                titulo
            """,
            (perfil["indice_academico"], perfil["id_nivel"]),
        )
        becas_recomendadas = cursor.fetchall()

        cursor.execute(
            """
            SELECT *
            FROM vw_intercambios_disponibles
            WHERE id_universidad_origen = %s
            ORDER BY
                CASE WHEN id_nivel = %s THEN 0 ELSE 1 END,
                cupos_disponibles DESC,
                fecha_limite ASC NULLS LAST,
                titulo
            """,
            (perfil["id_universidad_de_origen"], perfil["id_nivel"]),
        )
        intercambios_recomendados = cursor.fetchall()

    return render_template(
        "mi_panel.html",
        perfil=perfil,
        favoritos=favoritos,
        postulaciones=postulaciones,
        becas_recomendadas=becas_recomendadas,
        intercambios_recomendados=intercambios_recomendados,
        estados_por_oportunidad=estados_por_oportunidad,
        documentos_estudiante=documentos_estudiante,
        documento_categorias=DOCUMENT_CATEGORIES,
        bytes_documentos_usados=bytes_documentos_usados,
        max_bytes_documentos=MAX_STUDENT_DOCUMENT_BYTES,
    )
