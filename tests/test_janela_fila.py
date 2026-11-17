"""Fluxo da fila pela janela, sem tela e sem motor (Trabalho falso)."""

import os

os.environ["QT_QPA_PLATFORM"] = "offscreen"  # o ambiente dele define wayland: nada de janela na tela

import pymupdf  # noqa: E402
import pytest  # noqa: E402
from PySide6.QtCore import QObject, Signal  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from app.core import config  # noqa: E402
from app.core import fila as F  # noqa: E402


class _Estado:
    tentativas = 1


class TrabalhoFalso(QObject):
    etapa = Signal(str)
    progresso = Signal(dict)
    trechos = Signal(list)
    aguardando = Signal(str, float)
    pausado = Signal()
    concluido = Signal(dict)
    falhou = Signal(str, str)
    cancelado = Signal()
    criados: list = []

    def __init__(self, estado, parent=None):
        super().__init__(parent)
        self.estado = estado
        self.estado.tentativas = 1
        self.log = "/tmp/log"
        self._ativo = False
        TrabalhoFalso.criados.append(self)

    def iniciar(self):
        self._ativo = True

    def ativo(self):
        return self._ativo

    def pausar(self):
        self._ativo = False
        self.pausado.emit()

    def continuar(self):
        self._ativo = True

    def cancelar(self):
        self._ativo = False
        self.cancelado.emit()

    def encerrar(self):
        self._ativo = False

    def terminar(self, pt):
        self._ativo = False
        self.concluido.emit({"pt": pt, "lado_a_lado": None, "falhas": 0})

    def falhar(self, msg):
        self._ativo = False
        self.falhou.emit(msg, "/tmp/log")


def _pdf(caminho, texto="Chapter one. Spark is a unified analytics engine for large scale data. " * 3):
    doc = pymupdf.open()
    for _ in range(3):
        doc.new_page().insert_text((50, 72), texto, fontsize=9)
    doc.save(caminho)
    return caminho


_GUARDADAS = []


def _descartar(j):
    """Sem close() (com tradução "ativa" o closeEvent abre uma pergunta modal,
    que derruba o processo sem tela) e sem deleteLater (destruir a janela com
    sinais ainda ligados deu segfault): só esconde e guarda até o fim."""
    j.hide()
    _GUARDADAS.append(j)


@pytest.fixture
def janela(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "pasta_dados", lambda: tmp_path / "dados")
    (tmp_path / "dados").mkdir()
    app = QApplication.instance() or QApplication([])
    from app.ui.janela import Janela

    TrabalhoFalso.criados = []
    j = Janela()
    j.executor._fabrica = TrabalhoFalso
    j.prefs["pasta_saida"] = str(tmp_path / "saida")
    yield j, app, tmp_path
    _descartar(j)


def test_fila_pela_janela(janela):
    j, app, tmp = janela
    a, b, c = (_pdf(tmp / f"{n}.pdf") for n in ("Livro A", "Livro B", "Livro C"))
    j.escolher_pdf(a)
    j.escolher_pdf(b)
    j.escolher_pdf(a)  # repetido não entra
    assert len(j.selecionados) == 2
    assert j.bt_traduzir.text().startswith("Traduzir 2 livros")

    j.traduzir()
    assert j.paginas.currentWidget() is j.tela_progresso
    assert j.kicker_prog.text() == "TRADUZINDO · LIVRO 1 DE 2"
    assert len(TrabalhoFalso.criados) == 1

    j._receber_pdfs([c])  # arrastado durante a tradução: vai para a fila
    assert j.kicker_prog.text() == "TRADUZINDO · LIVRO 1 DE 3"
    assert any(l[1] == "Na fila: mais 2" for l in j.terminal.linhas)

    TrabalhoFalso.criados[0].terminar(_pdf(tmp / "A (PT).pdf"))
    assert len(TrabalhoFalso.criados) == 2 and j.kicker_prog.text() == "TRADUZINDO · LIVRO 2 DE 3"
    TrabalhoFalso.criados[1].falhar("sem internet")
    assert j.kicker_prog.text() == "TRADUZINDO · LIVRO 3 DE 3"
    TrabalhoFalso.criados[2].terminar(_pdf(tmp / "C (PT).pdf"))

    assert j.paginas.currentWidget() is j.tela_fim
    texto = j.rot_fim.text()
    assert texto.startswith("2 de 3 livros") and "✕ Livro B: sem internet" in texto
    assert j.executor.fila.itens == []  # finalizados saem da fila
    from app.core import historico

    assert len(historico.listar()) == 2


def test_um_livro_que_falha_vai_para_a_tela_de_erro(janela):
    j, app, tmp = janela
    j.escolher_pdf(_pdf(tmp / "A.pdf"))
    j.traduzir()
    TrabalhoFalso.criados[0].falhar("o serviço limitou")
    assert j.paginas.currentWidget() is j.tela_erro and j._log_falha == "/tmp/log"


def test_retomada_ao_abrir(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "pasta_dados", lambda: tmp_path)
    QApplication.instance() or QApplication([])
    a, b = (_pdf(tmp_path / f"{n}.pdf") for n in "AB")
    fila = F.Fila.carregar()
    x = fila.adicionar(a, tmp_path)
    fila.adicionar(b, tmp_path)
    fila.marcar(x.id, F.TRADUZINDO)  # o programa fechou no meio de A
    from app.ui.janela import Janela

    TrabalhoFalso.criados = []
    j = Janela()
    j.executor._fabrica = TrabalhoFalso
    assert j.paginas.currentWidget() is j.tela_retomar
    assert j.bt_continuar_pendente.text().startswith("Continuar os 2 livros")
    j.continuar_pendente()
    assert len(TrabalhoFalso.criados) == 1 and TrabalhoFalso.criados[0].estado.entrada == str(a)
    _descartar(j)
