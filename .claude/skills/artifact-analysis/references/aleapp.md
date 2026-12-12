# ALEAPP (Android Logs Events And Protobuf Parser)

- Proyecto: abrignoni/ALEAPP (Python ≥ 3.10). Se instala en **su propio venv**, fuera del de AFA.
- Uso: `python aleapp.py -t <zip|tar|fs|gz|raw> -i <extracción> -o <carpeta_salida_existente>`
- Requiere una extracción de sistema de archivos (FFS, TAR/ZIP de `/data`). **No** es útil con una
  adquisición ADB lógica sin root: AFA lo ofrece solo en la modalidad B cuando la entrada lo permite.
- Salida: informe HTML, TSV por módulo, timeline (SQLite), LAVA y KML.
- Adaptador AFA (`afa.tools.aleapp`): detecta la ruta (`AFA_ALEAPP_PATH`), ejecuta con el intérprete de su
  venv mediante `subprocess` y **parsea los TSV** de contactos, SMS, llamadas y apps para normalizarlos
  en los modelos de AFA, conservando la fuente (`aleapp:<módulo>`). AFA no reutiliza su HTML como informe.
- Registrar versión de ALEAPP y comando exacto en la cadena de custodia.
