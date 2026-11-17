"""Fila de livros: vários livros na lista, traduzidos UM DE CADA VEZ, em sequência.

Por que não em paralelo:
- O Bing limita pedidos por IP. Dois livros ao mesmo tempo dividem o mesmo
  limite e os dois param juntos na espera de 30 min: o total não fica mais rápido.
- Cada tradução é um processo pesado (modelo de layout, PDF inteiro em memória);
  nesta máquina o systemd-oomd já fechou o terminal por menos.
- O pipeline em shell (`traduzir.sh`) que funciona há meses também é sequencial.

Este módulo é só a lista em disco (`fila.json` na pasta de dados), sem Qt. Quem
anda a fila é o `executor.py`, que cria um `Trabalho` por item. O progresso de
cada livro continua no `Estado` (pasta `trabalhos/`), ligado ao item por
`estado_id`: retomar um livro é o mesmo mecanismo de antes.
"""

from __future__ import annotations

import json
import uuid
from dataclasses import asdict, dataclass, field, fields
from datetime import datetime
from pathlib import Path

from app.core import config

# na_fila → traduzindo → pronto | falhou | cancelado
# traduzindo → na_fila quando o programa fecha no meio (volta para o topo).
NA_FILA, TRADUZINDO, PRONTO, FALHOU, CANCELADO = "na_fila", "traduzindo", "pronto", "falhou", "cancelado"
ATIVOS = {NA_FILA, TRADUZINDO}
FINAIS = {PRONTO, FALHOU, CANCELADO}


@dataclass
class ItemFila:
    entrada: str
    pasta_saida: str
    origem: str = "en"
    formato: str = "ambos"
    ocr: bool = False
    paginas_livro: int | None = None  # do verificar_pdf, para a previsão de tempo
    situacao: str = NA_FILA
    estado_id: str | None = None  # Estado (trabalhos/<id>.json) do livro em andamento
    pt: str | None = None  # resultado
    lado_a_lado: str | None = None
    falhas: int = 0  # trechos que ficaram sem tradução no resultado entregue
    mensagem: str = ""  # por que falhou, para a pessoa
    log: str | None = None  # registro técnico da falha
    adicionado_em: str = field(default_factory=lambda: datetime.now().isoformat(timespec="seconds"))
    id: str = field(default_factory=lambda: uuid.uuid4().hex[:12])

    @classmethod
    def de_dict(cls, dados: dict) -> ItemFila:
        conhecidos = {f.name for f in fields(cls)}
        return cls(**{k: v for k, v in dados.items() if k in conhecidos})


class Fila:
    """A lista, gravada a cada mudança. Use `Fila.carregar()`."""

    def __init__(self, itens: list[ItemFila] | None = None, arquivo: Path | None = None):
        self.itens: list[ItemFila] = itens or []
        self._arquivo = arquivo or config.pasta_dados() / "fila.json"

    # -- disco ------------------------------------------------------------------
    @classmethod
    def carregar(cls, arquivo: Path | None = None) -> Fila:
        arquivo = arquivo or config.pasta_dados() / "fila.json"
        try:
            dados = json.loads(arquivo.read_text(encoding="utf-8"))
            itens = [ItemFila.de_dict(d) for d in dados if isinstance(d, dict)]
        except (OSError, ValueError, TypeError):
            itens = []  # fila ilegível não pode travar a abertura
        fila = cls(itens, arquivo)
        # O programa fechou no meio de um livro: ele volta para a fila, no topo,
        # e o Estado ligado a ele faz a retomada (o cache do motor guarda o resto).
        for item in fila.itens:
            if item.situacao == TRADUZINDO:
                item.situacao = NA_FILA
        return fila

    def salvar(self) -> None:
        tmp = self._arquivo.with_suffix(".tmp")
        tmp.write_text(json.dumps([asdict(i) for i in self.itens], ensure_ascii=False, indent=2), encoding="utf-8")
        tmp.replace(self._arquivo)

    # -- consulta ---------------------------------------------------------------
    def item(self, id_: str) -> ItemFila | None:
        return next((i for i in self.itens if i.id == id_), None)

    def ativos(self) -> list[ItemFila]:
        return [i for i in self.itens if i.situacao in ATIVOS]

    def proximo(self) -> ItemFila | None:
        """O que deve rodar agora: o que já estava traduzindo, senão o primeiro da fila."""
        return next((i for i in self.itens if i.situacao == TRADUZINDO), None) or next(
            (i for i in self.itens if i.situacao == NA_FILA), None
        )

    def posicao(self, id_: str) -> tuple[int, int]:
        """(n, total) entre os ativos, para "livro 2 de 5". (0, total) se não está ativo."""
        ativos = self.ativos()
        for n, i in enumerate(ativos, 1):
            if i.id == id_:
                return n, len(ativos)
        return 0, len(ativos)

    # -- mudanças ---------------------------------------------------------------
    def adicionar(self, entrada: str | Path, pasta_saida: str | Path, topo: bool = False, **opcoes) -> ItemFila | None:
        """Põe no fim (ou no topo). O mesmo arquivo já ativo na fila não entra de novo (devolve None)."""
        entrada = str(Path(entrada))
        if any(i.entrada == entrada for i in self.ativos()):
            return None
        item = ItemFila(entrada=entrada, pasta_saida=str(pasta_saida), **opcoes)
        if topo:
            self.itens.insert(0, item)
        else:
            self.itens.append(item)
        self.salvar()
        return item

    def remover(self, id_: str) -> bool:
        """Tira da lista. O que está traduzindo não sai por aqui: cancele antes."""
        item = self.item(id_)
        if item is None or item.situacao == TRADUZINDO:
            return False
        self.itens.remove(item)
        self.salvar()
        return True

    def mover(self, id_: str, nova_posicao: int) -> bool:
        """Muda a ordem entre os que esperam (0 = o próximo a rodar)."""
        item = self.item(id_)
        if item is None or item.situacao != NA_FILA:
            return False
        esperando = [i for i in self.itens if i.situacao == NA_FILA]
        esperando.remove(item)
        esperando.insert(max(0, min(nova_posicao, len(esperando))), item)
        resto = iter(esperando)
        self.itens = [next(resto) if i.situacao == NA_FILA else i for i in self.itens]
        self.salvar()
        return True

    def marcar(self, id_: str, situacao: str, **dados) -> ItemFila | None:
        item = self.item(id_)
        if item is None:
            return None
        item.situacao = situacao
        for chave, valor in dados.items():
            if hasattr(item, chave):
                setattr(item, chave, valor)
        self.salvar()
        return item

    def limpar_finalizados(self) -> int:
        """Tira da lista os prontos, falhos e cancelados (o histórico guarda os prontos)."""
        antes = len(self.itens)
        self.itens = [i for i in self.itens if i.situacao not in FINAIS]
        self.salvar()
        return antes - len(self.itens)
