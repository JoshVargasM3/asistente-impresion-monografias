#!/bin/bash
# Genera la app de macOS del Asistente de Impresión (AsistenteImpresion.app)
# Requisitos: Python 3. Resultado: packaging/dist/AsistenteImpresion.app
set -e
cd "$(dirname "$0")/.."
python3 -m pip install --quiet pyinstaller
python3 -m PyInstaller --onefile --windowed --name AsistenteImpresion \
  --distpath packaging/dist --workpath packaging/build --specpath packaging \
  asistente-impresion.py
echo "LISTO: packaging/dist/AsistenteImpresion.app"
echo "Nota: para distribuirla fuera de la App Store conviene firmarla y notarizarla con una cuenta de Apple Developer."
