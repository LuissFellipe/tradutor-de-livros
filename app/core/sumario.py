"""Sumário: achar as páginas e trocá-las pela versão traduzida à parte.

O problema (o mesmo do pipeline em shell, `corrigir-sumario.sh`): o motor junta
as linhas do sumário num parágrafo só ("Título.4 Outro título.6 ..."). Traduzir
cada página de sumário SOZINHA, com a separação de linhas curtas mais forte,
devolve cada item à sua linha. Em lote não funciona: uma página diferente (um
sumário resumido, por exemplo) muda a régua e as linhas voltam a grudar.

O worker faz a tradução avulsa; aqui ficam a detecção e a troca, que não
dependem do motor e são testadas em tests/test_sumario.py.
"""

from __future__ import annotations

import os
import re
from pathlib import Path

LIMITE_PAGINAS = 60  # o sumário só é procurado no começo do livro
MIN_LINHAS = 3  # linhas com pontilhado para a página contar como sumário
# Sumário sem pontilhado (ou página de continuação, que só tem pontilhado na
# linha do capítulo): muitas linhas terminando em número de página, quase
# sempre crescente. Medido em 2026-11-16: a regra do pontilhado pegava 5 das 17
# páginas de sumário do *Spark: O Guia Definitivo* e 1 das 7 do *Aprendendo
# Spark*; esta pega todas, e nenhuma página nos 8 livros de texto corrido.
MIN_LINHAS_NUMERADAS = 8
FRACAO_NUMERADAS = 0.4
FRACAO_CRESCENTE = 0.8
FATOR = 1.5  # --short-line-split-factor: quanto maior, mais linhas curtas separadas

# Linha de sumário: termina em pontilhado (". . . . ." ou ".....") seguido do
# número da página, arábico ou romano. A mesma regra do script em shell.
PONTILHADO = re.compile(r"(\.\s*){5,}\s*[0-9ivxlcIVXLC]*\s*$")
# Linha com texto que termina em número de página (arábico ou romano minúsculo).
NUMERADA = re.compile(r"^(?=.*[A-Za-z]).+?[\s.](\d{1,4}|[ivxlc]{1,6})\s*$")
_ROMANOS = {"i": 1, "v": 5, "x": 10, "l": 50, "c": 100}


def _valor(numero: str) -> int:
    """Página como número comparável; romanos (pré-textuais) vêm antes dos arábicos."""
    if numero.isdigit():
        return int(numero)
    total = 0
    for k, c in enumerate(numero):
        v = _ROMANOS[c]
        total += -v if k + 1 < len(numero) and _ROMANOS[numero[k + 1]] > v else v
    return total - 10_000


def e_sumario(texto: str) -> bool:
    linhas = [linha.strip() for linha in texto.splitlines() if linha.strip()]
    if sum(1 for linha in linhas if PONTILHADO.search(linha)) >= MIN_LINHAS:
        return True
    numeros = [_valor(m[1]) for linha in linhas if (m := NUMERADA.match(linha))]
    if len(numeros) < MIN_LINHAS_NUMERADAS or len(numeros) < FRACAO_NUMERADAS * len(linhas):
        return False
    crescentes = sum(b >= a for a, b in zip(numeros, numeros[1:]))
    return crescentes >= FRACAO_CRESCENTE * (len(numeros) - 1)


def _no_intervalo(intervalo: str | None) -> set[int] | None:
    """"1-5,8" -> {1,2,3,4,5,8}. None = o livro todo."""
    if not intervalo:
        return None
    paginas: set[int] = set()
    for parte in intervalo.split(","):
        parte = parte.strip()
        if not parte:
            continue
        if "-" in parte:
            ini, _, fim = parte.partition("-")
            paginas.update(range(int(ini), int(fim) + 1))
        else:
            paginas.add(int(parte))
    return paginas


def paginas_de_sumario(pdf: str | os.PathLike, intervalo: str | None = None) -> list[int]:
    """Números (1 = primeira) das páginas de sumário (ver e_sumario).

    `intervalo` é o mesmo "--paginas" da tradução: página fora dele não foi
    traduzida, então não há o que corrigir nela.
    """
    import pymupdf

    permitidas = _no_intervalo(intervalo)
    achadas: list[int] = []
    with pymupdf.open(pdf) as doc:
        for i in range(min(doc.page_count, LIMITE_PAGINAS)):
            n = i + 1
            if permitidas is not None and n not in permitidas:
                continue
            # sort=True junta na mesma linha o título, o pontilhado e o número,
            # que alguns PDFs gravam como pedaços separados.
            if e_sumario(doc[i].get_text("text", sort=True)):
                achadas.append(n)
    return achadas


def trocar_paginas(alvo: str | os.PathLike, substitutas: dict[int, str | os.PathLike]) -> int:
    """Troca páginas do PDF `alvo` pela primeira página de outro PDF.

    substitutas: {número da página no alvo (1 = primeira): PDF de uma página}.
    Grava num arquivo ao lado e só então substitui o alvo, para nunca deixar
    um PDF pela metade. Devolve quantas páginas foram trocadas.
    """
    import pymupdf

    alvo = Path(alvo)
    trocadas = 0
    with pymupdf.open(alvo) as doc:
        for numero in sorted(substitutas):
            i = numero - 1
            if not 0 <= i < doc.page_count:
                continue
            with pymupdf.open(substitutas[numero]) as nova:
                if nova.page_count == 0:
                    continue
                doc.insert_pdf(nova, from_page=0, to_page=0, start_at=i)
            doc.delete_page(i + 1)  # a antiga foi empurrada uma posição para frente
            trocadas += 1
        if not trocadas:
            return 0
        temporario = alvo.with_name(f".{alvo.name}.sumario")
        doc.save(temporario, garbage=3, deflate=True)
    os.replace(temporario, alvo)
    return trocadas
