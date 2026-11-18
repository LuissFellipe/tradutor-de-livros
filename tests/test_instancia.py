import subprocess
import sys
import time
from pathlib import Path

from PySide6.QtCore import QCoreApplication

from app import instancia

RAIZ = Path(__file__).resolve().parents[1]


def test_segunda_copia_avisa_a_primeira(monkeypatch):
    nome = f"tradutor-teste-{time.time_ns()}"
    monkeypatch.setattr(instancia, "NOME", nome)
    app = QCoreApplication.instance() or QCoreApplication([])
    assert instancia.avisar_primeira("mostrar") is False  # ninguém escutando ainda

    recados = []
    escuta = instancia.Escuta()
    escuta.recado.connect(recados.append)
    # A segunda cópia é outro processo, que manda o recado e sai. Numa thread
    # não serve: a espera bloqueante do Qt segura o GIL e a primeira cópia não
    # roda até a segunda desistir.
    segunda = subprocess.Popen(
        [sys.executable, "-c",
         "import sys; from app import instancia; instancia.NOME = sys.argv[1]; "
         "print(instancia.avisar_primeira('abrir /tmp/livro.pdf'))", nome],
        cwd=RAIZ, stdout=subprocess.PIPE, text=True,
    )
    inicio = time.monotonic()
    while segunda.poll() is None and time.monotonic() - inicio < 10:
        app.processEvents()
        time.sleep(0.01)
    duracao = time.monotonic() - inicio
    for _ in range(20):
        app.processEvents()
    assert segunda.stdout.read().strip() == "True"
    assert recados == ["abrir /tmp/livro.pdf"]
    # Saiu pela confirmação da primeira, não pelo tempo-limite de 3 s.
    assert duracao < 2.5, f"a segunda cópia levou {duracao:.1f} s"
