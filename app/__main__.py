"""Ponto de entrada: python -m app"""

from __future__ import annotations

import sys
from pathlib import Path

from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QApplication

from app import instancia
from app.core import config
from app.ui import tema
from app.ui.janela import Janela


def _registrar_erros() -> None:
    """Erro inesperado na janela vai para logs/erros.log e aparece numa mensagem,
    em vez de sumir no terminal (que a pessoa leiga nem abriu)."""
    import traceback
    from datetime import datetime

    from PySide6.QtWidgets import QMessageBox

    def gancho(tipo, valor, tb):
        texto = "".join(traceback.format_exception(tipo, valor, tb))
        try:
            with open(config.pasta_logs() / "erros.log", "a", encoding="utf-8") as f:
                f.write(f"\n===== {datetime.now():%Y-%m-%d %H:%M:%S} =====\n{texto}")
        except OSError:
            pass
        sys.__excepthook__(tipo, valor, tb)
        if QApplication.instance():
            QMessageBox.warning(None, config.NOME_APP,
                                f"Algo deu errado: {valor}\n\nO detalhe ficou em {config.pasta_logs() / 'erros.log'}.")

    sys.excepthook = gancho


def _traduzir_qt(app: QApplication) -> None:
    """Textos do próprio Qt (diálogo de arquivo: colunas, "Pasta", menus) em português."""
    from PySide6.QtCore import QLibraryInfo, QTranslator

    t = QTranslator(app)
    if t.load("qtbase_pt_BR", QLibraryInfo.path(QLibraryInfo.LibraryPath.TranslationsPath)):
        app.installTranslator(t)


def main() -> int:
    app = QApplication(sys.argv)
    _registrar_erros()
    _traduzir_qt(app)
    pdf = next((Path(a).resolve() for a in sys.argv[1:] if a.lower().endswith(".pdf") and Path(a).is_file()), None)
    if instancia.avisar_primeira(f"abrir {pdf}" if pdf else "mostrar"):
        return 0  # já estava aberto: a outra cópia mostra a janela
    app.setApplicationName(config.NOME_APP)
    app.setDesktopFileName("tradutor-de-livros")
    # Em segundo plano a janela fica escondida: o programa só sai pelo "Sair".
    app.setQuitOnLastWindowClosed(False)
    tema.carregar_fontes()
    app.setFont(tema.fonte(14))
    app.setWindowIcon(tema.icone())
    janela = Janela()
    janela.resize(1060, 700)
    janela.show()
    # PDF passado na linha de comando ("Abrir com…") já vem escolhido.
    if pdf:
        janela.escolher_pdf(pdf)
    escuta = instancia.Escuta(app)
    escuta.recado.connect(janela.receber_recado)
    QTimer.singleShot(0, janela.aviso_primeira_vez)
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
