# Preparación del piloto de Safe

El entorno actual de Render y Vercel usa planes gratuitos para pruebas. La base de Render vence el 28 de diciembre de 2026. Antes del cierre, el equipo decide qué datos conservar, dónde guardarlos y quién puede recuperarlos. [Vencimiento y límites del plan gratuito](https://render.com/docs/free#free-postgres).

## Accesos del equipo

- En el tablero, **Accesos del equipo → Nuevo acceso** permite dar una cuenta individual con Google o correo y contraseña. Asigna **Equipo clínico**, **Investigación** o **Administración** según la función. Usa la cuenta administradora existente para dar de alta al personal que el equipo designe.
- Los participantes solicitan el acceso desde Android. En **Solicitudes**, el equipo registra el consentimiento antes de aprobar. Las cuentas personales conservan acceso a sus funciones en Android hasta que obtengan acceso al estudio.
- Render guarda `JWT_SECRET`, `IDENTITY_HMAC_KEY` e `IDENTITY_ENCRYPTION_KEY` como variables protegidas. Safe exige valores válidos y distintos en los entornos desplegados. Custodia las claves de identidad en un gestor aprobado por el equipo. Las copias antiguas necesitan las claves de identidad vigentes al generarlas.
- Los accesos con contraseña tienen un máximo inicial de cinco intentos por cuenta y tipo de acceso cada quince minutos. Los accesos con Google y contraseña también tienen un máximo de 60 solicitudes por origen y ruta cada cinco minutos. El registro personal y de dispositivos tiene un máximo de 15 por origen y ruta en cinco minutos. Estos límites se pueden ajustar con las variables `AUTH_*_ATTEMPTS` y `AUTH_*_WINDOW_SECONDS`.

## Exportación y restauración

Render no genera respaldos administrados para la base gratuita. Para exportar antes del cierre, usa una máquina con acceso autorizado a la base, PostgreSQL cliente de la misma versión principal y [age](https://github.com/FiloSottile/age). Conserva la red privada y usa el medio de acceso que apruebe el responsable de la base. [Exportación con pg_dump](https://render.com/docs/postgresql-backups#exporting-with-pg_dump).

1. El responsable del respaldo prepara una clave age y guarda su parte privada en el almacén de secretos del equipo. Configura `AGE_RECIPIENT` con la parte pública y utiliza `PGHOST`, `PGPORT`, `PGDATABASE`, `PGUSER` y `PGPASSFILE` para el origen. Si el origen exige TLS, configura `PGSSLMODE=require`.
2. Desde `Backend`, ejecuta `bash scripts/backup_db.sh /ruta/segura/safe-AAAA-MM-DD.dump.age`. El comando guarda el archivo cifrado y excluye los contadores temporales de autenticación.
3. Para probar una recuperación, apunta las variables `PG*` a una base vacía aislada. Prepara los roles de PostgreSQL referenciados por el origen, incluidos `gsti_api` y `gsti_analyst` si corresponde. Configura `AGE_IDENTITY_FILE` con la ruta de la clave privada y ejecuta `bash scripts/restore_db.sh /ruta/segura/safe-AAAA-MM-DD.dump.age`. Comprueba la revisión de Alembic, el acceso con el rol de la API y el descifrado de una identidad de prueba con las claves custodiadas.
4. Guarda únicamente el archivo cifrado en el destino aprobado. Define quién puede consultarlo, cuánto tiempo debe conservarse y cuándo se elimina.

## Decisiones para la reunión del estudio

| Decisión | Propuesta inicial | Qué debe aprobar el equipo |
| --- | --- | --- |
| Cuestionarios | Usar los check-ins EMA que ya se pueden programar por participante. | Qué instrumentos adicionales asignar, a quién y en qué fechas. |
| Métricas | Usar pasos, pulso y sueño que ya recoge Android. | Indicadores adicionales, su finalidad y el consentimiento correspondiente. |
| Modelo | Ejecutarlo con datos de prueba mientras se valida el protocolo. | Versión del modelo, frecuencia, criterios de validación y responsable de revisar las alertas. |

En el ensayo previo, verifica con datos ficticios el acceso por rol, la aprobación de una solicitud, el envío manual y automático desde un teléfono y la recuperación de la base. Registra los responsables y la fecha de cierre en la reunión.
