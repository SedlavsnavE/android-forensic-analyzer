# Fuentes del informe PDF

AFA busca aquí `DejaVuSans.ttf`, `DejaVuSans-Bold.ttf` y, de forma opcional,
`DejaVuSansMono.ttf` (para los hashes). Para incluirlas, copia esos archivos y su
licencia (`LICENSE` de DejaVu Fonts) en esta carpeta. Se publican en
<https://dejavu-fonts.github.io/>.

Orden de búsqueda: esta carpeta → DejaVu Sans instalada en el sistema (Linux:
`/usr/share/fonts/truetype/dejavu`, `/usr/share/fonts/TTF`, …) → Bitstream Vera.

Si no hay DejaVu, el PDF usa Bitstream Vera, que viene con ReportLab (DejaVu deriva de
ella). Su licencia es `reportlab/fonts/bitstream-vera-license.txt`. Cubre los
caracteres del español (acentos, ñ, ü, ¿, ¡). Los hashes se escriben entonces en
Courier, porque solo contienen caracteres ASCII.

Cuando el contenido tiene caracteres que la fuente elegida no puede dibujar (flechas,
cirílico, griego…), el PDF añade al final una nota tipográfica con sus códigos
Unicode; el informe HTML y la evidencia los conservan siempre.
