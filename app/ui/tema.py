"""Identidade visual: cores (escuro e claro), fontes embutidas, ícone e folha de estilo.

Referência aprovada em 2026-11-16: fundo quase preto com brilho vermelho,
título grande em Inter bem fechado, painel tipo terminal em mono, caixa de
seleção azul de "canvas", botão principal em pílula.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import (
    QBrush, QColor, QFont, QFontDatabase, QGuiApplication, QIcon, QLinearGradient, QPainter,
    QPixmap,
)

RECURSOS = Path(__file__).resolve().parents[1] / "recursos"
SANS = "Inter"
MONO = "IBM Plex Mono"

VERMELHO = "#FF3B3B"
VERMELHO_ESCURO = "#D0161F"
AZUL = "#3B82F6"


@dataclass(frozen=True)
class Paleta:
    escuro: bool
    fundo: str
    brilho: tuple[int, int, int, int]  # cor do brilho no centro (RGBA)
    tinta: str
    suave: str
    fraco: str
    vidro: str  # rgba() para QSS
    vidro_forte: str
    fio: str
    cta_fundo: str
    cta_tinta: str
    destaque: str  # vermelho para texto
    pontos: tuple[int, int, int, int]
    # o painel de terminal é escuro nos dois temas
    terminal: str = "#16161A"
    terminal_tinta: str = "#F5F5F7"
    terminal_suave: str = "#8A8A93"
    terminal_fraco: str = "#55555E"
    terminal_destaque: str = "#FFB4B4"


ESCURO = Paleta(
    escuro=True, fundo="#08080A", brilho=(225, 25, 40, 120),
    tinta="#F5F5F7", suave="#8A8A93", fraco="#5C5C66",
    vidro="rgba(255,255,255,0.05)", vidro_forte="rgba(255,255,255,0.09)", fio="rgba(255,255,255,0.10)",
    cta_fundo="#F5F5F7", cta_tinta="#0A0A0C", destaque=VERMELHO, pontos=(255, 255, 255, 10),
)
CLARO = Paleta(
    escuro=False, fundo="#F6F6F7", brilho=(235, 40, 50, 80),
    tinta="#0B0B0D", suave="#5F5F69", fraco="#9A9AA3",
    vidro="rgba(255,255,255,0.72)", vidro_forte="rgba(255,255,255,0.95)", fio="rgba(0,0,0,0.10)",
    cta_fundo="#0B0B0D", cta_tinta="#FFFFFF", destaque=VERMELHO_ESCURO, pontos=(0, 0, 0, 14),
)

_atual: Paleta = ESCURO


def atual() -> Paleta:
    return _atual


def sistema_escuro() -> bool:
    esquema = QGuiApplication.styleHints().colorScheme()
    return esquema != Qt.ColorScheme.Light  # desconhecido → escuro (a identidade nasce escura)


def definir(escuro: bool) -> Paleta:
    global _atual
    _atual = ESCURO if escuro else CLARO
    return _atual


def carregar_fontes() -> None:
    for arq in (RECURSOS / "fontes").glob("*.ttf"):
        QFontDatabase.addApplicationFont(str(arq))


def fonte(px: int, peso: int = 400, mono: bool = False, espaco: float = 0.0) -> QFont:
    f = QFont(MONO if mono else SANS)
    f.setPixelSize(px)
    f.setWeight(QFont.Weight(peso))
    if not mono:
        # Inter é fonte variável: sem o eixo "wght" alguns motores desenham
        # tudo no peso regular (o "Aa" do ícone saiu fino).
        f.setVariableAxis(QFont.Tag("wght"), float(peso))
    if espaco:
        f.setLetterSpacing(QFont.SpacingType.AbsoluteSpacing, espaco)
    return f


def gradiente(r: QRectF) -> QLinearGradient:
    g = QLinearGradient(r.topLeft(), r.bottomRight())
    g.setColorAt(0, QColor(VERMELHO))
    g.setColorAt(1, QColor(VERMELHO_ESCURO))
    return g


def desenhar_marca(p: QPainter, r: QRectF) -> None:
    """Quadrado vermelho com "Aa": a marca do app (cabeçalho e ícone)."""
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QBrush(gradiente(r)))
    p.drawRoundedRect(r, r.width() * 0.28, r.width() * 0.28)
    f = fonte(max(6, int(r.height() * 0.46)), 800, espaco=-r.height() * 0.02)
    p.setFont(f)
    p.setPen(QColor("#FFFFFF"))
    p.drawText(r.adjusted(0, -r.height() * 0.02, 0, 0), Qt.AlignmentFlag.AlignCenter, "Aa")


def icone() -> QIcon:
    ic = QIcon()
    for tam in (16, 24, 32, 48, 64, 128, 256):
        pm = QPixmap(tam, tam)
        pm.fill(Qt.GlobalColor.transparent)
        p = QPainter(pm)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setRenderHint(QPainter.RenderHint.TextAntialiasing)
        m = tam * 0.06
        desenhar_marca(p, QRectF(m, m, tam - 2 * m, tam - 2 * m))
        p.end()
        ic.addPixmap(pm)
    return ic


def qss(t: Paleta) -> str:
    return f"""
* {{ font-family: "{SANS}"; color: {t.tinta}; }}
QWidget#raiz, QStackedWidget, QStackedWidget > QWidget {{ background: transparent; }}
QLabel {{ background: transparent; }}
QLabel[papel="titulo"] {{ font-size: 46px; font-weight: 800; letter-spacing: -1.8px; }}
QLabel[papel="titulo2"] {{ font-size: 34px; font-weight: 800; letter-spacing: -1.2px; }}
QLabel[papel="numero"] {{ font-size: 64px; font-weight: 800; letter-spacing: -2.5px; }}
QLabel[papel="sub"] {{ color: {t.suave}; font-size: 15px; }}
QLabel[papel="nota"] {{ color: {t.fraco}; font-size: 12px; }}
QLabel[papel="rotulo"] {{ color: {t.fraco}; font-family: "{MONO}"; font-size: 11px; font-weight: 500; letter-spacing: 1.2px; }}
QLabel[papel="kicker"] {{ color: {t.destaque}; font-family: "{MONO}"; font-size: 11px; font-weight: 500; letter-spacing: 1.2px; }}
QLabel[papel="titulo3"] {{ font-size: 22px; font-weight: 800; letter-spacing: -0.6px; }}
QLabel[papel="corpo"] {{ font-size: 14px; }}
QLabel[papel="explica"] {{
    background: {t.vidro}; border: 1px solid {t.fio}; border-radius: 12px;
    padding: 12px 14px; color: {t.suave}; font-size: 12px;
}}
QDialog#sobre {{ background: {"#0E0E11" if t.escuro else "#FFFFFF"}; }}
QLabel[papel="forte"] {{ font-size: 15px; font-weight: 600; }}
QLabel[papel="suave"] {{ color: {t.suave}; font-size: 13px; }}
QLabel[papel="mono"] {{ font-family: "{MONO}"; font-size: 13px; }}
QLabel[papel="problema"] {{ color: {t.destaque}; font-size: 13px; font-weight: 600; }}
QLabel[papel="alerta"] {{
    background: {t.vidro_forte}; border: 1px solid {t.fio}; border-left: 3px solid {VERMELHO};
    border-radius: 10px; padding: 10px 14px; font-size: 13px;
}}

QLabel[papel="pilula"] {{
    background: {t.vidro_forte}; border: 1px solid {t.fio}; border-radius: 17px;
    padding: 7px 16px; font-size: 13px; font-weight: 600;
}}
QLabel[papel="seta"] {{ color: {t.suave}; font-size: 16px; }}
QLabel[papel="eta"] {{ font-size: 15px; font-weight: 600; }}

QFrame[papel="vidro"] {{ background: {t.vidro}; border: 1px solid {t.fio}; border-radius: 18px; }}
QFrame[papel="cartao"] {{
    background: {"rgba(18,18,22,0.94)" if t.escuro else "rgba(255,255,255,0.96)"};
    border: 1px solid {t.fio}; border-radius: 16px;
}}
QFrame[papel="segmento"] {{
    background: {"rgba(0,0,0,0.35)" if t.escuro else "rgba(0,0,0,0.05)"};
    border: 1px solid {t.fio}; border-radius: 19px;
}}

QPushButton {{
    background: {t.vidro_forte}; border: 1px solid {t.fio}; border-radius: 17px;
    padding: 7px 18px; font-size: 13px; font-weight: 600; min-height: 20px;
}}
QPushButton:hover {{ border-color: {t.suave}; }}
QPushButton:disabled {{ color: {t.fraco}; }}
QPushButton[papel="cta"] {{
    background: {t.cta_fundo}; color: {t.cta_tinta}; border: none; border-radius: 26px;
    font-size: 16px; font-weight: 700; min-height: 52px; max-height: 52px; padding: 0 24px;
}}
QPushButton[papel="cta"]:hover {{ background: {"#FFFFFF" if t.escuro else "#26262B"}; }}
QPushButton[papel="cta"]:disabled {{
    background: {t.vidro_forte}; color: {t.fraco}; border: 1px solid {t.fio};
}}
QPushButton[papel="fantasma"] {{ background: transparent; color: {t.suave}; }}
QPushButton[papel="fantasma"]:disabled {{ color: {t.fraco}; }}
QPushButton[papel="link"] {{
    background: transparent; border: none; color: {t.destaque}; padding: 0; font-size: 13px;
}}
QPushButton[papel="link"]:hover {{ text-decoration: underline; }}
QPushButton[papel="seg"] {{
    background: transparent; border: none; border-radius: 15px; color: {t.suave};
    font-weight: 500; padding: 6px 10px;
}}
QPushButton[papel="seg"]:checked {{ background: {t.cta_fundo}; color: {t.cta_tinta}; font-weight: 600; }}
QPushButton[papel="seg"]:hover:!checked {{ color: {t.tinta}; }}

QComboBox {{
    background: {t.vidro_forte}; border: 1px solid {t.fio}; border-radius: 17px;
    padding: 7px 16px; font-size: 13px; font-weight: 600; min-width: 80px;
}}
QComboBox::drop-down {{ border: none; width: 26px; }}
QComboBox::down-arrow {{ image: url("{(RECURSOS / ("seta-escuro.svg" if t.escuro else "seta-claro.svg")).as_posix()}"); width: 12px; height: 12px; }}
QComboBox QAbstractItemView {{
    background: {"#1B1B20" if t.escuro else "#FFFFFF"}; color: {t.tinta};
    border: 1px solid {t.fio}; selection-background-color: {VERMELHO}; selection-color: #FFFFFF;
    outline: none; padding: 4px;
}}

QScrollArea {{ background: transparent; border: none; }}
QScrollArea > QWidget > QWidget {{ background: transparent; }}
QScrollBar:vertical {{ background: transparent; width: 10px; margin: 2px; }}
QScrollBar::handle:vertical {{ background: {t.fio}; border-radius: 4px; min-height: 30px; }}
QScrollBar::add-line, QScrollBar::sub-line {{ height: 0; }}

QMessageBox {{ background: {"#141418" if t.escuro else "#FFFFFF"}; }}
QMessageBox QLabel {{ font-size: 13px; }}
QToolTip {{ background: {"#1B1B20" if t.escuro else "#FFFFFF"}; color: {t.tinta}; border: 1px solid {t.fio}; }}
"""


