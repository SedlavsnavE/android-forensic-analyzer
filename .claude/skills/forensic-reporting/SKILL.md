---
name: forensic-reporting
description: Generación de informes técnicos forenses HTML (Jinja2) y PDF (ReportLab) en AFA, con hallazgos, evidencias, gráficos y conclusiones. Úsala al implementar src/afa/reporting/ o al revisar la estructura del informe.
---

# Forensic Reporting (AFA)

## Estructura obligatoria (sección 7 del enunciado, en este orden)
1. **Información general del caso**: número, nombre, investigador, fecha del análisis, tipo de evidencia, descripción, observaciones (5.1).
2. **Información de la evidencia**: marca, modelo, serie, versión de Android, nombre, almacenamiento, nº de apps, fecha/hora de adquisición, modalidad (ADB, AndroidQF, importación) (5.2).
3. **Validación de integridad**: tabla de archivos con SHA-256 (y MD5/SHA-1), fecha de cálculo, resultado de la verificación previa al informe, hash del manifiesto, estado de la cadena de custodia (5.3).
4. **Metodología utilizada**: etapas aplicadas, tipo de adquisición (lógica en vivo / importación), principios de preservación.
5. **Herramientas empleadas**: AFA (versión), ADB (versión), AndroidQF (versión si se usó), ALEAPP (versión si se usó), bibliotecas Python clave.
6. **Resultados del análisis**: dispositivo, contactos, SMS, llamadas, aplicaciones, sistema; resúmenes y tablas (truncadas con anexos completos).
7. **Hallazgos relevantes**: ordenados por severidad, con certeza (hecho/inferencia/sospecha), evidencia de soporte y fuente.
8. **Evidencia gráfica**: gráficos de llamadas por tipo, actividad por hora, top contactos, línea temporal, apps por origen.
9. **Conclusiones técnicas**: redactadas solo a partir de hallazgos existentes; sin afirmar lo que los datos no soportan.
10. **Anexos**: listados completos, manifiesto, registro de cadena de custodia, limitaciones de adquisición, log de comandos.

## Implementación
- Un único **modelo de datos del informe** (`ReportContext`, Pydantic) construido desde la base de datos del caso. HTML y PDF se generan desde ese mismo contexto: mismos datos en ambos.
- **HTML**: Jinja2 con `autoescape=True` (los SMS pueden contener HTML/JS malicioso). CSS embebido, imágenes de gráficos en base64: un solo archivo autocontenido y portable.
- **PDF**: ReportLab Platypus (`SimpleDocTemplate`, `Table`, `Paragraph`), encabezado/pie con nº de caso y página "X de Y", fuente con soporte de acentos (DejaVuSans incluida en el proyecto).
- **Gráficos**: generados con QtCharts para la UI y con `reportlab.graphics` (o Pillow) para el informe, sin depender de la UI.
- Escapar todo texto de evidencia en ambos formatos (`xml.sax.saxutils.escape` para Paragraph).
- El informe incluye su propio SHA-256 en el registro de custodia (no dentro de sí mismo).
- Nombre: `reports/<numero_caso>_<AAAAMMDDTHHMMSSZ>.html|pdf` dentro de la carpeta del caso.

## Redacción
- Lenguaje técnico, impersonal, en español.
- Cada hallazgo: título, descripción, certeza, severidad (informativo/bajo/medio/alto), artefactos de soporte con ruta y hash de la fuente.
- Sin datos no verificados; las inferencias se presentan como tales.
- Fechas en UTC con la zona del dispositivo indicada al lado.

## Pruebas
- Generar informe con un caso sintético y verificar: existen las 10 secciones, el hash aparece, el HTML es válido y escapado, el PDF abre (cabecera `%PDF`) y tiene páginas.
