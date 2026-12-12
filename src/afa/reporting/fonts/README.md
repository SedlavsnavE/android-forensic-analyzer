# Fuentes del informe PDF

Esta carpeta incluye **DejaVu Sans 2.37**: `DejaVuSans.ttf`, `DejaVuSans-Bold.ttf` y
`DejaVuSansMono.ttf` (esta última para los hashes), con su licencia en `LICENSE-DejaVu.txt`.
Proceden de la release oficial
<https://github.com/dejavu-fonts/dejavu-fonts/releases/tag/version_2_37>, y sus SHA-256 están
en `docs/herramientas_externas.md`.

Orden de búsqueda: esta carpeta → DejaVu Sans instalada en el sistema (Linux:
`/usr/share/fonts/truetype/dejavu`, `/usr/share/fonts/TTF`, …) → Bitstream Vera.

Si no hay DejaVu, el PDF usa Bitstream Vera, que viene con ReportLab (DejaVu deriva de
ella). Su licencia es `reportlab/fonts/bitstream-vera-license.txt`. Cubre los
caracteres del español (acentos, ñ, ü, ¿, ¡). Los hashes se escriben entonces en
Courier, porque solo contienen caracteres ASCII.

Cuando el contenido tiene caracteres que la fuente elegida no puede dibujar (flechas,
cirílico, griego…), el PDF añade al final una nota tipográfica con sus códigos
Unicode; el informe HTML y la evidencia los conservan siempre.
