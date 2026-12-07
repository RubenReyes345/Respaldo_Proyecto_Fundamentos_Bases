# Base de datos del sistema

## Propósito

El esquema PostgreSQL almacena catálogos académicos e institucionales, usuarios y sus perfiles, oportunidades de beca e intercambio, postulaciones/favoritos y archivos multimedia. La aplicación accede a PostgreSQL mediante SQL parametrizado con `psycopg2`; no usa ORM.

Para consultar qué se añadió recientemente al esquema y qué deben considerar los demás integrantes al integrarse, revisa [README_CAMBIOS_BASE_DE_DATOS.md](./README_CAMBIOS_BASE_DE_DATOS.md).

## Relaciones y cardinalidades

- **`pais` 1:N `institucion`**: cada institución pertenece a un país. El nombre del país es único y una institución no se repite con el mismo nombre dentro del mismo país.
- **`institucion` 1:N `usuario`**: `usuario.id_universidad_de_origen` relaciona la cuenta con su institución. En estudiantes indica su universidad de origen; en administradores, la institución a la que pertenecen.
- **`pais` 1:N `solicitud_institucion`**: cada solicitud identifica el país de la universidad que pide incorporarse.
- **`superadministrador` 1:N `solicitud_institucion`**: una solicitud aprobada o rechazada guarda quién la revisó; las cuentas de superadministrador se crean solo mediante la herramienta local, no desde un formulario público.
- **`solicitud_institucion` 1:0..1 `institucion`**: una solicitud aprobada crea una institución; una solicitud pendiente o rechazada no crea ninguna.
- **`solicitud_institucion` 1:N `auditoria_solicitud_institucion`** y **`superadministrador` 1:N `auditoria_solicitud_institucion`**: se registra quién descargó la carta y quién tomó la decisión. Los PDF pendientes se guardan fuera de `static/` y se eliminan al resolver la solicitud.
- **`usuario` 1:0..1 `estudiante`** y **`usuario` 1:0..1 `administrador_universidad`**: las FK únicas evitan más de un perfil del mismo tipo por usuario. El esquema permite que un usuario no tenga perfil, o que tenga ambos perfiles.
- **`institucion` 1:0..1 administrador activo**: cada administrador está vinculado a la institución y a una invitación consumida. Un índice único parcial permite una sola cuenta activa por institución, y una cuenta anterior puede desactivarse para transferir el acceso.
- **`institucion` 1:N `invitacion_administrador`**: cada invitación está vinculada a un correo, contiene el hash de un código de un solo uso y registra vencimiento, uso o revocación. En el registro no se puede escoger una institución distinta a la invitación.
- **`nivel_academico` 1:N `estudiante`** y **`nivel_academico` 1:N `oportunidad`**: los niveles se almacenan una vez y se referencian desde perfiles y convocatorias.
- **`carrera` 1:N `estudiante`** y **`carrera` 1:N `oportunidad`**: una oportunidad puede no especificar carrera; al borrar una carrera, esa referencia pasa a `NULL`.
- **`tipo_oportunidad` 1:N `oportunidad`**: cada oportunidad tiene un tipo, por ejemplo, beca o intercambio.
- **`oportunidad` 1:0..1 `beca`** y **`oportunidad` 1:0..1 `intercambio`**: el ID de cada detalle también es su FK a `oportunidad`. Triggers diferidos aseguran al confirmar la transacción que una beca tenga su detalle, que un intercambio tenga el suyo y que no tengan ambos.
- **`tipo_beca` 1:N `beca`** y **`modalidad_intercambio` 1:N `intercambio`**: los catálogos definen la clasificación de cada detalle.
- **`institucion` 1:N `oportunidad`** como institución de destino, y **`institucion` 1:N `intercambio`** como universidad de origen del convenio.
- **`administrador_universidad` 1:N `oportunidad`**: `id_admin_publicador` identifica quién publicó la oportunidad; es opcional para admitir registros sin publicador asignado.
- **`estudiante` N:M `oportunidad` mediante `interaccion`**: cada fila guarda el estado y la fecha. Una restricción `UNIQUE` por estudiante/oportunidad deja una sola interacción vigente para esa pareja; actualizarla cambia el estado.
- **`estudiante` 1:N `documento_estudiante`**: cada archivo privado pertenece a un estudiante y una categoría. Los archivos tienen un límite de 10 MB individual y una cuota de 50 MB total por estudiante.
- **`interaccion` N:M `documento_estudiante` mediante `interaccion_documento`**: vincula solo los archivos que el estudiante seleccionó para esa postulación. Claves foráneas compuestas garantizan que el documento y la postulación pertenezcan al mismo estudiante.
- **`oportunidad` 1:N `multimedia_oportunidad`**: guarda imágenes, enlaces de YouTube y PDFs. Un índice único parcial permite como máximo una portada por oportunidad.

## Integridad y reglas de negocio

Las claves foráneas evitan referencias a países, instituciones, estudiantes u oportunidades inexistentes. `UNIQUE` protege correos y nombres de catálogo; `CHECK` restringe el índice académico a 0–100, el mínimo de beca a 70–100 y los cupos a valores no negativos. Las eliminaciones de una oportunidad borran sus detalles, interacciones y multimedia mediante `ON DELETE CASCADE`.

Las restricciones/triggers también:

- Exigen que el tipo de la oportunidad coincida con su tabla de detalle.
- Al postularse a una beca, comparan el índice del estudiante con el mínimo requerido.
- Para un intercambio, exigen que la universidad de origen del estudiante coincida con el convenio.
- Reservan un cupo al crear una interacción `Postulado`, `En revision` o `aceptado`; bloquean la operación si no hay cupos.
- Devuelven el cupo al pasar a `Favorito` o `rechazado`, o al eliminar una interacción reservada. Las transiciones entre `Postulado`, `En revision` y `aceptado` conservan la reserva.
- No aplican requisitos de postulación a interacciones `Favorito`.
- Requieren invitación vigente, no usada y vinculada al mismo correo e institución para crear una cuenta administrativa; el código se consume en la transacción.
- Al reemplazar a un administrador inactivo, transfieren las oportunidades de esa institución a la nueva cuenta autorizada.
- Limitan cada oportunidad a 10 imágenes, 5 videos de YouTube y 50 MB en conjunto para archivos locales de imagen/PDF; cada archivo local tiene un máximo de 10 MB. Los videos se guardan como URLs seguras de `youtube-nocookie.com`, no como archivos.

Estas reglas se ejecutan dentro de la transacción PostgreSQL; ante una excepción, también se revierte la inserción o actualización.

## Archivos SQL

- [`Script.sql`](./Script.sql) crea el esquema, índices, vista y funciones/triggers. **Es un script de reinicio: elimina las tablas existentes antes de crearlas. No ejecutarlo sobre una base con datos que se quieran conservar.**
- [`Datos_becas.sql`](./Datos_becas.sql) carga catálogos y datos de demostración. Ejecutarlo después del esquema.
- [`Migracion_validar_detalle_oportunidad.sql`](./Migracion_validar_detalle_oportunidad.sql) corrige la función de validación de detalles en bases que ejecutaron una versión anterior de `Script.sql`; no elimina ni modifica datos.
- [`Migracion_documentos_estudiante.sql`](./Migracion_documentos_estudiante.sql) añade la biblioteca privada de documentos y su vínculo a postulaciones en una base existente. Cada archivo admite hasta 10 MB y cada estudiante hasta 50 MB en total.
- [`Migracion_certificado_notas_postulacion.sql`](./Migracion_certificado_notas_postulacion.sql) exige que cada postulación nueva a una beca incluya un documento de la categoría `certificados_cartas`; ejecútala después de `Migracion_documentos_estudiante.sql`.
- [`Migracion_seguridad_multimedia.sql`](./Migracion_seguridad_multimedia.sql) añade invitaciones, administrador único y cuotas a una base existente sin reiniciar sus tablas. Antes de ejecutarla, resuelve cualquier institución con más de un administrador activo. Después, ejecuta `python actualizar_tamanos_multimedia.py` para contar archivos locales anteriores.
- [`Migracion_solicitudes_institucion.sql`](./Migracion_solicitudes_institucion.sql) añade superadministradores, solicitudes de instituciones y su auditoría a una base que ya recibió la migración de seguridad/multimedia. Luego, crea la primera cuenta con `python crear_superadmin.py --correo <correo>`.
- [`Migracion_cierre_instituciones.sql`](./Migracion_cierre_instituciones.sql) añade el estado activo/inactivo y las solicitudes revisadas de cierre institucional. Debe aplicarse después de las migraciones de seguridad/multimedia y de solicitudes de instituciones.
- [`Migracion_recuperacion_contrasena.sql`](./Migracion_recuperacion_contrasena.sql) añade el almacenamiento de tokens de recuperación de un solo uso y completa `estudiante.password_hash` para bases existentes. Debe ejecutarse después de las migraciones anteriores; los estudiantes antiguos sin hash deben solicitar una recuperación para establecer su contraseña.
- `vw_becas_disponibles` expone becas vigentes con país, nivel, tipo, índice mínimo e imagen de portada.
- `vw_intercambios_disponibles` expone intercambios vigentes desde Honduras hacia el exterior, con institución de origen y destino, país destino, nivel, modalidad, cupos restantes e imagen de portada. Solo incluye convocatorias con fecha límite vigente (o sin fecha límite), al menos un cupo disponible e instituciones activas.

Para preparar una base vacía, crearla primero en PostgreSQL y ejecutar `Script.sql` seguido de `Datos_becas.sql`. El script de reinicio es destructivo; los datos reales deben tener respaldo antes de cualquier reinicialización.
