"""Remendos no motor que precisam valer também nos processos filhos dele.

Por que existe:

1. **Falha silenciosa.** Quando um trecho não consegue ser traduzido (internet
   caiu, Bing limitou), o BabelDOC engole a exceção, deixa o trecho no idioma
   original e diz que terminou com sucesso. Medido em 2026-11-16: com a conexão
   cortada no meio, saiu um PDF misturando português e inglês, sem nenhuma linha
   de erro no log. Aqui cada falha vira uma linha no arquivo indicado por
   TRADUTOR_FALHAS, que o worker conta no fim.

2. **Bing sem timeout.** O tradutor do Bing usa `requests` sem timeout
   (`read timeout=None` nos logs do pipeline): uma conexão que trava fica parada
   para sempre. Aqui todo pedido do `requests` ganha um timeout padrão.

A tradução roda num processo filho criado pelo pdf2zh_next. No Linux ele herda
os remendos (fork); no Windows (spawn) o filho reimporta o módulo principal do
worker, que chama `instalar()` ao ser importado.
"""

from __future__ import annotations

import os

VARIAVEL = "TRADUTOR_FALHAS"
TIMEOUT_REQUESTS = (30, 90)  # conexão, leitura (segundos)
POUCAS_FALHAS = 3  # ou 2% dos trechos, o que for maior


def poucas(falhas: int, trechos: int) -> bool:
    """Sobrou pouco o bastante para o resultado poder ser entregue (ver trabalho.decidir)."""
    return falhas <= max(POUCAS_FALHAS, int(trechos * 0.02))

_instalado = False


def instalar() -> None:
    global _instalado
    if _instalado:
        return
    _instalado = True
    _timeout_no_requests()
    _contar_falhas()
    from app.worker import correcoes

    correcoes.instalar()  # por fora do contador: correção não é falha


def _timeout_no_requests() -> None:
    import requests

    original = requests.Session.request

    def com_timeout(self, method, url, **kwargs):
        if kwargs.get("timeout") is None:
            kwargs["timeout"] = TIMEOUT_REQUESTS
        return original(self, method, url, **kwargs)

    requests.Session.request = com_timeout


def _registrar(erro: BaseException) -> None:
    caminho = os.environ.get(VARIAVEL)
    if not caminho:
        return
    # A RetryError do tenacity esconde a exceção real; desembrulha para o nome útil.
    real = erro
    try:
        real = erro.last_attempt.exception() or erro  # type: ignore[attr-defined]
    except Exception:  # noqa: BLE001
        pass
    try:
        with open(caminho, "a", encoding="utf-8") as f:
            f.write(f"{type(real).__name__}\t{str(real)[:200]}\n".replace("\n", " ").rstrip() + "\n")
    except OSError:
        pass


def _contar_falhas() -> None:
    from pdf2zh_next.translator.base_translator import BaseTranslator

    for nome in ("translate", "llm_translate"):
        original = getattr(BaseTranslator, nome)

        def embrulho(self, *args, _original=original, **kwargs):
            try:
                return _original(self, *args, **kwargs)
            except BaseException as e:
                _registrar(e)
                raise

        setattr(BaseTranslator, nome, embrulho)


def ler_falhas(caminho: str | os.PathLike) -> list[str]:
    """Nomes das exceções registradas (uma por trecho que falhou)."""
    try:
        with open(caminho, encoding="utf-8") as f:
            return [linha.split("\t", 1)[0] for linha in f if linha.strip()]
    except OSError:
        return []
