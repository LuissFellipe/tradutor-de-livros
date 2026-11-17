"""Gera app/recursos/icone.png (256 px) e icone.ico a partir da marca desenhada no app.

Uso: uv run python empacotamento/gerar_icone.py
"""
import sys
from pathlib import Path

from PySide6.QtWidgets import QApplication

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ))

from app.ui import tema  # noqa: E402

app = QApplication(sys.argv)
tema.carregar_fontes()
ic = tema.icone()
destino = RAIZ / "app" / "recursos"
ic.pixmap(256, 256).save(str(destino / "icone.png"))
ic.pixmap(256, 256).save(str(destino / "icone.ico"))
print(destino / "icone.png", destino / "icone.ico")
