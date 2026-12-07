import re
from pathlib import Path
from uuid import uuid4

from flask import current_app
from werkzeug.datastructures import FileStorage
from werkzeug.utils import secure_filename

from multimedia import validar_archivo_subido


MAX_DOCUMENT_BYTES = 10_000_000
MAX_STUDENT_DOCUMENT_BYTES = 50_000_000
ALLOWED_DOCUMENT_EXTENSIONS = {"pdf", "jpg", "jpeg", "png"}
DOCUMENT_CATEGORIES = {
    "personales_academicos": "Documentos personales y académicos",
    "certificados_cartas": "Certificados y cartas",
    "cv_otros": "Currículum y otros",
}
DOCUMENT_UPLOAD_FIELDS = (
    ("personales_academicos", "documentos_personales"),
    ("certificados_cartas", "documentos_certificados"),
    ("cv_otros", "documentos_cv"),
)
PRIVATE_DOCUMENT_FILENAME_PATTERN = re.compile(
    r"^[0-9a-f]{32}\.(?:pdf|jpg|jpeg|png)$"
)
DOCUMENT_MIME_TYPES = {
    "pdf": "application/pdf",
    "jpg": "image/jpeg",
    "jpeg": "image/jpeg",
    "png": "image/png",
}


def prepare_student_documents(
    uploads: list[tuple[str, FileStorage]],
) -> list[dict]:
    documents = []
    total_bytes = 0

    for category, upload in uploads:
        if not upload.filename:
            continue
        if category not in DOCUMENT_CATEGORIES:
            raise ValueError("Selecciona una categoría de documento válida.")

        original_name = secure_filename(upload.filename)
        if not original_name:
            raise ValueError("El nombre de uno de los archivos no es válido.")

        extension = original_name.rsplit(".", 1)[-1].lower() if "." in original_name else ""
        if extension not in ALLOWED_DOCUMENT_EXTENSIONS:
            raise ValueError("Solo se permiten documentos PDF, JPG, JPEG o PNG.")

        content = upload.stream.read(MAX_DOCUMENT_BYTES + 1)
        if len(content) > MAX_DOCUMENT_BYTES:
            raise ValueError("Cada documento debe pesar como máximo 10 MB.")

        try:
            validated_extension, _ = validar_archivo_subido(original_name, content)
        except ValueError as exc:
            raise ValueError(
                f"El archivo '{original_name}' no coincide con un PDF, JPG, JPEG o PNG válido."
            ) from exc

        if validated_extension != extension:
            raise ValueError(f"El archivo '{original_name}' tiene una extensión no válida.")

        total_bytes += len(content)
        if total_bytes > MAX_STUDENT_DOCUMENT_BYTES:
            raise ValueError("La carga total de documentos no puede superar 50 MB.")

        stored_filename = f"{uuid4().hex}.{extension}"
        name_stem = original_name.rsplit(".", 1)[0]
        display_name = f"{name_stem[:255 - len(extension) - 1]}.{extension}"
        documents.append(
            {
                "categoria": category,
                "nombre_original": display_name,
                "nombre_archivo": stored_filename,
                "tamano_bytes": len(content),
                "mimetype": DOCUMENT_MIME_TYPES[extension],
                "contenido": content,
            }
        )

    return documents


def private_document_path(filename: str | None) -> Path | None:
    if not filename or not PRIVATE_DOCUMENT_FILENAME_PATTERN.fullmatch(filename):
        return None
    return Path(current_app.instance_path) / "private" / "student_documents" / filename


def store_student_documents(documents: list[dict]) -> list[str]:
    stored_filenames = []
    try:
        for document in documents:
            path = private_document_path(document["nombre_archivo"])
            if path is None:
                raise ValueError("El nombre interno del documento no es válido.")
            path.parent.mkdir(parents=True, exist_ok=True)
            with path.open("xb") as document_file:
                stored_filenames.append(document["nombre_archivo"])
                document_file.write(document["contenido"])
    except (OSError, ValueError):
        delete_student_document_files(stored_filenames)
        raise
    return stored_filenames


def delete_student_document_files(filenames: list[str]) -> bool:
    success = True
    for filename in filenames:
        path = private_document_path(filename)
        if path is None:
            current_app.logger.error("Se rechazó un nombre de archivo privado inválido.")
            success = False
            continue
        try:
            if path.is_file():
                path.unlink()
        except OSError:
            current_app.logger.exception("No se pudo eliminar un documento privado de estudiante.")
            success = False
    return success
