"""Confere o PDF antes de começar, para não gastar minutos de análise à toa."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

# Fração do texto em modo invisível (render mode 3) acima da qual o PDF é
# escaneado com OCR, e não um PDF de texto.
FRACAO_INVISIVEL = 0.8
# Abaixo disso por página (média das páginas amostradas), o PDF é foto, não texto.
MIN_CARACTERES_POR_PAGINA = 40
AMOSTRA = 30


@dataclass
class Verificacao:
    ok: bool
    paginas: int | None = None
    problema: str | None = None  # mensagem em português quando ok=False
    ocr: bool = False  # escaneado com camada de OCR: texto invisível sobre a foto


def verificar_pdf(caminho: Path) -> Verificacao:
    try:
        import pymupdf
    except ImportError:  # sem pymupdf, deixa o motor decidir
        return Verificacao(ok=True)

    if not caminho.is_file():
        return Verificacao(False, problema="O arquivo não foi encontrado.")
    try:
        doc = pymupdf.open(caminho)
    except Exception:  # noqa: BLE001
        return Verificacao(False, problema="Este arquivo não abre como PDF. Ele pode estar danificado ou incompleto.")

    with doc:
        if doc.needs_pass:
            return Verificacao(
                False,
                problema="Este PDF está protegido por senha. Abra-o com a senha e salve uma cópia sem proteção.",
            )
        n = doc.page_count
        if n == 0:
            return Verificacao(False, 0, "Este PDF não tem páginas.")

        # Amostra espalhada pelo livro: capa e sumário costumam ter pouco texto.
        passo = max(1, n // AMOSTRA)
        indices = list(range(0, n, passo))[:AMOSTRA]
        caracteres = 0
        try:
            for i in indices:
                caracteres += len(doc[i].get_text("text").strip())
        except Exception:  # noqa: BLE001
            return Verificacao(False, n, "Não foi possível ler o texto deste PDF. Ele pode estar danificado.")

        if caracteres / len(indices) < MIN_CARACTERES_POR_PAGINA:
            return Verificacao(
                False,
                n,
                "Este PDF é uma foto das páginas e não tem texto para traduzir. "
                "Ele precisa passar por reconhecimento de texto (OCR) antes.",
            )
        return Verificacao(True, n, ocr=_texto_invisivel(doc, indices[:10]))


def _texto_invisivel(doc, indices: list[int]) -> bool:
    """Escaneado com OCR: quase todo o texto está em modo invisível (tipo 3)."""
    total = invisivel = 0
    try:
        for i in indices:
            for trecho in doc[i].get_texttrace():
                n = len(trecho["chars"])
                total += n
                if trecho["type"] == 3:
                    invisivel += n
    except Exception:  # noqa: BLE001
        return False
    return total > 0 and invisivel / total >= FRACAO_INVISIVEL
