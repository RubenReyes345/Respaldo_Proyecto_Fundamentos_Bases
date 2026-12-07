# Componentes y herramientas

Para instrucciones de instalación y uso destinadas al equipo, consulta el [Manual de uso de Campus Global](./MANUAL_USO_CAMPUS_GLOBAL.md).

## Tecnologías

- **Python 3** para la aplicación.
- **Flask 3.1.3** para el servidor web y los Blueprints.
- **PostgreSQL** como base de datos relacional.
- **psycopg2-binary 2.9.13** para conectarse a PostgreSQL y ejecutar SQL parametrizado, sin ORM.
- **Jinja2 3.1.6** para renderizar páginas y heredar plantillas.
- **Flask-WTF 1.2.2** para protección CSRF de formularios.
- **Cloudflare Turnstile** como CAPTCHA de registros y solicitudes de instituciones; las claves se configuran fuera del código.
- **Bootstrap 5.3.3** para el diseño responsivo; se carga desde CDN en la plantilla base.
- **CSS y JavaScript propios** para animaciones cortas, transiciones entre páginas y soporte de `prefers-reduced-motion`.
- **pgAdmin o `psql`** pueden usarse para administrar la base y ejecutar los scripts; son herramientas de desarrollo, no dependencias de Python.

## Componentes presentes

- [`app.py`](./app.py): crea la aplicación Flask y registra los Blueprints de becas, intercambios y administración.
- [`db.py`](./db.py): crea conexiones PostgreSQL desde `DATABASE_URL` o las variables `DB_NAME`, `DB_USER`, `DB_PASSWORD`, `DB_HOST` y `DB_PORT` (también reconoce `PGDATABASE`, `PGUSER`, `PGPASSWORD`, `PGHOST` y `PGPORT`).
- [`routes_becas.py`](./routes_becas.py): implementa `GET /becas` con filtros combinables y `GET /oportunidad/<id>` para la ficha y su multimedia.
- [`routes_intercambios.py`](./routes_intercambios.py): implementa `GET /intercambios` con filtros SQL parametrizados y `GET /universidades` con el directorio de universidades hondureñas y sus convenios vigentes.
- [`routes_estudiante.py`](./routes_estudiante.py): registro e inicio de sesión, panel del estudiante y acciones de favoritos/postulación.
- [`routes_admin.py`](./routes_admin.py): registro por invitación institucional, autenticación, CRUD de oportunidades y administración de multimedia/postulaciones.
- [`routes_superadmin.py`](./routes_superadmin.py): solicitudes públicas de incorporación institucional, autenticación privada del superadministrador y revisión/auditoría de documentos.
- [`crear_superadmin.py`](./crear_superadmin.py): crea una cuenta de superadministrador desde una consola autorizada; no existe registro público para este rol.
- [`auth_security.py`](./auth_security.py): reglas de contraseña y validación remota de tokens Turnstile.
- [`student_documents.py`](./student_documents.py): validación de formatos, cuotas y almacenamiento privado de los documentos del estudiante.
- [`sql_demo.py`](./sql_demo.py) y [`static/sql_demo.js`](./static/sql_demo.js): catálogo de consultas de referencia y bombillas demostrativas en formularios, filtros y acciones SQL de la aplicación.
- [`multimedia.py`](./multimedia.py): validación de enlaces de YouTube y firmas de archivos.
- [`manage_invitaciones.py`](./manage_invitaciones.py): emisión por consola de códigos de invitación de un solo uso.
- [`actualizar_tamanos_multimedia.py`](./actualizar_tamanos_multimedia.py): sincroniza tamaños de archivos locales existentes tras una migración.
- [`templates/base.html`](./templates/base.html): plantilla compartida, navegación, alertas y pie de página con contacto de soporte.
- [`templates/inicio.html`](./templates/inicio.html): bienvenida para estudiantes e instituciones; la ruta `/` conduce a los flujos principales.
- [`static/campus.css`](./static/campus.css) y [`static/campus.js`](./static/campus.js): estilo compartido, animaciones sutiles y transición de entrada a becas/intercambios.
- [`templates/solicitar_institucion.html`](./templates/solicitar_institucion.html): formulario de incorporación con carta de autorización PDF.
- [`templates/superadmin_solicitudes.html`](./templates/superadmin_solicitudes.html): bandeja privada para revisar y resolver solicitudes.
- [`templates/superadmin_login.html`](./templates/superadmin_login.html): acceso protegido del superadministrador.
- [`templates/404.html`](./templates/404.html): página de recurso no encontrado.
- [`templates/becas.html`](./templates/becas.html): formulario de filtros y tarjetas de resultados.
- [`templates/intercambios.html`](./templates/intercambios.html): filtros y resultados de intercambios con comparación de universidades y cupos restantes.
- [`templates/universidades.html`](./templates/universidades.html): directorio hondureño con conteo de convenios activos por institución.
- [`templates/detalle_oportunidad.html`](./templates/detalle_oportunidad.html): ficha de beca y galería/documentos.
- [`Script.sql`](./Script.sql): definición del esquema PostgreSQL, vistas, índices y reglas de integridad.
- [`Datos_becas.sql`](./Datos_becas.sql): datos de catálogo y ejemplos.

## Instalación y ejecución local

Desde la carpeta del proyecto, en PowerShell:

```powershell
python -m pip install -r requirements.txt
$env:DB_NAME = "becas_test"
$env:DB_USER = "postgres"
$env:DB_PASSWORD = "<tu contraseña local>"
$env:DB_HOST = "localhost"
$env:DB_PORT = "5432"
$env:SECRET_KEY = "<una clave aleatoria de desarrollo>"
$env:TURNSTILE_SITE_KEY = "<site key de Turnstile>"
$env:TURNSTILE_SECRET_KEY = "<secret key de Turnstile>"
$env:PUBLIC_BASE_URL = "http://127.0.0.1:5000"
$env:SMTP_HOST = "<servidor SMTP>"
$env:SMTP_PORT = "587"
$env:SMTP_USER = "<correo emisor>"
$env:SMTP_PASSWORD = "<contraseña de aplicación SMTP>"
python app.py
```

No escribas la contraseña en el repositorio ni la compartas. También se puede configurar `DATABASE_URL` en vez de las cinco variables `DB_*`.
El registro de estudiantes y administradores se rechaza si Turnstile no está configurado o no valida el token. Usa las claves oficiales de prueba del proveedor durante desarrollo; no desactives la verificación en el servidor.
La recuperación de contraseña envía enlaces de un solo uso por SMTP con STARTTLS. `SMTP_FROM` es opcional; si no se define, se usa `SMTP_USER`. En producción, configura `PUBLIC_BASE_URL` con HTTPS.

Antes de arrancar la app, la base debe tener el esquema y los datos de demostración. Para crear una base vacía, ejecutar [`Script.sql`](./Script.sql) y después [`Datos_becas.sql`](./Datos_becas.sql). **`Script.sql` borra y recrea tablas; no usarlo como migración de una base con información que se desea conservar.**

Para una base ya existente, revisa y ejecuta [`Migracion_seguridad_multimedia.sql`](./Migracion_seguridad_multimedia.sql) después de resolver cualquier institución con más de un administrador activo. Después, sincroniza el tamaño de archivos locales existentes:

```powershell
python actualizar_tamanos_multimedia.py
```

Aplica después [`Migracion_solicitudes_institucion.sql`](./Migracion_solicitudes_institucion.sql) para habilitar las solicitudes y el panel privado. Crea la primera cuenta desde PowerShell con:

```powershell
python crear_superadmin.py --correo responsable@ejemplo.edu
```

La herramienta solicita una contraseña de 12 a 128 caracteres sin mostrarla ni guardarla en texto plano. No compartas la contraseña en el código ni en el repositorio.

Finalmente, aplica [`Migracion_cierre_instituciones.sql`](./Migracion_cierre_instituciones.sql) y [`Migracion_recuperacion_contrasena.sql`](./Migracion_recuperacion_contrasena.sql), en ese orden, para habilitar el cierre institucional y la recuperación segura de contraseñas.

Para habilitar los documentos privados de estudiantes en una base existente, ejecuta [`Migracion_documentos_estudiante.sql`](./Migracion_documentos_estudiante.sql) después de que existan las tablas `estudiante` e `interaccion`, y luego [`Migracion_certificado_notas_postulacion.sql`](./Migracion_certificado_notas_postulacion.sql) para exigir un certificado al postular a becas. El esquema de una base nueva ya incluye ambas reglas en `Script.sql`.

Para emitir una invitación administrativa desde una consola autorizada:

```powershell
python manage_invitaciones.py --institucion 1 --correo representante@universidad.edu.hn
```

Entrega el código impreso solo al contacto institucional verificado. El código vence en 7 días por defecto, queda guardado como hash y solo se puede usar una vez. Para transferir la cuenta, desactiva primero al administrador actual en PostgreSQL; el siguiente registro autorizado recibirá sus oportunidades.

Las rutas de consulta son `http://127.0.0.1:5000/becas`, `http://127.0.0.1:5000/intercambios` y `http://127.0.0.1:5000/universidades`. Los enlaces de las plantillas usan `url_for()` en vez de rutas escritas manualmente.

## Dependencias

[`requirements.txt`](./requirements.txt) es el archivo estándar para instalar las dependencias de Python. `requerimientos.txt` se conserva como copia en español.
