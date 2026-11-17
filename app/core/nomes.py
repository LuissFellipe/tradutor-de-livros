"""Nome curto do livro traduzido, tirado do nome do arquivo original.

Livros baixados costumam vir com nomes como
"Learning Spark -- Jules Damji -- 2020 -- O'Reilly -- 9781492050049 -- Anna's Archive.pdf".
A saída fica "Learning Spark (PT).pdf". A mesma limpeza do `nome_curto` do
pipeline em shell (`traduzir.sh`); a lista de exceções dele (`nomes.txt`) era
pessoal e não veio para o app.
"""

from __future__ import annotations

import re

MAX_CARACTERES = 80


def nome_curto(arquivo: str) -> str:
    original = re.sub(r"\.pdf$", "", arquivo, flags=re.IGNORECASE).strip()
    nome = re.sub(r" -- .*", "", original)  # autor, ano, editora, ISBN...
    nome = re.sub(r" ?\(for [^)]*\)", "", nome)  # "(for Beginners)" e afins
    nome = re.sub(r" ?_ ?-? ?", " - ", nome)  # "Título_ Subtítulo" -> "Título - Subtítulo"
    nome = re.sub(r" +", " ", nome)
    nome = re.sub(r" - $", "", nome)
    nome = nome[:MAX_CARACTERES].rstrip(" -")
    return nome or original or "Livro"
