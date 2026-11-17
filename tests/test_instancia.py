import time

from PySide6.QtCore import QCoreApplication

from app import instancia


def test_segunda_copia_avisa_a_primeira(monkeypatch):
    monkeypatch.setattr(instancia, "NOME", f"tradutor-teste-{time.time_ns()}")
    app = QCoreApplication.instance() or QCoreApplication([])
    assert instancia.avisar_primeira("mostrar") is False  # ninguém escutando ainda

    recados = []
    escuta = instancia.Escuta()
    escuta.recado.connect(recados.append)
    assert instancia.avisar_primeira("abrir /tmp/livro.pdf") is True
    fim = time.monotonic() + 3
    while not recados and time.monotonic() < fim:
        app.processEvents()
    assert recados == ["abrir /tmp/livro.pdf"]
