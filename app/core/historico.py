"""Lista dos livros já traduzidos (historico.json na pasta de dados)."""

from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path

from app.core import config
from app.core.nomes import nome_curto

LIMITE = 200


def _arquivo() -> Path:
    return config.pasta_dados() / "historico.json"


def listar() -> list[dict]:
    try:
        itens = json.loads(_arquivo().read_text(encoding="utf-8"))
        return itens if isinstance(itens, list) else []
    except (OSError, ValueError):
        return []


def adicionar(entrada: str, pt: str | None, lado_a_lado: str | None, paginas: int | None, falhas: int = 0) -> None:
    itens = listar()
    itens.insert(0, {
        "livro": nome_curto(Path(entrada).name),
        "entrada": entrada,
        "pt": pt,
        "lado_a_lado": lado_a_lado,
        "paginas": paginas,
        "falhas": falhas,
        "quando": datetime.now().isoformat(timespec="seconds"),
    })
    tmp = _arquivo().with_suffix(".tmp")
    tmp.write_text(json.dumps(itens[:LIMITE], ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(_arquivo())


def remover(indice: int) -> None:
    itens = listar()
    if 0 <= indice < len(itens):
        del itens[indice]
        _arquivo().write_text(json.dumps(itens, ensure_ascii=False, indent=2), encoding="utf-8")
