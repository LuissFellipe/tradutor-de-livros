"""Converte os eventos do pdf2zh_next/BabelDOC no protocolo JSON do app.

Fica separado do __main__ para poder ser testado sem carregar o motor.

Protocolo (uma linha JSON por evento no stdout do subprocesso):
  {"tipo": "etapa", "texto": "Preparando..."}
  {"tipo": "progresso", "porcento": 42.0, "etapa": "Traduzindo o texto",
   "atual": 120, "total": 800}
  {"tipo": "concluido", "pt": "/caminho.pdf" | null, "lado_a_lado": "/caminho.pdf" | null}
  {"tipo": "erro", "mensagem": "texto em português", "detalhe": "texto técnico"}
"""

from __future__ import annotations

ETAPAS = {
    "Parse PDF and Create Intermediate Representation": "Lendo o PDF",
    "DetectScannedFile": "Verificando se o PDF tem texto",
    "Parse Page Layout": "Analisando o layout das páginas",
    "Parse Table": "Analisando tabelas",
    "Parse Paragraphs": "Separando os parágrafos",
    "Parse Formulas and Styles": "Identificando fórmulas e estilos",
    "Automatic Term Extraction": "Extraindo termos",
    "Translate Paragraphs": "Traduzindo o texto",
    "Typesetting": "Encaixando o texto traduzido",
    "Add Fonts": "Adicionando fontes",
    "Generate drawing instructions": "Desenhando as páginas",
    "Subset font": "Otimizando fontes",
    "Save PDF": "Salvando o PDF",
}


# As 13 etapas do motor agrupadas nas 4 fases que a pessoa vê.
FASES = ["Ler o PDF", "Analisar o layout das páginas", "Traduzir o texto", "Montar o PDF em português"]
FASE_DA_ETAPA = {
    "Parse PDF and Create Intermediate Representation": 0,
    "DetectScannedFile": 0,
    "Parse Page Layout": 1,
    "Parse Table": 1,
    "Parse Paragraphs": 1,
    "Parse Formulas and Styles": 1,
    "Automatic Term Extraction": 2,
    "Translate Paragraphs": 2,
    "Typesetting": 3,
    "Add Fonts": 3,
    "Generate drawing instructions": 3,
    "Subset font": 3,
    "Save PDF": 3,
}


def nome_etapa(stage: str) -> str:
    return ETAPAS.get(stage, stage)


def de_progresso(evento: dict) -> dict:
    return {
        "tipo": "progresso",
        "porcento": float(evento.get("overall_progress", 0.0)),
        "etapa": nome_etapa(evento.get("stage", "")),
        "atual": int(evento.get("stage_current", 0) or 0),
        "total": int(evento.get("stage_total", 0) or 0),
        "fase": FASE_DA_ETAPA.get(evento.get("stage", ""), -1),
    }


# Classes de erro: o orquestrador decide pela classe se espera e tenta de novo
# (rede, limite) ou se para e explica (o resto).
MENSAGENS = {
    "escaneado": (
        "Este PDF é uma foto das páginas e não tem texto para traduzir. "
        "Ele precisa passar por reconhecimento de texto (OCR) antes."
    ),
    "senha": "Este PDF está protegido por senha. Abra-o com a senha e salve uma cópia sem proteção.",
    "rede": "Não foi possível falar com o serviço de tradução. Confira a internet.",
    "limite": (
        "O serviço de tradução limitou os pedidos por enquanto. "
        "O que já foi traduzido não se perde."
    ),
    "arquivo": "O arquivo não foi encontrado ou está danificado.",
    "outro": "A tradução parou por um erro inesperado. Os detalhes técnicos estão no registro.",
}

REDE = (
    "connectionerror", "connecterror", "proxyerror", "readtimeout", "connecttimeout",
    "timeout", "timed out", "network", "name resolution", "connection refused",
    "connection reset", "remotedisconnected", "sslerror",
)


def classificar(texto: str) -> str:
    t = texto.lower()
    if "scanned" in t:
        return "escaneado"
    if "password" in t or "encrypt" in t:
        return "senha"
    if "429" in t or "too many requests" in t or "rate limit" in t:
        return "limite"
    if any(p in t for p in REDE):
        return "rede"
    if "no such file" in t or "not found" in t or "file does not exist" in t or "cannot open" in t:
        return "arquivo"
    return "outro"


def mensagem_de_erro(texto: str) -> str:
    return MENSAGENS[classificar(texto)]


def de_erro(texto: str) -> dict:
    classe = classificar(texto)
    return {"tipo": "erro", "classe": classe, "mensagem": MENSAGENS[classe], "detalhe": texto.strip()}
