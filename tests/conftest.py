"""Um QApplication para a sessão de testes inteira, sempre fora da tela.

Teste que cria widget precisa de QApplication; se outro teste criar antes um
QCoreApplication, o Qt aborta o processo ao criar a janela. E o ambiente do
dono define QT_QPA_PLATFORM=wayland: sem forçar, janela de teste pisca na tela.
"""

import os

os.environ["QT_QPA_PLATFORM"] = "offscreen"

from PySide6.QtWidgets import QApplication  # noqa: E402

_APP = QApplication.instance() or QApplication([])
