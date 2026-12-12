# Guion de la sustentación oral (15–20 min)

Fecha: 16/12/2026. Peso: **30 %** de la nota. Rúbrica del §9.2: dominio del tema (8), demo en
vivo (5), arquitectura (5), metodología (5), participación de todos los integrantes (3) y
respuestas a preguntas (4).

Material: AFA abierta con el **caso sintético**, el informe de ejemplo HTML y PDF, la terminal
con el venv activado y el teléfono de prueba (opcional, sin mostrar datos personales). Si el
proyecto es de dos personas, hay que repartir las secciones para que hablen los dos.

## Estructura

| Tiempo | Bloque (criterio) | Contenido clave |
|---|---|---|
| 0:00–1:30 | Introducción | Problema forense, objetivo de AFA y alcance del Tema 5: dispositivo, contactos, SMS, llamadas, apps y sistema. |
| 1:30–5:00 | **Dominio del tema** (8) | Tipos de adquisición: lógica, sistema de archivos y física. Qué permite ADB sin root: `getprop`, `pm`, `dumpsys`, `settings` y *content providers*. Artefactos Android y dónde viven (`contacts2.db`, `calllog.db`, `mmssms.db` en `/data/data`). Restricciones del sistema: sandbox de apps, SELinux, fabricantes y Google Messages/RCS. Principios forenses: integridad, custodia, reproducibilidad y no alteración. |
| 5:00–8:00 | **Arquitectura** (5) | Diagrama de capas: la UI separada del motor, el CLI con el mismo motor, los adaptadores de herramientas, los parsers independientes, el motor de reglas declarativo y SQLite por caso con tablas *append-only*. Seguir el recorrido de un dato: comando ADB → `raw/` → hash → parser → `artifact_records` → regla → hallazgo → informe. |
| 8:00–10:30 | **Metodología** (5) | Las seis etapas del §5 aplicadas en orden. Hash antes de analizar y reverificación antes del informe. Lista blanca de comandos. `raw/` en solo lectura. Hecho, inferencia y sospecha. Documentación de limitaciones. Pruebas: 231 automáticas, cobertura del 95 %, CI en Windows y Linux, y casos de robustez. |
| 10:30–16:00 | **Demo en vivo** (5) | 1) Crear un caso. 2) Dispositivos: identificar el teléfono, mostrando solo marca y modelo. 3) Abrir el caso sintético: Evidencias e Integridad (Verificar ahora). 4) Análisis, Dashboard y Llamadas (perdidas). 5) Hallazgos: uno de cada certeza con su evidencia de soporte. 6) Línea temporal. 7) Cadena de custodia (Verificar cadena). 8) Informes: generar el PDF y recorrer las 10 secciones. |
| 16:00–17:00 | Valor agregado y cierre | Qué aporta AFA frente a ejecutar ADB, AndroidQF o ALEAPP a mano. Limitaciones y trabajo futuro: adquisición física, más artefactos (WhatsApp con root), firma del informe. |
| 17:00–20:00 | **Preguntas** (4) | Ver abajo. |

**Plan B para la demo:** si el teléfono no conecta, se usa todo el caso sintético. Si falla la
interfaz, se ejecuta `afa-cli` y se abre el informe ya generado.

## 20 preguntas probables y respuestas breves

1. **¿Qué diferencia hay entre adquisición lógica, de sistema de archivos y física?**
   La lógica obtiene lo que el sistema expone por APIs o ADB, sin datos borrados. La de sistema
   de archivos copia archivos (`/data`) y normalmente requiere root. La física copia bit a bit
   la memoria, incluido el espacio no asignado. AFA hace una adquisición lógica en vivo.

2. **¿Por qué adquisición lógica y no física?**
   Porque no requiere root ni desbloquear el bootloader, procedimientos que modifican el
   dispositivo y pueden borrar datos. Es reproducible con cualquier teléfono con depuración
   USB. El coste es que se pierde lo eliminado y las bases privadas, y eso se documenta.

3. **¿Qué pasa sin root?**
   No se accede a `/data/data`, así que no hay bases privadas de apps (WhatsApp, Google
   Messages) ni datos borrados. Los contactos, SMS y llamadas se obtienen por
   `content query`, con lo que el proveedor exponga. AFA lo indica en la sección de
   limitaciones.

4. **¿Por qué SHA-256 y además MD5 y SHA-1?**
   SHA-256 es la referencia: no se conocen colisiones prácticas. MD5 y SHA-1 están rotos frente
   a colisiones, pero el enunciado los menciona y muchos laboratorios los usan para cotejar,
   así que se calculan como información complementaria. La integridad se decide con SHA-256.

5. **¿Cómo garantizas que no modificas la evidencia?**
   En el teléfono, una lista blanca de comandos ADB de solo lectura, sin `install`, `rm` ni
   `settings put`. En el equipo, `raw/` en solo lectura, las bases SQLite abiertas en modo
   `ro&immutable` (sin `-wal`), el trabajo sobre copias y la reverificación de hashes antes de
   parsear y antes de cada informe.

6. **¿Qué es la cadena de custodia encadenada por hash?**
   Cada evento guarda `entry_hash = SHA-256(prev_hash + JSON canónico del evento)`. Si se
   modifica, borra o reordena un evento, la cadena se rompe desde ese punto, y AFA indica en
   qué evento. Además, unos triggers SQLite impiden UPDATE y DELETE.

7. **¿Diferencia entre hecho, inferencia y sospecha?**
   Hecho: se lee literalmente en la evidencia (un permiso concedido, un instalador). Inferencia:
   se deduce (un número desconocido identificado por sus últimos dígitos, la hora local con
   zona supuesta). Sospecha: un patrón asociado a abuso que debe valorar el perito (un enlace
   acortado en un SMS). Cada hallazgo y cada registro lleva su certeza.

8. **¿Por qué solo aparecen SMS recibidos en el teléfono real?**
   La app predeterminada es Google Messages. Los enviados, y sobre todo los chats RCS, no se
   escriben en `content://sms`, sino en su base privada. Se comprobó consultando todas las URI
   (`sent`, `outbox`, `mms`). Es una limitación del dispositivo, no de AFA, y una regla la
   informa.

9. **¿Qué papel tiene AndroidQF?**
   Es una adquisición alternativa reconocida (proyecto MVT). AFA la orquesta módulo a módulo
   porque la 1.8.3 no tiene modo desatendido, valida su `hashes.csv` y parsea sus salidas.

10. **¿Y ALEAPP?**
    Interpreta extracciones de sistema de archivos, que normalmente requieren root. AFA lo
    ejecuta como proceso externo en su propio entorno (modalidad B) e importa sus TSV con un
    parser propio.

11. **¿Cuál es el valor agregado frente a usar ADB directamente?**
    La gestión del caso, la custodia encadenada, la integridad automática, los parsers trazables
    con normalización, los cruces, las 15 reglas con certeza y severidad, la línea temporal, el
    informe de 10 secciones y el traslado verificado.

12. **¿Cómo se identifica el dispositivo?**
    Con `getprop` (marca, modelo, serie y versión de Android), `settings` (nombre), `df`
    (almacenamiento) y `pm list packages` (apps), además de la fecha del dispositivo y la del
    equipo para medir el desfase.

13. **¿Cómo manejas las fechas y las zonas horarias?**
    Todo se guarda en UTC (ISO-8601 con `Z`). La hora local se calcula con la zona de
    `persist.sys.timezone`. Si se supone, la certeza baja a inferencia.

14. **¿Qué ocurre si se desconecta el teléfono a mitad?**
    Los pasos restantes se registran como `ACQUISITION_LIMITATION`. Lo obtenido se sella y se
    verifica, y la aplicación no se cierra. Hay una prueba automática que lo comprueba.

15. **¿Qué ocurre si alguien altera un archivo de evidencia?**
    La verificación da FAILED, el parseo se bloquea y el informe se genera con una advertencia
    destacada en la sección de integridad.

16. **¿Cómo se relacionan contactos y llamadas si los números tienen formatos distintos?**
    Se normalizan y se comparan por los últimos 9 dígitos (configurable). Como es una
    aproximación, el resultado se marca como inferencia.

17. **¿Cómo detectas apps sospechosas?**
    Por el instalador distinto de Play Store, los permisos sensibles concedidos (SMS, registro
    de llamadas, ubicación, micrófono), un servicio de accesibilidad activo y las instalaciones
    recientes. No implica malicia: la valoración es del perito.

18. **¿Dónde se guardan las evidencias y por qué no en el repositorio?**
    En `AFA_CASES_DIR`, fuera de Git. AFA se niega a crear casos dentro de un repositorio. Así
    se evita publicar datos personales y se protege la cadena de custodia.

19. **¿Cómo aseguraste la calidad del software?**
    231 pruebas con pytest sobre fixtures sintéticos y 2 pruebas con dispositivo real, cobertura
    del 95 %, Ruff, Mypy en modo estricto y CI en Windows y Ubuntu.

20. **¿Qué mejorarías?**
    Adquisición de sistema de archivos con root o con exploits autorizados, más artefactos
    (WhatsApp, navegador, ubicación), firma digital del informe, exportación a formatos de
    intercambio (CASE/UCO) y hashing en streaming en paralelo.
