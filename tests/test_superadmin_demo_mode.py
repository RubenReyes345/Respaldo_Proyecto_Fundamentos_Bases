import re
import unittest
from datetime import datetime
from unittest.mock import patch

from app import create_app
from sql_demo import SQL_DEMO_OPERATIONS


class SuperadminDemoModeTests(unittest.TestCase):
    def setUp(self):
        self.app = create_app(
            {
                "TESTING": True,
                "SECRET_KEY": "superadmin-demo-mode-test-key",
                "WTF_CSRF_ENABLED": True,
            }
        )
        self.client = self.app.test_client()
        self.superadmin = {
            "id_superadmin": 3,
            "correo": "reviewer@example.invalid",
        }

    def _render_panel(self, requests=None, closure_requests=None):
        with patch(
            "routes_superadmin._superadmin_actual",
            return_value=self.superadmin,
        ), patch(
            "routes_superadmin._load_requests",
            return_value=requests or [],
        ), patch(
            "routes_superadmin._load_closure_requests",
            return_value=closure_requests or [],
        ):
            return self.client.get("/superadmin/solicitudes")

    def test_demo_mode_is_off_by_default_and_toggle_requires_csrf(self):
        with self.client.session_transaction() as browser_session:
            browser_session["id_superadmin"] = self.superadmin["id_superadmin"]

        page = self._render_panel()
        self.assertEqual(page.status_code, 200)
        self.assertIn(b"Modo demostrativo: Desactivado", page.data)
        self.assertNotIn(b"Consulta parametrizada", page.data)
        token = re.search(rb'name="csrf_token" value="([^"]+)"', page.data)
        self.assertIsNotNone(token)

        with patch(
            "routes_superadmin._superadmin_actual",
            return_value=self.superadmin,
        ):
            response = self.client.post(
                "/superadmin/modo-demostrativo",
                data={"csrf_token": token.group(1).decode("ascii")},
            )

        self.assertEqual(response.status_code, 302)
        with self.client.session_transaction() as browser_session:
            self.assertTrue(browser_session["modo_demostrativo"])

    def test_demo_mode_explains_superadmin_endpoints_and_operations(self):
        with self.client.session_transaction() as browser_session:
            browser_session["id_superadmin"] = self.superadmin["id_superadmin"]
            browser_session["modo_demostrativo"] = True

        institution_request = {
            "id_solicitud": 12,
            "nombre_institucion": "Universidad de prueba",
            "pais": "Honduras",
            "sitio_web": "https://universidad.example",
            "nombre_contacto": "Persona de prueba",
            "cargo_contacto": "Representante",
            "correo_contacto": "representante@example.invalid",
            "telefono_contacto": None,
            "motivo": "Solicitud de prueba.",
            "estado": "pendiente",
            "fecha_solicitud": datetime(2026, 12, 1, 10, 0),
            "id_institucion_creada": None,
            "notas_revision": None,
            "tiene_documento": True,
            "activa": True,
        }
        closure_request = {
            "id_solicitud_cierre": 23,
            "id_institucion": 8,
            "nombre_institucion": "Universidad de cierre",
            "pais": "Honduras",
            "id_admin_solicitante": 7,
            "nombre1": "Representante",
            "apellido1": "Prueba",
            "correo": "representante@example.invalid",
            "motivo": "Cierre de prueba.",
            "estado": "pendiente",
            "fecha_solicitud": datetime(2026, 12, 1, 10, 0),
            "fecha_revision": None,
            "notas_revision": None,
            "activa": True,
        }

        page = self._render_panel([institution_request], [closure_request])

        self.assertEqual(page.status_code, 200)
        for expected in (
            b"Modo demostrativo: Activado",
            b"GET /superadmin/solicitudes",
            b"GET /superadmin/solicitudes/12/documento",
            b"POST /superadmin/solicitudes/12/decision",
            b"POST /superadmin/cierres/23/decision",
            b"solicitud_institucion",
            b"auditoria_solicitud_institucion",
            b"INSERT INTO invitacion_administrador",
            b"Consulta parametrizada",
        ):
            self.assertIn(expected, page.data)

    def test_demo_mode_endpoint_requires_superadmin(self):
        csrf_enabled = self.app.config["WTF_CSRF_ENABLED"]
        self.app.config["WTF_CSRF_ENABLED"] = False
        try:
            response = self.client.post("/superadmin/modo-demostrativo")
        finally:
            self.app.config["WTF_CSRF_ENABLED"] = csrf_enabled

        self.assertEqual(response.status_code, 302)
        self.assertIn("/superadmin/login", response.headers["Location"])

    def test_demo_mode_survives_logout_for_the_same_presenter_session(self):
        with self.client.session_transaction() as browser_session:
            browser_session["id_superadmin"] = self.superadmin["id_superadmin"]
            browser_session["modo_demostrativo"] = True

        page = self._render_panel()
        csrf_token = re.search(rb'name="csrf_token" value="([^"]+)"', page.data)
        self.assertIsNotNone(csrf_token)
        with patch(
            "routes_superadmin._superadmin_actual",
            return_value=self.superadmin,
        ):
            response = self.client.post(
                "/superadmin/logout",
                data={"csrf_token": csrf_token.group(1).decode("ascii")},
            )

        self.assertEqual(response.status_code, 302)
        with self.client.session_transaction() as browser_session:
            self.assertNotIn("id_superadmin", browser_session)
            self.assertTrue(browser_session["modo_demostrativo"])

        page = self.client.get("/")
        self.assertIn(b"Modo demostrativo", page.data)
        self.assertIn(b'id="sql-demo-catalog"', page.data)

    def test_password_reset_demo_uses_real_account_tables(self):
        recovery = next(
            item
            for item in SQL_DEMO_OPERATIONS
            if item["path"].startswith("^/recuperar-contrasena/")
            and item["method"] == "POST"
        )
        reset = next(
            item
            for item in SQL_DEMO_OPERATIONS
            if item["path"] == r"^/restablecer-contrasena/[^/]+$"
            and item["method"] == "POST"
        )
        reset_link = next(
            item
            for item in SQL_DEMO_OPERATIONS
            if item["path"] == r"^/restablecer-contrasena/[^/]+$"
            and item["method"] == "GET"
        )

        self.assertNotIn("FROM cuenta", recovery["sql"])
        self.assertIn("FROM estudiante", recovery["sql"])
        self.assertIn("FROM administrador_universidad", recovery["sql"])
        self.assertIn("FROM superadministrador", recovery["sql"])
        self.assertNotIn("UPDATE cuenta", reset["sql"])
        self.assertIn("UPDATE estudiante", reset["sql"])
        self.assertIn("id_admin", reset["sql"])
        self.assertIn("id_superadmin", reset["sql"])
        self.assertIn("id_estudiante, id_admin, id_superadmin", reset_link["sql"])

    def test_demo_mode_is_not_available_when_disabled_for_production(self):
        production_app = create_app(
            {
                "TESTING": True,
                "SECRET_KEY": "production-demo-disabled-test-key",
                "WTF_CSRF_ENABLED": False,
                "SQL_DEMO_ENABLED": False,
            }
        )
        client = production_app.test_client()
        with client.session_transaction() as browser_session:
            browser_session["id_superadmin"] = self.superadmin["id_superadmin"]

        page = client.get("/")
        self.assertNotIn(b"sql-demo-catalog", page.data)
        self.assertNotIn(b"Modo demostrativo", page.data)

        with patch(
            "routes_superadmin._superadmin_actual",
            return_value=self.superadmin,
        ):
            response = client.post("/superadmin/modo-demostrativo")
        self.assertEqual(response.status_code, 404)


if __name__ == "__main__":
    unittest.main()
