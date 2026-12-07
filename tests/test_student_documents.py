import re
import unittest
from contextlib import contextmanager
from io import BytesIO
from tempfile import TemporaryDirectory
from unittest.mock import MagicMock, patch

from flask import Flask
from werkzeug.datastructures import FileStorage

from app import create_app
from student_documents import (
    DOCUMENT_CATEGORIES,
    MAX_DOCUMENT_BYTES,
    MAX_STUDENT_DOCUMENT_BYTES,
    delete_student_document_files,
    prepare_student_documents,
    private_document_path,
    store_student_documents,
)


class StudentDocumentValidationTests(unittest.TestCase):
    def file(self, filename, content):
        return FileStorage(stream=BytesIO(content), filename=filename)

    def test_accepts_allowed_document_types_and_assigns_private_random_names(self):
        uploads = [
            ("personales_academicos", self.file("identidad.pdf", b"%PDF-1.7")),
            (
                "certificados_cartas",
                self.file("idioma.jpg", b"\xff\xd8\xff" + b"image"),
            ),
            (
                "cv_otros",
                self.file("notas.png", b"\x89PNG\r\n\x1a\n" + b"image"),
            ),
        ]

        documents = prepare_student_documents(uploads)

        self.assertEqual(len(documents), 3)
        self.assertEqual(
            {document["categoria"] for document in documents},
            set(DOCUMENT_CATEGORIES),
        )
        for document in documents:
            self.assertRegex(
                document["nombre_archivo"],
                re.compile(r"^[0-9a-f]{32}\.(pdf|jpg|png)$"),
            )
            self.assertIn(".", document["nombre_original"])

    def test_rejects_unsupported_extensions_and_mismatched_signatures(self):
        with self.assertRaisesRegex(ValueError, "Solo se permiten"):
            prepare_student_documents(
                [("cv_otros", self.file("cv.docx", b"not a PDF"))]
            )

        with self.assertRaisesRegex(ValueError, "no coincide"):
            prepare_student_documents(
                [("cv_otros", self.file("cv.pdf", b"not a PDF"))]
            )

    def test_enforces_per_file_and_total_student_quotas(self):
        with patch("student_documents.MAX_DOCUMENT_BYTES", 8):
            with self.assertRaisesRegex(ValueError, "10 MB"):
                prepare_student_documents(
                    [("cv_otros", self.file("cv.pdf", b"%PDF-1.7x"))]
                )

        with patch(
            "student_documents.MAX_DOCUMENT_BYTES", 10
        ), patch("student_documents.MAX_STUDENT_DOCUMENT_BYTES", 15):
            with self.assertRaisesRegex(ValueError, "50 MB"):
                prepare_student_documents(
                    [
                        ("cv_otros", self.file("first.pdf", b"%PDF-1.7")),
                        ("cv_otros", self.file("second.pdf", b"%PDF-1.7")),
                    ]
                )

        self.assertEqual(MAX_DOCUMENT_BYTES, 10_000_000)
        self.assertEqual(MAX_STUDENT_DOCUMENT_BYTES, 50_000_000)

    def test_private_storage_uses_non_public_directory_and_rejects_traversal(self):
        with TemporaryDirectory() as temp_dir:
            app = Flask(__name__, instance_path=temp_dir)
            document = prepare_student_documents(
                [("cv_otros", self.file("cv.pdf", b"%PDF-1.7"))]
            )
            with app.app_context():
                filename = store_student_documents(document)[0]
                path = private_document_path(filename)
                self.assertEqual(path.parent.name, "student_documents")
                self.assertNotIn("static", path.parts)
                self.assertTrue(path.is_file())
                self.assertIsNone(private_document_path("../cv.pdf"))
                self.assertTrue(delete_student_document_files([filename]))
                self.assertFalse(path.exists())


class StudentDocumentAccessTests(unittest.TestCase):
    def setUp(self):
        self.app = create_app(
            {
                "TESTING": True,
                "SECRET_KEY": "student-document-test-key",
                "WTF_CSRF_ENABLED": False,
            }
        )
        self.client = self.app.test_client()

    def test_upload_requires_student_session(self):
        response = self.client.post(
            "/estudiante/documentos",
            data={"categoria": "cv_otros"},
        )

        self.assertEqual(response.status_code, 302)
        self.assertIn("/registro", response.headers["Location"])

    def test_request_body_limit_returns_a_clear_document_quota_message(self):
        limited_app = create_app(
            {
                "TESTING": True,
                "SECRET_KEY": "student-document-size-test-key",
                "WTF_CSRF_ENABLED": False,
                "MAX_CONTENT_LENGTH": 10,
            }
        )
        limited_client = limited_app.test_client()
        with limited_client.session_transaction() as browser_session:
            browser_session["id_estudiante"] = 42
        response = limited_client.post(
            "/estudiante/documentos",
            data=b"01234567890",
            content_type="multipart/form-data",
        )

        self.assertEqual(response.status_code, 413)
        self.assertIn(b"cuota de documentos", response.data)

    def test_student_cannot_download_a_document_not_owned_by_their_account(self):
        class FakeCursor:
            query = ""
            parameters = ()

            def execute(self, query, parameters):
                self.query = query
                self.parameters = parameters

            def fetchone(self):
                return None

        fake_cursor = FakeCursor()

        @contextmanager
        def fake_database_cursor():
            yield fake_cursor

        with self.client.session_transaction() as browser_session:
            browser_session["id_estudiante"] = 42
        with patch(
            "routes_estudiante._database_cursor", fake_database_cursor
        ):
            response = self.client.get("/estudiante/documentos/9")

        self.assertEqual(response.status_code, 404)
        self.assertEqual(fake_cursor.parameters, (9, 42))

    def test_application_attaches_only_selected_documents_owned_by_the_student(self):
        class FakeCursor:
            query = ""
            result = None
            attached = []

            def execute(self, query, parameters):
                self.query = query
                if "SELECT id_estado, nombre" in query:
                    self.result = {"id_estado": 2, "nombre": "Postulado"}
                elif "SELECT tipo.nombre AS tipo_oportunidad" in query:
                    self.result = {"tipo_oportunidad": "Beca"}
                elif "SELECT id_documento, categoria" in query:
                    self.result = [
                        {
                            "id_documento": 9,
                            "categoria": "certificados_cartas",
                        }
                    ]
                elif "RETURNING id_interaccion" in query:
                    self.result = {"id_interaccion": 12}

            def fetchone(self):
                return self.result

            def fetchall(self):
                return self.result

            def executemany(self, query, values):
                self.attached.extend(values)

        fake_cursor = FakeCursor()

        @contextmanager
        def fake_database_cursor():
            yield fake_cursor

        with self.client.session_transaction() as browser_session:
            browser_session["id_estudiante"] = 42
        with patch(
            "routes_estudiante._database_cursor", fake_database_cursor
        ):
            response = self.client.post(
                "/interaccion",
                data={
                    "id_oportunidad": "3",
                    "estado": "Postulado",
                    "certificado_notas_id": "9",
                },
            )

        self.assertEqual(response.status_code, 302)
        self.assertEqual(fake_cursor.attached, [(12, 9, 42)])

    def test_application_rejects_documents_not_owned_by_the_student(self):
        class FakeCursor:
            queries = []
            result = None

            def execute(self, query, parameters):
                self.queries.append(query)
                if "SELECT id_estado, nombre" in query:
                    self.result = {"id_estado": 2, "nombre": "Postulado"}
                elif "SELECT tipo.nombre AS tipo_oportunidad" in query:
                    self.result = {"tipo_oportunidad": "Beca"}
                elif "SELECT id_documento, categoria" in query:
                    self.result = []

            def fetchone(self):
                return self.result

            def fetchall(self):
                return self.result

        fake_cursor = FakeCursor()

        @contextmanager
        def fake_database_cursor():
            yield fake_cursor

        with self.client.session_transaction() as browser_session:
            browser_session["id_estudiante"] = 42
        with patch(
            "routes_estudiante._database_cursor", fake_database_cursor
        ):
            response = self.client.post(
                "/interaccion",
                data={
                    "id_oportunidad": "3",
                    "estado": "Postulado",
                    "certificado_notas_id": "999",
                },
            )

        self.assertEqual(response.status_code, 302)
        self.assertFalse(
            any("INSERT INTO interaccion (" in query for query in fake_cursor.queries)
        )

    def test_scholarship_application_requires_a_selected_grade_certificate(self):
        cursor = MagicMock()
        cursor.fetchone.side_effect = [
            {"id_estado": 2, "nombre": "Postulado"},
            {"tipo_oportunidad": "Beca"},
        ]

        @contextmanager
        def fake_database_cursor():
            yield cursor

        with self.client.session_transaction() as browser_session:
            browser_session["id_estudiante"] = 42
        with patch("routes_estudiante._database_cursor", fake_database_cursor):
            response = self.client.post(
                "/interaccion",
                data={"id_oportunidad": "3", "estado": "Postulado"},
            )

        self.assertEqual(response.status_code, 302)
        executed_queries = [call.args[0] for call in cursor.execute.call_args_list]
        self.assertFalse(
            any("INSERT INTO interaccion (" in query for query in executed_queries)
        )

    def test_scholarship_application_rejects_a_non_certificate_document(self):
        cursor = MagicMock()
        cursor.fetchone.side_effect = [
            {"id_estado": 2, "nombre": "Postulado"},
            {"tipo_oportunidad": "Beca"},
        ]
        cursor.fetchall.return_value = [
            {"id_documento": 9, "categoria": "personales_academicos"}
        ]

        @contextmanager
        def fake_database_cursor():
            yield cursor

        with self.client.session_transaction() as browser_session:
            browser_session["id_estudiante"] = 42
        with patch("routes_estudiante._database_cursor", fake_database_cursor):
            response = self.client.post(
                "/interaccion",
                data={
                    "id_oportunidad": "3",
                    "estado": "Postulado",
                    "certificado_notas_id": "9",
                },
            )

        self.assertEqual(response.status_code, 302)
        executed_queries = [call.args[0] for call in cursor.execute.call_args_list]
        self.assertFalse(
            any("INSERT INTO interaccion (" in query for query in executed_queries)
        )

    def test_exchange_application_does_not_require_a_grade_certificate(self):
        cursor = MagicMock()
        cursor.fetchone.side_effect = [
            {"id_estado": 2, "nombre": "Postulado"},
            {"tipo_oportunidad": "Intercambio"},
            {"id_interaccion": 12},
        ]

        @contextmanager
        def fake_database_cursor():
            yield cursor

        with self.client.session_transaction() as browser_session:
            browser_session["id_estudiante"] = 42
        with patch("routes_estudiante._database_cursor", fake_database_cursor):
            response = self.client.post(
                "/interaccion",
                data={"id_oportunidad": "3", "estado": "Postulado"},
            )

        self.assertEqual(response.status_code, 302)
        executed_queries = [call.args[0] for call in cursor.execute.call_args_list]
        self.assertTrue(
            any("INSERT INTO interaccion (" in query for query in executed_queries)
        )

    def test_institution_can_only_fetch_documents_attached_to_its_opportunity(self):
        from routes_admin import admin_bp

        class FakeCursor:
            query = ""
            parameters = ()

            def execute(self, query, parameters):
                self.query = query
                self.parameters = parameters

            def fetchone(self):
                return None

        fake_cursor = FakeCursor()

        @contextmanager
        def fake_database_cursor():
            yield fake_cursor

        with self.client.session_transaction() as browser_session:
            browser_session["id_admin"] = 7
        with patch("routes_admin._admin_actual", return_value={"id_admin": 7}), patch(
            "routes_admin._database_cursor", fake_database_cursor
        ):
            response = self.client.get(
                "/admin/interacciones/12/documentos/9"
            )

        self.assertEqual(response.status_code, 404)
        self.assertIn("o.id_admin_publicador = %s", fake_cursor.query)
        self.assertEqual(fake_cursor.parameters, (12, 9, 7))


if __name__ == "__main__":
    unittest.main()
