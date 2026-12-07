# Cambios recientes en la base de datos

Este documento resume los cambios incorporados a `Script.sql` y `Datos_becas.sql` para que el equipo conozca las nuevas reglas y pueda integrarse con ellas. La descripción general de tablas y relaciones está en [README_BASE_DE_DATOS.md](./README_BASE_DE_DATOS.md).

## Cambios en el esquema (`Script.sql`)

### Integridad entre oportunidad y detalle

Las oportunidades de tipo `Beca` deben tener un registro en `beca`; las de tipo `Intercambio`, uno en `intercambio`. No se permite guardar ambos detalles para una misma oportunidad. Triggers diferidos validan esta correspondencia al confirmar la transacción, por lo que la inserción de la oportunidad y su detalle puede hacerse dentro de una misma transacción.

La función compartida por los triggers distingue `INSERT`, `UPDATE` y `DELETE` antes de leer los registros `NEW` y `OLD`. Esto evita consultar columnas que no pertenecen a la tabla disparadora. Si una base creada con una versión anterior falla al cargar los datos con `record "new" has no field "id_estado"`, ejecuta `Migracion_validar_detalle_oportunidad.sql` en esa misma base y vuelve a correr `Datos_becas.sql`; la migración reemplaza solo la función y conserva los datos.

El tipo `Práctica profesional` no tiene una tabla de detalle en el esquema actual y no admite postulaciones.

### Requisitos para postularse

Al crear o cambiar una interacción a un estado que representa postulación (`Postulado`, `En revision` o `aceptado`), la base valida que:

- Para una beca, el índice académico del estudiante alcance el mínimo definido en `beca`.
- Para un intercambio, la universidad de origen del estudiante coincida con la universidad de origen indicada en `intercambio`.

El estado `Favorito` no ejecuta estas validaciones ni reserva un cupo.

Al pasar de `Favorito` a una postulación de beca, también se debe adjuntar un documento de la categoría `certificados_cartas`. La ruta comprueba que el documento pertenezca al estudiante y PostgreSQL rechaza la postulación si no quedó adjunto. La aplicación no lee ni valida automáticamente las notas del archivo: la revisión del certificado es manual por parte de la institución. Este requisito no se aplica a intercambios.

### Documentos privados de estudiantes

- Los estudiantes pueden subir documentos opcionales al registrarse y administrar su biblioteca desde **Mi panel**, organizada en documentos personales/académicos, certificados/cartas y currículum/otros.
- Aunque la carga de documentos a la biblioteca es opcional, el certificado de notas de **Certificados y cartas** es obligatorio al postular a una beca. Se selecciona desde la biblioteca en el detalle de la oportunidad y se comparte solo con la institución responsable de esa beca.
- Se aceptan PDF, JPG/JPEG y PNG. El máximo es 10 MB por archivo y 50 MB combinados por estudiante; no hay límite adicional de cantidad.
- Los archivos se guardan bajo `instance/private/student_documents/`, no dentro de `static/`. La aplicación verifica la extensión y la firma del contenido.
- Un archivo no se comparte automáticamente. Al postularse, el estudiante elige los documentos que adjunta; el panel institucional solo permite descargarlos para postulaciones de oportunidades publicadas por ese administrador.
- La relación entre documento, estudiante e interacción se protege con claves foráneas compuestas, para impedir que se adjunte el documento de otro estudiante.
- Para actualizar una base existente, ejecuta `Migracion_documentos_estudiante.sql` después de que existan `estudiante` e `interaccion`. Las bases nuevas reciben el esquema desde `Script.sql`.
- Después, ejecuta `Migracion_certificado_notas_postulacion.sql` para instalar la regla de certificado obligatorio en esa base.

### Reserva y devolución de cupos

Para intercambios, los estados `Postulado`, `En revision` y `aceptado` reservan un cupo. La base rechaza la operación cuando no quedan cupos. Al cambiar a `Favorito` o `rechazado`, o al eliminar una interacción con cupo reservado, el cupo se devuelve. Pasar entre estados que reservan cupo mantiene la reserva.

**Importante para la aplicación:** no descuenten ni devuelvan cupos desde las rutas Flask; los triggers realizan ese trabajo. `intercambio.cupos_disponibles` representa los cupos que quedan disponibles.

### Multimedia e índices

- Un índice único parcial permite como máximo una multimedia marcada como portada por oportunidad.
- Se añadieron índices para acelerar búsquedas y relaciones frecuentes, como las consultas por tipo de oportunidad, institución, estudiante, oportunidad y multimedia.
- `multimedia_oportunidad.tamano_bytes` registra el tamaño de archivos locales. PostgreSQL limita a 10 las imágenes, a 5 los videos y a 50 MB el total de imágenes y PDFs locales por oportunidad; cada archivo local tiene un máximo de 10 MB.
- Los videos son enlaces externos canonicalizados a `youtube-nocookie.com`; la base exige ese patrón y tamaño local cero. No se almacenan archivos de video.
- `vw_intercambios_disponibles` reúne los datos del convenio, sus instituciones de origen y destino, el país de destino, el nivel, la modalidad, los cupos y la imagen de portada. Solo incluye convenios desde Honduras hacia el exterior, vigentes y con cupos disponibles.

### Reinicio del esquema

El script ahora también elimina `usuario` durante el reinicio, junto con las demás tablas dependientes. Esto permite volver a crear el esquema desde cero, pero **no convierte el script en una migración segura**: elimina las tablas y sus datos.

## Acceso administrativo y autenticación

- `invitacion_administrador` guarda el hash del código `Id_Acceso`, institución, correo autorizado, vencimiento y si se usó o revocó. El código de texto no se guarda en PostgreSQL.
- Cada institución puede tener solo un administrador activo. El alta requiere una invitación vigente vinculada al correo y la institución; PostgreSQL la consume al crear la cuenta.
- El código se emite desde la consola autorizada con `python manage_invitaciones.py --institucion <id> --correo <correo>`. Se imprime una sola vez, vence en 7 días por defecto y debe enviarse al contacto institucional verificado.
- Para transferir la cuenta, el responsable desactiva al administrador anterior y emite una invitación nueva. Al registrarse el nuevo administrador, hereda las oportunidades anteriores de esa institución.
- Los registros de estudiante y administrador requieren verificación de Cloudflare Turnstile. Formularios que cambian datos requieren CSRF; contraseñas nuevas deben tener entre 8 y 128 caracteres.
- El seed ya no crea una cuenta administrativa compartida o con contraseña conocida.
- `token_recuperacion_contrasena` guarda únicamente el hash de tokens temporales, vinculados a un estudiante, administrador institucional o superadministrador. Los tokens vencen en 30 minutos y se invalidan al usarse o al solicitar uno nuevo. La migración añade `estudiante.password_hash` nullable para conservar filas antiguas; esos estudiantes deben usar la recuperación para establecer su primera contraseña.

## Solicitudes de nuevas instituciones

- `superadministrador` mantiene cuentas privadas, creadas solo desde la consola mediante `python crear_superadmin.py --correo <correo>` con contraseña de 12 a 128 caracteres; no hay registro web para este rol.
- `solicitud_institucion` conserva los datos de contacto, sitio oficial, país, motivo, estado y resolución. Solo una solicitud pendiente por nombre de institución y país puede existir a la vez.
- `auditoria_solicitud_institucion` registra descargas de cartas y decisiones por superadministrador. Los documentos se guardan bajo `instance/private/`, fuera de los archivos públicos, y se eliminan al resolver la solicitud.
- Aprobar requiere descargar la carta y registrar una fuente oficial independiente de verificación. La operación crea la institución y un `Id_Acceso` de un solo uso, vinculado al correo del contacto; el código se muestra una sola vez en el panel para entrega manual.
- El formulario público verifica Turnstile, acepta únicamente PDF con firma válida y limita cada carta a 10 MB. En la navegación aparece como **Represento institución**; el acceso al panel superadministrador está en pequeño al pie de la pantalla de acceso institucional.

## Cierre de instituciones

- `institucion.activa` permite desactivar una institución sin borrar sus registros históricos.
- `solicitud_cierre_institucion` conserva el motivo, estado, solicitante, superadministrador revisor, fechas y notas. Solo se permite una solicitud pendiente por institución.
- Aprobar un cierre marca la institución como inactiva, desactiva las cuentas administrativas activas y revoca las invitaciones pendientes. Las vistas públicas y los catálogos de registro ignoran instituciones inactivas.
- Los perfiles de estudiantes, oportunidades, interacciones y postulaciones existentes se conservan; no se borran en cascada.
- Una institución cerrada puede reincorporarse mediante una nueva solicitud pública verificada; la aprobación reactiva el mismo registro y emite una invitación nueva.
- Para actualizar una base existente, aplica primero `Migracion_cierre_instituciones.sql` y después `Migracion_recuperacion_contrasena.sql`. Para una base vacía, `Script.sql` ya contiene el esquema actualizado.

## Cambios en los datos de catálogo (`Datos_becas.sql`)

- Los tipos de beca acordados son `Completa`, `Parcial` y `Manutención`. Los registros que usaban el tipo antiguo `Anual` se reasignan a `Completa`; los tipos antiguos sin becas asociadas se eliminan.
- Se añadió el estado de interacción `Favorito`.
- Se añadió `PDF` al catálogo `tipo_multimedia`, además de `Imagen` y `Video`.
- Los ejemplos incluyen oportunidades de beca e intercambio y las interacciones correspondientes.
- El catálogo de modalidad de intercambio incluye `Semestral`, `Anual` y `Verano`.

Los nombres de estado se guardan tal como aparecen en el catálogo, por lo que las consultas y formularios deben usar esos valores. Para distinguir estados que reservan cupo, la base compara el nombre sin distinguir mayúsculas/minúsculas.

## Consideraciones para los integrantes

1. Al crear una beca o intercambio, inserten la fila en `oportunidad` y su detalle correspondiente en `beca` o `intercambio` dentro de la misma transacción. No dejen una oportunidad sin detalle.
2. Al postular, inserten o actualicen la fila de `interaccion`; no actualicen `cupos_disponibles` directamente.
3. La restricción única de `interaccion` permite una sola fila por pareja estudiante/oportunidad. Para cambiar entre `Favorito`, `Postulado` u otro estado, actualicen esa fila en vez de insertar otra.
4. Manejen los rechazos de PostgreSQL en las operaciones de postulación: pueden deberse a índice insuficiente, universidad de origen no elegible, tipo no postulable, falta de cupos o certificado ausente en una beca.
5. Las vistas `vw_becas_disponibles` y `vw_intercambios_disponibles` se crean en `Script.sql`; debe existir el esquema actualizado antes de usar las rutas correspondientes.

## Cómo aplicar los cambios

Para una instalación nueva, creen una base vacía y ejecuten `Script.sql`, seguido de `Datos_becas.sql`. **No ejecuten `Script.sql` en una base compartida o con datos que deban conservarse.**

Si `Script.sql` ya se ejecutó en una base vacía pero `Datos_becas.sql` falló con el error de `id_estado` indicado arriba, ejecuten `Migracion_validar_detalle_oportunidad.sql` en esa base y repitan `Datos_becas.sql`. No vuelvan a ejecutar `Script.sql`: elimina y recrea las tablas.

Para actualizar una base existente, primero revisen si hay más de un administrador activo por institución y desactiven los duplicados que correspondan. Luego ejecuten `Migracion_seguridad_multimedia.sql` y `python actualizar_tamanos_multimedia.py` para contar archivos existentes en `static/uploads/`. La migración preserva los administradores actuales como cuentas heredadas, mediante invitaciones ya consumidas, y crea `vw_intercambios_disponibles` para la ruta pública de intercambios. Después ejecuten `Migracion_solicitudes_institucion.sql`, `Migracion_cierre_instituciones.sql` y `Migracion_recuperacion_contrasena.sql`, en ese orden, y creen al menos una cuenta de superadministrador con `python crear_superadmin.py --correo <correo>`. Para habilitar documentos en esa base, ejecuten `Migracion_documentos_estudiante.sql` y luego `Migracion_certificado_notas_postulacion.sql`.
