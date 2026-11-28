# Safe · Tablero web

Frontend React/Vite conectado con la API FastAPI de `../Backend`. Muestra datos del servidor y errores de conexión; no utiliza resultados de demostración como reemplazo.

## Ejecución local

Con el backend y PostgreSQL encendidos en Docker, desde esta carpeta:

```powershell
npm install
npm run dev
```

Abre http://localhost:5173. El proxy de Vite reenvía `/api` y `/ws` a `127.0.0.1:8000`.

Las cuentas con contraseña ingresan con su correo de personal. El alias `admin` corresponde a `admin@example.org` si esa cuenta ya existe en la base de datos.

### Acceso con Google

1. En Google Auth Platform, configura la audiencia del proyecto y crea un cliente OAuth de tipo **Aplicación web**. Agrega `http://localhost` y `http://localhost:5173` como orígenes JavaScript autorizados. Para un despliegue agrega también el origen HTTPS del tablero. Deja vacías las URI de redirección para el flujo con ventana emergente. [Google Auth Platform](https://console.cloud.google.com/auth/clients)
2. Añade `GOOGLE_CLIENT_ID` al archivo `Backend/.env` con el ID del cliente web. Desde `Backend`, ejecuta `docker compose up -d --build api`.
3. Autoriza el correo de Gmail o de Google Workspace que administrará el tablero. Usa este comando desde `Backend` en una base nueva.

   ```sh
   docker compose exec api python -m scripts.create_admin --google --email tu-correo@gmail.com --name "Administrador Safe"
   ```

4. Abre el tablero y selecciona **Iniciar sesión con Google**. El correo debe coincidir con una cuenta activa de personal en PostgreSQL. En el primer acceso se guarda el identificador de Google. Los siguientes accesos validan ese identificador y el correo autorizado. [Tablero local](http://localhost:5173)

Las cuentas existentes pueden usar el formulario de correo y contraseña o el botón de Google que aparece debajo. El acceso con Google usa la cuenta que corresponde al correo autorizado. Para producción, el servidor web debe permitir la biblioteca de Google Identity Services y su ventana emergente si aplica una política de seguridad de contenido o de apertura de ventanas. [Configuración oficial de Google](https://developers.google.com/identity/gsi/web/guides/get-google-api-clientid).

El JWT se conserva en memoria y se elimina al cerrar sesión, recargar la página o vencer. La API decide los permisos: administración, equipo clínico e investigación. Las cuentas de servicio no acceden al tablero.

## Funciones conectadas

- Participantes: listado, búsqueda, filtro por prioridad de alertas activas, CSV, resumen, adherencia EMA y dispositivos.
- Evaluaciones: únicamente PHQ-9 (`PHQ9`), GAD-7 (`GAD7`), ULS-6 (`ULS6`) y C-SSRS (`CSSRS_SCREEN`), leídas de `/api/v1/catalog/questionnaires/{code}` con sus opciones y condiciones. La ficha filtra resultados a estos cuatro instrumentos.
- Administración/investigación: registro de participantes, configuración del acceso a Android, revocación de dispositivos y programación o cancelación de avisos EMA desde la ficha. El calendario está disponible para consulta del equipo clínico. Para el acceso al estudio con contraseña, asigna una contraseña de Safe de al menos 12 caracteres.
- Administración/equipo clínico: historial de alertas paginado con filtros por estado y prioridad, inicio de revisión, resolución, historial de predicciones y consultas auditadas de contacto y respuestas por ítem.
- Administración: listado y creación de cuentas de personal, retiro de participantes e historial de auditoría paginado.
- Métricas de latencia y eventos por WebSocket autenticado. Los datos se actualizan también cada minuto.

El tablero calcula la prioridad a partir del resumen de todas las alertas activas del servidor. Las alertas y predicciones son información para revisión profesional. Los puntajes y valores por ítem se muestran tal como los devuelve el backend.

## Límites actuales de la API

El canal en vivo muestra eventos desde que se abre la sesión. La auditoría consulta las operaciones persistidas del servidor. **Evaluaciones** permite consultar el catálogo. Los participantes responden los cuestionarios desde Android.

## Configuración y verificación

`.env.example` documenta `VITE_API_BASE_URL` y `VITE_WS_URL` para otro servidor. En producción, configura un proxy HTTPS para `/api` y `/ws` o define esas variables antes de compilar y permite el origen web en el CORS del backend. El proxy de Vite se aplica solo al desarrollo.

```powershell
npm test
npm run build
```

Las pruebas del frontend cubren el filtro de instrumentos, prioridades por alertas, permisos de rol, protección CSV y errores del cliente HTTP. Las pruebas del backend verifican paginación y permisos, programación y cancelación EMA, lectura auditada de ítems, predicciones y listado de cuentas.
