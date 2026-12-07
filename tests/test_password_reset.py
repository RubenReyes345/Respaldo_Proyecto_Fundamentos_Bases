import hashlib
import unittest
from contextlib import nullcontext
from unittest.mock import MagicMock, patch
from urllib.parse import urlparse

from app import create_app
from password_reset import _send_reset_email


class PasswordResetTests(unittest.TestCase):
    def setUp(self):
        self.app = create_app(
            {
                "TESTING": True,
                "SECRET_KEY": "password-reset-test-key",
                "WTF_CSRF_ENABLED": False,
                "TURNSTILE_SITE_KEY": "test-site-key",
                "PUBLIC_BASE_URL": "https://campus.example.invalid",
            }
        )
        self.client = self.app.test_client()

    def test_request_stores_only_a_hash_and_sends_a_single_use_link(self):
        cursor = MagicMock()
        cursor.fetchone.return_value = {
            "id_cuenta": 6,
            "correo": "student@example.invalid",
        }
        sent_emails = []

        with patch(
            "password_reset._database_cursor",
            return_value=nullcontext(cursor),
        ), patch("password_reset.verify_turnstile", return_value=True), patch(
            "password_reset._send_reset_email",
            side_effect=lambda *args: sent_emails.append(args),
        ):
            response = self.client.post(
                "/recuperar-contrasena/estudiante",
                data={
                    "correo": "Student@example.invalid",
                    "cf-turnstile-response": "test-token",
                },
                follow_redirects=True,
            )

        self.assertEqual(response.status_code, 200)
        self.assertIn(b"Si existe una cuenta activa", response.data)
        self.assertEqual(len(sent_emails), 1)
        recipient, reset_link, account_label = sent_emails[0]
        self.assertEqual(recipient, "student@example.invalid")
        self.assertEqual(account_label, "estudiante")
        token = urlparse(reset_link).path.rsplit("/", 1)[-1]
        stored_hash = cursor.execute.call_args_list[2].args[1][0]
        self.assertEqual(stored_hash, hashlib.sha256(token.encode("utf-8")).hexdigest())
        self.assertNotEqual(stored_hash, token)
        self.assertIn("INTERVAL '1 minute'", cursor.execute.call_args_list[2].args[0])

    def test_unknown_email_gets_same_response_without_sending_email(self):
        cursor = MagicMock()
        cursor.fetchone.return_value = None

        with patch(
            "password_reset._database_cursor",
            return_value=nullcontext(cursor),
        ), patch("password_reset.verify_turnstile", return_value=True), patch(
            "password_reset._send_reset_email"
        ) as send_email:
            response = self.client.post(
                "/recuperar-contrasena/estudiante",
                data={
                    "correo": "unknown@example.invalid",
                    "cf-turnstile-response": "test-token",
                },
                follow_redirects=True,
            )

        self.assertEqual(response.status_code, 200)
        self.assertIn(b"Si existe una cuenta activa", response.data)
        send_email.assert_not_called()
        self.assertEqual(cursor.execute.call_count, 1)

    def test_valid_token_updates_password_and_invalidates_account_tokens(self):
        cursor = MagicMock()
        cursor.fetchone.return_value = {
            "id_recuperacion": 14,
            "tipo_cuenta": "estudiante",
            "id_estudiante": 6,
            "id_admin": None,
            "id_superadmin": None,
        }
        cursor.rowcount = 1

        with patch(
            "password_reset._database_cursor",
            return_value=nullcontext(cursor),
        ), patch(
            "password_reset.generate_password_hash",
            return_value="new-password-hash",
        ):
            response = self.client.post(
                "/restablecer-contrasena/one-time-token",
                data={
                    "password": "NuevaClave123",
                    "confirm_password": "NuevaClave123",
                },
            )

        self.assertEqual(response.status_code, 302)
        executed_sql = "\n".join(call.args[0] for call in cursor.execute.call_args_list).lower()
        self.assertIn("update estudiante", executed_sql)
        self.assertIn("update token_recuperacion_contrasena", executed_sql)
        self.assertIn("new-password-hash", str(cursor.execute.call_args_list))
        with self.client.session_transaction() as session:
            self.assertNotIn("id_estudiante", session)

    def test_short_password_shows_minimum_length_and_does_not_update_account(self):
        cursor = MagicMock()
        cursor.fetchone.return_value = {
            "id_recuperacion": 14,
            "tipo_cuenta": "estudiante",
            "id_estudiante": 6,
            "id_admin": None,
            "id_superadmin": None,
        }

        with patch(
            "password_reset._database_cursor",
            return_value=nullcontext(cursor),
        ):
            response = self.client.post(
                "/restablecer-contrasena/one-time-token",
                data={
                    "password": "short",
                    "confirm_password": "short",
                },
            )

        self.assertEqual(response.status_code, 200)
        self.assertIn(b"al menos 8 caracteres", response.data)
        self.assertIn(b"M\xc3\xadnimo 8 caracteres; m\xc3\xa1ximo 128.", response.data)
        executed_sql = "\n".join(
            call.args[0] for call in cursor.execute.call_args_list
        ).lower()
        self.assertNotIn("update estudiante", executed_sql)
        self.assertEqual(cursor.execute.call_count, 1)

    def test_expired_or_used_token_cannot_change_password(self):
        cursor = MagicMock()
        cursor.fetchone.return_value = None

        with patch(
            "password_reset._database_cursor",
            return_value=nullcontext(cursor),
        ):
            response = self.client.post(
                "/restablecer-contrasena/expired-token",
                data={
                    "password": "NuevaClave123",
                    "confirm_password": "NuevaClave123",
                },
            )

        self.assertEqual(response.status_code, 400)
        self.assertEqual(cursor.execute.call_count, 1)

    def test_student_with_no_legacy_password_hash_is_not_crashed_by_login(self):
        cursor = MagicMock()
        cursor.fetchone.return_value = {
            "id_estudiante": 6,
            "password_hash": None,
        }

        with patch(
            "routes_estudiante._database_cursor",
            return_value=nullcontext(cursor),
        ):
            response = self.client.post(
                "/estudiante/login",
                data={
                    "correo": "student@example.invalid",
                    "password": "any-password",
                },
            )

        self.assertEqual(response.status_code, 302)
        self.assertIn("/registro", response.headers["Location"])
        self.assertEqual(cursor.execute.call_count, 1)

    def test_reset_email_uses_authenticated_starttls(self):
        smtp_settings = {
            "SMTP_HOST": "smtp.example.invalid",
            "SMTP_PORT": "587",
            "SMTP_USER": "sender@example.invalid",
            "SMTP_PASSWORD": "test-smtp-password",
            "SMTP_FROM": "sender@example.invalid",
        }

        with self.app.app_context(), patch.dict("os.environ", smtp_settings), patch(
            "password_reset.smtplib.SMTP"
        ) as smtp_factory:
            smtp = smtp_factory.return_value.__enter__.return_value
            _send_reset_email(
                "student@example.invalid",
                "https://campus.example.invalid/restablecer-contrasena/token",
                "estudiante",
            )

        smtp.starttls.assert_called_once()
        smtp.login.assert_called_once_with("sender@example.invalid", "test-smtp-password")
        message = smtp.send_message.call_args.args[0]
        self.assertEqual(message["To"], "student@example.invalid")
        self.assertEqual(message["From"], "sender@example.invalid")
        self.assertIn(
            "https://campus.example.invalid/restablecer-contrasena/token",
            message.get_content(),
        )


if __name__ == "__main__":
    unittest.main()
