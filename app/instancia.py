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
    # Espera a primeira cópia confirmar antes de fechar. Sair logo depois de
    # escrever perdia o recado no Windows (medido no CI em 2026-11-18): o pipe
    # fechava antes de a primeira cópia ler.
    s.waitForReadyRead(3000)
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
            # No Windows (pipe nomeado) o recado pode chegar junto com a
            # conexão, antes de o readyRead estar ligado, e ele não dispara de
            # novo para o que já está no buffer; a segunda cópia também pode
            # desconectar antes de alguém ler. Lê nos dois momentos.
            c.disconnected.connect(lambda c=c: self._fechou(c))
            if c.bytesAvailable():
                self._ler(c)

    def _fechou(self, c: QLocalSocket):
        self._ler(c)
        try:
            c.deleteLater()
        except RuntimeError:
            pass  # o servidor está sendo destruído e levou o socket junto

    def _ler(self, c: QLocalSocket):
        try:
            dados = bytes(c.readAll())
        except RuntimeError:
            return  # o servidor está sendo destruído e levou o socket junto
        recebeu = False
        for linha in dados.decode("utf-8", "replace").splitlines():
            if linha.strip():
                recebeu = True
                self.recado.emit(linha.strip())
        if recebeu:
            try:
                c.write(b"ok\n")  # a segunda cópia pode sair (ver avisar_primeira)
                c.flush()
            except RuntimeError:
                pass
