BEGIN;

CREATE UNIQUE INDEX IF NOT EXISTS uq_interaccion_id_estudiante
    ON interaccion(id_interaccion, id_estudiante);

CREATE TABLE IF NOT EXISTS documento_estudiante (
    id_documento   BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    id_estudiante  INT NOT NULL REFERENCES estudiante(id_estudiante) ON DELETE CASCADE,
    categoria      VARCHAR(32) NOT NULL
                   CHECK (categoria IN (
                       'personales_academicos',
                       'certificados_cartas',
                       'cv_otros'
                   )),
    nombre_original VARCHAR(255) NOT NULL,
    nombre_archivo  VARCHAR(40) NOT NULL UNIQUE
                    CHECK (nombre_archivo ~ '^[0-9a-f]{32}\.(pdf|jpg|jpeg|png)$'),
    tamano_bytes    BIGINT NOT NULL CHECK (tamano_bytes BETWEEN 1 AND 10000000),
    fecha_subida    TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    UNIQUE (id_documento, id_estudiante)
);

CREATE INDEX IF NOT EXISTS idx_documento_estudiante_propietario
    ON documento_estudiante(id_estudiante, categoria, fecha_subida DESC);

CREATE TABLE IF NOT EXISTS interaccion_documento (
    id_interaccion INT NOT NULL,
    id_documento   BIGINT NOT NULL,
    id_estudiante  INT NOT NULL,
    PRIMARY KEY (id_interaccion, id_documento),
    FOREIGN KEY (id_interaccion, id_estudiante)
        REFERENCES interaccion(id_interaccion, id_estudiante) ON DELETE CASCADE,
    FOREIGN KEY (id_documento, id_estudiante)
        REFERENCES documento_estudiante(id_documento, id_estudiante) ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS idx_interaccion_documento_documento
    ON interaccion_documento(id_documento);

CREATE OR REPLACE FUNCTION validar_cuota_documentos_estudiante()
RETURNS TRIGGER AS $$
DECLARE
    v_total_bytes BIGINT;
    v_id_excluido BIGINT;
BEGIN
    v_id_excluido := NULL;
    IF TG_OP = 'UPDATE' THEN
        v_id_excluido := OLD.id_documento;
    END IF;

    PERFORM 1
    FROM estudiante
    WHERE id_estudiante = NEW.id_estudiante
    FOR UPDATE;

    IF NOT FOUND THEN
        RAISE EXCEPTION 'No se encontró el perfil del estudiante.'
            USING ERRCODE = '23503';
    END IF;

    SELECT COALESCE(SUM(tamano_bytes), 0)
    INTO v_total_bytes
    FROM documento_estudiante
    WHERE id_estudiante = NEW.id_estudiante
      AND (v_id_excluido IS NULL OR id_documento <> v_id_excluido);

    IF v_total_bytes + NEW.tamano_bytes > 50000000 THEN
        RAISE EXCEPTION 'La carga total de documentos no puede superar 50 MB por estudiante.'
            USING ERRCODE = '23514';
    END IF;

    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

DROP TRIGGER IF EXISTS trg_validar_cuota_documentos_estudiante
    ON documento_estudiante;
CREATE TRIGGER trg_validar_cuota_documentos_estudiante
BEFORE INSERT OR UPDATE ON documento_estudiante
FOR EACH ROW EXECUTE FUNCTION validar_cuota_documentos_estudiante();

COMMIT;
