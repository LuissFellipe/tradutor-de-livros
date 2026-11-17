"""Componentes desenhados à mão: fundo, canvas da página, terminal, barra, segmentado."""

from __future__ import annotations

from PySide6.QtCore import QEasingCurve, QPointF, QRectF, Qt, QVariantAnimation, Signal
from PySide6.QtGui import QBrush, QColor, QFont, QImage, QLinearGradient, QPainter, QPainterPath, QPen, QRadialGradient
from PySide6.QtWidgets import QButtonGroup, QFrame, QHBoxLayout, QPushButton, QSizePolicy, QWidget

from app.core.paginas import Pagina
from app.ui import tema


def _rgba(c: tuple[int, int, int, int]) -> QColor:
    return QColor(*c)


class Fundo(QWidget):
    """Fundo quase preto (ou claro), brilho vermelho e pontinhos de canvas."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("raiz")
        self.brilho = QPointF(0.74, 0.5)  # posição relativa do brilho

    def paintEvent(self, e):
        t = tema.atual()
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.fillRect(self.rect(), QColor(t.fundo))
        c = QPointF(self.width() * self.brilho.x(), self.height() * self.brilho.y())
        g = QRadialGradient(c, max(self.width(), self.height()) * 0.45)
        r, gg, b, a = t.brilho
        g.setColorAt(0.0, QColor(r, gg, b, a))
        g.setColorAt(0.5, QColor(int(r * 0.75), int(gg * 0.6), int(b * 0.75), a // 3))
        g.setColorAt(1.0, QColor(0, 0, 0, 0))
        p.fillRect(self.rect(), QBrush(g))
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(_rgba(t.pontos))
        for x in range(10, self.width(), 24):
            for y in range(10, self.height(), 24):
                p.drawEllipse(QPointF(x, y), 0.9, 0.9)


class Marca(QWidget):
    def __init__(self, tam: int = 26, parent=None):
        super().__init__(parent)
        self.setFixedSize(tam, tam)

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        tema.desenhar_marca(p, QRectF(0, 0, self.width(), self.height()))


class Barra(QWidget):
    """Barra fina com gradiente vermelho."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedHeight(6)
        self.valor = 0.0  # 0..1

    def definir(self, v: float):
        self.valor = max(0.0, min(1.0, v))
        self.update()

    def paintEvent(self, e):
        t = tema.atual()
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        r = QRectF(0, 0, self.width(), self.height())
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(255, 255, 255, 22) if t.escuro else QColor(0, 0, 0, 18))
        p.drawRoundedRect(r, 3, 3)
        if self.valor > 0:
            cheio = QRectF(0, 0, max(6.0, r.width() * self.valor), r.height())
            p.setBrush(QBrush(tema.gradiente(QRectF(0, 0, r.width(), r.height()))))
            p.drawRoundedRect(cheio, 3, 3)


class Placar(QWidget):
    """Progresso em três colunas: PRONTO · FALTAM · TERMINA, com a barra fina em cima.

    O peso dos números vai pela fonte (tema.fonte), não pelo QSS: o Inter é
    variável e o "font-weight" do QSS não chega ao eixo de peso em todo sistema
    (no KDE o "17%" saía fino).
    """

    ROTULOS = ("PRONTO", "FALTAM", "TERMINA")

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedHeight(88)
        self.valor = 0.0
        self.valores = ["0%", "…", "—"]

    def definir(self, valor: float | None = None, faltam: str | None = None, termina: str | None = None):
        if valor is not None:
            self.valor = max(0.0, min(1.0, valor))
            self.valores[0] = f"{self.valor * 100:.0f}%"
        if faltam is not None:
            self.valores[1] = faltam
        if termina is not None:
            self.valores[2] = termina
        self.update()

    def _caber(self, p: QPainter, texto: str, px: int, largura: float):
        """Maior fonte (até px) em que o texto cabe na coluna."""
        while px > 14:
            f = tema.fonte(px, 800, espaco=-px * 0.035)
            p.setFont(f)
            if p.fontMetrics().horizontalAdvance(texto) <= largura:
                return f
            px -= 2
        return tema.fonte(14, 700)

    def paintEvent(self, e):
        t = tema.atual()
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        w = self.width()
        # barra
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(255, 255, 255, 22) if t.escuro else QColor(0, 0, 0, 18))
        p.drawRoundedRect(QRectF(0, 0, w, 4), 2, 2)
        if self.valor > 0:
            p.setBrush(QBrush(tema.gradiente(QRectF(0, 0, w, 4))))
            p.drawRoundedRect(QRectF(0, 0, max(4.0, w * self.valor), 4), 2, 2)
        # colunas
        larg = w / 3
        for i, (rotulo, valor) in enumerate(zip(self.ROTULOS, self.valores)):
            x = i * larg + (16 if i else 0)
            util = larg - (16 if i else 0) - 8
            if i:
                p.setPen(QPen(QColor(255, 255, 255, 30) if t.escuro else QColor(0, 0, 0, 28), 1))
                p.drawLine(QPointF(i * larg, 22), QPointF(i * larg, 84))
            p.setFont(tema.fonte(11, 500, mono=True, espaco=1.2))
            p.setPen(QColor(t.destaque if i == 0 else t.fraco))
            p.drawText(QPointF(x, 32), rotulo)
            p.setFont(self._caber(p, valor, 44 if i == 0 else 30, util))
            p.setPen(QColor(t.tinta))
            p.drawText(QRectF(x, 38, util, 48), Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, valor)


class Segmentado(QFrame):
    """Escolha única em pílula (ex.: Só português | Lado a lado | Os dois)."""

    mudou = Signal(str)

    def __init__(self, opcoes: list[tuple[str, str]], parent=None):
        super().__init__(parent)
        self.setProperty("papel", "segmento")
        self.grupo = QButtonGroup(self)
        self.grupo.setExclusive(True)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(3, 3, 3, 3)
        lay.setSpacing(2)
        self._botoes: dict[str, QPushButton] = {}
        for rotulo, valor in opcoes:
            b = QPushButton(rotulo)
            b.setProperty("papel", "seg")
            b.setCheckable(True)
            b.setCursor(Qt.CursorShape.PointingHandCursor)
            b.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
            b.clicked.connect(lambda _=False, v=valor: self.mudou.emit(v))
            self.grupo.addButton(b)
            lay.addWidget(b)
            self._botoes[valor] = b

    def valor(self) -> str:
        for v, b in self._botoes.items():
            if b.isChecked():
                return v
        return next(iter(self._botoes))

    def definir(self, valor: str):
        (self._botoes.get(valor) or next(iter(self._botoes.values()))).setChecked(True)


class Terminal(QWidget):
    """Painel escuro com bolinhas de janela e um log em mono.

    linhas: lista de (estado, texto, detalhe), estado em
    titulo | feito | atual | pendente | aviso.
    """

    def __init__(self, titulo: str = "Tradução", parent=None):
        super().__init__(parent)
        self.titulo = titulo
        self.linhas: list[tuple[str, str, str]] = []
        self.setMinimumHeight(220)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)

    def definir(self, linhas: list[tuple[str, str, str]]):
        self.linhas = linhas
        self.setFixedHeight(50 + 28 * max(4, len(linhas)) + 6)
        self.update()

    def paintEvent(self, e):
        t = tema.atual()
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        r = QRectF(0.5, 0.5, self.width() - 1, self.height() - 1)
        p.setPen(QPen(QColor(255, 255, 255, 26), 1))
        p.setBrush(QColor(t.terminal))
        p.drawRoundedRect(r, 14, 14)
        p.drawLine(QPointF(r.left(), 34), QPointF(r.right(), 34))
        for i, cor in enumerate(("#FF5F57", "#FEBC2E", "#28C840")):
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(cor))
            p.drawEllipse(QPointF(18 + i * 16, 17), 5, 5)
        p.setFont(tema.fonte(12, 500, mono=True))
        p.setPen(QColor(t.terminal_suave))
        p.drawText(QRectF(0, 0, self.width(), 34), Qt.AlignmentFlag.AlignCenter, self.titulo)

        mono = tema.fonte(13, 400, mono=True)
        p.setFont(mono)
        fm = p.fontMetrics()
        y = 64
        for estado, texto, detalhe in self.linhas:
            marca, cor_m, cor_t = {
                "titulo": ("›", t.terminal_tinta, t.terminal_tinta),
                "feito": ("●", t.terminal_suave, t.terminal_suave),
                "atual": ("●", tema.VERMELHO, t.terminal_destaque),
                "pendente": ("○", t.terminal_fraco, t.terminal_fraco),
                "aviso": ("!", tema.VERMELHO, t.terminal_destaque),
            }[estado]
            p.setPen(QColor(cor_m))
            p.drawText(QPointF(20, y), marca)
            largura = self.width() - 62
            linha = fm.elidedText(texto, Qt.TextElideMode.ElideMiddle, largura)
            p.setPen(QColor(cor_t))
            p.drawText(QPointF(42, y), linha)
            if detalhe:
                x = 42 + fm.horizontalAdvance(linha) + 10
                if x < self.width() - 40:
                    p.setPen(QColor(t.terminal_fraco if estado != "atual" else t.terminal_suave))
                    p.drawText(QPointF(x, y), fm.elidedText(detalhe, Qt.TextElideMode.ElideRight, self.width() - x - 20))
            y += 28


class Canvas(QWidget):
    """Lado direito: a página do livro como num canvas de design.

    modos:
      vazio       quadro tracejado para arrastar o PDF
      livro       a página do livro
      pronto      original apagado atrás, tradução na frente
      lendo       páginas reais do livro passando de uma pilha para outra (fase 1)
      layout      a página vitrine com as caixas de cada bloco aparecendo (fase 2)
      traduzindo  original e português lado a lado (como a prévia do PDFMathTranslate):
                  uma varredura desce pela página da direita e troca o inglês dos
                  parágrafos pelo português dos trechos que acabaram de voltar
    """

    def __init__(self, parent=None):
        super().__init__(parent)
        self.modo = "vazio"
        self.original: QImage | None = None
        self.traduzida: QImage | None = None
        self.pagina: Pagina | None = None
        self.legenda = ""
        self.trechos: list[dict] = []  # [{"en", "pt"}], o mais novo por último
        self.vitrine: Pagina | None = None  # página com parágrafos, para o lado a lado
        self._img_vitrine: QImage | None = None
        self._folhas: list[QImage] = []  # páginas pequenas para o folhear
        self._volta = 0  # quantas páginas já passaram no folhear
        # Uma animação em loop para os três modos animados; a duração muda por modo.
        self._varredura = 0.0
        self._anim = QVariantAnimation(self)
        self._anim.setDuration(7000)
        self._anim.setStartValue(0.0)
        self._anim.setEndValue(1.0)
        self._anim.setLoopCount(-1)
        self._anim.valueChanged.connect(self._animar)
        self._anim.currentLoopChanged.connect(self._virou)
        # Ponto "ao vivo" pulsando ao lado de PORTUGUÊS.
        self._pulso = 0.0
        self._anim_pulso = QVariantAnimation(self)
        self._anim_pulso.setDuration(1600)
        self._anim_pulso.setStartValue(0.0)
        self._anim_pulso.setKeyValueAt(0.5, 1.0)
        self._anim_pulso.setEndValue(0.0)
        self._anim_pulso.setEasingCurve(QEasingCurve.Type.InOutSine)
        self._anim_pulso.setLoopCount(-1)
        self._anim_pulso.valueChanged.connect(self._pulsar)
        self._arrastando = False
        self.rodape: QWidget | None = None  # cartão do arquivo, sobreposto embaixo
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self.setMinimumWidth(360)

    # -- dados ----------------------------------------------------------------
    def definir_pagina(self, pagina: Pagina | None):
        self.pagina = pagina
        self.original = QImage.fromData(pagina.png) if pagina else None
        self.update()

    def definir_traduzida(self, pagina: Pagina | None):
        self.traduzida = QImage.fromData(pagina.png) if pagina else None
        self.update()

    def definir_trechos(self, trechos: list[dict]):
        self.trechos = trechos[-12:]
        self.update()

    def definir_vitrine(self, pagina: Pagina | None):
        if pagina is self.vitrine:
            return
        self.vitrine = pagina
        self._img_vitrine = QImage.fromData(pagina.png) if pagina else None
        self.update()

    def definir_folhas(self, pngs: list[bytes]):
        self._folhas = [QImage.fromData(b) for b in pngs]
        self._folhas = [i for i in self._folhas if not i.isNull()]
        self.update()

    def _animar(self, v):
        self._varredura = float(v)
        self.update()

    def _virou(self, _):
        self._volta += 1

    def _pulsar(self, v):
        self._pulso = float(v)
        self.update()

    DURACAO = {"lendo": 1300, "layout": 6000, "traduzindo": 7000}

    def definir_modo(self, modo: str, legenda: str = ""):
        mudou = modo != self.modo
        self.modo = modo
        animado = modo in self.DURACAO
        if mudou and animado:
            self._anim.stop()
            self._anim.setDuration(self.DURACAO[modo])
        for anim in (self._anim, self._anim_pulso):
            if animado and anim.state() != QVariantAnimation.State.Running:
                anim.start()
            elif not animado:
                anim.stop()
        self.legenda = legenda
        self._posicionar_rodape()
        self.update()

    def destacar_arraste(self, ativo: bool):
        self._arrastando = ativo
        self.update()

    def resizeEvent(self, e):
        self._posicionar_rodape()

    def _posicionar_rodape(self):
        if not self.rodape:
            return
        visivel = self.modo == "livro" and self.original is not None
        self.rodape.setVisible(visivel)
        if visivel:
            w = min(420, self.width() - 20)
            h = self._altura_rodape(w)
            area = self._area_livro()
            # logo abaixo da página, sem cobrir nada (antes ficava por cima do pé da capa)
            self.rodape.setGeometry(int((self.width() - w) / 2), int(area.bottom() + 16), int(w), h)

    def _altura_rodape(self, largura: int) -> int:
        """Altura do cartão na largura dada: com texto que quebra, o sizeHint mente."""
        r = self.rodape
        if r.layout():
            r.layout().activate()
        return r.heightForWidth(largura) if r.hasHeightForWidth() else r.sizeHint().height()

    def _area_livro(self) -> QRectF:
        """Onde a página vai no modo livro. Com o cartão do arquivo embaixo, a
        página encolhe para os dois caberem acima da legenda."""
        if not (self.rodape and self.rodape.isVisibleTo(self) and self.original is not None):
            return self._area_pagina(self.original)
        h_cartao = self._altura_rodape(min(420, self.width() - 20)) + 16
        livre = self.height() - 40 - 24  # legenda embaixo, folga em cima
        escala = max(0.3, (livre - h_cartao) / self.height())
        area = self._area_pagina(self.original, escala)
        topo = (self.height() - 40 - (area.height() + h_cartao)) / 2
        return QRectF(area.x(), topo, area.width(), area.height())

    # -- desenho --------------------------------------------------------------
    def _area_pagina(self, img: QImage | None, escala: float = 0.84, dx: float = 0.0, dy: float = 0.0) -> QRectF:
        if img is None or img.isNull():
            return QRectF()
        disp_w, disp_h = self.width() * 0.78, self.height() * escala
        prop = img.width() / img.height()
        h = disp_h
        w = h * prop
        if w > disp_w:
            w = disp_w
            h = w / prop
        x = (self.width() - w) / 2 + dx
        y = (self.height() - h) / 2 - 18 + dy
        return QRectF(x, y, w, h)

    def _desenhar_pagina(self, p: QPainter, img: QImage, r: QRectF, opac: float = 1.0, sombra: bool = True):
        if sombra:
            p.setPen(Qt.PenStyle.NoPen)
            for i in range(12, 0, -2):
                p.setBrush(QColor(0, 0, 0, 16 if tema.atual().escuro else 8))
                p.drawRoundedRect(r.adjusted(-i, -i + 8, i, i + 8), 10, 10)
        p.save()
        p.setOpacity(opac)
        caminho = QPainterPath()
        caminho.addRoundedRect(r, 6, 6)
        p.setClipPath(caminho)
        p.drawImage(r, img)
        p.restore()
        if not tema.atual().escuro:
            p.setPen(QPen(QColor(0, 0, 0, 30), 1))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawRoundedRect(r, 6, 6)

    def _rotulo(self, p: QPainter, x: float, y: float, s: str, forte: bool = False):
        t = tema.atual()
        p.setFont(tema.fonte(10, 500, mono=True, espaco=1.2))
        p.setPen(QColor(t.suave if forte else t.fraco))
        p.drawText(QPointF(x, y), s)

    REQUISITO = ("O PDF precisa ter texto selecionável",
                 "Livro escaneado, foto de página ou impressão digitalizada não serve.")

    def _requisito(self, p: QPainter, t, r: QRectF) -> float:
        """O que o PDF precisa ter, no pé do quadro onde ele é escolhido.
        Devolve o topo da caixa, para o resto do quadro se centrar acima dela."""
        titulo, corpo = self.REQUISITO
        largura = min(r.width() - 56, 520.0)  # numa janela larga não estica o quadro todo
        f_titulo, f_corpo = tema.fonte(13, 600), tema.fonte(12)
        flags = Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop | Qt.TextFlag.TextWordWrap
        medir = QRectF(0, 0, largura - 32, 1000)
        p.setFont(f_titulo)
        h1 = p.boundingRect(medir, flags, titulo).height()
        p.setFont(f_corpo)
        h2 = p.boundingRect(medir, flags, corpo).height()
        altura = h1 + h2 + 4 + 22
        caixa = QRectF(r.center().x() - largura / 2, r.bottom() - 28 - altura, largura, altura)
        p.setPen(QPen(QColor(255, 255, 255, 26) if t.escuro else QColor(0, 0, 0, 22), 1))
        p.setBrush(QColor(255, 255, 255, 14) if t.escuro else QColor(255, 255, 255, 200))
        p.drawRoundedRect(caixa, 10, 10)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(tema.VERMELHO))
        p.drawRoundedRect(QRectF(caixa.left(), caixa.top() + 10, 3, caixa.height() - 20), 1.5, 1.5)
        x, y, w = caixa.left() + 18, caixa.top() + 11, largura - 32
        p.setFont(f_titulo)
        p.setPen(QColor(t.tinta))
        p.drawText(QRectF(x, y, w, h1), flags, titulo)
        p.setFont(f_corpo)
        p.setPen(QColor(t.suave))
        p.drawText(QRectF(x, y + h1 + 4, w, h2), flags, corpo)
        return caixa.top()

    def _desenhar_leitura(self, p: QPainter, t) -> None:
        """Fase 1: páginas do livro passam da pilha da direita (por ler) para a da esquerda."""
        import math
        n = len(self._folhas)
        prop = self._folhas[0].width() / max(1, self._folhas[0].height())
        ph = min(self.height() * 0.5, self.width() * 0.34 / prop)
        pw = ph * prop
        cy = self.height() / 2 - 20
        xe, xd = self.width() * 0.3, self.width() * 0.7
        atual = self._volta % n

        def pilha(xc, inicio, passo):
            for k in range(3, -1, -1):
                img = self._folhas[(inicio + passo * k) % n]
                r = QRectF(xc - pw / 2 + k * 4 * passo, cy - ph / 2 + k * 4, pw, ph)
                self._desenhar_pagina(p, img, r, opac=1.0 - 0.18 * k, sombra=k == 0)

        pilha(xe, atual - 1, -1)  # lidas
        pilha(xd, atual + 1, 1)  # por ler
        # a página passando, num arco, girando de um lado para o outro
        e = self._varredura
        e = e * e * (3 - 2 * e)
        x = xd + (xe - xd) * e
        y = cy - math.sin(math.pi * e) * ph * 0.12
        escala = 1 + 0.18 * math.sin(math.pi * e)
        p.save()
        p.translate(x, y)
        p.rotate(7 - 14 * e)
        r = QRectF(-pw * escala / 2, -ph * escala / 2, pw * escala, ph * escala)
        self._desenhar_pagina(p, self._folhas[atual], r)
        p.restore()

    def _desenhar_layout(self, p: QPainter, t) -> None:
        """Fase 2: a página vitrine com as caixas de cada bloco aparecendo sob uma varredura azul."""
        img, pag = self._img_vitrine, self.vitrine
        area = self._area_pagina(img, 0.82)
        self._desenhar_pagina(p, img, area)
        escala = area.width() / pag.largura_pt
        linha_y = area.top() + area.height() * self._varredura
        azul = QColor(tema.AZUL)
        preench = QColor(azul)
        preench.setAlpha(26)
        p.setFont(tema.fonte(8, 600, mono=True, espaco=0.6))
        fm = p.fontMetrics()
        for x0, y0, x1, y1, tipo in pag.caixas:
            b = QRectF(area.left() + x0 * escala - 2, area.top() + y0 * escala - 2,
                       (x1 - x0) * escala + 4, (y1 - y0) * escala + 4)
            if b.top() > linha_y:
                continue
            p.setBrush(preench)
            p.setPen(QPen(azul, 1.2))
            p.drawRect(b)
            # etiqueta do tipo dentro do canto, para não cobrir a caixa de cima
            etiqueta = QRectF(b.left(), b.top(), fm.horizontalAdvance(tipo) + 8, 12)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(azul)
            p.drawRect(etiqueta)
            p.setPen(QColor("#FFFFFF"))
            p.drawText(etiqueta, Qt.AlignmentFlag.AlignCenter, tipo)
        self._linha_de_varredura(p, area, linha_y, azul)

    def _desenhar_legenda(self, p: QPainter, t) -> None:
        if self.legenda:
            p.setFont(tema.fonte(12))
            p.setPen(QColor(t.fraco))
            p.drawText(QRectF(0, self.height() - 28, self.width(), 22), Qt.AlignmentFlag.AlignCenter, self.legenda)

    def _linha_de_varredura(self, p: QPainter, r: QRectF, y: float, cor: QColor) -> None:
        brilho = QLinearGradient(QPointF(0, y - 18), QPointF(0, y))
        c0, c1 = QColor(cor), QColor(cor)
        c0.setAlpha(0)
        c1.setAlpha(70)
        brilho.setColorAt(0, c0)
        brilho.setColorAt(1, c1)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QBrush(brilho))
        p.drawRect(QRectF(r.left(), y - 18, r.width(), 18))
        p.setBrush(cor)
        p.drawRect(QRectF(r.left() - 4, y - 1, r.width() + 8, 2))

    def _texto_portugues(self) -> str:
        """Português dos últimos trechos, emendado, para encher os parágrafos."""
        return " ".join(tr["pt"] for tr in reversed(self.trechos)) if self.trechos else ""

    def _desenhar_traducao(self, p: QPainter, t) -> None:
        """Original à esquerda, português à direita, com a varredura descendo."""
        img, pag = self._img_vitrine, self.vitrine
        prop = img.width() / max(1, img.height())
        vao = 16
        larg_max = (self.width() * 0.96 - vao) / 2
        alt = min(self.height() * 0.8, larg_max / prop)
        larg = alt * prop
        x0 = (self.width() - (2 * larg + vao)) / 2
        y0 = (self.height() - alt) / 2 - 8
        esq = QRectF(x0, y0, larg, alt)
        dir_ = QRectF(x0 + larg + vao, y0, larg, alt)
        self._desenhar_pagina(p, img, esq)
        self._desenhar_pagina(p, img, dir_)

        # rótulos, com o ponto "ao vivo" no PORTUGUÊS
        self._rotulo(p, esq.left(), esq.top() - 12, "ORIGINAL")
        centro = QPointF(dir_.left() + 3.5, dir_.top() - 16)
        halo = QColor(tema.VERMELHO)
        halo.setAlpha(int(110 * (1 - self._pulso)))
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(halo)
        p.drawEllipse(centro, 3.5 + 5 * self._pulso, 3.5 + 5 * self._pulso)
        p.setBrush(QColor(tema.VERMELHO))
        p.drawEllipse(centro, 3.5, 3.5)
        self._rotulo(p, dir_.left() + 13, dir_.top() - 12, "PORTUGUÊS", forte=True)

        # parágrafos acima da varredura viram português
        escala = larg / pag.largura_pt
        linha_y = dir_.top() + dir_.height() * self._varredura
        texto = self._texto_portugues()
        if texto:
            p.save()
            caminho = QPainterPath()
            caminho.addRoundedRect(dir_, 6, 6)
            p.setClipPath(caminho)
            px_por_pt = img.width() / pag.largura_pt
            inicio = 0
            for bx0, by0, bx1, by1, corpo in pag.textos:
                bloco = QRectF(dir_.left() + bx0 * escala, dir_.top() + by0 * escala,
                               (bx1 - bx0) * escala, (by1 - by0) * escala)
                if bloco.top() >= linha_y:
                    continue
                visivel = QRectF(bloco.left() - 1.5, bloco.top() - 1.5, bloco.width() + 3,
                                 min(bloco.height() + 3, linha_y - bloco.top() + 1.5))
                # cor do papel ao lado do bloco, para cobrir o inglês
                papel = img.pixelColor(max(0, int(bx0 * px_por_pt) - 3), max(0, int(by0 * px_por_pt) - 3))
                p.setPen(Qt.PenStyle.NoPen)
                p.setBrush(papel)
                p.drawRect(visivel)
                fonte = QFont("Noto Serif")
                fonte.setStyleHint(QFont.StyleHint.Serif)
                fonte.setPixelSize(max(3, round(corpo * escala * 0.92)))
                p.setFont(fonte)
                p.save()
                p.setClipRect(visivel, Qt.ClipOperation.IntersectClip)
                p.setPen(QColor(25, 25, 28))
                # cada bloco pega um pedaço diferente; repete até encher o bloco
                caber = int(bloco.width() * bloco.height() / max(1.0, fonte.pixelSize() ** 2 * 0.45)) + 40
                pedaco = (texto[inicio:] + " " + texto[:inicio] + " ") * (caber // max(1, len(texto)) + 1)
                pedaco = pedaco[pedaco.find(" ") + 1:] if inicio else pedaco  # começa numa palavra inteira
                # uma linha só (título): à esquerda; justificar esticaria as palavras
                uma_linha = (by1 - by0) < corpo * 1.8
                alinhar = Qt.AlignmentFlag.AlignLeft if uma_linha else Qt.AlignmentFlag.AlignJustify
                if uma_linha:
                    caber = max(8, int(bloco.width() / max(1.0, fonte.pixelSize() * 0.5)))
                    pedaco = pedaco.lstrip()
                p.drawText(bloco, alinhar | Qt.AlignmentFlag.AlignTop | Qt.TextFlag.TextWordWrap,
                           pedaco[:caber])
                p.restore()
                inicio = (inicio + caber) % max(1, len(texto))
            p.restore()

        self._linha_de_varredura(p, dir_, linha_y, QColor(tema.VERMELHO))

    def paintEvent(self, e):
        t = tema.atual()
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)

        if self.modo == "lendo" and self._folhas:
            self._desenhar_leitura(p, t)
            self._desenhar_legenda(p, t)
            return
        if self.modo == "layout" and self._img_vitrine is not None and self.vitrine is not None:
            self._desenhar_layout(p, t)
            self._desenhar_legenda(p, t)
            return
        if self.modo == "traduzindo" and self._img_vitrine is not None and self.vitrine is not None:
            self._desenhar_traducao(p, t)
            self._desenhar_legenda(p, t)
            return

        if self.modo == "vazio" or self.original is None:
            r = QRectF(self.width() * 0.08, self.height() * 0.1, self.width() * 0.84, self.height() * 0.78)
            cor = QColor(tema.VERMELHO) if self._arrastando else (QColor(255, 255, 255, 60) if t.escuro else QColor(0, 0, 0, 60))
            caneta = QPen(cor, 1.6, Qt.PenStyle.DashLine)
            caneta.setDashPattern([5, 5])
            p.setPen(caneta)
            p.setBrush(QColor(255, 59, 59, 20) if self._arrastando else Qt.BrushStyle.NoBrush)
            p.drawRoundedRect(r, 22, 22)
            # requisito no pé; ícone, textos e botão (200 px de -70 a +130 em
            # torno de c) centrados no espaço acima dele
            topo_req = self._requisito(p, t, r)
            c = QPointF(r.center().x(), (r.top() + topo_req) / 2 - 30)
            fr = QRectF(c.x() - 30, c.y() - 70, 60, 76)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QBrush(tema.gradiente(fr)))
            p.drawRoundedRect(fr, 10, 10)
            p.setFont(tema.fonte(13, 700, mono=True))
            p.setPen(QColor("#FFFFFF"))
            p.drawText(fr.adjusted(0, 26, 0, 0), Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignTop, "PDF")
            p.setFont(tema.fonte(17, 600))
            p.setPen(QColor(t.tinta))
            p.drawText(QRectF(r.left(), c.y() + 22, r.width(), 26), Qt.AlignmentFlag.AlignCenter, "Arraste o livro em PDF para cá")
            p.setFont(tema.fonte(13))
            p.setPen(QColor(t.suave))
            p.drawText(QRectF(r.left(), c.y() + 50, r.width(), 22), Qt.AlignmentFlag.AlignCenter, "ou clique no botão abaixo")
            # botão desenhado: o quadro inteiro é clicável, mas o botão diz isso sem ler
            p.setFont(tema.fonte(14, 600))
            rotulo_bt = "Escolher PDF"
            lb = p.fontMetrics().horizontalAdvance(rotulo_bt) + 48
            bt = QRectF(c.x() - lb / 2, c.y() + 88, lb, 42)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(t.cta_fundo))
            p.drawRoundedRect(bt, 21, 21)
            p.setPen(QColor(t.cta_tinta))
            p.drawText(bt, Qt.AlignmentFlag.AlignCenter, rotulo_bt)
            return

        if self.modo == "pronto" and self.traduzida is not None:
            atras = self._area_pagina(self.original, 0.72, -self.width() * 0.13, -self.height() * 0.05)
            self._desenhar_pagina(p, self.original, atras, opac=0.35, sombra=False)
            self._rotulo(p, atras.left(), atras.top() - 10, "ORIGINAL")
            frente = self._area_pagina(self.traduzida, 0.76, self.width() * 0.1, self.height() * 0.05)
            self._desenhar_pagina(p, self.traduzida, frente)
            self._rotulo(p, frente.right() - 74, frente.top() - 10, "PORTUGUÊS", forte=True)
            return

        area = self._area_livro() if self.modo == "livro" else self._area_pagina(self.original)
        self._desenhar_pagina(p, self.original, area, opac=1.0)
        if self.modo == "livro" and self.legenda:
            p.setFont(tema.fonte(12))
            p.setPen(QColor(t.fraco))
            p.drawText(QRectF(0, self.height() - 28, self.width(), 22), Qt.AlignmentFlag.AlignCenter, self.legenda)

    clicado = Signal()

    def mouseReleaseEvent(self, e):
        # Vazio: escolher o PDF. Na tela inicial (a única com o cartão do arquivo),
        # clicar na capa também troca o arquivo.
        escolhe = self.modo == "vazio" or (self.modo == "livro" and self.rodape is not None)
        if escolhe and e.button() == Qt.MouseButton.LeftButton:
            self.clicado.emit()
