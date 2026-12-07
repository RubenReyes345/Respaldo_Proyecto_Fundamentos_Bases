BEGIN;

CREATE OR REPLACE FUNCTION exigir_certificado_notas_beca()
RETURNS TRIGGER AS $$
DECLARE
    v_estado VARCHAR(20);
    v_estado_anterior VARCHAR(20);
    v_tipo_oportunidad VARCHAR(30);
BEGIN
    IF TG_OP = 'UPDATE' THEN
        SELECT lower(nombre)
        INTO v_estado_anterior
        FROM estado_interaccion
        WHERE id_estado = OLD.id_estado;

        IF v_estado_anterior IS DISTINCT FROM 'favorito' THEN
            RETURN NULL;
        END IF;
    END IF;

    SELECT lower(estado.nombre), tipo.nombre
    INTO v_estado, v_tipo_oportunidad
    FROM interaccion
    JOIN estado_interaccion AS estado
      ON estado.id_estado = interaccion.id_estado
    JOIN oportunidad
      ON oportunidad.id_oportunidad = interaccion.id_oportunidad
    JOIN tipo_oportunidad AS tipo
      ON tipo.id_tipo_oportunidad = oportunidad.id_tipo_oportunidad
    WHERE interaccion.id_interaccion = NEW.id_interaccion;

    IF NOT FOUND
       OR v_estado = 'favorito'
       OR v_tipo_oportunidad <> 'Beca' THEN
        RETURN NULL;
    END IF;

    IF NOT EXISTS (
        SELECT 1
        FROM interaccion_documento AS adjunto
        JOIN documento_estudiante AS documento
          ON documento.id_documento = adjunto.id_documento
         AND documento.id_estudiante = adjunto.id_estudiante
        WHERE adjunto.id_interaccion = NEW.id_interaccion
          AND documento.categoria = 'certificados_cartas'
    ) THEN
        RAISE EXCEPTION
            'Toda postulación a una beca debe incluir un certificado de notas en la categoría Certificados y cartas.'
            USING ERRCODE = '23514';
    END IF;

    RETURN NULL;
END;
$$ LANGUAGE plpgsql;

DROP TRIGGER IF EXISTS trg_exigir_certificado_notas_beca ON interaccion;
CREATE CONSTRAINT TRIGGER trg_exigir_certificado_notas_beca
AFTER INSERT OR UPDATE ON interaccion
DEFERRABLE INITIALLY DEFERRED
FOR EACH ROW EXECUTE FUNCTION exigir_certificado_notas_beca();

COMMIT;
