"""Correções de texto aplicadas antes do pedido ao tradutor (e antes do cache).

Medido no *Aprendendo Spark* (2026-11-16), registrando o que o motor manda ao Bing:

1. **Termo de abertura traduzido errado.** "Foreword" volta como "Prefácio", e o
   sumário fica com dois "Prefácio" seguidos (o segundo é o "Preface"). O
   glossário do pdf2zh só vale para tradutores de IA, então a tabela fica aqui.
   Vale para o trecho que é SÓ o termo, com ou sem pontilhado e número de
   página ("Foreword. . . . xiii").

2. **Pedaço de palavra.** A análise de layout cortou o título no meio da
   palavra e mandou "Introd" e "uction to Apache Spark…" como dois trechos. O
   Bing devolve "Introd" igual, e o motor o desenha na fonte original, por cima
   do título traduzido. Um trecho de uma palavra só que NÃO aparece inteiro em
   lugar nenhum do texto do livro, mas é começo de uma palavra que aparece, só
   pode ter sido criado pelo corte: ele é apagado (o resto da frase já traz a
   palavra traduzida). Uma palavra que é um trecho de verdade (um título de uma
   palavra) aparece inteira no próprio livro, então nunca é apagada.
"""

from __future__ import annotations

import json
import os
import re
import unicodedata

VARIAVEL_VOCABULARIO = "TRADUTOR_VOCABULARIO"

# Termos de abertura e fechamento de livro técnico. Só entram termos que o
# tradutor erra ou que precisam ser iguais em todo o livro.
TERMOS = {
    "foreword": "Apresentação",
    "preface": "Prefácio",
    "table of contents": "Sumário",
    "contents": "Sumário",
    "acknowledgments": "Agradecimentos",
    "acknowledgements": "Agradecimentos",
    "afterword": "Posfácio",
    "about the author": "Sobre o autor",
    "about the authors": "Sobre os autores",
    "colophon": "Colofão",
    "index": "Índice",
}

# termo + (pontilhado e/ou número de página, opcionais)
_TERMO = re.compile(
    # O número precisa de espaço ou ponto antes: sem isso, o "d" de "Foreword"
    # passaria por número romano.
    r"^(?P<termo>[A-Za-z][A-Za-z ]*?)(?P<resto>(?:(?:\s*\.)+\s*|\s*(?:\||\{v\d+\})\s*|\s+)(?:\d{1,4}|[ivxlcdm]{1,7})?)?\s*$",
    re.IGNORECASE,
)
_PALAVRA = re.compile(r"[^\W\d_]+")
_FRAGMENTO = re.compile(r"^[^\W\d_]{3,15}$")


def _nfkc(texto: str) -> str:
    return unicodedata.normalize("NFKC", texto)


# Rodapé de página par: "vi | Table of Contents" (o Bing deu "Índice").
# A barra chega ao tradutor como marcador de fórmula: "vi {v1}Table of Contents".
_RODAPE = re.compile(
    r"^(?P<antes>(?:\d{1,4}|[ivxlcdm]{1,7})\s*(?:\||\{v\d+\})\s*)(?P<termo>.+)$", re.IGNORECASE
)


def termo_fixo(texto: str) -> str | None:
    """Tradução fixa para "Foreword", "Preface. . . xv", "vi | Contents" etc., ou None."""
    texto = texto.strip()
    antes = ""
    if r := _RODAPE.match(texto):
        antes, texto = r["antes"], r["termo"]
    m = _TERMO.match(texto)
    if not m:
        return None
    traducao = TERMOS.get(" ".join(m["termo"].split()).lower())
    if traducao is None:
        return None
    return antes + traducao + (m["resto"] or "").rstrip()


def vocabulario(textos) -> set[str]:
    """Palavras inteiras do texto do livro."""
    palavras: set[str] = set()
    for t in textos:
        palavras.update(_PALAVRA.findall(_nfkc(t)))
    return palavras


def e_fragmento(texto: str, palavras: set[str]) -> bool:
    """Trecho que é um pedaço de palavra criado pelo corte do layout."""
    t = _nfkc(texto.strip())
    if not palavras or not _FRAGMENTO.match(t) or t in palavras:
        return False
    return any(len(p) > len(t) and p.startswith(t) for p in palavras)


# --- nomes próprios ----------------------------------------------------------------
# Na etapa do sumário cada linha vai sozinha ao Bing, sem o contexto do parágrafo,
# e um nome que também é palavra comum vira tradução literal: "Spark Stages"
# virou "Estágios de Faísca" (medido em 2026-11-16; no parágrafo inteiro da
# tradução principal saía "Estágios do Spark"). Quem sabe o que é nome é o próprio
# Bing com contexto: na tradução principal, cada palavra com maiúscula é anotada
# como mantida ou traduzida. Na etapa do sumário, se a tradução perde um nome que
# o Bing manteve no resto do livro, o trecho é pedido de novo com o nome entre
# aspas ('"Spark" Stages' -> 'Estágios de "Spark"'), e as aspas saem depois.
# Marcador no lugar do nome ("{v1} Jobs") foi testado e é pior: "{v1} Jó".
VARIAVEL_REGISTRO = "TRADUTOR_REGISTRO_NOMES"
VARIAVEL_NOMES = "TRADUTOR_NOMES"
MIN_OCORRENCIAS = 5
FRACAO_MANTIDA = 0.9
_MAIUSCULA = re.compile(r"\b[A-Z][a-z]{2,}\b")
_ASPAS = ('"{}"', "“{}”", "«{}»", "'{}'")


def maiusculas(texto: str) -> set[str]:
    return set(_MAIUSCULA.findall(_nfkc(texto)))


def nomes_mantidos(linhas) -> set[str]:
    """Lê o registro ("Palavra\t1" = mantida, "\t0" = traduzida) e devolve os nomes."""
    total: dict[str, int] = {}
    mantida: dict[str, int] = {}
    for linha in linhas:
        palavra, _, valor = linha.rstrip("\n").partition("\t")
        if not palavra or valor not in ("0", "1"):
            continue
        total[palavra] = total.get(palavra, 0) + 1
        mantida[palavra] = mantida.get(palavra, 0) + (valor == "1")
    return {
        p for p, n in total.items()
        if n >= MIN_OCORRENCIAS and mantida[p] >= FRACAO_MANTIDA * n
    }


def nomes_perdidos(texto: str, traducao: str, nomes: set[str]) -> set[str]:
    return {p for p in maiusculas(texto) & nomes if p not in traducao}


def entre_aspas(texto: str, nomes: set[str]) -> str:
    for p in nomes:
        texto = re.sub(rf"\b{re.escape(p)}\b", f'"{p}"', texto)
    return texto


def sem_aspas(texto: str, nomes: set[str]) -> str:
    for p in nomes:
        for modelo in _ASPAS:
            texto = texto.replace(modelo.format(p), p)
    return texto


# --- trechos para a tela -------------------------------------------------------------
# A janela mostra os últimos trechos traduzidos (original e português). A tradução
# roda num processo filho do motor, que no Windows não herda o canal JSON do
# worker; por isso os pares vão para um arquivo, que o app lê aos poucos.
VARIAVEL_TRECHOS = "TRADUTOR_TRECHOS"
MIN_PALAVRAS_TELA = 6
_MARCADOR = re.compile(r"\{\s*v\s*\d+\s*\}|<\s*style\s*id\s*=\s*'\s*\d+\s*'\s*>|<\s*/\s*style\s*>")


def limpar_para_tela(texto: str) -> str:
    """Tira os marcadores de fórmula e de estilo que o motor põe no texto."""
    return " ".join(_MARCADOR.sub(" ", texto).split())


def _mostrar(texto: str, traducao: str) -> None:
    caminho = os.environ.get(VARIAVEL_TRECHOS)
    if not caminho or not isinstance(traducao, str):
        return
    en, pt = limpar_para_tela(texto), limpar_para_tela(traducao)
    if len(en.split()) < MIN_PALAVRAS_TELA or en == pt:
        return  # título, número, código: não diz nada na tela
    try:
        with open(caminho, "a", encoding="utf-8") as f:
            f.write(json.dumps({"en": en, "pt": pt}, ensure_ascii=False) + "\n")
    except OSError:
        pass


def _registrar(texto: str, traducao: str) -> None:
    caminho = os.environ.get(VARIAVEL_REGISTRO)
    if not caminho or not isinstance(traducao, str):
        return
    linhas = "".join(f"{p}\t{int(p in traducao)}\n" for p in maiusculas(texto))
    if linhas:
        try:
            with open(caminho, "a", encoding="utf-8") as f:
                f.write(linhas)
        except OSError:
            pass


# --- ligação com o motor (instalada por vigia.instalar) ---------------------------
_listas: dict[str, set[str]] = {}  # caminho -> conteúdo (lido uma vez por processo)


def _carregar(variavel: str = VARIAVEL_VOCABULARIO) -> set[str]:
    caminho = os.environ.get(variavel)
    if not caminho:
        return set()
    if caminho not in _listas:
        try:
            with open(caminho, encoding="utf-8") as f:
                _listas[caminho] = {linha.rstrip("\n") for linha in f if linha.strip()}
        except OSError:
            _listas[caminho] = set()
    return _listas[caminho]


def gravar_vocabulario(pdf: str, destino: str) -> None:
    """Grava as palavras do livro, uma por linha, para os processos do motor."""
    import pymupdf

    with pymupdf.open(pdf) as doc:
        palavras = vocabulario(pg.get_text("text") for pg in doc)
    with open(destino, "w", encoding="utf-8") as f:
        f.write("\n".join(sorted(palavras)))


def instalar() -> None:
    from pdf2zh_next.translator.base_translator import BaseTranslator

    original = BaseTranslator.translate

    def corrigido(self, text, *args, **kwargs):
        # ignore_cache=True só no teste de conexão do motor (translate("Hello")),
        # que precisa da resposta de verdade.
        teste = kwargs.get("ignore_cache", args[0] if args else False)
        if isinstance(text, str) and not teste:
            fixo = termo_fixo(text)
            if fixo is not None:
                return fixo
            if e_fragmento(text, _carregar()):
                return ""
        traducao = original(self, text, *args, **kwargs)
        if not isinstance(text, str) or teste:
            return traducao
        _registrar(text, traducao)
        nomes = _carregar(VARIAVEL_NOMES)
        perdidos = nomes_perdidos(text, traducao, nomes) if nomes else set()
        if perdidos:
            try:
                nova = sem_aspas(original(self, entre_aspas(text, perdidos), *args, **kwargs), perdidos)
            except Exception:  # noqa: BLE001 — a primeira tradução continua valendo
                return traducao
            if not nomes_perdidos(text, nova, nomes):
                traducao = nova
        _mostrar(text, traducao)
        return traducao

    BaseTranslator.translate = corrigido
