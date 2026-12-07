import unittest

from app import create_app
from flask import render_template


class OpportunityDetailTests(unittest.TestCase):
    def setUp(self):
        self.app = create_app(
            {
                "TESTING": True,
                "SECRET_KEY": "opportunity-detail-test-key",
                "WTF_CSRF_ENABLED": False,
            }
        )

    def render_detail(self, interaction, documents=None, tipo_oportunidad="Beca"):
        opportunity = {
            "id_oportunidad": 12,
            "titulo": "Beca de prueba",
            "tipo_oportunidad": tipo_oportunidad,
            "tipo_beca": None,
            "modalidad": None,
            "nivel_academico": "Pregrado",
            "institucion_destino": "Universidad de prueba",
            "pais_destino": "Honduras",
            "descripcion": "Descripción de prueba.",
            "carrera": None,
            "indice_minimo": None,
            "universidad_origen": None,
            "cupos_disponibles": None,
            "fecha_limite": None,
        }
        with self.app.test_request_context("/oportunidad/12"):
            return render_template(
                "detalle_oportunidad.html",
                oportunidad=opportunity,
                multimedia=[],
                galeria=[],
                documentos=[],
                interaccion_actual=interaction,
                documentos_estudiante=documents or [],
                documentos_adjuntos=set(),
                documento_categorias={},
                estudiante_actual={
                    "nombre1": "Ana",
                    "apellido1": "Prueba",
                    "universidad_origen": "UNAH",
                    "indice_academico": 90,
                },
            )

    def test_applied_student_sees_status_but_not_application_or_favorite_actions(self):
        page = self.render_detail({"estado": "Postulado"})

        self.assertIn("Tu postulación ya está registrada", page)
        self.assertNotIn("Postularme", page)
        self.assertNotIn(">Guardar en Favoritos<", page)

    def test_student_with_favorite_can_still_apply(self):
        page = self.render_detail({"estado": "Favorito"})

        self.assertIn("Postularme", page)
        self.assertNotIn(">Guardar en Favoritos<", page)

    def test_student_without_interaction_can_apply_or_save_favorite(self):
        page = self.render_detail(None)

        self.assertIn("Postularme", page)
        self.assertIn("Guardar en Favoritos", page)

    def test_scholarship_requires_a_certificate_saved_in_the_student_library(self):
        page = self.render_detail(None)

        self.assertIn("Certificado de notas", page)
        self.assertIn("(obligatorio)", page)
        self.assertIn("Ir a Mi panel", page)
        self.assertIn("disabled", page)

    def test_scholarship_certificate_selector_is_required_and_only_uses_certificate_documents(self):
        page = self.render_detail(
            None,
            [
                {
                    "id_documento": 31,
                    "categoria": "certificados_cartas",
                    "nombre_original": "notas.pdf",
                },
                {
                    "id_documento": 32,
                    "categoria": "personales_academicos",
                    "nombre_original": "identidad.pdf",
                },
            ],
        )

        self.assertIn('name="certificado_notas_id" required', page)
        self.assertIn("notas.pdf", page)
        self.assertNotIn(">identidad.pdf</label>", page)

    def test_exchange_application_has_no_mandatory_grade_certificate(self):
        page = self.render_detail(None, tipo_oportunidad="Intercambio")

        self.assertNotIn("certificado_notas_id", page)
        self.assertIn("Postularme", page)


if __name__ == "__main__":
    unittest.main()
