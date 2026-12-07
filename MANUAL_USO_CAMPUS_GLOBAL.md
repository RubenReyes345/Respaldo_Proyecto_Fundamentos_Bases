# Manual de uso y puesta en marcha de Campus Global

Esta guía es para los integrantes que necesitan instalar el proyecto, conectarlo a PostgreSQL y probar los flujos principales. Los cambios de esquema y las decisiones técnicas se documentan en `README_BASE_DE_DATOS.md`, `README_CAMBIOS_BASE_DE_DATOS.md` y `README_PANEL_ADMIN.md`.

## 1. Requisitos

- Python 3 instalado y disponible como `python` en PowerShell.
- PostgreSQL instalado y en ejecución; pgAdmin es opcional.
- Git para obtener cambios del repositorio.
- Acceso a las claves de Cloudflare Turnstile de desarrollo para probar registros y solicitudes.
- Un servidor SMTP configurado solo si se probará el envío de recuperación de contraseña.

## 2. Obtener el proyecto e instalar dependencias

Abre PowerShell en la carpeta del proyecto. Si aún no tienes una copia:

```powershell
git clone <URL_DEL_REPOSITORIO>
Set-Location .\Proyecto-baededatos
```

Si ya tienes el repositorio, guarda tus cambios propios antes de actualizar:

```powershell
git pull
```

Crea un entorno virtual e instala las dependencias:

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
```

Si PowerShell bloquea la activación del entorno virtual, puedes ejecutar los comandos con `.\.venv\Scripts\python.exe` sin cambiar la política de ejecución.

## 3. Preparar PostgreSQL

En pgAdmin o con `psql`, crea una base de datos vacía para desarrollo y un usuario que tenga permiso para crear tablas y ejecutar los scripts. No uses una base compartida con datos que deban conservarse para las pruebas.

Para una instalación nueva, ejecuta en esa base, en este orden:

1. `Script.sql`
2. `Datos_becas.sql`

**`Script.sql` elimina y vuelve a crear las tablas. No lo ejecutes sobre una base existente que tenga datos que quieras conservar.**

Si ya ejecutaste una versión anterior de `Script.sql` y `Datos_becas.sql` falla con `record "new" has no field "id_estado"`, no reinicies la base: ejecuta `Migracion_validar_detalle_oportunidad.sql` en esa misma base y vuelve a ejecutar `Datos_becas.sql`.

Si estás conectando una base existente, no vuelvas a ejecutar `Script.sql`. Verifica qué migraciones ya se aplicaron y sigue las instrucciones de `README_CAMBIOS_BASE_DE_DATOS.md`; no repitas una migración que ya esté aplicada.

## 4. Configurar variables locales

La aplicación lee un archivo `.env` local mediante `python-dotenv`. Crea ese archivo en la carpeta del proyecto, no lo subas a Git ni compartas sus valores. Configura los datos propios de tu máquina:

```dotenv
DB_NAME=nombre_de_tu_base
DB_USER=tu_usuario_postgres
DB_PASSWORD=tu_contrasena_local
DB_HOST=localhost
DB_PORT=5432
SECRET_KEY=una_clave_aleatoria_larga
TURNSTILE_SITE_KEY=clave_publica_de_desarrollo
TURNSTILE_SECRET_KEY=clave_secreta_de_desarrollo
PUBLIC_BASE_URL=http://127.0.0.1:5000
```

`DATABASE_URL` puede usarse en lugar de las variables `DB_NAME`, `DB_USER`, `DB_PASSWORD`, `DB_HOST` y `DB_PORT`. Para probar recuperación de contraseña, añade `SMTP_HOST`, `SMTP_PORT`, `SMTP_USER` y `SMTP_PASSWORD`; `SMTP_FROM` es opcional. Nunca pegues credenciales en el chat, documentación, código o commits. En producción, usa `APP_ENV=production`, una `SECRET_KEY` privada, HTTPS y `PUBLIC_BASE_URL` con la dirección pública.

Turnstile debe estar configurado para que funcionen los registros y las solicitudes de incorporación institucional. Usa las claves oficiales de prueba del proveedor durante desarrollo; no elimines ni desactives la validación del servidor.

## 5. Iniciar y verificar la aplicación

Con PostgreSQL iniciado, desde la carpeta que contiene `app.py`:

```powershell
python app.py
```

Abre <http://127.0.0.1:5000>. Al terminar, detén el servidor en PowerShell con `Ctrl+C`.

Para ejecutar las pruebas:

```powershell
python -m unittest discover -s tests
```

## 6. Flujos disponibles

### Visitantes

- **Inicio (`/`)**: portada y accesos a los flujos del sistema.
- **Becas (`/becas`)**: consultar y filtrar oportunidades.
- **Intercambios (`/intercambios`)**: consultar convenios vigentes y cupos disponibles.
- **Universidades (`/universidades`)**: explorar instituciones y convenios.
- **Detalle de oportunidad**: abrir una tarjeta para ver requisitos y multimedia.

### Estudiantes

1. Entra por **Soy estudiante**, completa el registro y confirma la verificación Turnstile.
2. Inicia sesión para abrir **Mi panel**.
3. Explora las oportunidades y usa las acciones de favorito o postulación disponibles.
4. Puedes subir documentos opcionales al registrarte o después, desde la pestaña **Mis documentos** del panel. Organízalos en documentos personales/académicos, certificados/cartas o currículum/otros. Se aceptan PDF, JPG/JPEG y PNG; el máximo es 10 MB por archivo y 50 MB en total por estudiante.
5. Para postularte a una beca, primero sube tu certificado de notas en **Mi panel → Mis documentos → Certificados y cartas**. Luego selecciónalo como obligatorio en el detalle de la beca. Puedes seleccionar otros documentos opcionales; solo los que adjuntes estarán disponibles para la institución responsable y los demás seguirán privados. Los intercambios no requieren este certificado.
6. PostgreSQL valida los requisitos académicos, la universidad de origen y los cupos al postular; no se deben modificar los cupos manualmente.
7. Si olvidas tu contraseña, solicita recuperación desde el acceso. El enlace se envía al correo de la cuenta cuando SMTP está configurado; no se envía al correo del administrador del sistema.

### Administradores de instituciones

1. El registro requiere un código de invitación vigente ligado al correo autorizado. El superadministrador o responsable autorizado debe generar y entregar ese código.
2. Entra por **Represento institución**, inicia sesión y abre el panel.
3. Publica y administra las oportunidades de la institución. Las instituciones hondureñas publican intercambios al exterior; las instituciones de otros países publican becas.
4. En becas, intercambios y postulaciones, usa las acciones de pantalla. Los videos se agregan como enlaces de YouTube; no se cargan como archivos.
5. Desde el panel puedes revisar postulaciones y solicitar el cierre institucional. Solo el superadministrador resuelve la solicitud de cierre.

### Solicitudes de nuevas instituciones y superadministración

1. Un representante puede enviar una solicitud de incorporación desde el acceso institucional. Debe proporcionar la información oficial y una carta de autorización PDF; enviar una solicitud no crea una cuenta ni habilita automáticamente la institución.
2. El superadministrador inicia sesión en su acceso privado y revisa las solicitudes. Las decisiones requieren verificación y quedan auditadas.
3. Al aprobarse, el sistema emite una invitación de un solo uso para el contacto verificado; el representante la usa para registrar la cuenta institucional.
4. La primera cuenta de superadministrador se crea desde una consola autorizada con `python crear_superadmin.py --correo responsable@ejemplo.edu`.

## 7. Archivos y buenas prácticas

- Los archivos de imagen/PDF y enlaces de video se administran desde el panel institucional; se aplican límites de tamaño y cantidad.
- Los documentos personales de estudiantes se guardan de forma privada y solo se consultan desde una postulación autorizada; no los copies a carpetas públicas ni compartas sus enlaces.
- Los documentos de solicitudes institucionales son privados y no deben copiarse a carpetas públicas.
- No subas `.env`, contraseñas, códigos de invitación ni documentos privados al repositorio.
- No ejecutes scripts SQL de reinicio o migraciones sin confirmar primero el estado de la base y respaldar los datos.
- Para habilitar la biblioteca de documentos en una base que ya existe, aplica `Migracion_documentos_estudiante.sql` una sola vez.
- Después, aplica `Migracion_certificado_notas_postulacion.sql` para exigir certificados en las nuevas postulaciones a becas.
- Si una pantalla muestra un error de base de datos, revisa que PostgreSQL esté activo, que las variables de conexión apunten a la base correcta y que el esquema y los datos estén instalados.
