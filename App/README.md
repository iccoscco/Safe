# Safe (Android)

Aplicación móvil en Kotlin y Jetpack Compose para el participante del estudio GSTI. Se integra con el backend de `gsti_back_datos` mediante `/api/v1`.

## Estructura MVC

- `model/`: contratos y cliente de la API, reglas de disponibilidad EMA y sesión cifrada.
- `controller/GstiController.kt`: estado de pantalla, navegación y coordinación de operaciones.
- `ui/GstiView.kt`: pantallas Compose y controles visuales; recibe el estado y envía acciones al controlador.
- `MainActivity.kt`: crea el controlador y monta la vista.

## Implementado

- Registro personal desde la app con correo y contraseña, o acceso directo con Google. El backend registra el dispositivo del estudio cuando entra un participante autorizado.
- Las cuentas personales pueden solicitar participar desde **Inicio** o **Perfil** y consultar la decisión. El equipo revisa la solicitud en **Solicitudes**, registra la versión del consentimiento y aprueba el acceso.
- Token de dispositivo cifrado mediante Android Keystore; los datos de la aplicación quedan fuera del respaldo automático.
- Comprobación de sesión, consulta de avisos EMA y recordatorios opcionales que abren el check-in correspondiente (`GET /devices/me`, `GET /ema/prompts`).
- Check-in EMA_DAILY con los cuatro ítems del catálogo (0–10), vinculado a un aviso o enviado en contexto `ema` sin aviso.
- Envío idempotente de respuestas: el cuerpo queda cifrado localmente hasta recibir confirmación, y puede reintentarse con el mismo `client_response_id`.
- Pantalla de apoyo cuando el backend devuelve `support_resources: true`, accesible también desde el inicio.
- Pantalla «Qué incluye el estudio» alimentada por los catálogos reales (`GET /catalog/instruments` y `GET /catalog/metrics`). Distingue capacidades del backend de funciones disponibles en el teléfono.
- PHQ-9 y GAD-7 en español con respuestas 0–3; UCLA-3 con tres respuestas 1–3; MSPSS con doce respuestas 1–7; y SUS en español con diez respuestas 1–5. Los cinco se envían como `adhoc` con idempotencia. No se muestran resultados o diagnósticos. Si el ítem 9 del PHQ-9 es positivo, se muestran recursos de ayuda de inmediato, incluso sin red. SUS evalúa la usabilidad de la app, no la salud.
- Cada instrumento que el backend enumera pero que aún no está listo muestra en el catálogo el motivo concreto: derechos de reproducción, texto faltante o protocolo clínico pendiente. No aparece un botón que permita enviar una escala incompleta.
- Sincronización voluntaria con Health Connect, manual o automática cuando el participante la activa y Android la admite. Lee pasos y pulso por bloque de 30 minutos y duración de la última noche completa. Solo envía valores existentes y guarda cifrado el lote pendiente para reintentarlo con el mismo `batch_id`.
- Interfaz Compose de superficies translúcidas, bordes luminosos y botones con relieve suave.

## Ejecutar

1. Levanta el backend.
2. Abre este proyecto en Android Studio y ejecuta la variante `debug` en un emulador.
3. Pulsa **Crear cuenta** y elige un correo y una contraseña de al menos 12 caracteres, o usa **Acceder con Google**. En `debug`, `http://10.0.2.2:8000` apunta al backend del equipo anfitrión desde el emulador.
4. En un teléfono físico o compilación de producción, define `SAFE_API_BASE_URL=https://safe.example.org` como propiedad Gradle o pasa `-PSAFE_API_BASE_URL=https://safe.example.org` al compilar.
5. En una cuenta del estudio, activa **Recordatorios de check-in** desde **Perfil** y concede permiso de notificaciones. Solo se muestran avisos vigentes que el servidor haya programado.
6. Para sincronizar datos de salud, abre **Datos de salud** y toca **Autorizar y sincronizar**. Si Health Connect admite lectura en segundo plano, activa **Sincronización automática** y concede ese permiso adicional.

Los recordatorios consultan los avisos con conexión y Android puede retrasarlos según las restricciones del dispositivo. La sincronización automática programa intentos cada 12 horas con conexión. Ambas funciones se pausan al cerrar la sesión del estudio y se pueden desactivar desde la app.

La compilación `debug` y las pruebas unitarias terminaron correctamente. La integración local ya se probó con una instancia de la API: se vinculó un dispositivo y se envió una respuesta EMA. Los catálogos del servidor responden con 12 instrumentos y 8 métricas. La navegación de PHQ-9 y Health Connect se comprobó en el emulador; no se otorgaron permisos de salud ni se enviaron datos reales durante esa prueba. UCLA-3, MSPSS y SUS cuentan con pruebas de número de ítems y rango, pero aún no con una prueba de envío de extremo a extremo.

## Fuentes de los cuestionarios

- PHQ-9 español (US): https://www.phqscreeners.com/images/sites/g/files/g10060481/f/201412/PHQ9_Spanish%20for%20the%20USA.pdf
- GAD-7 español (US): https://www.phqscreeners.com/images/sites/g/files/g10060481/f/201412/GAD7_Spanish%20for%20the%20USA.pdf
- UCLA-3: estructura de tres ítems y respuestas de tres niveles según la guía del Health and Retirement Study: https://hrsonline.isr.umich.edu/sitedocs/userg/HRS2006LBQscale.pdf ; redacción española de las preguntas contrastada con la encuesta MEPS/AHRQ: https://meps.ahrq.gov/survey_comp/hc_survey/paper_quest/2024/2024_PSAQ_SP.shtml . Antes del piloto, el equipo de investigación debe aprobar esta combinación de redacción y opciones de respuesta.
- MSPSS: Zimet GD, Dahlem NW, Zimet SG y Farley GK. *The Multidimensional Scale of Perceived Social Support*. Journal of Personality Assessment. 1988;52:30–41. El autor declara libre su uso con atribución: https://gzimet.wixsite.com/mspss . Se contrastó una redacción española de 12 ítems con un formulario del repositorio de la Universidad Privada San Juan Bautista que usa la escala 1–7: https://repositorio.upsjb.edu.pe/backend/api/core/bitstreams/1dd51b23-a2a2-4c0b-9e0d-3704f2c431e2/content . La redacción incorporada es una versión de trabajo; no se afirma que sea la versión validada para la población GSTI. Requiere aprobación metodológica antes de un piloto.
- SUS: Sevilla-González MDR, Moreno Loaeza L, Lázaro-Carrera LS, Bourguet Ramírez B, Vázquez Rodríguez A, Peralta-Pedrero ML y Almeda-Valdés P. *Spanish Version of the System Usability Scale for the Assessment of Electronic Tools: Development and Validation*. JMIR Human Factors. 2020;7(4):e21161. Cuestionario en el apéndice 2 de https://humanfactors.jmir.org/2020/4/e21161/ . © Autores, disponible bajo Creative Commons Attribution 4.0: https://creativecommons.org/licenses/by/4.0/ . La app muestra la atribución junto al formulario.

Los formularios PHQ-9 y GAD-7 citados indican que no se requiere permiso para reproducirlos. El equipo clínico debe aprobar que las variantes de español, los contextos de aplicación y las frecuencias sean adecuados para el protocolo local antes de un piloto con personas.

## Pendiente para el piloto

- Acordar la política de sincronización a largo plazo y verificar Health Connect con teléfonos o relojes y registros reales.
- Indicadores `app_use` y `at_home`. El segundo requiere un protocolo de consentimiento y una inferencia local de domicilio; no se recopilan coordenadas sin definirlo.
- Las escalas adicionales requieren definir la versión, los derechos de uso y el protocolo del estudio. Los cuatro cuestionarios habilitados se enumeran más abajo.
- Asignación de cuestionarios por participante. El backend programa los avisos EMA y recibe los demás cuestionarios en modalidad `adhoc`.
- Pruebas integradas con backend desplegado, red HTTPS y dispositivos reales.

## Integración con GSTI_TIF_App · 2026-11-01

Backend de referencia: `../Backend` (`C:/Users/User/Documents/GitHub/Safe/Backend`), API local en `http://localhost:8000` (en Android Emulator, `http://10.0.2.2:8000`).

Safe consume `/catalog/questionnaires` y su detalle para PHQ-9, GAD-7, ULS-6 y C-SSRS. Respeta las opciones explícitas, el `backend_item`, las dependencias y los subítems; los ítems descartados por salto no se envían. PHQ-9 y GAD-7 incluyen impacto funcional opcional y condicional. Se conserva una copia cifrada del contenido para su consulta sin conexión. UCLA-3, MSPSS y SUS siguen disponibles localmente y son aceptados por la API. Esta sección actualiza las descripciones previas del README sobre la disponibilidad de C-SSRS y ULS-6.

Se verificaron registro real, consultas de catálogos y sesión, respuestas Android para C-SSRS/PHQ-9/ULS-6/EMA, estado delivered, persistencia/reintento sin conexión, y recepción idempotente de formularios y sensores sintéticos. `assembleDebug`, las 3 pruebas unitarias y las 7 pruebas instrumentadas terminaron correctamente. La colección desde un reloj/dispositivo con datos reales sigue pendiente.

En esa etapa el chat era una demostración visual y quedaban pendientes las notificaciones EMA y la captura en segundo plano. Los endpoints de personal, alertas y analítica corresponden al tablero web.

## Ubicación del proyecto Android · 2026-11-02

Abre esta carpeta directamente en Android Studio: `C:/Users/User/Documents/GitHub/Safe/App`. `settings.gradle.kts` define el proyecto `Safe` y solo incluye el módulo `:app`. La carpeta anidada `gsti_back_datos` es una copia anterior y no participa en la compilación Android; el backend activo del repositorio está en `../Backend`.

El SDK se configura en `local.properties` (archivo local ignorado por Git). Mover el proyecto no cambia la URL del backend: en el emulador se utiliza `http://10.0.2.2:8000`.

## Cuestionarios habilitados actualmente

La app muestra únicamente PHQ-9, GAD-7, ULS-6 y C-SSRS, en ese orden, consumiendo el texto y las opciones de `/api/v1/catalog/questionnaires`. Los demás instrumentos quedan fuera del listado de la app, incluso de su sección de pendientes. Este apartado reemplaza las listas anteriores del README.

Con una sesión iniciada, sin conexión se utiliza la copia cifrada de los cuatro formularios ya descargados. El check-in EMA diario es una función independiente.

## Acceso con Google

1. En el proyecto de Google Auth Platform que contiene el cliente web usado en `GOOGLE_CLIENT_ID`, crea también un cliente OAuth de tipo **Android** con el paquete `com.example.appgestin` y el SHA-1 de la firma instalada. En Windows, usa `gradlew.bat :app:signingReport` para consultar la firma debug. Para una app firmada con Play App Signing, registra la huella de firma de la app distribuida.
2. Usa un emulador con Google Play Services o un teléfono compatible. Si la pantalla de consentimiento está en modo de prueba y Google exige acceso de prueba, agrega allí la cuenta que probará la app.
3. Selecciona **Acceder con Google** en Android. El primer acceso puede crear la cuenta personal. La app toma el ID del cliente web de `/api/v1/auth/options`. [Guía de Credential Manager](https://developer.android.com/identity/sign-in/credential-manager-siwg-implementation).

## Perfil y sesión

Las cuentas personales permiten acceder a recursos de apoyo y completar el check-in y los cuestionarios como ejercicios de reflexión. Las respuestas personales se descartan al finalizar. Después de que el equipo aprueba una solicitud, la persona vuelve a iniciar sesión con la misma cuenta y el mismo método de acceso para usar **Datos de salud**. El equipo también puede habilitar el acceso directamente desde la ficha de un participante.

El perfil se guarda cifrado en el teléfono por cuenta personal, con la foto en el almacenamiento privado. Por seguridad, las cuentas personales de correo y Google se identifican mediante sus propias credenciales. Cerrar sesión vuelve al formulario y conserva los envíos pendientes del estudio para el participante que los originó.
