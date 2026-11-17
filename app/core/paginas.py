"""Imagens de páginas do livro para a prévia da janela (original e traduzida)."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

DPI = 100


@dataclass
class Pagina:
    png: bytes  # imagem da página
    largura_pt: float  # tamanho da página em pontos PDF, para posicionar os blocos
    altura_pt: float
    numero: int  # 1 = primeira
    blocos: list[tuple[float, float, float, float]] = field(default_factory=list)  # parágrafos (pt)
    # Todo bloco de texto corrido (não código): x0, y0, x1, y1, corpo da fonte (pt).
    textos: list[tuple[float, float, float, float, float]] = field(default_factory=list)
    # Todo bloco com o tipo (TEXTO, TÍTULO, CÓDIGO, FIGURA, RODAPÉ), para a animação da
    # análise de layout. Tirado do próprio PDF, não do modelo do motor.
    caixas: list[tuple[float, float, float, float, str]] = field(default_factory=list)


def _caixas_tipadas(pagina) -> list[tuple[float, float, float, float, str]]:
    saida = []
    altura = pagina.rect.height
    for b in pagina.get_text("dict").get("blocks", []):
        x0, y0, x1, y1 = b["bbox"]
        if b.get("type") == 1:
            saida.append((x0, y0, x1, y1, "FIGURA"))
            continue
        spans = [s for linha in b.get("lines", []) for s in linha.get("spans", [])]
        if not "".join(s.get("text", "") for s in spans).strip():
            continue
        fonte = spans[0].get("font", "").lower()
        corpo = max(s.get("size", 10) for s in spans)
        if any(m in fonte for m in ("mono", "courier", "code")):
            tipo = "CÓDIGO"
        elif y0 > altura * 0.9:
            tipo = "RODAPÉ"
        elif corpo >= 11 and (y1 - y0) < corpo * 2.2:
            tipo = "TÍTULO"
        else:
            tipo = "TEXTO"
        saida.append((x0, y0, x1, y1, tipo))
    return saida


def folhas(caminho: Path, quantas: int = 8, dpi: int = 45) -> list[bytes]:
    """PNGs pequenos de páginas espalhadas pelo livro, para o folhear da leitura."""
    try:
        import pymupdf

        with pymupdf.open(caminho) as doc:
            n = doc.page_count
            if n == 0:
                return []
            indices = sorted({min(n - 1, int(n * (k + 0.5) / quantas)) for k in range(quantas)})
            return [doc[i].get_pixmap(dpi=dpi).tobytes("png") for i in indices]
    except Exception:  # noqa: BLE001 — enfeite
        return []


def _blocos_de_prosa(pagina) -> list[tuple[float, float, float, float, float]]:
    """Blocos de texto corrido, com o corpo da fonte, para a animação do lado a
    lado. Código (muito símbolo, fonte mono) fica de fora: na tradução ele não muda."""
    saida = []
    for b in pagina.get_text("dict").get("blocks", []):
        if b.get("type") != 0:
            continue
        spans = [s for linha in b.get("lines", []) for s in linha.get("spans", [])]
        texto = "".join(s.get("text", "") for s in spans).strip()
        if len(texto) < 20:
            continue
        letras = sum(c.isalpha() or c.isspace() for c in texto) / len(texto)
        mono = sum("mono" in s.get("font", "").lower() or "courier" in s.get("font", "").lower()
                   or "code" in s.get("font", "").lower() for s in spans) > len(spans) / 2
        if letras < 0.8 or mono:
            continue
        corpo = max((s.get("size", 10) for s in spans), default=10)
        x0, y0, x1, y1 = b["bbox"]
        saida.append((x0, y0, x1, y1, corpo))
    return saida


def _blocos_de_texto(pagina) -> list[tuple[float, float, float, float]]:
    """Parágrafos de verdade. Alguns PDFs trazem cada linha como um bloco; as
    linhas vizinhas (até 10 pt de distância) são juntadas antes de filtrar."""
    linhas = sorted(
        (b for b in pagina.get_text("blocks") if b[6] == 0 and b[4].strip()),
        key=lambda b: (b[1], b[0]),
    )
    grupos: list[list] = []
    for x0, y0, x1, y1, texto, *_ in linhas:
        if grupos:
            g = grupos[-1]
            sobrepoe = min(x1, g[2]) - max(x0, g[0]) > 0
            if sobrepoe and 0 <= y0 - g[3] <= 10:
                g[0], g[1], g[2], g[3] = min(g[0], x0), g[1], max(g[2], x1), y1
                g[4] += len(texto.strip())
                continue
        grupos.append([x0, y0, x1, y1, len(texto.strip())])
    return [
        (g[0], g[1], g[2], g[3]) for g in grupos
        if g[4] >= 120 and (g[3] - g[1]) >= 30
    ]


def renderizar(caminho: Path, indice: int, com_blocos: bool = False) -> Pagina | None:
    try:
        import pymupdf

        with pymupdf.open(caminho) as doc:
            if not 0 <= indice < doc.page_count:
                return None
            pg = doc[indice]
            png = pg.get_pixmap(dpi=DPI).tobytes("png")
            return Pagina(
                png, pg.rect.width, pg.rect.height, indice + 1,
                _blocos_de_texto(pg) if com_blocos else [],
                _blocos_de_prosa(pg) if com_blocos else [],
                _caixas_tipadas(pg) if com_blocos else [],
            )
    except Exception:  # noqa: BLE001 — a prévia é enfeite; nunca deve travar o app
        return None


def pagina_vitrine(caminho: Path) -> Pagina | None:
    """Uma página bonita para mostrar: com dois ou mais parágrafos, longe da capa.

    Procura a partir de 8% do livro (pula capa, créditos e sumário).
    """
    try:
        import pymupdf

        with pymupdf.open(caminho) as doc:
            n = doc.page_count
            if n == 0:
                return None
            inicio = min(n - 1, max(0, int(n * 0.08)))
            candidatas = list(range(inicio, min(n, inicio + 40))) + list(range(0, inicio))
            for i in candidatas:
                if len(_blocos_de_texto(doc[i])) >= 2:
                    break
            else:
                i = inicio
    except Exception:  # noqa: BLE001
        return None
    return renderizar(caminho, i, com_blocos=True)
