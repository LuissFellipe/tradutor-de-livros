"""Como lançar o processo de tradução, rodando do código ou do executável.

Do código, é `python -m app.worker`. Empacotado (PyInstaller) não existe
`python`: o pacote traz um segundo executável, `motor` (`motor.exe` no
Windows), que é o mesmo programa compilado como aplicativo de console e que
roda o worker quando recebe `--motor`. Precisa ser outro executável porque o da
janela é um aplicativo gráfico do Windows, e nele o stdout, por onde o
progresso volta em JSON, não é garantido.

O Qt lança um processo de console sem abrir janela quando quem lança é um
aplicativo gráfico (`CREATE_NO_WINDOW`), então a pessoa não vê terminal.
"""

from __future__ import annotations

import sys
from pathlib import Path

FLAG = "--motor"
RAIZ = Path(__file__).resolve().parents[1]  # pasta que contém o pacote "app"


def empacotado() -> bool:
    return bool(getattr(sys, "frozen", False))


def comando(args: list[str]) -> tuple[str, list[str]]:
    """Programa e argumentos para rodar o worker com `args`."""
    if empacotado():
        nome = "motor.exe" if sys.platform == "win32" else "motor"
        return str(Path(sys.executable).with_name(nome)), [FLAG, *args]
    return sys.executable, ["-m", "app.worker", *args]


def pasta_de_trabalho() -> str:
    """Do código, a raiz do projeto (para o `-m app.worker` achar o pacote)."""
    return str(Path(sys.executable).parent if empacotado() else RAIZ)
