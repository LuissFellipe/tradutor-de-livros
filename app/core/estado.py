"""Estado do trabalho em disco, para continuar depois de fechar ou desligar.

Retomar não exige guardar o que já foi traduzido: o cache do motor faz isso.
Basta lembrar QUAL trabalho estava em andamento e com quais opções.
"""

from __future__ import annotations

import json
import uuid
from dataclasses import asdict, dataclass, field
from datetime import datetime
from pathlib import Path

from app.core import config

PENDENTES = {"em_andamento", "pausado", "aguardando"}


def _pasta() -> Path:
    p = config.pasta_dados() / "trabalhos"
    p.mkdir(parents=True, exist_ok=True)
    return p


@dataclass
class Estado:
    entrada: str
    pasta_saida: str
    origem: str = "en"
    formato: str = "ambos"
    paginas: str | None = None
    ocr: bool = False  # escaneado com OCR (ver verificar.py)
    situacao: str = "em_andamento"  # em_andamento | pausado | aguardando | concluido | falhou
    tentativas: int = 0
    falhas: list[int] = field(default_factory=list)  # trechos que falharam em cada tentativa
    iniciado_em: str = field(default_factory=lambda: datetime.now().isoformat(timespec="seconds"))
    id: str = field(default_factory=lambda: uuid.uuid4().hex[:12])

    @property
    def arquivo(self) -> Path:
        return _pasta() / f"{self.id}.json"

    def salvar(self) -> None:
        tmp = self.arquivo.with_suffix(".tmp")
        tmp.write_text(json.dumps(asdict(self), ensure_ascii=False, indent=2), encoding="utf-8")
        tmp.replace(self.arquivo)

    def apagar(self) -> None:
        self.arquivo.unlink(missing_ok=True)


def todos_pendentes() -> list[Estado]:
    """Todos os trabalhos pela metade, sem apagar nenhum (a fila pode ter vários)."""
    achados = []
    for arq in _pasta().glob("*.json"):
        try:
            e = Estado(**json.loads(arq.read_text(encoding="utf-8")))
        except (OSError, ValueError, TypeError):
            continue
        if e.situacao in PENDENTES:
            achados.append(e)
    return achados
