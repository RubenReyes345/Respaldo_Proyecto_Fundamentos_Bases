# Panel administrativo universitario

El panel permite a un representante gestionar las oportunidades de su universidad y revisar sus postulaciones. Las operaciones de escritura requieren sesión y token CSRF.

## Modo demostrativo de la aplicación

En `/superadmin/solicitudes`, el superadministrador puede activar **Modo demostrativo** para toda la aplicación en la sesión actual. Las bombillas aparecen junto a las consultas de página, formularios y acciones con operaciones PostgreSQL en las vistas públicas, de estudiantes, administradores institucionales y superadministradores. Muestran endpoint HTTP, tablas, operaciones y SQL parametrizado de referencia; el SQL no se ejecuta desde la interfaz ni incluye los valores del formulario. Los paneles flotan sobre el contenido, se mantienen dentro de la ventana y se cierran al hacer clic fuera o pulsar Escape; solo puede permanecer uno abierto. El modo se conserva al cambiar de cuenta en la misma sesión, se puede apagar desde el panel superadministrador y está deshabilitado en producción.

## Invitaciones administrativas

El registro en `/admin/registro` no permite escoger una universidad. El responsable del sistema emite un `Id_Acceso` vinculado a una institución y correo:

```powershell
python manage_invitaciones.py --institucion 1 --correo representante@universidad.edu.hn
```

El código se imprime una sola vez, vence en 7 días por defecto y se almacena como hash. Envíalo solo al contacto verificado por un canal institucional; la cuenta queda vinculada al correo invitado. Cada institución puede tener un único administrador activo.

Para transferir una cuenta, desactiva al administrador anterior en PostgreSQL y emite una invitación nueva. Al registrarse el nuevo representante, PostgreSQL reasigna a su cuenta las oportunidades que quedaron a nombre del administrador inactivo o sin publicador de esa institución.

Las cuentas heredadas por la migración conservan sus contraseñas y quedan asociadas a invitaciones ya consumidas. El seed de una instalación nueva ya no incluye un administrador ni una contraseña de demostración.

## Oportunidades y postulaciones

- El administrador autenticado crea, edita y elimina sus oportunidades; el acceso se comprueba por `id_admin_publicador` en cada ruta, incluida la gestión de multimedia.
- Las becas usan la institución del administrador como destino; los intercambios la usan como institución de origen.
- Las instituciones de Honduras solo pueden publicar intercambios, con destino fuera del país; las instituciones de otros países publican becas.
- Al revisar postulaciones, las rutas actualizan el estado y PostgreSQL se encarga de validar requisitos y reservar/devolver cupos.
- En cada postulación, el administrador puede descargar únicamente los documentos que el estudiante seleccionó para esa oportunidad. Los documentos no adjuntados permanecen privados en la biblioteca del estudiante.
- Las postulaciones a becas incluyen obligatoriamente un certificado de notas seleccionado por el estudiante. La institución debe revisar el documento manualmente; la aplicación no compara por sí sola el contenido con el índice académico del perfil.
- No se debe actualizar `cupos_disponibles` desde el código de postulaciones.

## Solicitudes de nuevas instituciones

- La opción **Represento institución** conduce al acceso de representantes universitarios. Desde ese acceso se abre el formulario público de solicitud; una solicitud no crea automáticamente ni una institución ni una cuenta.
- Quien solicita aporta el sitio oficial, un contacto institucional y una carta de autorización PDF de hasta 10 MB. Turnstile limita el abuso automatizado.
- El superadministrador, con una cuenta creada fuera de la web mediante `python crear_superadmin.py --correo <correo>` y una contraseña de al menos 12 caracteres, revisa la carta y debe registrar una fuente oficial independiente antes de aprobar.
- Solo las rutas protegidas de `/superadmin/solicitudes` pueden listar, descargar o resolver solicitudes. Cada descarga y decisión queda auditada; ningún administrador universitario puede acceder a esos documentos.
- Al aprobar, se crea la institución y un `Id_Acceso` de un solo uso, vinculado al correo verificado, con vigencia de 7 días. El código se muestra una sola vez al superadministrador para entrega manual; la carta privada se elimina al resolver la solicitud.
- Cuando una institución reincorporada recibe una invitación para el mismo correo de su antiguo administrador, ese registro activa de nuevo la cuenta anterior y establece la contraseña nueva; no crea un usuario duplicado. Si se invita a un correo nuevo, se registra una cuenta nueva.

## Solicitudes de cierre de instituciones

- El administrador activo puede solicitar el cierre desde su panel, indicando el motivo. Solo se permite una solicitud pendiente por institución.
- El superadministrador puede aprobar o rechazar la solicitud desde el panel de revisión.
- Aprobar marca la institución como inactiva, desactiva sus administradores y revoca las invitaciones aún no usadas. La institución y sus oportunidades dejan de ofrecerse en los catálogos y listados públicos.
- No se borran estudiantes, oportunidades, postulaciones ni registros de revisión. Las instituciones inactivas no admiten nuevos administradores ni nuevos registros de estudiantes.
- Si una institución cerrada desea volver, puede presentar nuevamente su solicitud de incorporación; tras la verificación, el superadministrador puede reactivar el mismo registro y emitir una invitación nueva.
- Para actualizar una base existente, aplica `Migracion_cierre_instituciones.sql`. Para una base vacía, `Script.sql` ya contiene el esquema actualizado.

## Multimedia

- Se permiten imágenes PNG, JPG/JPEG, WEBP, GIF y PDFs. Se revisan extensión y firma del contenido.
- El límite por archivo es 10 MB y el total de archivos locales de imagen/PDF es 50 MB por oportunidad.
- Cada oportunidad admite hasta 10 imágenes y 5 videos de YouTube. Los videos se guardan como enlaces canonicalizados; no se suben archivos de video ni se necesita YouTube Data API para reproducirlos.
- PostgreSQL aplica las cuotas y bloquea sus incumplimientos incluso si se intenta insertar multimedia fuera de Flask.
- La portada solo puede ser una imagen y una oportunidad puede tener como máximo una.

## Documentos de postulaciones

Los documentos del estudiante son archivos privados, separados de la multimedia pública de las oportunidades. Se aceptan PDF, JPG/JPEG y PNG; cada archivo puede medir hasta 10 MB y la biblioteca de cada estudiante tiene una cuota total de 50 MB, sin límite adicional de cantidad. Para una beca, el estudiante debe seleccionar un certificado guardado en **Certificados y cartas**. El administrador solo obtiene acceso a los archivos que el estudiante adjunta expresamente a una postulación de una oportunidad que administra.

## Configuración

Además de las variables de conexión PostgreSQL, configura `SECRET_KEY`, `TURNSTILE_SITE_KEY` y `TURNSTILE_SECRET_KEY` en el entorno. Los registros de estudiantes y administradores y las solicitudes de instituciones fallan de forma cerrada cuando Turnstile no está configurado o rechaza el token. En producción, establece `APP_ENV=production` y no habilites `FLASK_DEBUG`.

La recuperación de contraseña está disponible para estudiantes, administradores institucionales y superadministradores. Requiere `PUBLIC_BASE_URL`, `SMTP_HOST`, `SMTP_PORT` (587 por defecto), `SMTP_USER` y `SMTP_PASSWORD`; `SMTP_FROM` es opcional y, si falta, se usa `SMTP_USER`. Configura SMTP con STARTTLS y usa una URL HTTPS en producción. Los enlaces son de un solo uso y vencen en 30 minutos; las solicitudes requieren Turnstile.

Para crear un esquema nuevo, ejecuta `Script.sql` y después `Datos_becas.sql`. Para una base existente, ejecuta las migraciones [Migracion_seguridad_multimedia.sql](./Migracion_seguridad_multimedia.sql), [Migracion_solicitudes_institucion.sql](./Migracion_solicitudes_institucion.sql), [Migracion_cierre_instituciones.sql](./Migracion_cierre_instituciones.sql) y [Migracion_recuperacion_contrasena.sql](./Migracion_recuperacion_contrasena.sql), siguiendo [README_CAMBIOS_BASE_DE_DATOS.md](./README_CAMBIOS_BASE_DE_DATOS.md). No ejecutes el script destructivo de reinicio en una base con datos que deban conservarse.

Para usar la biblioteca de documentos en una base existente, aplica `Migracion_documentos_estudiante.sql` y después `Migracion_certificado_notas_postulacion.sql`.
