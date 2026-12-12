# Cómo contribuir a AFA

1. **Entorno:** Python 3.12 y `pip install -e ".[dev]"` en un venv por sistema operativo
   (`.venv-win` o `.venv-linux`). Ver [docs/manual_instalacion.md](docs/manual_instalacion.md).
2. **Reglas forenses** (no negociables; ver [CLAUDE.md](CLAUDE.md)):
   - No modificar nunca la evidencia: ADB solo con comandos de la lista blanca de lectura, SQLite
     en `ro&immutable` y `raw/` en solo lectura.
   - Registrar en la cadena de custodia toda operación sobre un caso.
   - No inventar resultados y marcar la certeza (`fact`, `inference` o `suspicion`).
   - **Ningún dato personal real** en el código, los fixtures, las capturas ni los issues. Usar
     el caso sintético y números con el prefijo +999.
3. **Arquitectura:** nada fuera de `src/afa/ui` importa PySide6. Usar `pathlib` en las rutas.
   Para añadir parsers y reglas, ver [docs/arquitectura.md](docs/arquitectura.md).
4. **Antes de abrir un pull request**, todo debe estar en verde:
   ```bash
   ruff check . && ruff format --check . && mypy src
   pytest -m "not device" --cov=afa
   ```
   Cada funcionalidad nueva lleva sus pruebas con fixtures sintéticos.
5. **Commits** descriptivos y en español, con una entrada en [CHANGELOG.md](CHANGELOG.md).
