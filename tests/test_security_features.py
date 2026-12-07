import os
import re
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

from app import create_app
from auth_security import validate_password, verify_turnstile
from multimedia import extraer_id_youtube, url_embed_youtube, validar_archivo_subido
from routes_admin import (
    _eliminar_archivo_local,
    _parsear_y_validar_oportunidad,
)


class AuthenticationValidationTests(unittest.TestCase):
    def test_password_rules_apply_minimum_maximum_and_confirmation(self):
        self.assertIsNotNone(validate_password("short7"))
        self.assertIsNone(validate_password("long passphrase"))
        self.assertIsNotNone(validate_password("a" * 129))
        self.assertIsNotNone(validate_password("long passphrase", "different phrase"))

    def test_turnstile_requires_success_and_expected_action(self):
        response = MagicMock()
        response.__enter__.return_value.read.return_value = (
            b'{"success": true, "action": "student_register"}'
        )
        with patch.dict(
            os.environ,
            {"TURNSTILE_SITE_KEY": "site-key", "TURNSTILE_SECRET_KEY": "secret-key"},
        ), patch("auth_security.urlopen", return_value=response):
            with create_app({"TESTING": True, "SECRET_KEY": "test-key"}).app_context():
                self.assertTrue(verify_turnstile("valid-token", None, "student_register"))
                self.assertFalse(verify_turnstile("valid-token", None, "admin_register"))

    def test_registration_is_rejected_when_turnstile_is_unconfigured(self):
        with patch.dict(os.environ, {}, clear=True):
            with create_app({"TESTING": True, "SECRET_KEY": "test-key"}).app_context():
                self.assertFalse(verify_turnstile("token", None, "student_register"))


class MultimediaValidationTests(unittest.TestCase):
    def test_youtube_links_are_reduced_to_a_validated_video_id(self):
        cases = (
            "https://youtu.be/AbCdEfGhI_1",
            "https://www.youtube.com/watch?v=AbCdEfGhI_1",
            "https://youtube.com/shorts/AbCdEfGhI_1",
        )
        for value in cases:
            with self.subTest(value=value):
                self.assertEqual(extraer_id_youtube(value), "AbCdEfGhI_1")

        self.assertEqual(
            url_embed_youtube("AbCdEfGhI_1"),
            "https://www.youtube-nocookie.com/embed/AbCdEfGhI_1",
        )

    def test_youtube_parser_rejects_non_youtube_and_malformed_urls(self):
        for value in (
            "http://youtu.be/AbCdEfGhI_1",
            "https://youtube.com.evil.example/watch?v=AbCdEfGhI_1",
            "https://youtube.com@evil.example/watch?v=AbCdEfGhI_1",
            "https://youtube.com:443/watch?v=AbCdEfGhI_1",
            "javascript:alert(1)",
            "https://youtu.be/short",
        ):
            with self.subTest(value=value):
                self.assertIsNone(extraer_id_youtube(value))

    def test_uploaded_file_extension_must_match_file_signature(self):
        self.assertEqual(
            validar_archivo_subido("image.png", b"\x89PNG\r\n\x1a\ncontent"),
            ("png", "Imagen"),
        )
        self.assertEqual(validar_archivo_subido("guide.pdf", b"%PDF-1.7"), ("pdf", "PDF"))
        with self.assertRaises(ValueError):
            validar_archivo_subido("image.jpg", b"%PDF-1.7")

    def test_local_file_cleanup_reports_os_errors(self):
        app = create_app({"TESTING": True, "SECRET_KEY": "test-key"})
        with app.app_context(), patch("routes_admin.Path.is_file", return_value=True), patch(
            "routes_admin.os.remove", side_effect=PermissionError("access denied")
        ), patch("routes_admin.current_app.logger.exception") as log_exception:
            self.assertFalse(_eliminar_archivo_local("/static/uploads/example.png"))
        log_exception.assert_called_once()


class OpportunityCountryRulesTests(unittest.TestCase):
    def test_honduran_institutions_cannot_publish_scholarships(self):
        admin = {"id_institucion": 1, "pais": "Honduras"}
        form = {
            "tipo": "Beca",
            "titulo": "Beca local",
            "id_nivel": "1",
            "indice_minimo": "80",
            "id_tipo_beca": "1",
        }

        data, errors = _parsear_y_validar_oportunidad(form, admin, [])

        self.assertIsNone(data)
        self.assertEqual(
            errors,
            [
                "Las instituciones de Honduras solo pueden publicar oportunidades de intercambio."
            ],
        )

    def test_only_honduran_institutions_can_publish_exchange_opportunities(self):
        admin = {"id_institucion": 2, "pais": "Guatemala"}
        form = {
            "tipo": "Intercambio",
            "titulo": "Intercambio internacional",
            "id_nivel": "1",
        }

        data, errors = _parsear_y_validar_oportunidad(form, admin, [])

        self.assertIsNone(data)
        self.assertEqual(
            errors,
            ["Solo las instituciones de Honduras pueden publicar intercambios."],
        )

    def test_honduran_exchange_destination_must_be_abroad(self):
        admin = {"id_institucion": 1, "pais": "Honduras"}
        form = {
            "tipo": "Intercambio",
            "titulo": "Intercambio internacional",
            "id_nivel": "1",
            "id_carrera": "",
            "id_institucion_destino": "2",
            "cupos_disponibles": "5",
            "id_modalidad": "1",
        }

        data, errors = _parsear_y_validar_oportunidad(
            form,
            admin,
            [{"id_institucion": 2, "pais": "Honduras"}],
        )

        self.assertEqual(
            errors,
            ["El destino del intercambio debe estar fuera de Honduras."],
        )
        self.assertEqual(data["tipo"], "Intercambio")

    def test_honduran_institution_can_publish_exchange_to_foreign_destination(self):
        admin = {"id_institucion": 1, "pais": "Honduras"}
        form = {
            "tipo": "Intercambio",
            "titulo": "Intercambio internacional",
            "id_nivel": "1",
            "id_carrera": "",
            "id_institucion_destino": "2",
            "cupos_disponibles": "5",
            "id_modalidad": "1",
        }

        data, errors = _parsear_y_validar_oportunidad(
            form,
            admin,
            [{"id_institucion": 2, "pais": "España"}],
        )

        self.assertEqual(errors, [])
        self.assertEqual(data["tipo"], "Intercambio")
        self.assertEqual(data["id_universidad_origen"], 1)
        self.assertEqual(data["id_institucion_destino"], 2)


class CsrfProtectionTests(unittest.TestCase):
    def setUp(self):
        self.app = create_app(
            {
                "TESTING": True,
                "SECRET_KEY": "csrf-test-key",
                "WTF_CSRF_ENABLED": True,
            }
        )
        self.client = self.app.test_client()

    def test_state_changing_request_without_token_is_rejected(self):
        response = self.client.post("/admin/logout")
        self.assertEqual(response.status_code, 400)
        self.assertIn(b"CSRF", response.data)

    def test_valid_token_allows_state_changing_request(self):
        page = self.client.get("/admin/login")
        self.assertEqual(page.status_code, 200)
        token_match = re.search(
            rb'name="csrf_token" value="([^"]+)"',
            page.data,
        )
        self.assertIsNotNone(token_match)
        response = self.client.post(
            "/admin/logout",
            data={"csrf_token": token_match.group(1).decode("ascii")},
        )
        self.assertEqual(response.status_code, 302)

    def test_admin_registration_requires_an_invitation_and_does_not_offer_university_choice(self):
        page = self.client.get("/admin/registro")
        self.assertEqual(page.status_code, 200)
        self.assertIn(b'name="id_acceso"', page.data)
        self.assertRegex(
            page.data,
            rb'<input class="form-control" id="id_acceso" name="id_acceso" type="text"',
        )
        self.assertNotIn(b'name="universidad"', page.data)

        token_match = re.search(rb'name="csrf_token" value="([^"]+)"', page.data)
        self.assertIsNotNone(token_match)
        with patch("routes_admin.verify_turnstile", return_value=False):
            response = self.client.post(
                "/admin/registro",
                data={
                    "csrf_token": token_match.group(1).decode("ascii"),
                    "nombre1": "Admin",
                    "apellido1": "Test",
                    "correo": "admin@example.invalid",
                    "id_acceso": "nonexistent-invite",
                    "password": "valid passphrase",
                    "confirm_password": "valid passphrase",
                },
            )
        self.assertEqual(response.status_code, 200)
        self.assertIn("CAPTCHA".encode(), response.data)

    def test_every_post_form_in_templates_contains_a_csrf_token(self):
        templates = Path(__file__).parent.parent / "templates"
        forms = []
        for path in templates.glob("*.html"):
            content = path.read_text(encoding="utf-8")
            forms.extend(
                (path.name, match.group(0))
                for match in re.finditer(r"<form\b[^>]*>.*?</form>", content, re.DOTALL | re.IGNORECASE)
                if re.search(r"\bmethod=[\"']post[\"']", match.group(0), re.IGNORECASE)
            )
        self.assertTrue(forms)
        missing_tokens = [
            f"{name}: form missing csrf_token"
            for name, form in forms
            if 'name="csrf_token"' not in form
        ]
        self.assertEqual(missing_tokens, [])


if __name__ == "__main__":
    unittest.main()
