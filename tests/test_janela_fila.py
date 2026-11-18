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


def _nomes_selecionados(j):
    return [s["pdf"].stem for s in j.selecionados]


def _botoes(w):
    from PySide6.QtWidgets import QPushButton

    return {b.text(): b for b in w.findChildren(QPushButton)}


def test_mudar_a_ordem_antes_de_traduzir(janela):
    j, app, tmp = janela
    for n in "ABC":
        j.escolher_pdf(_pdf(tmp / f"{n}.pdf"))
    j._mover_selecionado(2, -1)
    assert _nomes_selecionados(j) == ["A", "C", "B"]
    j._mover_selecionado(0, -1)  # o primeiro não sobe mais
    j._mover_selecionado(2, +1)  # o último não desce mais
    assert _nomes_selecionados(j) == ["A", "C", "B"]

    # As setas do cartão: o primeiro sem ↑, o último sem ↓, e o clique reordena.
    linhas = [j.cartao._linhas.itemAt(i).widget() for i in range(j.cartao._linhas.count())]
    assert not _botoes(linhas[0])["↑"].isEnabled() and _botoes(linhas[0])["↓"].isEnabled()
    assert not _botoes(linhas[2])["↓"].isEnabled()
    _botoes(linhas[0])["↓"].click()
    assert _nomes_selecionados(j) == ["C", "A", "B"]

    j.traduzir()  # a fila roda na ordem escolhida
    assert TrabalhoFalso.criados[0].estado.entrada == str(tmp / "C.pdf")
    TrabalhoFalso.criados[0].terminar(_pdf(tmp / "C (PT).pdf"))
    assert TrabalhoFalso.criados[1].estado.entrada == str(tmp / "A.pdf")


def test_mudar_a_ordem_durante_a_traducao(janela):
    from app.ui.janela import DialogoFila

    j, app, tmp = janela
    for n in "ABCD":
        j.escolher_pdf(_pdf(tmp / f"{n}.pdf"))
    j.traduzir()
    assert j.bt_ordem.isVisibleTo(j) and j.bt_ordem.text() == "Mudar a ordem (3 na fila)"

    d = DialogoFila(j.executor, j)
    esperando = lambda: [__import__("pathlib").Path(i.entrada).stem for i in j.executor.esperando()]
    assert esperando() == ["B", "C", "D"]
    linhas = [d._linhas.itemAt(i).widget() for i in range(d._linhas.count())]
    _botoes(linhas[2])["↑"].click()  # D antes de C
    assert esperando() == ["B", "D", "C"]
    assert F.Fila.carregar().itens[2].entrada.endswith("D.pdf")  # gravado na hora

    # A lista se redesenha sozinha: o × do primeiro tira B da fila.
    linhas = [d._linhas.itemAt(i).widget() for i in range(d._linhas.count())]
    _botoes(linhas[0])["×"].click()
    assert esperando() == ["D", "C"]
    assert j.kicker_prog.text() == "TRADUZINDO · LIVRO 1 DE 3"
    assert j.bt_ordem.text() == "Mudar a ordem (2 na fila)"

    # O livro atual termina com a janelinha aberta: o próximo é D, e ele sai da lista.
    TrabalhoFalso.criados[0].terminar(_pdf(tmp / "A (PT).pdf"))
    assert TrabalhoFalso.criados[1].estado.entrada == str(tmp / "D.pdf")
    assert "D.pdf" in d.rot_atual.text() or "Traduzindo agora: D" in d.rot_atual.text()
    assert d._linhas.count() == 1
    d.accept()
    assert j.bt_ordem.text() == "Ver a fila"

    TrabalhoFalso.criados[1].terminar(_pdf(tmp / "D (PT).pdf"))
    TrabalhoFalso.criados[2].terminar(_pdf(tmp / "C (PT).pdf"))
    assert len(TrabalhoFalso.criados) == 3  # B não rodou
    assert j.rot_fim.text().startswith("3 de 3 livros")


def test_tirar_da_fila_apaga_o_estado_de_antes(tmp_path, monkeypatch):
    """Livro que começou numa sessão anterior e foi tirado da fila não pode
    voltar na próxima abertura como "continuar de onde parou"."""
    monkeypatch.setattr(config, "pasta_dados", lambda: tmp_path)
    QApplication.instance() or QApplication([])
    from app.core import estado
    from app.core.estado import Estado
    from app.core.executor import Executor

    a, b = (_pdf(tmp_path / f"{n}.pdf") for n in "AB")
    e = Estado(entrada=str(b), pasta_saida=str(tmp_path), origem="en", formato="ambos", ocr=False)
    e.salvar()
    fila = F.Fila.carregar()
    fila.adicionar(a, tmp_path)
    x = fila.adicionar(b, tmp_path, estado_id=e.id)
    ex = Executor(fila, TrabalhoFalso)
    TrabalhoFalso.criados = []
    ex.andar()
    assert ex.tirar(x.id)
    assert [i.entrada for i in fila.itens] == [str(a)]
    assert all(p.id != e.id for p in estado.todos_pendentes())
    assert not ex.tirar(ex.atual.id)  # o que está traduzindo só sai cancelando


def test_previsao_da_fila_inteira(janela):
    import time

    j, app, tmp = janela
    for n in "ABC":
        j.escolher_pdf(_pdf(tmp / f"{n}.pdf"))  # 3 páginas cada
    j.traduzir()
    linha = next(l for l in j.terminal.linhas if l[1].startswith("Na fila"))
    assert linha[2].startswith("tudo termina ~")

    # Ritmo medido: 10 min por página; o atual acaba daqui a 1 h. Os 2 que
    # esperam somam 6 páginas = 1 h. Fim: daqui a 2 h.
    agora = time.time()
    j._fim_atual = agora + 3600
    j._seg_por_pagina = 600
    esperado = time.strftime("%H:%M", time.localtime(agora + 7200))
    assert j._previsao_fila(j.executor.esperando()) in (
        f"tudo termina ~{esperado}", f"tudo termina ~amanhã {esperado}")

    j._fim_atual = agora + 2 * 86400  # passa de um dia
    assert " dias, " in j._previsao_fila(j.executor.esperando())  # 2 ou 3, conforme a hora do teste

    j.executor.fila.item(j.executor.esperando()[0].id).paginas_livro = None
    assert j._previsao_fila(j.executor.esperando()).endswith("+")  # sem contagem: no mínimo isso
