# Plan de desarrollo — AFA

Fecha de inicio: 12/12/2026. Video: 15/12/2026. Sustentación: 16/12/2026.
Estrategia: cada fase entrega algo funcional y probado; primero un flujo completo mínimo
(caso → adquisición → hash → análisis → hallazgos → informe) y después profundidad e interfaz.

| Fase | Contenido | Entregable verificable | Pruebas | Día |
|---|---|---|---|---|
| 1 | Lectura del enunciado y requisitos | `docs/requisitos.md` | — | 12/12 ✓ |
| 2 | Entorno y configuración de Claude Code | `CLAUDE.md`, `pyproject.toml`, scripts de entorno | `check_tools.py` | 12/12 ✓ |
| 3 | Seis Skills | `.claude/skills/*/SKILL.md` + referencias | `test_estructura.py` | 12/12 ✓ |
| 4 | Arquitectura y estructura | Paquetes `src/afa/*`, `.gitignore`, licencia | `test_estructura.py`, Ruff | 12/12 ✓ |
| 5 | Gestión de casos y cadena de custodia | Modelos Pydantic, BD SQLite por caso, hashing SHA-256/MD5/SHA-1, manifiesto, custodia encadenada | unitarias de hash, manifiesto, cadena manipulada | 12/12 ✓ |
| 6 | ADB y adquisición | Adaptador ADB (lista blanca), identificación del dispositivo, adquisición en carpeta `raw/` solo lectura, adaptador AndroidQF, importación | `FakeAdb` con salidas grabadas; `@device` con el teléfono real | 12/12 ✓ |
| 7 | Parsers | getprop, df, pm/dumpsys, content query (contactos/SMS/llamadas), packages.json de AndroidQF, SQLite (contacts2/calllog/mmssms), TSV de ALEAPP | fixtures sintéticos por parser | 12/12 ✓ |
| 8 | Hallazgos y cronología | Estadísticas, cruces contactos↔comunicaciones, apps fuera de Play Store y permisos sensibles, patrones, línea temporal | unitarias por regla | 12/12 ✓ |
| 9 | Interfaz gráfica | Ventana principal oscura con las 15 vistas; tareas en segundo plano | pytest-qt (arranque, navegación, flujo básico) | 12/12 ✓ |
| 10 | Informes | HTML (Jinja2) y PDF (ReportLab) con las 10 secciones y gráficos | presencia de secciones, escape HTML, PDF válido | 12/12 ✓ |
| 11 | Validación multiplataforma | Ejecución completa en Windows 11 y en Linux; prueba con el teléfono real | suite completa + checklist manual | 12/12 Windows ✓ · Linux y teléfono pendientes |
| 12 | Documentación y demo | README final, manuales, capturas, dataset sintético, guion del video y de la sustentación | revisión contra `requisitos.md` | 12/12 ✓ (video publicado: https://youtu.be/7Z4_JnmqQy8) |

## Producto mínimo (si el tiempo se reduce)
Fases 5–8 y 10 completas en CLI, interfaz con Dashboard, Caso, Adquisición, Contactos, SMS,
Llamadas, Apps, Hallazgos, Integridad e Informes. Las vistas restantes se añaden después.

## Dependencias del estudiante
- Teléfono con **Opciones de desarrollador → Depuración USB** activada (Fase 6).
- Python 3.12 y ADB (platform-tools) en Windows; AndroidQF y ALEAPP descargados en su propia carpeta (se pedirá autorización antes de instalar).
- Carpeta del proyecto en el PC (para trabajar directamente en VS Code).
- Decidir cuándo publicar el repositorio en GitHub (antes del 15/12).
