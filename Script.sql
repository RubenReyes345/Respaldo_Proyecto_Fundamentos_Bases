DROP VIEW IF EXISTS vw_intercambios_disponibles CASCADE;
DROP VIEW IF EXISTS vw_becas_disponibles CASCADE;

DROP TABLE IF EXISTS auditoria_solicitud_institucion CASCADE;
DROP TABLE IF EXISTS solicitud_institucion CASCADE;
DROP TABLE IF EXISTS solicitud_cierre_institucion CASCADE;
DROP TABLE IF EXISTS token_recuperacion_contrasena CASCADE;
DROP TABLE IF EXISTS superadministrador CASCADE;
DROP TABLE IF EXISTS interaccion_documento CASCADE;
DROP TABLE IF EXISTS documento_estudiante CASCADE;

DROP FUNCTION IF EXISTS registrar_estudiante(
    VARCHAR, VARCHAR, VARCHAR, VARCHAR, VARCHAR, INT, INT, INT, NUMERIC
);
DROP FUNCTION IF EXISTS registrar_admin_universidad(
    VARCHAR, VARCHAR, VARCHAR, VARCHAR, VARCHAR, INT, VARCHAR
);

DROP TABLE IF EXISTS multimedia_oportunidad CASCADE;
DROP TABLE IF EXISTS interaccion CASCADE;
DROP TABLE IF EXISTS intercambio CASCADE;
DROP TABLE IF EXISTS beca CASCADE;
DROP TABLE IF EXISTS oportunidad CASCADE;
DROP TABLE IF EXISTS administrador_universidad CASCADE;
DROP TABLE IF EXISTS invitacion_administrador CASCADE;
DROP TABLE IF EXISTS estudiante CASCADE;
DROP TABLE IF EXISTS usuario CASCADE;
DROP TABLE IF EXISTS tipo_oportunidad CASCADE;
DROP TABLE IF EXISTS tipo_multimedia CASCADE;
DROP TABLE IF EXISTS carrera CASCADE;
DROP TABLE IF EXISTS estado_interaccion CASCADE;
DROP TABLE IF EXISTS modalidad_intercambio CASCADE;
DROP TABLE IF EXISTS tipo_beca CASCADE;
DROP TABLE IF EXISTS nivel_academico CASCADE;
DROP TABLE IF EXISTS institucion CASCADE;
DROP TABLE IF EXISTS pais CASCADE;


CREATE TABLE pais (
    id_pais  INT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    nombre   VARCHAR(80) NOT NULL UNIQUE
);

CREATE TABLE institucion (
    id_institucion INT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    nombre         VARCHAR(200) NOT NULL,
    id_pais        INT NOT NULL REFERENCES pais(id_pais),
    logo_url       VARCHAR(255),
    activa         BOOLEAN NOT NULL DEFAULT TRUE,
    UNIQUE (nombre, id_pais)
);

CREATE TABLE invitacion_administrador (
    id_invitacion INT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    id_institucion INT NOT NULL REFERENCES institucion(id_institucion),
    correo         VARCHAR(120) NOT NULL,
    token_hash     CHAR(64) NOT NULL UNIQUE,
    creada_en      TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    expira_en      TIMESTAMP NOT NULL,
    usada_en       TIMESTAMP,
    revocada_en    TIMESTAMP,
    UNIQUE (id_invitacion, id_institucion),
    CHECK (expira_en > creada_en),
    CHECK (usada_en IS NULL OR revocada_en IS NULL)
);

CREATE UNIQUE INDEX uq_invitacion_pendiente_por_institucion
    ON invitacion_administrador(id_institucion)
    WHERE usada_en IS NULL AND revocada_en IS NULL;

CREATE TABLE superadministrador (
    id_superadmin   INT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    correo          VARCHAR(120) NOT NULL,
    password_hash   VARCHAR(255) NOT NULL,
    activo          BOOLEAN NOT NULL DEFAULT TRUE,
    fecha_registro  TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE UNIQUE INDEX uq_superadministrador_correo_ci
    ON superadministrador (LOWER(correo));

CREATE TABLE solicitud_institucion (
    id_solicitud          INT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    nombre_institucion    VARCHAR(200) NOT NULL,
    id_pais               INT NOT NULL REFERENCES pais(id_pais),
    sitio_web             VARCHAR(255) NOT NULL,
    nombre_contacto       VARCHAR(100) NOT NULL,
    cargo_contacto        VARCHAR(100) NOT NULL,
    correo_contacto       VARCHAR(120) NOT NULL,
    telefono_contacto     VARCHAR(40),
    motivo                VARCHAR(1000) NOT NULL,
    archivo_autorizacion  VARCHAR(100),
    estado                VARCHAR(12) NOT NULL DEFAULT 'pendiente'
                          CHECK (estado IN ('pendiente', 'aprobada', 'rechazada')),
    fecha_solicitud       TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    id_superadmin_revisor INT REFERENCES superadministrador(id_superadmin),
    fecha_revision        TIMESTAMP,
    id_institucion_creada INT REFERENCES institucion(id_institucion),
    notas_revision        VARCHAR(1000),
    CHECK (
        (estado = 'pendiente'
            AND archivo_autorizacion IS NOT NULL
            AND id_superadmin_revisor IS NULL
            AND fecha_revision IS NULL
            AND id_institucion_creada IS NULL)
        OR
        (estado = 'aprobada'
            AND archivo_autorizacion IS NULL
            AND id_superadmin_revisor IS NOT NULL
            AND fecha_revision IS NOT NULL
            AND id_institucion_creada IS NOT NULL)
        OR
        (estado = 'rechazada'
            AND archivo_autorizacion IS NULL
            AND id_superadmin_revisor IS NOT NULL
            AND fecha_revision IS NOT NULL
            AND id_institucion_creada IS NULL)
    )
);
CREATE UNIQUE INDEX uq_solicitud_institucion_pendiente
    ON solicitud_institucion (LOWER(nombre_institucion), id_pais)
    WHERE estado = 'pendiente';
CREATE INDEX idx_solicitud_institucion_estado_fecha
    ON solicitud_institucion (estado, fecha_solicitud DESC);

CREATE TABLE auditoria_solicitud_institucion (
    id_auditoria   INT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    id_solicitud   INT NOT NULL REFERENCES solicitud_institucion(id_solicitud),
    id_superadmin  INT NOT NULL REFERENCES superadministrador(id_superadmin),
    evento         VARCHAR(30) NOT NULL
                   CHECK (evento IN ('documento_descargado', 'aprobada', 'rechazada')),
    detalle        VARCHAR(1000),
    fecha_evento   TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE INDEX idx_auditoria_solicitud_fecha
    ON auditoria_solicitud_institucion (id_solicitud, fecha_evento DESC);

CREATE TABLE nivel_academico (
    id_nivel INT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    nombre   VARCHAR(30) NOT NULL UNIQUE
);

CREATE TABLE tipo_oportunidad (
    id_tipo_oportunidad INT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    nombre              VARCHAR(30) NOT NULL UNIQUE 
);

CREATE TABLE tipo_beca (
    id_tipo_beca INT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    nombre       VARCHAR(30) NOT NULL UNIQUE
);

CREATE TABLE modalidad_intercambio (
    id_modalidad INT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    nombre       VARCHAR(30) NOT NULL UNIQUE
);

CREATE TABLE estado_interaccion (
    id_estado INT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    nombre    VARCHAR(20) NOT NULL UNIQUE
);

CREATE TABLE carrera (
    id_carrera INT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    nombre     VARCHAR(120) NOT NULL UNIQUE
);

CREATE TABLE tipo_multimedia (
    id_tipo_multimedia INT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    nombre             VARCHAR(30) NOT NULL UNIQUE
);
CREATE TABLE usuario(
    id_usuario    INT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    nombre1       VARCHAR(30) NOT NULL,
    nombre2               VARCHAR(30) NULL,
    apellido1             VARCHAR(30) NOT NULL,
    apellido2             VARCHAR(30) NULL,
    correo                VARCHAR(120) NOT NULL UNIQUE,
    id_universidad_de_origen INT NOT NULL REFERENCES institucion(id_institucion),
    UNIQUE (id_usuario, id_universidad_de_origen)
);
CREATE TABLE estudiante (
    id_estudiante         INT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    id_carrera            INT NOT NULL REFERENCES carrera(id_carrera),
    id_nivel              INT NOT NULL REFERENCES nivel_academico(id_nivel),
    indice_academico      NUMERIC(5,2) NOT NULL CHECK (indice_academico BETWEEN 0 AND 100),
    password_hash         VARCHAR(255) NOT NULL,
    id_usuario            INT NOT NULL UNIQUE REFERENCES usuario(id_usuario)
    );


CREATE TABLE administrador_universidad (
    id_admin        INT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    password_hash   VARCHAR(255) NOT NULL,
    activo          BOOLEAN NOT NULL DEFAULT TRUE,
    fecha_registro  TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    id_usuario      INT NOT NULL UNIQUE,
    id_institucion  INT NOT NULL,
    id_invitacion   INT NOT NULL UNIQUE,
    FOREIGN KEY (id_usuario, id_institucion)
        REFERENCES usuario(id_usuario, id_universidad_de_origen),
    FOREIGN KEY (id_invitacion, id_institucion)
        REFERENCES invitacion_administrador(id_invitacion, id_institucion),
    UNIQUE (id_admin, id_institucion)
);

CREATE TABLE token_recuperacion_contrasena (
    id_recuperacion BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    token_hash      CHAR(64) NOT NULL UNIQUE
                    CHECK (token_hash ~ '^[0-9a-f]{64}$'),
    tipo_cuenta     VARCHAR(24) NOT NULL
                    CHECK (tipo_cuenta IN ('estudiante', 'administrador', 'superadministrador')),
    id_estudiante   INT REFERENCES estudiante(id_estudiante) ON DELETE CASCADE,
    id_admin        INT REFERENCES administrador_universidad(id_admin) ON DELETE CASCADE,
    id_superadmin   INT REFERENCES superadministrador(id_superadmin) ON DELETE CASCADE,
    creada_en       TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    expira_en       TIMESTAMP NOT NULL,
    usada_en        TIMESTAMP,
    CHECK (expira_en > creada_en),
    CHECK (
        (tipo_cuenta = 'estudiante'
            AND id_estudiante IS NOT NULL
            AND id_admin IS NULL
            AND id_superadmin IS NULL)
        OR
        (tipo_cuenta = 'administrador'
            AND id_estudiante IS NULL
            AND id_admin IS NOT NULL
            AND id_superadmin IS NULL)
        OR
        (tipo_cuenta = 'superadministrador'
            AND id_estudiante IS NULL
            AND id_admin IS NULL
            AND id_superadmin IS NOT NULL)
    )
);
CREATE UNIQUE INDEX uq_token_recuperacion_estudiante_pendiente
    ON token_recuperacion_contrasena(id_estudiante)
    WHERE usada_en IS NULL;
CREATE UNIQUE INDEX uq_token_recuperacion_admin_pendiente
    ON token_recuperacion_contrasena(id_admin)
    WHERE usada_en IS NULL;
CREATE UNIQUE INDEX uq_token_recuperacion_superadmin_pendiente
    ON token_recuperacion_contrasena(id_superadmin)
    WHERE usada_en IS NULL;

CREATE TABLE solicitud_cierre_institucion (
    id_solicitud_cierre INT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    id_institucion       INT NOT NULL,
    id_admin_solicitante INT NOT NULL,
    motivo              VARCHAR(1000) NOT NULL,
    estado              VARCHAR(12) NOT NULL DEFAULT 'pendiente'
                        CHECK (estado IN ('pendiente', 'aprobada', 'rechazada')),
    fecha_solicitud     TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    id_superadmin_revisor INT REFERENCES superadministrador(id_superadmin),
    fecha_revision      TIMESTAMP,
    notas_revision      VARCHAR(1000),
    CHECK (length(trim(motivo)) > 0),
    CHECK (
        (estado = 'pendiente'
            AND id_superadmin_revisor IS NULL
            AND fecha_revision IS NULL)
        OR
        (estado IN ('aprobada', 'rechazada')
            AND id_superadmin_revisor IS NOT NULL
            AND fecha_revision IS NOT NULL)
    ),
    FOREIGN KEY (id_admin_solicitante, id_institucion)
        REFERENCES administrador_universidad(id_admin, id_institucion)
);
CREATE UNIQUE INDEX uq_solicitud_cierre_institucion_pendiente
    ON solicitud_cierre_institucion(id_institucion)
    WHERE estado = 'pendiente';
CREATE INDEX idx_solicitud_cierre_estado_fecha
    ON solicitud_cierre_institucion(estado, fecha_solicitud DESC);

CREATE UNIQUE INDEX uq_admin_activo_por_institucion
    ON administrador_universidad(id_institucion)
    WHERE activo = TRUE;
CREATE TABLE oportunidad (
    id_oportunidad         INT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    id_tipo_oportunidad    INT NOT NULL REFERENCES tipo_oportunidad(id_tipo_oportunidad),
    titulo                 VARCHAR(150) NOT NULL,
    descripcion            VARCHAR(500),
    fecha_limite           DATE,
    id_institucion_destino INT NOT NULL REFERENCES institucion(id_institucion),
    id_nivel               INT NOT NULL REFERENCES nivel_academico(id_nivel),
    id_carrera             INT NULL REFERENCES carrera(id_carrera) ON DELETE SET NULL,
    id_admin_publicador    INT REFERENCES administrador_universidad(id_admin)
);

CREATE TABLE beca (
    id_oportunidad INT PRIMARY KEY REFERENCES oportunidad(id_oportunidad) ON DELETE CASCADE,
    indice_minimo  NUMERIC(5,2) NOT NULL CHECK (indice_minimo BETWEEN 70 AND 100),
    id_tipo_beca   INT NOT NULL REFERENCES tipo_beca(id_tipo_beca)
);

CREATE TABLE intercambio (
    id_oportunidad        INT PRIMARY KEY REFERENCES oportunidad(id_oportunidad) ON DELETE CASCADE,
    id_universidad_origen INT NOT NULL REFERENCES institucion(id_institucion),
    cupos_disponibles     INT NOT NULL CHECK (cupos_disponibles >= 0),
    id_modalidad          INT NOT NULL REFERENCES modalidad_intercambio(id_modalidad)
);


CREATE TABLE interaccion (
    id_interaccion INT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    id_estudiante  INT NOT NULL REFERENCES estudiante(id_estudiante),
    id_oportunidad INT NOT NULL REFERENCES oportunidad(id_oportunidad),
    id_estado      INT NOT NULL REFERENCES estado_interaccion(id_estado),
    fecha_accion   TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    UNIQUE (id_estudiante, id_oportunidad),
    UNIQUE (id_interaccion, id_estudiante)
);

CREATE TABLE documento_estudiante (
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
CREATE INDEX idx_documento_estudiante_propietario
    ON documento_estudiante(id_estudiante, categoria, fecha_subida DESC);

CREATE TABLE interaccion_documento (
    id_interaccion INT NOT NULL,
    id_documento   BIGINT NOT NULL,
    id_estudiante  INT NOT NULL,
    PRIMARY KEY (id_interaccion, id_documento),
    FOREIGN KEY (id_interaccion, id_estudiante)
        REFERENCES interaccion(id_interaccion, id_estudiante) ON DELETE CASCADE,
    FOREIGN KEY (id_documento, id_estudiante)
        REFERENCES documento_estudiante(id_documento, id_estudiante) ON DELETE CASCADE
);
CREATE INDEX idx_interaccion_documento_documento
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

CREATE TRIGGER trg_validar_cuota_documentos_estudiante
BEFORE INSERT OR UPDATE ON documento_estudiante
FOR EACH ROW EXECUTE FUNCTION validar_cuota_documentos_estudiante();

CREATE TABLE multimedia_oportunidad (
    id_multimedia      INT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    id_oportunidad     INT NOT NULL REFERENCES oportunidad(id_oportunidad) ON DELETE CASCADE,
    id_tipo_multimedia INT NOT NULL REFERENCES tipo_multimedia(id_tipo_multimedia),
    url_archivo        VARCHAR(255) NOT NULL,
    titulo_descriptivo VARCHAR(100),
    es_portada         BOOLEAN NOT NULL DEFAULT FALSE,
    fecha_subida       TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    tamano_bytes       BIGINT NOT NULL DEFAULT 0
                       CHECK (tamano_bytes BETWEEN 0 AND 10000000)
);



CREATE OR REPLACE FUNCTION registrar_estudiante(
    p_nombre1 VARCHAR,
    p_nombre2 VARCHAR,
    p_apellido1 VARCHAR,
    p_apellido2 VARCHAR,
    p_correo VARCHAR,
    p_id_universidad INT,
    p_id_carrera INT,
    p_id_nivel INT,
    p_indice NUMERIC,
    p_password_hash VARCHAR
)
RETURNS INT AS $$
DECLARE
    v_id_usuario INT;
BEGIN
    PERFORM 1
    FROM institucion
    WHERE id_institucion = p_id_universidad
      AND activa = TRUE;
    IF NOT FOUND THEN
        RAISE EXCEPTION 'No se puede registrar un estudiante en una institución inactiva.'
            USING ERRCODE = '23514';
    END IF;

    INSERT INTO usuario (nombre1, nombre2, apellido1, apellido2, correo, id_universidad_de_origen)
    VALUES (p_nombre1, p_nombre2, p_apellido1, p_apellido2, p_correo, p_id_universidad)
    RETURNING id_usuario INTO v_id_usuario;

    INSERT INTO estudiante (id_carrera, id_nivel, indice_academico, password_hash, id_usuario)
    VALUES (p_id_carrera, p_id_nivel, p_indice, p_password_hash, v_id_usuario);

    RETURN v_id_usuario;
END;
$$ LANGUAGE plpgsql;

CREATE OR REPLACE FUNCTION consumir_invitacion_administrador()
RETURNS TRIGGER AS $$
DECLARE
    v_id_invitacion INT;
BEGIN
    SELECT ia.id_invitacion
    INTO v_id_invitacion
    FROM invitacion_administrador AS ia
    JOIN usuario AS u
      ON u.id_usuario = NEW.id_usuario
    JOIN institucion AS i
      ON i.id_institucion = ia.id_institucion
     AND i.activa = TRUE
    WHERE ia.id_invitacion = NEW.id_invitacion
      AND ia.id_institucion = NEW.id_institucion
      AND lower(ia.correo) = lower(u.correo)
      AND ia.usada_en IS NULL
      AND ia.revocada_en IS NULL
      AND ia.expira_en > CURRENT_TIMESTAMP
    FOR UPDATE OF ia;

    IF NOT FOUND THEN
        RAISE EXCEPTION
            'La invitación administrativa es inválida, vencida, usada o no corresponde a esta cuenta.'
            USING ERRCODE = '23514';
    END IF;

    UPDATE invitacion_administrador
    SET usada_en = CURRENT_TIMESTAMP
    WHERE id_invitacion = v_id_invitacion;

    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

CREATE TRIGGER trg_consumir_invitacion_administrador
BEFORE INSERT ON administrador_universidad
FOR EACH ROW EXECUTE FUNCTION consumir_invitacion_administrador();

CREATE OR REPLACE FUNCTION reasignar_oportunidades_al_transferir_admin()
RETURNS TRIGGER AS $$
BEGIN
    UPDATE oportunidad AS o
    SET id_admin_publicador = NEW.id_admin
    WHERE (
          (
              o.id_admin_publicador IS NULL
              AND (
              EXISTS (
                  SELECT 1
                  FROM tipo_oportunidad AS tipo
                  WHERE tipo.id_tipo_oportunidad = o.id_tipo_oportunidad
                    AND tipo.nombre = 'Beca'
              )
              AND o.id_institucion_destino = NEW.id_institucion
          )
          OR EXISTS (
              SELECT 1
              FROM intercambio AS inc
              WHERE inc.id_oportunidad = o.id_oportunidad
                AND inc.id_universidad_origen = NEW.id_institucion
              )
          )
          OR (
              o.id_admin_publicador IS NOT NULL
              AND EXISTS (
              SELECT 1
              FROM administrador_universidad AS anterior
              WHERE anterior.id_institucion = NEW.id_institucion
                AND anterior.activo = FALSE
                AND anterior.id_admin <> NEW.id_admin
                AND anterior.id_admin = o.id_admin_publicador
              )
          )
      );

    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

CREATE TRIGGER trg_reasignar_oportunidades_al_transferir_admin
AFTER INSERT ON administrador_universidad
FOR EACH ROW EXECUTE FUNCTION reasignar_oportunidades_al_transferir_admin();

CREATE OR REPLACE FUNCTION validar_cuotas_multimedia()
RETURNS TRIGGER AS $$
DECLARE
    v_id_excluido INT;
    v_id_bloqueo INT;
    v_tipo VARCHAR(30);
    v_cantidad INT;
    v_total_bytes BIGINT;
BEGIN
    v_id_excluido := NULL;
    IF TG_OP = 'UPDATE' THEN
        v_id_excluido := OLD.id_multimedia;
    END IF;

    IF TG_OP = 'UPDATE' AND OLD.id_oportunidad <> NEW.id_oportunidad THEN
        FOR v_id_bloqueo IN
            SELECT o.id_oportunidad
            FROM oportunidad AS o
            WHERE o.id_oportunidad IN (OLD.id_oportunidad, NEW.id_oportunidad)
            ORDER BY o.id_oportunidad
            FOR UPDATE
        LOOP
            NULL;
        END LOOP;
    ELSE
        PERFORM 1
        FROM oportunidad
        WHERE id_oportunidad = NEW.id_oportunidad
        FOR UPDATE;
    END IF;

    SELECT nombre
    INTO v_tipo
    FROM tipo_multimedia
    WHERE id_tipo_multimedia = NEW.id_tipo_multimedia;

    IF v_tipo IS NULL OR v_tipo NOT IN ('Imagen', 'Video', 'PDF') THEN
        RAISE EXCEPTION 'Tipo multimedia no soportado por las cuotas.'
            USING ERRCODE = '23514';
    END IF;

    IF NEW.es_portada AND v_tipo <> 'Imagen' THEN
        RAISE EXCEPTION 'Solo una imagen puede ser portada.'
            USING ERRCODE = '23514';
    END IF;

    IF v_tipo = 'Video' THEN
        IF NEW.tamano_bytes <> 0
           OR NEW.es_portada
           OR NEW.url_archivo !~ '^https://www\.youtube-nocookie\.com/embed/[A-Za-z0-9_-]{11}$' THEN
            RAISE EXCEPTION 'El video debe ser un enlace de YouTube válido, externo y sin portada.'
                USING ERRCODE = '23514';
        END IF;
    ELSIF NEW.tamano_bytes < 0 OR NEW.tamano_bytes > 10000000
       OR (
           NEW.url_archivo LIKE '/static/uploads/%'
           AND NEW.tamano_bytes = 0
       ) THEN
        RAISE EXCEPTION 'Cada archivo local de imagen o PDF debe medir entre 1 byte y 10 MB.'
            USING ERRCODE = '23514';
    END IF;

    IF v_tipo = 'Imagen' THEN
        SELECT COUNT(*)
        INTO v_cantidad
        FROM multimedia_oportunidad AS m
        JOIN tipo_multimedia AS t
          ON t.id_tipo_multimedia = m.id_tipo_multimedia
        WHERE m.id_oportunidad = NEW.id_oportunidad
          AND t.nombre = 'Imagen'
          AND (v_id_excluido IS NULL OR m.id_multimedia <> v_id_excluido);

        IF v_cantidad >= 10 THEN
            RAISE EXCEPTION 'Cada oportunidad admite como máximo 10 imágenes.'
                USING ERRCODE = '23514';
        END IF;
    ELSIF v_tipo = 'Video' THEN
        SELECT COUNT(*)
        INTO v_cantidad
        FROM multimedia_oportunidad AS m
        JOIN tipo_multimedia AS t
          ON t.id_tipo_multimedia = m.id_tipo_multimedia
        WHERE m.id_oportunidad = NEW.id_oportunidad
          AND t.nombre = 'Video'
          AND (v_id_excluido IS NULL OR m.id_multimedia <> v_id_excluido);

        IF v_cantidad >= 5 THEN
            RAISE EXCEPTION 'Cada oportunidad admite como máximo 5 videos de YouTube.'
                USING ERRCODE = '23514';
        END IF;
    END IF;

    IF v_tipo IN ('Imagen', 'PDF') THEN
        SELECT COALESCE(SUM(m.tamano_bytes), 0)
        INTO v_total_bytes
        FROM multimedia_oportunidad AS m
        JOIN tipo_multimedia AS t
          ON t.id_tipo_multimedia = m.id_tipo_multimedia
        WHERE m.id_oportunidad = NEW.id_oportunidad
          AND t.nombre IN ('Imagen', 'PDF')
          AND (v_id_excluido IS NULL OR m.id_multimedia <> v_id_excluido);

        IF v_total_bytes + NEW.tamano_bytes > 50000000 THEN
            RAISE EXCEPTION 'El total de imágenes y PDF no puede superar 50 MB por oportunidad.'
                USING ERRCODE = '23514';
        END IF;
    END IF;

    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

CREATE TRIGGER trg_validar_cuotas_multimedia
BEFORE INSERT OR UPDATE ON multimedia_oportunidad
FOR EACH ROW EXECUTE FUNCTION validar_cuotas_multimedia();

CREATE INDEX idx_estudiante_carrera ON estudiante(id_carrera);
CREATE INDEX idx_oportunidad_tipo ON oportunidad(id_tipo_oportunidad);
CREATE INDEX idx_oportunidad_institucion ON oportunidad(id_institucion_destino);
CREATE INDEX idx_oportunidad_nivel ON oportunidad(id_nivel);
CREATE INDEX idx_oportunidad_admin ON oportunidad(id_admin_publicador);
CREATE INDEX idx_usuario_institucion ON usuario(id_universidad_de_origen);
CREATE INDEX idx_intercambio_origen ON intercambio(id_universidad_origen);
CREATE INDEX idx_interaccion_estudiante ON interaccion(id_estudiante);
CREATE INDEX idx_interaccion_oportunidad ON interaccion(id_oportunidad);
CREATE INDEX idx_multimedia_oportunidad ON multimedia_oportunidad(id_oportunidad);
CREATE INDEX idx_multimedia_tipo ON multimedia_oportunidad(id_tipo_multimedia);
CREATE UNIQUE INDEX uq_multimedia_una_portada_por_oportunidad
    ON multimedia_oportunidad(id_oportunidad)
    WHERE es_portada = TRUE;

CREATE OR REPLACE FUNCTION validar_detalle_oportunidad()
RETURNS TRIGGER AS $$
DECLARE
    v_ids INT[];
    v_id INT;
    v_tipo VARCHAR(30);
    v_tiene_beca BOOLEAN;
    v_tiene_intercambio BOOLEAN;
BEGIN
    IF TG_OP = 'INSERT' THEN
        v_ids := ARRAY[NEW.id_oportunidad];
    ELSIF TG_OP = 'DELETE' THEN
        v_ids := ARRAY[OLD.id_oportunidad];
    ELSE
        v_ids := ARRAY[OLD.id_oportunidad, NEW.id_oportunidad];
    END IF;

    FOREACH v_id IN ARRAY v_ids LOOP
        SELECT t.nombre
        INTO v_tipo
        FROM oportunidad AS o
        JOIN tipo_oportunidad AS t
          ON t.id_tipo_oportunidad = o.id_tipo_oportunidad
        WHERE o.id_oportunidad = v_id;

        IF NOT FOUND THEN
            CONTINUE;
        END IF;

        SELECT EXISTS (
            SELECT 1 FROM beca WHERE id_oportunidad = v_id
        )
        INTO v_tiene_beca;

        SELECT EXISTS (
            SELECT 1 FROM intercambio WHERE id_oportunidad = v_id
        )
        INTO v_tiene_intercambio;

        IF (v_tipo = 'Beca') IS DISTINCT FROM v_tiene_beca THEN
            RAISE EXCEPTION
                'La oportunidad % debe tener exactamente el detalle correspondiente al tipo Beca.',
                v_id
                USING ERRCODE = '23514';
        END IF;

        IF (v_tipo = 'Intercambio') IS DISTINCT FROM v_tiene_intercambio THEN
            RAISE EXCEPTION
                'La oportunidad % debe tener exactamente el detalle correspondiente al tipo Intercambio.',
                v_id
                USING ERRCODE = '23514';
        END IF;
    END LOOP;

    RETURN NULL;
END;
$$ LANGUAGE plpgsql;

CREATE CONSTRAINT TRIGGER trg_validar_detalle_oportunidad
AFTER INSERT OR UPDATE OR DELETE ON oportunidad
DEFERRABLE INITIALLY DEFERRED
FOR EACH ROW EXECUTE FUNCTION validar_detalle_oportunidad();

CREATE CONSTRAINT TRIGGER trg_validar_detalle_beca
AFTER INSERT OR UPDATE OR DELETE ON beca
DEFERRABLE INITIALLY DEFERRED
FOR EACH ROW EXECUTE FUNCTION validar_detalle_oportunidad();

CREATE CONSTRAINT TRIGGER trg_validar_detalle_intercambio
AFTER INSERT OR UPDATE OR DELETE ON intercambio
DEFERRABLE INITIALLY DEFERRED
FOR EACH ROW EXECUTE FUNCTION validar_detalle_oportunidad();

CREATE OR REPLACE FUNCTION estado_reserva_cupo(p_id_estado INT)
RETURNS BOOLEAN AS $$
    SELECT lower(nombre) IN ('postulado', 'en revision', 'aceptado')
    FROM estado_interaccion
    WHERE id_estado = p_id_estado;
$$ LANGUAGE sql STABLE;

CREATE OR REPLACE FUNCTION validar_interaccion_postulacion()
RETURNS TRIGGER AS $$
DECLARE
    v_indice NUMERIC(5,2);
    v_universidad_estudiante INT;
    v_tipo_oportunidad VARCHAR(30);
    v_indice_minimo NUMERIC(5,2);
    v_universidad_origen INT;
    v_instituciones_activas BOOLEAN;
BEGIN
    SELECT destino.activa
           AND (intercambio.id_oportunidad IS NULL OR origen.activa)
    INTO v_instituciones_activas
    FROM oportunidad AS o
    JOIN institucion AS destino
      ON destino.id_institucion = o.id_institucion_destino
    LEFT JOIN intercambio
      ON intercambio.id_oportunidad = o.id_oportunidad
    LEFT JOIN institucion AS origen
      ON origen.id_institucion = intercambio.id_universidad_origen
    WHERE o.id_oportunidad = NEW.id_oportunidad;

    IF NOT FOUND OR NOT COALESCE(v_instituciones_activas, FALSE) THEN
        RAISE EXCEPTION 'La oportunidad pertenece a una institución inactiva.'
            USING ERRCODE = '23514';
    END IF;

    IF NOT estado_reserva_cupo(NEW.id_estado) THEN
        RETURN NEW;
    END IF;

    SELECT e.indice_academico, u.id_universidad_de_origen
    INTO v_indice, v_universidad_estudiante
    FROM estudiante AS e
    JOIN usuario AS u
      ON u.id_usuario = e.id_usuario
    WHERE e.id_estudiante = NEW.id_estudiante;

    IF NOT FOUND THEN
        RAISE EXCEPTION 'No se encontró el perfil del estudiante %.', NEW.id_estudiante
            USING ERRCODE = '23514';
    END IF;

    SELECT t.nombre, b.indice_minimo, i.id_universidad_origen
    INTO v_tipo_oportunidad, v_indice_minimo, v_universidad_origen
    FROM oportunidad AS o
    JOIN tipo_oportunidad AS t
      ON t.id_tipo_oportunidad = o.id_tipo_oportunidad
    LEFT JOIN beca AS b
      ON b.id_oportunidad = o.id_oportunidad
    LEFT JOIN intercambio AS i
      ON i.id_oportunidad = o.id_oportunidad
    WHERE o.id_oportunidad = NEW.id_oportunidad;

    IF NOT FOUND THEN
        RAISE EXCEPTION 'No se encontró la oportunidad %.', NEW.id_oportunidad
            USING ERRCODE = '23514';
    END IF;

    IF v_tipo_oportunidad = 'Beca' THEN
        IF v_indice_minimo IS NULL OR v_indice < v_indice_minimo THEN
            RAISE EXCEPTION
                'El índice académico (%) no alcanza el mínimo requerido (%) para esta beca.',
                v_indice, v_indice_minimo
                USING ERRCODE = '23514';
        END IF;
    ELSIF v_tipo_oportunidad = 'Intercambio' THEN
        IF v_universidad_origen IS NULL
           OR v_universidad_estudiante <> v_universidad_origen THEN
            RAISE EXCEPTION
                'El intercambio no está disponible para la universidad de origen del estudiante.'
                USING ERRCODE = '23514';
        END IF;
    ELSE
        RAISE EXCEPTION
            'No se permiten postulaciones para este tipo de oportunidad.'
            USING ERRCODE = '23514';
    END IF;

    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

CREATE OR REPLACE FUNCTION reservar_cupo_intercambio(p_id_oportunidad INT)
RETURNS VOID AS $$
BEGIN
    UPDATE intercambio
    SET cupos_disponibles = cupos_disponibles - 1
    WHERE id_oportunidad = p_id_oportunidad
      AND cupos_disponibles > 0;

    IF NOT FOUND THEN
        RAISE EXCEPTION
            'No quedan cupos disponibles para el intercambio %.',
            p_id_oportunidad
            USING ERRCODE = '23514';
    END IF;
END;
$$ LANGUAGE plpgsql;

CREATE OR REPLACE FUNCTION reservar_cupo_al_insertar_interaccion()
RETURNS TRIGGER AS $$
BEGIN
    IF estado_reserva_cupo(NEW.id_estado)
       AND EXISTS (
           SELECT 1 FROM intercambio
           WHERE id_oportunidad = NEW.id_oportunidad
       ) THEN
        PERFORM reservar_cupo_intercambio(NEW.id_oportunidad);
    END IF;

    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

CREATE OR REPLACE FUNCTION ajustar_cupo_al_actualizar_interaccion()
RETURNS TRIGGER AS $$
DECLARE
    v_reserva_anterior BOOLEAN;
    v_nueva_reserva BOOLEAN;
BEGIN
    v_reserva_anterior := estado_reserva_cupo(OLD.id_estado);
    v_nueva_reserva := estado_reserva_cupo(NEW.id_estado);

    IF v_reserva_anterior
       AND (
           NOT v_nueva_reserva
           OR OLD.id_oportunidad <> NEW.id_oportunidad
       )
       AND EXISTS (
           SELECT 1 FROM intercambio
           WHERE id_oportunidad = OLD.id_oportunidad
       ) THEN
        UPDATE intercambio
        SET cupos_disponibles = cupos_disponibles + 1
        WHERE id_oportunidad = OLD.id_oportunidad;
    END IF;

    IF v_nueva_reserva
       AND (
           NOT v_reserva_anterior
           OR OLD.id_oportunidad <> NEW.id_oportunidad
       )
       AND EXISTS (
           SELECT 1 FROM intercambio
           WHERE id_oportunidad = NEW.id_oportunidad
       ) THEN
        PERFORM reservar_cupo_intercambio(NEW.id_oportunidad);
    END IF;

    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

CREATE OR REPLACE FUNCTION liberar_cupo_al_eliminar_interaccion()
RETURNS TRIGGER AS $$
BEGIN
    IF estado_reserva_cupo(OLD.id_estado)
       AND EXISTS (
           SELECT 1 FROM intercambio
           WHERE id_oportunidad = OLD.id_oportunidad
       ) THEN
        UPDATE intercambio
        SET cupos_disponibles = cupos_disponibles + 1
        WHERE id_oportunidad = OLD.id_oportunidad;
    END IF;

    RETURN OLD;
END;
$$ LANGUAGE plpgsql;

CREATE TRIGGER trg_validar_interaccion_postulacion
BEFORE INSERT OR UPDATE ON interaccion
FOR EACH ROW EXECUTE FUNCTION validar_interaccion_postulacion();

CREATE TRIGGER trg_reservar_cupo_al_insertar_interaccion
AFTER INSERT ON interaccion
FOR EACH ROW EXECUTE FUNCTION reservar_cupo_al_insertar_interaccion();

CREATE TRIGGER trg_ajustar_cupo_al_actualizar_interaccion
BEFORE UPDATE ON interaccion
FOR EACH ROW EXECUTE FUNCTION ajustar_cupo_al_actualizar_interaccion();

CREATE TRIGGER trg_liberar_cupo_al_eliminar_interaccion
AFTER DELETE ON interaccion
FOR EACH ROW EXECUTE FUNCTION liberar_cupo_al_eliminar_interaccion();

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

CREATE CONSTRAINT TRIGGER trg_exigir_certificado_notas_beca
AFTER INSERT OR UPDATE ON interaccion
DEFERRABLE INITIALLY DEFERRED
FOR EACH ROW EXECUTE FUNCTION exigir_certificado_notas_beca();

CREATE OR REPLACE VIEW vw_becas_disponibles AS
SELECT
    o.id_oportunidad,
    o.titulo,
    o.descripcion,
    o.fecha_limite,
    i.nombre AS institucion_destino,
    p.id_pais,
    p.nombre AS pais_destino,
    n.id_nivel,
    n.nombre AS nivel_academico,
    c.nombre AS carrera,
    b.indice_minimo,
    tb.id_tipo_beca,
    tb.nombre AS tipo_beca,
    (
        SELECT m.url_archivo
        FROM multimedia_oportunidad AS m
        JOIN tipo_multimedia AS tm
          ON tm.id_tipo_multimedia = m.id_tipo_multimedia
        WHERE m.id_oportunidad = o.id_oportunidad
          AND m.es_portada = TRUE
          AND tm.nombre = 'Imagen'
        ORDER BY m.fecha_subida DESC, m.id_multimedia DESC
        LIMIT 1
    ) AS portada_url
FROM oportunidad AS o
JOIN tipo_oportunidad AS to_tipo
  ON to_tipo.id_tipo_oportunidad = o.id_tipo_oportunidad
JOIN beca AS b
  ON b.id_oportunidad = o.id_oportunidad
JOIN tipo_beca AS tb
  ON tb.id_tipo_beca = b.id_tipo_beca
JOIN institucion AS i
  ON i.id_institucion = o.id_institucion_destino
JOIN pais AS p
  ON p.id_pais = i.id_pais
JOIN nivel_academico AS n
  ON n.id_nivel = o.id_nivel
LEFT JOIN carrera AS c
  ON c.id_carrera = o.id_carrera
WHERE to_tipo.nombre = 'Beca'
  AND i.activa = TRUE
  AND (o.fecha_limite IS NULL OR o.fecha_limite >= CURRENT_DATE);

CREATE OR REPLACE VIEW vw_intercambios_disponibles AS
SELECT
    o.id_oportunidad,
    o.titulo,
    o.descripcion,
    o.fecha_limite,
    origen.id_institucion AS id_universidad_origen,
    origen.nombre AS universidad_origen,
    destino.id_institucion AS id_institucion_destino,
    destino.nombre AS institucion_destino,
    pais.id_pais,
    pais.nombre AS pais_destino,
    nivel.id_nivel,
    nivel.nombre AS nivel_academico,
    carrera.nombre AS carrera,
    modalidad.id_modalidad,
    modalidad.nombre AS modalidad,
    intercambio.cupos_disponibles,
    (
        SELECT multimedia.url_archivo
        FROM multimedia_oportunidad AS multimedia
        JOIN tipo_multimedia AS tipo
          ON tipo.id_tipo_multimedia = multimedia.id_tipo_multimedia
        WHERE multimedia.id_oportunidad = o.id_oportunidad
          AND multimedia.es_portada = TRUE
          AND tipo.nombre = 'Imagen'
        ORDER BY multimedia.fecha_subida DESC, multimedia.id_multimedia DESC
        LIMIT 1
    ) AS portada_url
FROM oportunidad AS o
JOIN tipo_oportunidad AS tipo_oportunidad
  ON tipo_oportunidad.id_tipo_oportunidad = o.id_tipo_oportunidad
JOIN intercambio
  ON intercambio.id_oportunidad = o.id_oportunidad
JOIN institucion AS origen
  ON origen.id_institucion = intercambio.id_universidad_origen
JOIN pais AS pais_origen
  ON pais_origen.id_pais = origen.id_pais
JOIN institucion AS destino
  ON destino.id_institucion = o.id_institucion_destino
JOIN pais
  ON pais.id_pais = destino.id_pais
JOIN nivel_academico AS nivel
  ON nivel.id_nivel = o.id_nivel
JOIN modalidad_intercambio AS modalidad
  ON modalidad.id_modalidad = intercambio.id_modalidad
LEFT JOIN carrera
  ON carrera.id_carrera = o.id_carrera
WHERE tipo_oportunidad.nombre = 'Intercambio'
  AND pais_origen.nombre = 'Honduras'
  AND pais.nombre <> 'Honduras'
  AND origen.activa = TRUE
  AND destino.activa = TRUE
  AND (o.fecha_limite IS NULL OR o.fecha_limite >= CURRENT_DATE)
  AND intercambio.cupos_disponibles > 0;

