import re
import unittest
from contextlib import contextmanager
from datetime import datetime
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import MagicMock, patch

from app import create_app
from crear_superadmin import crear_superadministrador
from routes_superadmin import _load_requests


class InstitutionRequestTests(unittest.TestCase):
    def setUp(self):
        self.app = create_app(
            {
                "TESTING": True,
                "SECRET_KEY": "institution-request-test-key",
                "TURNSTILE_SITE_KEY": "test-site-key",
                "WTF_CSRF_ENABLED": True,
            }
        )
        self.client = self.app.test_client()

    def test_request_form_explains_review_and_protects_the_private_pdf_flow(self):
        countries = [{"id_pais": 1, "nombre": "Honduras"}]
        with patch("routes_superadmin._load_countries", return_value=countries):
            response = self.client.get("/solicitar-institucion")
        self.assertEqual(response.status_code, 200)
        self.assertIn(b"no crea una instituci", response.data)
        self.assertIn(b"data-action=\"institution_request\"", response.data)
        self.assertIn(b'name="csrf_token"', response.data)
        for field in (b"nombre1", b"nombre2", b"apellido1", b"apellido2"):
            self.assertIn(b'name="' + field + b'"', response.data)
        self.assertNotIn(b'name="nombre_contacto"', response.data)

    def test_request_is_not_saved_when_turnstile_rejects_submission(self):
        with patch(
            "routes_superadmin._load_countries",
            return_value=[{"id_pais": 1, "nombre": "Honduras"}],
        ):
            page = self.client.get("/solicitar-institucion")
        csrf = re.search(rb'name="csrf_token" value="([^"]+)"', page.data)
        self.assertIsNotNone(csrf)

        with patch("routes_superadmin.verify_turnstile", return_value=False), patch(
            "routes_superadmin._private_documents_dir"
        ) as private_dir, patch(
            "routes_superadmin._load_countries",
            return_value=[{"id_pais": 1, "nombre": "Honduras"}],
        ):
            response = self.client.post(
                "/solicitar-institucion",
                data={
                    "csrf_token": csrf.group(1).decode("ascii"),
                    "nombre_institucion": "Universidad de Prueba",
                    "id_pais": "1",
                    "sitio_web": "https://universidad.example",
                    "nombre1": "Persona",
                    "nombre2": "Autorizada",
                    "apellido1": "Ejemplo",
                    "apellido2": "",
                    "cargo_contacto": "Representante",
                    "correo_contacto": "contacto@universidad.example",
                    "telefono_contacto": "",
                    "motivo": "Solicitud de prueba.",
                    "documento_autorizacion": (BytesIO(b"%PDF-1.7 test"), "carta.pdf"),
                },
                content_type="multipart/form-data",
            )
        self.assertEqual(response.status_code, 200)
        self.assertIn(b"No se pudo verificar el CAPTCHA", response.data)
        private_dir.assert_not_called()

    def test_invalid_website_shows_a_specific_error_next_to_its_field(self):
        countries = [{"id_pais": 1, "nombre": "Honduras"}]
        with patch("routes_superadmin._load_countries", return_value=countries):
            page = self.client.get("/solicitar-institucion")
        csrf = re.search(rb'name="csrf_token" value="([^"]+)"', page.data)
        self.assertIsNotNone(csrf)

        with patch("routes_superadmin._load_countries", return_value=countries):
            response = self.client.post(
                "/solicitar-institucion",
                data={
                    "csrf_token": csrf.group(1).decode("ascii"),
                    "nombre_institucion": "Universidad de Prueba",
                    "id_pais": "1",
                    "sitio_web": "http://universidad.example",
                    "nombre1": "Persona",
                    "nombre2": "Autorizada",
                    "apellido1": "Ejemplo",
                    "apellido2": "",
                    "cargo_contacto": "Representante",
                    "correo_contacto": "contacto@universidad.example",
                    "telefono_contacto": "",
                    "motivo": "Solicitud de prueba.",
                    "documento_autorizacion": (BytesIO(b"%PDF-1.7 test"), "carta.pdf"),
                },
                content_type="multipart/form-data",
            )

        self.assertEqual(response.status_code, 200)
        self.assertIn(b"La direcci\xc3\xb3n debe ser una URL v\xc3\xa1lida", response.data)
        self.assertRegex(
            response.data,
            rb'class="form-control is-invalid"\s+id="sitio_web"',
        )
        self.assertIn(b"https://www.universidad.edu", response.data)

    def test_request_stores_normalized_name_parts_as_a_full_contact_name(self):
        page = self.client.get("/solicitar-institucion")
        csrf = re.search(rb'name="csrf_token" value="([^"]+)"', page.data)
        self.assertIsNotNone(csrf)

        class FakeCursor:
            def __init__(self):
                self.results = [(1,), None]
                self.calls = []

            def execute(self, query, params=None):
                self.calls.append((query, params))

            def fetchone(self):
                return self.results.pop(0)

        cursor = FakeCursor()

        @contextmanager
        def fake_database_cursor():
            yield cursor

        with TemporaryDirectory() as temp_dir:
            private_path = Path(temp_dir) / "authorization.pdf"
            with patch("routes_superadmin.verify_turnstile", return_value=True), patch(
                "routes_superadmin._database_cursor", fake_database_cursor
            ), patch(
                "routes_superadmin._private_document_path",
                return_value=private_path,
            ), patch(
                "routes_superadmin._load_countries",
                return_value=[{"id_pais": 1, "nombre": "Honduras"}],
            ):
                response = self.client.post(
                    "/solicitar-institucion",
                    data={
                        "csrf_token": csrf.group(1).decode("ascii"),
                        "nombre_institucion": "Universidad de Prueba",
                        "id_pais": "1",
                        "sitio_web": "https://universidad.example",
                        "nombre1": "Ana",
                        "nombre2": "María",
                        "apellido1": "López",
                        "apellido2": "Pérez",
                        "cargo_contacto": "Representante",
                        "correo_contacto": "contacto@universidad.example",
                        "telefono_contacto": "",
                        "motivo": "Solicitud de prueba.",
                        "documento_autorizacion": (
                            BytesIO(b"%PDF-1.7 test"),
                            "carta.pdf",
                        ),
                    },
                    content_type="multipart/form-data",
                )

        self.assertEqual(response.status_code, 302)
        insert_call = cursor.calls[-1]
        self.assertIn("INSERT INTO solicitud_institucion", insert_call[0])
        self.assertEqual(insert_call[1][3], "Ana María López Pérez")

    def test_superadmin_routes_require_a_superadmin_session(self):
        response = self.client.get("/superadmin/solicitudes")
        self.assertEqual(response.status_code, 302)
        self.assertIn("/superadmin/login", response.headers["Location"])

        document_response = self.client.get(
            "/superadmin/solicitudes/1/documento"
        )
        self.assertEqual(document_response.status_code, 302)
        self.assertIn("/superadmin/login", document_response.headers["Location"])

    def test_institution_admin_login_has_hidden_system_access_and_request_link(self):
        response = self.client.get("/admin/login")
        self.assertEqual(response.status_code, 200)
        self.assertIn(b"Acceso de sistema", response.data)
        self.assertIn(b"Solicitar registro de instituci", response.data)

    def test_institution_request_query_loads_active_status_from_created_institution(self):
        cursor = MagicMock()

        @contextmanager
        def fake_database_cursor():
            yield cursor

        with patch("routes_superadmin._database_cursor", fake_database_cursor):
            _load_requests()

        query = cursor.execute.call_args.args[0].lower()
        self.assertIn("i.activa", query)
        self.assertIn("left join institucion", query)
        self.assertIn("i.id_institucion = s.id_institucion_creada", query)

    def test_institution_status_badge_only_appears_when_an_institution_exists(self):
        requests = [
            {
                "id_solicitud": 41,
                "nombre_institucion": "Universidad activa de prueba",
                "pais": "Argentina",
                "sitio_web": "https://activa.example",
                "nombre_contacto": "Contacto",
                "cargo_contacto": "Representante",
                "correo_contacto": "activa@example.invalid",
                "telefono_contacto": None,
                "motivo": "Solicitud aprobada.",
                "estado": "aprobada",
                "fecha_solicitud": datetime(2026, 12, 1, 10, 0),
                "id_institucion_creada": 27,
                "activa": True,
                "notas_revision": None,
                "tiene_documento": False,
            },
            {
                "id_solicitud": 42,
                "nombre_institucion": "Universidad pendiente de prueba",
                "pais": "Brasil",
                "sitio_web": "https://pendiente.example",
                "nombre_contacto": "Contacto",
                "cargo_contacto": "Representante",
                "correo_contacto": "pendiente@example.invalid",
                "telefono_contacto": None,
                "motivo": "Solicitud pendiente.",
                "estado": "pendiente",
                "fecha_solicitud": datetime(2026, 12, 2, 10, 0),
                "id_institucion_creada": None,
                "activa": None,
                "notas_revision": None,
                "tiene_documento": False,
            },
        ]
        superadmin = {"id_superadmin": 3, "correo": "reviewer@example.invalid"}

        with patch(
            "routes_superadmin._superadmin_actual",
            return_value=superadmin,
        ), patch(
            "routes_superadmin._load_requests",
            return_value=requests,
        ), patch(
            "routes_superadmin._load_closure_requests",
            return_value=[],
        ):
            response = self.client.get("/superadmin/solicitudes")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data.count(b"Instituci\xc3\xb3n activa"), 1)
        self.assertNotIn(b"Instituci\xc3\xb3n inactiva", response.data)

    def test_superadmin_creation_rejects_short_password_before_database_access(self):
        with patch("crear_superadmin.get_connection") as get_connection:
            with self.assertRaises(ValueError):
                crear_superadministrador(
                    "superadmin@example.invalid",
                    "only-eleven",
                )
        get_connection.assert_not_called()


if __name__ == "__main__":
    unittest.main()
