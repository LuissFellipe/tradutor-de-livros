"""Locais de dados e preferências do programa."""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

NOME_APP = "Tradutor de Livros"


def pasta_dados() -> Path:
    """Pasta de dados do usuário (cache, logs, estado). Nunca a pasta de instalação."""
    if sys.platform == "win32":
        base = Path(os.environ.get("LOCALAPPDATA", Path.home() / "AppData" / "Local"))
        pasta = base / "TradutorDeLivros"
    elif sys.platform == "darwin":
        pasta = Path.home() / "Library" / "Application Support" / "TradutorDeLivros"
    else:
        base = Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local" / "share")
        pasta = base / "tradutor-de-livros"
    pasta.mkdir(parents=True, exist_ok=True)
    return pasta


def pasta_logs() -> Path:
    p = pasta_dados() / "logs"
    p.mkdir(parents=True, exist_ok=True)
    return p


def pasta_motor() -> Path:
    """HOME do processo de tradução: o motor guarda ali modelos, fontes e o cache
    de trechos já traduzidos (em vez de espalhar por ~/.cache e ~/.config)."""
    p = pasta_dados() / "motor"
    p.mkdir(parents=True, exist_ok=True)
    return p


def _documentos() -> Path:
    if sys.platform.startswith("linux"):
        try:
            saida = subprocess.run(
                ["xdg-user-dir", "DOCUMENTS"], capture_output=True, text=True, timeout=5
            ).stdout.strip()
            if saida and Path(saida).is_dir() and Path(saida) != Path.home():
                return Path(saida)
        except (OSError, subprocess.SubprocessError):
            pass
    for nome in ("Documentos", "Documents"):
        if (Path.home() / nome).is_dir():
            return Path.home() / nome
    return Path.home()


def pasta_saida_padrao() -> Path:
    return _documentos() / "Livros traduzidos"


# --- preferências (config.json na pasta de dados) ----------------------------

PADRAO = {
    "pasta_saida": None,  # None = Documentos/Livros traduzidos
    "origem": "en",
    "formato": "ambos",
    "aviso_visto": False,
}


def _arquivo() -> Path:
    return pasta_dados() / "config.json"


def carregar() -> dict:
    prefs = dict(PADRAO)
    try:
        prefs.update(json.loads(_arquivo().read_text(encoding="utf-8")))
    except (OSError, ValueError):
        pass
    return prefs


def salvar(prefs: dict) -> None:
    tmp = _arquivo().with_suffix(".tmp")
    tmp.write_text(json.dumps(prefs, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(_arquivo())
