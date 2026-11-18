"""Anda a fila: um `Trabalho` por livro, um de cada vez (ver fila.py).

Quando um livro termina, falha ou é cancelado, o próximo da fila começa
sozinho. Pausar pausa só o livro atual e segura a fila; continuar retoma de
onde parou. O `Trabalho` não mudou: o executor só o cria e escuta.

A janela fala só com o executor: adiciona livros, pausa, cancela; e escuta
`comecou` (para ligar o progresso do `Trabalho` do livro atual), `terminou_item`
e `fila_vazia`.
"""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QObject, Signal

from app.core import estado as estado_mod
from app.core import fila as F
from app.core.estado import Estado


class Executor(QObject):
    comecou = Signal(object, object)  # ItemFila, Trabalho — a janela liga os sinais de progresso
    terminou_item = Signal(object)  # ItemFila já marcado (pronto | falhou | cancelado)
    fila_vazia = Signal()  # não há mais nada para traduzir
    mudou = Signal()  # a lista mudou (para redesenhar o painel da fila)

    def __init__(self, fila: F.Fila, fabrica_trabalho=None, parent: QObject | None = None):
        super().__init__(parent)
        self.fila = fila
        if fabrica_trabalho is None:
            from app.core.trabalho import Trabalho

            fabrica_trabalho = Trabalho
        self._fabrica = fabrica_trabalho  # trocável nos testes
        self.trabalho = None
        self.atual: F.ItemFila | None = None
        self.segurando = False  # pausado: não começa o próximo sozinho

    # -- comandos -----------------------------------------------------------------
    def adicionar(self, entrada: str | Path, pasta_saida: str | Path, **opcoes) -> F.ItemFila | None:
        item = self.fila.adicionar(entrada, pasta_saida, **opcoes)
        self.mudou.emit()
        if item and not self.ocupado() and not self.segurando:
            self.andar()
        return item

    def ocupado(self) -> bool:
        return self.trabalho is not None

    def andar(self) -> None:
        """Começa o próximo da fila, se nada estiver rodando."""
        if self.ocupado():
            return
        item = self.fila.proximo()
        while item is not None and not Path(item.entrada).exists():
            # Arquivo movido ou disco desconectado desde que entrou na fila: pula.
            self.fila.marcar(item.id, F.FALHOU, mensagem="O arquivo não foi encontrado (movido ou disco desconectado).")
            self.terminou_item.emit(self.fila.item(item.id))
            item = self.fila.proximo()
        if item is None:
            self.mudou.emit()
            self.fila_vazia.emit()
            return
        e = self._estado_do(item)
        self.fila.marcar(item.id, F.TRADUZINDO, estado_id=e.id)
        self.atual = item
        t = self._fabrica(e, self)
        t.concluido.connect(self._concluido)
        t.falhou.connect(self._falhou)
        t.cancelado.connect(self._cancelado)
        self.trabalho = t
        self.mudou.emit()
        self.comecou.emit(item, t)
        t.iniciar()

    def pausar(self) -> None:
        self.segurando = True
        if self.trabalho:
            self.trabalho.pausar()

    def continuar(self) -> None:
        self.segurando = False
        if self.trabalho:
            self.trabalho.continuar()
        else:
            self.andar()

    def cancelar_atual(self) -> None:
        """Cancela o livro atual; a fila segue para o próximo."""
        if self.trabalho:
            self.trabalho.cancelar()

    def esperando(self) -> list[F.ItemFila]:
        """Os que estão na fila depois do atual."""
        return [i for i in self.fila.itens if i.situacao == F.NA_FILA]

    def mover(self, id_: str, nova_posicao: int) -> bool:
        """Muda a ordem entre os que esperam (0 = o próximo). O atual não se move."""
        ok = self.fila.mover(id_, nova_posicao)
        if ok:
            self.mudou.emit()
        return ok

    def tirar(self, id_: str) -> bool:
        """Tira da fila um livro que espera. Se ele já tinha começado numa sessão
        anterior, o Estado dele vai junto (senão a retomada o ofereceria de novo)."""
        item = self.fila.item(id_)
        if item is None or item.situacao != F.NA_FILA:
            return False
        self._descartar_estado(item)
        self.fila.remover(id_)
        self.mudou.emit()
        return True

    def cancelar_tudo(self) -> None:
        """Cancela o atual e tira da fila os que esperam."""
        for item in self.esperando():
            self._descartar_estado(item)
            self.fila.marcar(item.id, F.CANCELADO)
        self.mudou.emit()
        if self.trabalho:
            self.trabalho.cancelar()
        else:
            self.fila_vazia.emit()

    def descartar_tudo(self) -> None:
        """Esquece a fila inteira sem rodar nada (tela de retomada → "Descartar")."""
        for item in self.fila.ativos():
            self._descartar_estado(item)
            self.fila.marcar(item.id, F.CANCELADO)
        self.fila.limpar_finalizados()
        self.mudou.emit()

    @staticmethod
    def _descartar_estado(item: F.ItemFila) -> None:
        if not item.estado_id:
            return
        for e in estado_mod.todos_pendentes():
            if e.id == item.estado_id:
                e.apagar()

    def encerrar(self) -> None:
        """Programa fechando: o livro atual pausa e volta para a fila na próxima abertura."""
        if self.trabalho:
            self.trabalho.encerrar()

    # -- internos -------------------------------------------------------------------
    def _estado_do(self, item: F.ItemFila) -> Estado:
        """Reaproveita o Estado do livro se ele já começou antes (retomada)."""
        if item.estado_id:
            achado = next((e for e in estado_mod.todos_pendentes() if e.id == item.estado_id), None)
            if achado:
                return achado
        e = Estado(
            entrada=item.entrada, pasta_saida=item.pasta_saida, origem=item.origem,
            formato=item.formato, ocr=item.ocr,
        )
        e.salvar()
        return e

    def _fechar(self, situacao: str, **dados) -> None:
        item = self.fila.marcar(self.atual.id, situacao, **dados) if self.atual else None
        self.trabalho = None
        self.atual = None
        self.mudou.emit()
        if item:
            self.terminou_item.emit(item)
        if not self.segurando:
            self.andar()

    def _concluido(self, saida: dict) -> None:
        self._fechar(
            F.PRONTO,
            pt=str(saida["pt"]) if saida.get("pt") else None,
            lado_a_lado=str(saida["lado_a_lado"]) if saida.get("lado_a_lado") else None,
            falhas=int(saida.get("falhas", 0)),
        )

    def _falhou(self, mensagem: str, log: str) -> None:
        self._fechar(F.FALHOU, mensagem=mensagem, log=log)

    def _cancelado(self) -> None:
        self._fechar(F.CANCELADO)
