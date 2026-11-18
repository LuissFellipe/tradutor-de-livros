import json
from pathlib import Path

import pytest
from PySide6.QtCore import QObject, Signal

from app.core import config
from app.core import fila as F
from app.core.executor import Executor


def caminhos(*nomes):
    """Como a fila grava (str(Path)): no Windows "/l/A.pdf" vira "\\l\\A.pdf"."""
    return [str(Path(n)) for n in nomes]


@pytest.fixture
def dados(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "pasta_dados", lambda: tmp_path)
    return tmp_path


def test_adicionar_sem_repetir_e_gravar(dados):
    f = F.Fila.carregar()
    a = f.adicionar("/l/A.pdf", "/s")
    assert f.adicionar("/l/A.pdf", "/s") is None  # o mesmo arquivo ativo não entra duas vezes
    f.adicionar("/l/B.pdf", "/s", formato="pt")
    assert [i.entrada for i in F.Fila.carregar().itens] == caminhos("/l/A.pdf", "/l/B.pdf")
    f.marcar(a.id, F.PRONTO)
    assert f.adicionar("/l/A.pdf", "/s") is not None  # pronto pode ser traduzido de novo


def test_proximo_e_posicao(dados):
    f = F.Fila.carregar()
    a, b, c = (f.adicionar(f"/l/{n}.pdf", "/s") for n in "ABC")
    assert f.proximo() is a
    f.marcar(a.id, F.PRONTO)
    assert f.proximo() is b
    assert f.posicao(c.id) == (2, 2)


def test_mover_so_entre_os_que_esperam(dados):
    f = F.Fila.carregar()
    a, b, c = (f.adicionar(f"/l/{n}.pdf", "/s") for n in "ABC")
    f.marcar(a.id, F.TRADUZINDO)
    assert f.mover(c.id, 0)
    assert [i.entrada for i in f.itens] == caminhos("/l/A.pdf", "/l/C.pdf", "/l/B.pdf")
    assert not f.mover(a.id, 2)  # o que está traduzindo não muda de lugar
    assert not f.remover(a.id)  # nem sai da lista sem cancelar


def test_fechou_no_meio_volta_para_a_fila(dados):
    f = F.Fila.carregar()
    a = f.adicionar("/l/A.pdf", "/s")
    f.marcar(a.id, F.TRADUZINDO, estado_id="abc")
    g = F.Fila.carregar()
    assert g.itens[0].situacao == F.NA_FILA and g.itens[0].estado_id == "abc"


def test_arquivo_ilegivel_nao_trava(dados):
    (dados / "fila.json").write_text("{lixo", encoding="utf-8")
    assert F.Fila.carregar().itens == []
    (dados / "fila.json").write_text(json.dumps([{"entrada": "/a.pdf", "pasta_saida": "/s", "campo_novo": 1}]))
    assert F.Fila.carregar().itens[0].entrada == "/a.pdf"  # campo desconhecido é ignorado


class _TrabalhoFalso(QObject):
    concluido = Signal(dict)
    falhou = Signal(str, str)
    cancelado = Signal()
    criados: list = []

    def __init__(self, estado, parent=None):
        super().__init__(parent)
        self.estado = estado
        self.iniciado = False
        _TrabalhoFalso.criados.append(self)

    def iniciar(self):
        self.iniciado = True

    def pausar(self):
        pass

    def continuar(self):
        pass

    def cancelar(self):
        self.cancelado.emit()


def _pdfs(pasta, *nomes):
    caminhos = []
    for n in nomes:
        p = pasta / f"{n}.pdf"
        p.write_bytes(b"%PDF-1.4")
        caminhos.append(str(p))
    return caminhos


def test_executor_anda_um_de_cada_vez(dados):
    _TrabalhoFalso.criados = []
    A, B = _pdfs(dados, "A", "B")
    ex = Executor(F.Fila.carregar(), _TrabalhoFalso)
    vazia = []
    ex.fila_vazia.connect(lambda: vazia.append(True))
    a = ex.adicionar(A, "/s")
    b = ex.adicionar(B, "/s")
    assert len(_TrabalhoFalso.criados) == 1  # B espera A terminar
    assert ex.fila.item(a.id).situacao == F.TRADUZINDO
    _TrabalhoFalso.criados[0].concluido.emit({"pt": "/s/A (PT).pdf", "falhas": 0})
    assert ex.fila.item(a.id).situacao == F.PRONTO and ex.fila.item(a.id).pt == "/s/A (PT).pdf"
    assert len(_TrabalhoFalso.criados) == 2 and _TrabalhoFalso.criados[1].estado.entrada == B
    _TrabalhoFalso.criados[1].falhou.emit("sem internet", "/log")
    item_b = ex.fila.item(b.id)
    assert (item_b.situacao, item_b.mensagem, item_b.log) == (F.FALHOU, "sem internet", "/log")
    assert vazia == [True] and not ex.ocupado()


def test_pausado_nao_comeca_o_proximo(dados):
    _TrabalhoFalso.criados = []
    A, B = _pdfs(dados, "A", "B")
    ex = Executor(F.Fila.carregar(), _TrabalhoFalso)
    ex.adicionar(A, "/s")
    ex.adicionar(B, "/s")
    ex.pausar()
    _TrabalhoFalso.criados[0].cancelar()  # cancelar o atual com a fila segurada
    assert len(_TrabalhoFalso.criados) == 1
    ex.continuar()
    assert len(_TrabalhoFalso.criados) == 2


def test_arquivo_sumido_e_pulado(dados):
    _TrabalhoFalso.criados = []
    (B,) = _pdfs(dados, "B")
    ex = Executor(F.Fila.carregar(), _TrabalhoFalso)
    ex.segurando = True  # monta a fila antes de andar
    a = ex.adicionar(str(dados / "sumiu.pdf"), "/s")
    ex.adicionar(B, "/s")
    ex.continuar()
    assert ex.fila.item(a.id).situacao == F.FALHOU and "não foi encontrado" in ex.fila.item(a.id).mensagem
    assert _TrabalhoFalso.criados[0].estado.entrada == B


def test_cancelar_tudo(dados):
    _TrabalhoFalso.criados = []
    A, B, C = _pdfs(dados, "A", "B", "C")
    ex = Executor(F.Fila.carregar(), _TrabalhoFalso)
    for p in (A, B, C):
        ex.adicionar(p, "/s")
    ex.cancelar_tudo()
    assert [i.situacao for i in ex.fila.itens] == [F.CANCELADO] * 3
    assert len(_TrabalhoFalso.criados) == 1 and not ex.ocupado()
