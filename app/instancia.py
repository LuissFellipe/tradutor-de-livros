"""Uma cópia só do programa.

A primeira cópia escuta num canal local. Uma segunda cópia (o atalho do
teclado, um clique no menu, "Abrir com…" num PDF) só manda o recado para a
primeira e sai. Assim o atalho traz de volta a janela que está em segundo
plano, em vez de abrir outra tradução do mesmo livro em paralelo.
"""

from __future__ import annotations

import getpass

from PySide6.QtCore import QObject, Signal
from PySide6.QtNetwork import QLocalServer, QLocalSocket

NOME = f"tradutor-de-livros-{getpass.getuser()}"


def avisar_primeira(mensagem: str) -> bool:
    """Se já houver uma cópia rodando, entrega a mensagem e devolve True."""
    s = QLocalSocket()
    s.connectToServer(NOME)
    if not s.waitForConnected(500):
        return False
    s.write((mensagem + "\n").encode("utf-8"))
    s.flush()
    s.waitForBytesWritten(1000)
    s.disconnectFromServer()
    return True


class Escuta(QObject):
    recado = Signal(str)  # "mostrar" ou "abrir <caminho do pdf>"

    def __init__(self, parent=None):
        super().__init__(parent)
        self._srv = QLocalServer(self)
        QLocalServer.removeServer(NOME)  # canal órfão de uma cópia que caiu
        self._srv.listen(NOME)
        self._srv.newConnection.connect(self._nova)

    def _nova(self):
        while self._srv.hasPendingConnections():
            c = self._srv.nextPendingConnection()
            c.readyRead.connect(lambda c=c: self._ler(c))
            c.disconnected.connect(c.deleteLater)

    def _ler(self, c: QLocalSocket):
        for linha in bytes(c.readAll()).decode("utf-8", "replace").splitlines():
            if linha.strip():
                self.recado.emit(linha.strip())
