# Guion del video demostrativo (~10 min)

Orden del §8.2 del enunciado: problema → arquitectura → herramientas integradas → demo con datos
de prueba → análisis completo → resultados → informe → valor agregado.
Publicación en YouTube **a más tardar el 15/12/2026**. Después se pega el enlace en el README,
en la línea «Video demostrativo».

## Preparación (antes de grabar)

1. Generar un caso sintético nuevo:
   `python scripts/generate_sample_case.py --cases-dir <carpeta_demo>`.
   Conviene usar una carpeta aparte para que en la lista de casos no aparezca el caso real.
2. Abrir la interfaz con ese caso:
   `afa --cases-dir <carpeta_demo> --case <carpeta_del_caso> --investigator "Perito Demo"`.
3. Pantalla a 1440×900 o 1920×1080, sin notificaciones y con el escritorio limpio. Cerrar el
   explorador si muestra rutas con el nombre de usuario.
4. Tener abiertos en pestañas el informe de ejemplo HTML y el PDF
   (`reports/ejemplo_sintetico/`).
5. Abrir una terminal en la carpeta del proyecto con el venv activado, para la parte de CLI.

### Si se usa el teléfono real (opcional)

- **No mostrar** contactos, SMS, números, nombres ni el número de serie. Basta con enseñar la
  vista **Dispositivos** (marca, modelo, versión de Android) y la barra de progreso de la
  adquisición. Si el serial aparece en pantalla, recortarlo o difuminarlo en la edición.
- Las vistas Contactos, SMS, Llamadas, Hallazgos e Informes se muestran **solo con el caso
  sintético**.
- No abrir el informe del caso real ni su carpeta.

## Guion

| Tiempo | Sección | Qué se dice (resumen) | Qué se muestra |
|---|---|---|---|
| 0:00–0:45 | **Presentación y problema** | Qué es AFA. Un teléfono Android contiene actividad relevante para una investigación. Hay que obtenerla sin alterarla, demostrar que no cambió, interpretarla y documentarla. Las herramientas sueltas no gestionan el caso, la custodia ni el informe. | README (título y diagrama del flujo) |
| 0:45–2:00 | **Arquitectura** | Seis etapas del §5. Capas: `ui` → `core` → `acquisition`, `parsers`, `analysis`, `integrity`, `reporting`, `database` y `tools`. La interfaz solo consume el motor, y el mismo motor funciona por CLI. Una base SQLite por caso, con tablas de custodia *append-only*. | Diagrama mermaid del README y `docs/arquitectura.md` |
| 2:00–3:00 | **Herramientas integradas** | ADB con lista blanca de comandos de solo lectura. AndroidQF como adquisición alternativa, ejecutado módulo a módulo. ALEAPP para extracciones completas (modalidad B). SQLite en `ro&immutable`. Cada herramienta tiene su propio entorno, fuera del venv. | `afa-cli tools` en la terminal y `docs/herramientas_externas.md` |
| 3:00–4:15 | **Demo: caso y adquisición** | Crear un caso (número, investigador, tipo de evidencia). Buscar e identificar el dispositivo (§5.2). Iniciar la adquisición: cada comando se guarda en `raw/` y se hashea, y la carpeta queda en solo lectura. Explicar el dispositivo sintético: datos inventados con prefijo +999. | Vistas **Investigaciones**, **Dispositivos** y **Adquisición** (con el teléfono real, solo marca y modelo) |
| 4:15–5:00 | **Integridad antes del análisis** | SHA-256, MD5 y SHA-1 por archivo, más un manifiesto. La verificación se repite antes de parsear y antes del informe. La cadena de custodia está encadenada por hash. | Vistas **Evidencias**, **Integridad** (Verificar ahora) y **Cadena de custodia** (Verificar cadena) |
| 5:00–6:30 | **Análisis completo** | Parsear y analizar. Los parsers propios normalizan números y fechas, y cada registro conserva su archivo fuente y su hash. Mostrar los totales: 60 contactos, 300 SMS, 149 llamadas y 113 apps. Llamadas entrantes, salientes y perdidas. Apps con instalador y permisos. | **Análisis** (Parsear y analizar), **Contactos**, **SMS**, **Llamadas** y **Aplicaciones** (filtros) |
| 6:30–8:00 | **Resultados y hallazgos** | Dashboard con gráficos y top de números. Hallazgos con severidad y **certeza**: hecho (permiso concedido), inferencia (número desconocido frecuente) y sospecha (SMS con enlace acortado). Mostrar la evidencia de soporte de un hallazgo. Línea temporal filtrada por tipo y rango. | **Dashboard**, **Hallazgos** (abrir uno alto y uno de sospecha) y **Línea temporal** |
| 8:00–9:00 | **Informe técnico** | Generar HTML y PDF. Las 10 secciones del §7. Antes de generarlo se reverifica la integridad, y el SHA-256 del informe queda en la custodia. Recorrer las secciones de integridad, hallazgos, gráficos y conclusiones. | Vista **Informes** (Generar HTML y PDF, Abrir informe), luego el HTML y el PDF |
| 9:00–9:40 | **Robustez** (opcional, rápido) | Si se altera un byte de la evidencia, la verificación falla, el parseo se bloquea y el informe sale con la advertencia. | Terminal: `afa-cli verify` sobre una **copia** alterada del caso sintético |
| 9:40–10:15 | **Valor agregado y cierre** | AFA hace más que ejecutar comandos: gestiona el caso, mantiene una custodia encadenada, usa parsers propios trazables, tiene un motor de hallazgos con certeza, hace cruces, construye una línea temporal, genera un informe propio y permite el traslado verificado. Limitaciones honestas: sin root, Google Messages/RCS. Enlace al repositorio. | README (sección Valor agregado y Limitaciones) |

## Comprobaciones antes de publicar

- [ ] No aparece ningún dato personal: nombres, números, SMS, serial ni la ruta `C:\Users\<usuario>`.
- [ ] Se oye bien y la duración está entre 9 y 11 min.
- [ ] La descripción de YouTube incluye el enlace al repositorio público.
- [ ] El enlace del video está pegado en el README y se hizo el commit.
