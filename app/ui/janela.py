"""Janela principal: escolher o PDF, acompanhar a tradução e abrir o resultado.

Visual: ver app/ui/tema.py. À esquerda, os controles; à direita, o "canvas"
com a página do livro.
"""

from __future__ import annotations

import time
from datetime import datetime
from pathlib import Path

from PySide6.QtCore import QRectF, Qt, QTimer, QUrl
from PySide6.QtGui import QDesktopServices, QDragEnterEvent, QDropEvent, QGuiApplication, QPainter
from PySide6.QtWidgets import (
    QAbstractItemView,
    QApplication,
    QSplitter,
    QComboBox,
    QDialog,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QMenu,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QStackedWidget,
    QSystemTrayIcon,
    QVBoxLayout,
    QWidget,
)

from app.core import config, estado, historico
from app.core import fila as F
from app.core.estado import Estado
from app.core.executor import Executor
from app.core.nomes import nome_curto
from app.core.paginas import folhas, pagina_vitrine, renderizar
from app.core.trabalho import Trabalho, limpar_restos
from app.core.verificar import verificar_pdf
from app.ui import tema
from app.ui.componentes import Canvas, Fundo, Marca, Placar, Segmentado, Terminal
from app.worker.eventos import FASES

IDIOMAS = [
    ("Inglês", "en"),
    ("Espanhol", "es"),
    ("Francês", "fr"),
    ("Alemão", "de"),
    ("Italiano", "it"),
]
FORMATOS = [
    ("Só português", "pt"),
    ("Lado a lado", "lado_a_lado"),
    ("Os dois", "ambos"),
]
AVISO = (
    "Para traduzir, o programa envia <b>só o texto</b> do livro ao tradutor do Bing, "
    "pela sua internet. O arquivo, as imagens, o nome do arquivo e seus dados não saem "
    "do computador. Sem conta, sem cadastro."
)
PRIVACIDADE = "Seu PDF não sai do computador: só o texto vai para o tradutor."

MOTOR_URL = "https://github.com/PDFMathTranslate/PDFMathTranslate-next"
SEGUNDOS_POR_PAGINA = 20
POR_QUE_DEMORA = (
    "<b>Por que demora?</b> O tradutor gratuito do Bing bloqueia quem pede rápido, "
    "então o programa envia um trecho por segundo, e um livro tem milhares. Antes "
    "disso, cada página passa por uma análise de layout para figuras e tabelas "
    "ficarem no lugar.<br><br><b>Pode usar o computador normalmente.</b> Deixe a "
    "janela aberta ou mande para o segundo plano: o aviso chega quando terminar."
)  # média medida no pipeline em shell (Bing, 1 pedido/s)
LARGURA_ESQUERDA = 420
SOBRE = [
    ("DE ONDE VEM", (
        f'Este programa é feito sobre o <a href="{MOTOR_URL}">PDFMathTranslate-next</a>, '
        "um projeto de código aberto no GitHub que traduz PDFs sem desmontar o layout. "
        "É ele, junto com o BabelDOC, que analisa as páginas e monta o livro traduzido "
        "com figuras, tabelas e fórmulas no lugar."
    )),
    ("O QUE ESTE PROGRAMA ACRESCENTA", (
        "Uma janela simples para quem não usa terminal: escolher o PDF, acompanhar o "
        "progresso, pausar e continuar de onde parou, esperar sozinho quando a internet "
        "cai e conferir se nenhum trecho ficou sem tradução."
    )),
    ("O QUE ESPERAR", (
        "A tradução é automática. O layout fica no lugar e o texto sai legível, mas "
        "podem aparecer erros eventuais ao longo do livro: um termo traduzido de outro "
        "jeito, uma linha fora do lugar, um trecho que ficou em inglês. O sumário e "
        "alguns erros conhecidos do tradutor são corrigidos sozinhos; o resto, na "
        "dúvida, confira no original."
    )),
    ("PRIVACIDADE", (
        "Só o texto do livro é enviado ao tradutor do Bing, pela sua internet. O arquivo, "
        "as imagens e os seus dados ficam no computador. Sem conta, sem cadastro."
    )),
    ("CÓDIGO ABERTO", (
        "O código deste programa também vai ser disponibilizado no GitHub, sob a mesma "
        "licença do projeto em que ele se baseia (AGPL-3.0)."
    )),
]
FEITO = {
    "Ler o PDF": "Leu o PDF",
    "Analisar o layout das páginas": "Analisou o layout das páginas",
    "Traduzir o texto": "Traduziu o texto",
    "Montar o PDF em português": "Montou o PDF",
}


def duracao(seg: float) -> str:
    seg = int(seg)
    if seg >= 3600:
        return f"{seg // 3600} h {seg % 3600 // 60:02d} min"
    if seg >= 60:
        return f"{(seg + 59) // 60} min"
    return "menos de 1 min"


AVISO_ERROS = (
    "A tradução é automática e pode ter erros eventuais ao longo do livro: um termo "
    "traduzido de outro jeito, uma linha fora do lugar, um trecho que ficou em inglês. "
    "Na dúvida, compare com o original."
)


def rotulo(texto: str, papel: str = "rotulo") -> QLabel:
    l = QLabel(texto)
    l.setProperty("papel", papel)
    l.setWordWrap(papel not in ("rotulo", "kicker", "pilula", "seta", "numero", "eta", "mono"))
    return l


def botao(texto: str, papel: str | None = None) -> QPushButton:
    b = QPushButton(texto)
    if papel:
        b.setProperty("papel", papel)
    b.setCursor(Qt.CursorShape.PointingHandCursor)
    return b


class IconePDF(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedSize(42, 42)

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        r = QRectF(0, 0, 42, 42)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(tema.gradiente(r))
        p.drawRoundedRect(r, 11, 11)
        p.setFont(tema.fonte(11, 600, mono=True))
        p.setPen(Qt.GlobalColor.white)
        p.drawText(r, Qt.AlignmentFlag.AlignCenter, "PDF")


def escolher_pdf_com_um_clique(pai: QWidget, pasta: Path) -> Path | None:
    """Diálogo do próprio Qt, em que UM clique num PDF já o escolhe e um clique
    numa pasta entra nela (sem "Abrir"). O seletor do sistema (portal) foi
    trocado por este: no KDE dele, escolher pelo portal não chegava ao app, e
    o portal não deixa mudar o clique duplo."""
    d = QFileDialog(pai, "Escolher livro em PDF", str(pasta), "PDF (*.pdf)")
    d.setOption(QFileDialog.Option.DontUseNativeDialog, True)
    d.setFileMode(QFileDialog.FileMode.ExistingFile)
    d.setViewMode(QFileDialog.ViewMode.Detail)
    d.resize(900, 580)
    rotulos = {
        QFileDialog.DialogLabel.LookIn: "Pasta:",
        QFileDialog.DialogLabel.FileName: "Arquivo:",
        QFileDialog.DialogLabel.FileType: "Tipo:",
        QFileDialog.DialogLabel.Accept: "Escolher",
        QFileDialog.DialogLabel.Reject: "Cancelar",
    }
    for qual, texto in rotulos.items():
        d.setLabelText(qual, texto)
    # Lateral: pasta pessoal, as de sempre e os discos montados (o HDD dos livros).
    casa = Path.home()
    lugares = [casa] + [casa / n for n in ("Documentos", "Documents", "Downloads", "Área de trabalho", "Desktop")]
    for raiz in (Path("/run/media") / casa.name, Path("/media") / casa.name, Path("/mnt")):
        if raiz.is_dir():
            lugares += sorted(p for p in raiz.iterdir() if p.is_dir())
    d.setSidebarUrls([QUrl.fromLocalFile(str(p)) for p in lugares if p.is_dir()])

    def clicou(indice):
        if not indice.isValid():
            return
        caminho = Path(d.directory().absoluteFilePath(indice.siblingAtColumn(0).data()))
        if caminho.is_dir():
            d.setDirectory(str(caminho))
        elif caminho.suffix.lower() == ".pdf" and caminho.is_file():
            d.selectFile(str(caminho))
            d.accept()

    for vista in d.findChildren(QAbstractItemView):
        if vista.objectName() in ("listView", "treeView"):
            vista.clicked.connect(clicou)
        if vista.objectName() == "treeView":
            vista.setColumnWidth(0, 420)  # nomes de livro são longos
    for divisor in d.findChildren(QSplitter):
        divisor.setSizes([190, 710])  # lateral larga o bastante para "Documentos"
    if d.exec() != QDialog.DialogCode.Accepted:
        return None
    escolhidos = d.selectedFiles()
    return Path(escolhidos[0]) if escolhidos else None


def botao_icone(texto: str, dica: str, ao_clicar, tamanho: int = 18) -> QPushButton:
    """Botão quadrado de 34 px com um símbolo (×, ↑, ↓)."""
    b = botao(texto, "fantasma")
    b.setToolTip(dica)
    # 34 px e sem o preenchimento lateral da pílula: com ele, o "×" era cortado
    # até virar um ponto.
    b.setFixedSize(34, 34)
    # Desligada (↑ do primeiro, ↓ do último) sem a borda: com ela, parecia clicável.
    b.setStyleSheet(f"QPushButton {{ padding: 0; font-size: {tamanho}px; }}"
                    "QPushButton:disabled { border-color: transparent; }")
    b.clicked.connect(lambda _=False: ao_clicar())
    return b


def linha_livro(nome: str, info: str, largura_nome: int, ao_tirar=None, ao_subir=None, ao_descer=None) -> QWidget:
    """Um livro numa lista: ícone, nome, informação e os botões que couberem.
    Sem ao_subir / ao_descer (primeiro / último da lista), a seta fica desligada."""
    w = QWidget()
    lay = QHBoxLayout(w)
    lay.setContentsMargins(0, 0, 0, 0)
    lay.setSpacing(12)
    lay.addWidget(IconePDF())
    col = QVBoxLayout()
    col.setSpacing(1)
    r_nome = rotulo("", "forte")
    r_nome.setWordWrap(False)
    r_nome.setText(r_nome.fontMetrics().elidedText(nome, Qt.TextElideMode.ElideMiddle, largura_nome))
    r_nome.setToolTip(nome)
    col.addWidget(r_nome)
    col.addWidget(rotulo(info, "suave"))
    lay.addLayout(col, 1)
    if ao_subir is not None or ao_descer is not None:
        setas = QHBoxLayout()
        setas.setSpacing(0)
        for texto, dica, acao in (("↑", "Traduzir antes", ao_subir), ("↓", "Traduzir depois", ao_descer)):
            b = botao_icone(texto, dica, acao or (lambda: None), 16)
            b.setEnabled(acao is not None)
            setas.addWidget(b)
        lay.addLayout(setas)
    if ao_tirar is not None:
        lay.addWidget(botao_icone("×", "Tirar da lista", ao_tirar))
    return w


class CartaoFila(QFrame):
    """Os livros escolhidos, embaixo da capa no canvas: um por linha, com ↑ ↓
    para mudar a ordem e × para tirar, e "+ Adicionar outro livro" no pé (a fila
    traduz um de cada vez, de cima para baixo)."""

    VISIVEIS = 4

    def __init__(self, ao_adicionar, ao_tirar, ao_mover, parent=None):
        super().__init__(parent)
        self.setProperty("papel", "cartao")
        self._ao_tirar = ao_tirar
        self._ao_mover = ao_mover  # (índice, +1 | -1)
        self._lay = QVBoxLayout(self)
        self._lay.setContentsMargins(16, 12, 14, 12)
        self._lay.setSpacing(8)
        self._linhas = QVBoxLayout()
        self._linhas.setSpacing(8)
        self._lay.addLayout(self._linhas)
        pe = QHBoxLayout()
        self.bt_mais = botao("+  Adicionar outro livro", "link")
        self.bt_mais.clicked.connect(ao_adicionar)
        pe.addWidget(self.bt_mais)
        pe.addStretch()
        # Previsão de tempo aqui e não na coluna da esquerda: lá, em 640 px de
        # altura, a linha a mais espremia o painel de idioma e formato.
        self.previsao = rotulo("", "suave")
        pe.addWidget(self.previsao)
        self._lay.addLayout(pe)

    def definir(self, itens: list[tuple[str, str]]):
        """itens: (nome do arquivo, informação) na ordem da fila."""
        while self._linhas.count():
            w = self._linhas.takeAt(0).widget()
            if w:
                w.hide()  # deleteLater só destrói depois; até lá ficava por baixo da linha nova
                w.deleteLater()
        novos = [self._linha(i, nome, info, len(itens)) for i, (nome, info) in enumerate(itens[: self.VISIVEIS])]
        if len(itens) > self.VISIVEIS:
            novos.append(rotulo(f"… e mais {len(itens) - self.VISIVEIS}", "suave"))
        for w in novos:
            self._linhas.addWidget(w)
            # Filho novo num pai que já está na tela nasce oculto (regra do Qt), e o
            # layout não conta oculto: o cartão media 46 px e as linhas se sobrepunham.
            w.show()
        self._lay.activate()
        self.updateGeometry()

    def _linha(self, i: int, nome: str, info: str, total: int) -> QWidget:
        if total == 1:
            return linha_livro(nome, info, 250, ao_tirar=lambda: self._ao_tirar(i))
        return linha_livro(
            nome, f"{i + 1}º na fila · {info}",
            180,  # as setas tomam 68 px; o nome encolhe para o cartão não alargar
            ao_tirar=lambda: self._ao_tirar(i),
            ao_subir=(lambda: self._ao_mover(i, -1)) if i > 0 else None,
            ao_descer=(lambda: self._ao_mover(i, +1)) if i < total - 1 else None,
        )


class DialogoFila(QDialog):
    """Durante a tradução: os livros que esperam, com ↑ ↓ e ×. Cada clique já
    vale (grava a fila); a lista se redesenha quando o executor avisa que a fila
    mudou, inclusive quando o livro atual termina e o primeiro daqui começa."""

    def __init__(self, executor: Executor, parent=None):
        super().__init__(parent)
        self.executor = executor
        self.setWindowTitle("Ordem da fila")
        self.setObjectName("sobre")  # mesmo fundo do "Sobre o projeto"
        self.setFixedWidth(560)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(32, 28, 32, 24)
        lay.setSpacing(12)
        lay.addWidget(rotulo("Ordem da fila", "titulo3"))
        self.rot_atual = rotulo("", "suave")
        self.rot_atual.setWordWrap(True)
        lay.addWidget(self.rot_atual)
        lay.addSpacing(4)
        self._linhas = QVBoxLayout()
        self._linhas.setSpacing(10)
        lay.addLayout(self._linhas)
        lay.addSpacing(6)
        botoes = QHBoxLayout()
        botoes.addStretch()
        fechar = botao("Pronto")
        fechar.clicked.connect(self.accept)
        botoes.addWidget(fechar)
        lay.addLayout(botoes)
        executor.mudou.connect(self.redesenhar)
        self.redesenhar()

    def done(self, r):
        self.executor.mudou.disconnect(self.redesenhar)
        super().done(r)

    def redesenhar(self):
        atual = self.executor.atual
        self.rot_atual.setText(
            (f"Traduzindo agora: {nome_curto(Path(atual.entrada).name)}. " if atual else "")
            + "Os de baixo esperam, e o de cima é o próximo."
        )
        while self._linhas.count():
            w = self._linhas.takeAt(0).widget()
            if w:
                w.hide()
                w.deleteLater()
        esperando = self.executor.esperando()
        if not esperando:
            self._linhas.addWidget(rotulo("Nenhum livro esperando.", "suave"))
        for n, item in enumerate(esperando):
            info = f"{n + 1}º · " + (f"{item.paginas_livro} páginas" if item.paginas_livro else "")
            w = linha_livro(
                Path(item.entrada).name, info.rstrip(" ·"), 280,
                ao_tirar=lambda k=item.id: self.executor.tirar(k),
                ao_subir=(lambda k=item.id, p=n - 1: self.executor.mover(k, p)) if n > 0 else None,
                ao_descer=(lambda k=item.id, p=n + 1: self.executor.mover(k, p)) if n < len(esperando) - 1 else None,
            )
            self._linhas.addWidget(w)
            w.show()
        self.adjustSize()


class Janela(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle(config.NOME_APP)
        self.setMinimumSize(980, 640)
        self.setAcceptDrops(True)
        self.prefs = config.carregar()
        self.pdf: Path | None = None
        self._n_paginas: int | None = None
        self._ocr = False
        self._vitrine = None
        self._capa = None
        self.trabalho: Trabalho | None = None
        # Livros escolhidos na tela inicial (ainda não na fila): dicts com
        # pdf, paginas, ocr, info. Ao clicar em Traduzir, vão todos para a fila.
        self.selecionados: list[dict] = []
        self._lote: list[str] = []  # ids dos itens desta rodada, para a tela final
        self.executor = Executor(F.Fila.carregar(), parent=self)
        self.executor.comecou.connect(self._comecou)
        self.executor.terminou_item.connect(self._item_terminou)
        self.executor.fila_vazia.connect(self._fila_acabou)
        self.executor.mudou.connect(lambda: self._atualizar_terminal() if self.trabalho else None)
        self.resultado: dict = {}
        self._inicio = 0.0
        self._inicio_lote = 0.0
        self._log_falha: str | None = None
        self._marco: tuple[float, float] | None = None  # (instante, porcento) de referência para a estimativa
        self._espera_ate = 0.0
        self._espera_texto = ""
        self._fase = -1
        self._etapa_texto = ""
        self._detalhe_fase = ""
        self._pausado = False
        self._kicker_texto = "TRADUZINDO"
        # Previsão da fila inteira: fim do livro atual (instante, pelo ritmo
        # medido) e segundos por página do último ritmo medido, que vale também
        # para os livros que esperam.
        self._pct = 0.0
        self._fim_atual: float | None = None
        self._seg_por_pagina: float | None = None
        self._tela_anterior: QWidget | None = None

        self.fundo = Fundo()
        self.setCentralWidget(self.fundo)
        raiz = QVBoxLayout(self.fundo)
        raiz.setContentsMargins(28, 20, 28, 24)
        raiz.setSpacing(0)
        raiz.addLayout(self._cabecalho())

        self.paginas = QStackedWidget()
        raiz.addWidget(self.paginas, 1)
        self.tela_inicio = self._montar_inicio()
        self.tela_progresso = self._montar_progresso()
        self.tela_fim = self._montar_fim()
        self.tela_erro = self._montar_erro()
        self.tela_retomar = self._montar_retomar()
        self.tela_traduzidos = self._montar_traduzidos()
        for t in (self.tela_inicio, self.tela_progresso, self.tela_fim, self.tela_erro,
                  self.tela_retomar, self.tela_traduzidos):
            self.paginas.addWidget(t)
        self.paginas.currentChanged.connect(self._tela_mudou)

        # Relógio da espera ("continua às 15:30 · faltam 12 min").
        self._relogio = QTimer(self)
        self._relogio.setInterval(15_000)
        self._relogio.timeout.connect(self._atualizar_espera)

        self.setWindowIcon(tema.icone())
        self.bandeja = QSystemTrayIcon(self.windowIcon(), self) if QSystemTrayIcon.isSystemTrayAvailable() else None
        self._montar_bandeja()

        QGuiApplication.styleHints().colorSchemeChanged.connect(lambda _: self.aplicar_tema())
        self.aplicar_tema()
        self._contar_traduzidos()
        self._oferecer_retomada()

    # -- tema ----------------------------------------------------------------
    def aplicar_tema(self):
        t = tema.definir(tema.sistema_escuro())
        QApplication.instance().setStyleSheet(tema.qss(t))
        self.rot_rodape.setText(
            f'{PRIVACIDADE}<br><a href="#sobre" style="color:{t.destaque}; text-decoration:none">'
            "Sobre o projeto</a>"
        )
        for w in self.findChildren(QWidget):
            w.update()
        self.fundo.update()

    # -- estrutura -------------------------------------------------------------
    def _cabecalho(self) -> QHBoxLayout:
        h = QHBoxLayout()
        h.setSpacing(10)
        h.addWidget(Marca(26))
        nome = QLabel("Tradutor de Livros")
        nome.setFont(tema.fonte(14, 600, espaco=-0.2))
        h.addWidget(nome)
        h.addStretch()
        bt_sobre = botao("Sobre", "fantasma")
        bt_sobre.clicked.connect(self.mostrar_sobre)
        h.addWidget(bt_sobre)
        self.bt_traduzidos = botao("Traduzidos")
        self.bt_traduzidos.clicked.connect(self.mostrar_traduzidos)
        h.addWidget(self.bt_traduzidos)
        return h

    def _tela(self) -> tuple[QWidget, QVBoxLayout, Canvas]:
        w = QWidget()
        lay = QHBoxLayout(w)
        lay.setContentsMargins(16, 24, 0, 0)
        lay.setSpacing(40)
        esq = QWidget()
        esq.setFixedWidth(LARGURA_ESQUERDA)
        col = QVBoxLayout(esq)
        col.setContentsMargins(0, 0, 0, 0)
        col.setSpacing(14)
        lay.addWidget(esq)
        canvas = Canvas()
        lay.addWidget(canvas, 1)
        return w, col, canvas

    def _montar_inicio(self) -> QWidget:
        w, col, self.canvas_inicio = self._tela()
        col.addWidget(rotulo("Traduza livros\ninteiros.", "titulo"))
        col.addWidget(rotulo("O PDF sai em português com figuras, tabelas e páginas no lugar.", "sub"))
        col.addSpacing(6)

        painel = QFrame()
        painel.setProperty("papel", "vidro")
        pl = QVBoxLayout(painel)
        pl.setContentsMargins(20, 18, 20, 18)
        pl.setSpacing(10)
        pl.addWidget(rotulo("IDIOMA"))
        linha = QHBoxLayout()
        self.cb_origem = QComboBox()
        self.cb_origem.setCursor(Qt.CursorShape.PointingHandCursor)
        for nome, cod in IDIOMAS:
            self.cb_origem.addItem(nome, cod)
        self.cb_origem.setCurrentIndex(max(0, self.cb_origem.findData(self.prefs["origem"])))
        linha.addWidget(self.cb_origem)
        linha.addWidget(rotulo("→", "seta"))
        linha.addWidget(rotulo("Português", "pilula"))
        linha.addStretch()
        pl.addLayout(linha)
        pl.addSpacing(6)
        pl.addWidget(rotulo("RESULTADO"))
        self.seg_formato = Segmentado(FORMATOS)
        self.seg_formato.definir(self.prefs["formato"])
        pl.addWidget(self.seg_formato)
        pl.addSpacing(6)
        pl.addWidget(rotulo("SALVAR A TRADUÇÃO EM"))
        linha = QHBoxLayout()
        self.rot_pasta = rotulo("", "mono")
        linha.addWidget(self.rot_pasta, 1)
        bt_pasta = botao("Trocar pasta", "link")
        bt_pasta.clicked.connect(self.trocar_pasta)
        linha.addWidget(bt_pasta)
        pl.addLayout(linha)
        col.addWidget(painel)

        self.rot_problema = rotulo("", "problema")
        self.rot_problema.hide()
        col.addWidget(self.rot_problema)
        col.addStretch()
        # O botão principal guia os dois passos: sem livro, escolhe o PDF; com
        # livro, traduz. Antes ele ficava apagado sem dizer o que fazer, e o
        # "Alterar" da pasta parecia o botão de mandar o livro.
        self.bt_traduzir = botao("Escolher livro em PDF", "cta")
        self.bt_traduzir.clicked.connect(self._acao_principal)
        col.addWidget(self.bt_traduzir)
        self.rot_previsao = rotulo("", "suave")
        self.rot_previsao.setAlignment(Qt.AlignmentFlag.AlignHCenter)
        self.rot_previsao.hide()
        col.addWidget(self.rot_previsao)
        self.rot_rodape = rotulo("", "nota")
        self.rot_rodape.setTextFormat(Qt.TextFormat.RichText)
        self.rot_rodape.setAlignment(Qt.AlignmentFlag.AlignHCenter)
        self.rot_rodape.linkActivated.connect(lambda _: self.mostrar_sobre())
        col.addWidget(self.rot_rodape)

        self.cartao = CartaoFila(self.escolher_dialogo, self._tirar_selecionado, self._mover_selecionado, self.canvas_inicio)
        self.canvas_inicio.rodape = self.cartao
        self.canvas_inicio.clicado.connect(self.escolher_dialogo)
        self._mostrar_pasta()
        return w

    def _montar_progresso(self) -> QWidget:
        w, col, self.canvas_prog = self._tela()
        self.col_prog = col
        self.kicker_prog = rotulo("TRADUZINDO", "kicker")
        # O link da fila fica na linha do "LIVRO 1 DE 4", à direita: embaixo do
        # terminal não havia altura em 980x640 (o terminal o cobria), e na
        # fileira de baixo Pausar, Cancelar e Segundo plano já ocupam os 420 px.
        self.bt_ordem = botao("", "link")
        self.bt_ordem.clicked.connect(self.mostrar_fila)
        self.bt_ordem.hide()
        linha_kicker = QHBoxLayout()
        linha_kicker.setContentsMargins(0, 0, 0, 0)
        linha_kicker.addWidget(self.kicker_prog)
        linha_kicker.addStretch()
        linha_kicker.addWidget(self.bt_ordem)
        col.addLayout(linha_kicker)
        self.rot_livro = rotulo("", "titulo2")
        col.addWidget(self.rot_livro)
        self.placar = Placar()
        col.addWidget(self.placar)
        self.terminal = Terminal("Tradução")
        col.addWidget(self.terminal)
        self.rot_espera = rotulo("", "alerta")
        self.rot_espera.hide()
        col.addWidget(self.rot_espera)
        self.rot_porque = rotulo(POR_QUE_DEMORA, "explica")
        self.rot_porque.setTextFormat(Qt.TextFormat.RichText)
        col.addWidget(self.rot_porque)
        col.addStretch()
        botoes = QHBoxLayout()
        self.bt_agora = botao("Tentar agora")
        self.bt_agora.clicked.connect(lambda: self.trabalho and self.trabalho.continuar())
        self.bt_agora.hide()
        self.bt_pausar = botao("Pausar")
        self.bt_pausar.setMinimumWidth(110)
        self.bt_pausar.clicked.connect(self.pausar_ou_continuar)
        self.bt_cancelar = botao("Cancelar", "fantasma")
        self.bt_cancelar.setMinimumWidth(110)
        self.bt_cancelar.clicked.connect(self.cancelar)
        botoes.addWidget(self.bt_pausar)
        botoes.addWidget(self.bt_cancelar)
        botoes.addStretch()
        botoes.addWidget(self.bt_agora)
        self.bt_fundo = botao("Segundo plano  ↓")
        self.bt_fundo.setToolTip("Esconde a janela e continua traduzindo. O ícone fica perto do relógio.")
        self.bt_fundo.clicked.connect(self.ir_para_segundo_plano)
        botoes.addWidget(self.bt_fundo)
        col.addLayout(botoes)
        return w

    def _montar_fim(self) -> QWidget:
        w, col, self.canvas_fim = self._tela()
        col.addWidget(rotulo("PRONTO", "kicker"))
        col.addWidget(rotulo("Livro\ntraduzido.", "titulo"))
        self.rot_fim = rotulo("", "sub")
        self.rot_fim.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        col.addWidget(self.rot_fim)
        self.rot_parcial = rotulo("", "alerta")
        col.addWidget(self.rot_parcial)
        # Sempre visível: a tradução é automática e o motor erra sem avisar.
        self.rot_aviso = rotulo(AVISO_ERROS, "nota")
        col.addWidget(self.rot_aviso)
        col.addStretch()
        self.bt_abrir = botao("Abrir livro traduzido   →", "cta")
        self.bt_abrir.clicked.connect(self.abrir_livro)
        col.addWidget(self.bt_abrir)
        linha = QHBoxLayout()
        self.bt_abrir_lado = botao("Versão lado a lado")
        self.bt_abrir_lado.clicked.connect(lambda: self._abrir(self.resultado.get("lado_a_lado")))
        bt_pasta = botao("Abrir a pasta")
        bt_pasta.clicked.connect(lambda: self._abrir(self._pasta_do_resultado()))
        bt_outro = botao("Traduzir outro", "fantasma")
        bt_outro.clicked.connect(self.traduzir_outro)
        linha.addWidget(self.bt_abrir_lado)
        linha.addWidget(bt_pasta)
        linha.addStretch()
        linha.addWidget(bt_outro)
        col.addLayout(linha)
        return w

    def _montar_erro(self) -> QWidget:
        w, col, self.canvas_erro = self._tela()
        col.addWidget(rotulo("A TRADUÇÃO PAROU", "kicker"))
        col.addWidget(rotulo("Não deu para\nterminar.", "titulo"))
        self.rot_erro = rotulo("", "sub")
        col.addWidget(self.rot_erro)
        self.rot_log = rotulo("", "nota")
        self.rot_log.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        col.addWidget(self.rot_log)
        col.addStretch()
        self.bt_de_novo = botao("Tentar de novo   →", "cta")
        self.bt_de_novo.clicked.connect(self.tentar_de_novo)
        col.addWidget(self.bt_de_novo)
        linha = QHBoxLayout()
        bt_log = botao("Ver registro técnico")
        bt_log.clicked.connect(lambda: self._abrir(self._log_falha))
        bt_voltar = botao("Voltar", "fantasma")
        bt_voltar.clicked.connect(self.recomecar)
        linha.addWidget(bt_log)
        linha.addStretch()
        linha.addWidget(bt_voltar)
        col.addLayout(linha)
        return w

    def _montar_retomar(self) -> QWidget:
        w, col, self.canvas_retomar = self._tela()
        col.addWidget(rotulo("TRADUÇÃO PELA METADE", "kicker"))
        col.addWidget(rotulo("Continuar de\nonde parou?", "titulo"))
        self.rot_retomar = rotulo("", "sub")
        self.rot_retomar.setTextFormat(Qt.TextFormat.RichText)
        col.addWidget(self.rot_retomar)
        col.addWidget(rotulo(
            "O que já foi traduzido ficou guardado. Ao continuar, essa parte passa rápido "
            "e só o restante vai para o tradutor.", "suave"))
        col.addStretch()
        self.bt_continuar_pendente = botao("Continuar   →", "cta")
        self.bt_continuar_pendente.clicked.connect(self.continuar_pendente)
        col.addWidget(self.bt_continuar_pendente)
        bt_descartar = botao("Descartar e escolher outro livro", "fantasma")
        bt_descartar.clicked.connect(self.descartar_pendente)
        col.addWidget(bt_descartar)
        return w

    def _montar_traduzidos(self) -> QWidget:
        w = QWidget()
        col = QVBoxLayout(w)
        col.setContentsMargins(16, 24, 0, 0)
        col.setSpacing(14)
        topo = QHBoxLayout()
        cab = QVBoxLayout()
        cab.addWidget(rotulo("HISTÓRICO", "kicker"))
        cab.addWidget(rotulo("Traduzidos", "titulo2"))
        topo.addLayout(cab)
        topo.addStretch()
        bt_voltar = botao("←  Voltar")
        bt_voltar.clicked.connect(self._voltar)
        topo.addWidget(bt_voltar, alignment=Qt.AlignmentFlag.AlignBottom)
        col.addLayout(topo)
        self.lista = QWidget()
        self.lista_lay = QVBoxLayout(self.lista)
        self.lista_lay.setContentsMargins(0, 0, 12, 0)
        self.lista_lay.setSpacing(10)
        rolagem = QScrollArea()
        rolagem.setWidgetResizable(True)
        rolagem.setWidget(self.lista)
        col.addWidget(rolagem, 1)
        return w

    # -- telas e canvas --------------------------------------------------------
    def _tela_mudou(self, _):
        atual = self.paginas.currentWidget()
        QTimer.singleShot(0, self._caber_explicacao)  # depois do layout assentar
        x, y = {
            self.tela_progresso: (0.74, 0.45),
            self.tela_fim: (0.7, 0.55),
            self.tela_traduzidos: (0.9, 0.2),
        }.get(atual, (0.74, 0.5))
        self.fundo.brilho.setX(x)
        self.fundo.brilho.setY(y)
        self.fundo.update()

    def _mostrar_livro_nos_canvas(self, pdf: Path | None):
        # Capa: o que identifica o livro (início, retomada, erro).
        # Vitrine: uma página com texto, para mostrar original x tradução no fim.
        self._capa = renderizar(pdf, 0) if pdf else None
        self._vitrine = pagina_vitrine(pdf) if pdf else None
        # A tela inicial NÃO entra aqui: ela mostra só o arquivo escolhido em
        # escolher_pdf. Antes, a oferta de retomada punha a capa do livro pendente
        # na tela inicial sem escolher o arquivo: cartão vazio e "Traduzir" desativado.
        for c in (self.canvas_erro, self.canvas_retomar, self.canvas_prog):
            c.definir_pagina(self._capa)
            c.definir_traduzida(None)
        self.canvas_fim.definir_pagina(self._vitrine)
        self.canvas_fim.definir_traduzida(None)
        self.canvas_prog.definir_folhas(folhas(pdf) if pdf else [])
        self.canvas_erro.definir_modo("livro")
        self.canvas_retomar.definir_modo("livro")

    # -- escolher e começar --------------------------------------------------
    def pasta_saida(self) -> Path:
        p = self.prefs.get("pasta_saida")
        return Path(p) if p else config.pasta_saida_padrao()

    def _mostrar_pasta(self):
        p = self.pasta_saida()
        texto = str(p).replace(str(Path.home()), "~", 1)
        fm = self.rot_pasta.fontMetrics()
        self.rot_pasta.setText(fm.elidedText(texto, Qt.TextElideMode.ElideMiddle, 290))
        self.rot_pasta.setToolTip(str(p))

    def trocar_pasta(self):
        p = QFileDialog.getExistingDirectory(self, "Onde salvar os livros traduzidos", str(self.pasta_saida()))
        if p:
            self.prefs["pasta_saida"] = p
            config.salvar(self.prefs)
            self._mostrar_pasta()

    def escolher_dialogo(self):
        ultimo = self.selecionados[-1]["pdf"] if self.selecionados else self.pdf
        caminho = escolher_pdf_com_um_clique(self, ultimo.parent if ultimo else Path.home())
        if caminho:
            self.escolher_pdf(caminho)

    def escolher_pdf(self, pdf: Path):
        """Soma o livro à seleção da tela inicial (que vira fila ao traduzir)."""
        pdf = Path(pdf)
        if any(s["pdf"] == pdf for s in self.selecionados):
            self.paginas.setCurrentWidget(self.tela_inicio)
            return
        v = verificar_pdf(pdf)
        if v.ok:
            try:
                mb = pdf.stat().st_size / 1_048_576
            except OSError:
                mb = 0
            partes = [f"{v.paginas} páginas" if v.paginas else None, f"{mb:.0f} MB" if mb >= 1 else None]
            if v.ocr:
                partes.append("escaneado")
            self.selecionados.append({
                "pdf": pdf, "paginas": v.paginas, "ocr": v.ocr,
                "info": " · ".join(p for p in partes if p),
            })
            self.rot_problema.hide()
            if v.ocr:
                self.rot_problema.setProperty("papel", "suave")
                self._repolir(self.rot_problema)
                self.rot_problema.setText(
                    f"{pdf.name}: PDF escaneado; a tradução aparece em caixas brancas por cima das páginas.")
                self.rot_problema.show()
        else:
            self.rot_problema.setProperty("papel", "problema")
            self._repolir(self.rot_problema)
            self.rot_problema.setText(f"{pdf.name}: {v.problema}")
            self.rot_problema.show()
        self._mostrar_selecao(capa_de=pdf if v.ok else None)
        self.paginas.setCurrentWidget(self.tela_inicio)

    def _tirar_selecionado(self, indice: int):
        if 0 <= indice < len(self.selecionados):
            del self.selecionados[indice]
        self._mostrar_selecao()

    def _mover_selecionado(self, indice: int, delta: int):
        destino = indice + delta
        if 0 <= indice < len(self.selecionados) and 0 <= destino < len(self.selecionados):
            self.selecionados.insert(destino, self.selecionados.pop(indice))
        self._mostrar_selecao()

    def _mostrar_selecao(self, capa_de: Path | None = None):
        """Capa (do último escolhido), cartão com a lista, botão e previsão."""
        if not self.selecionados:
            self.canvas_inicio.definir_pagina(None)
            self.canvas_inicio.definir_modo("vazio")
            self._botao_principal("outro" if self.rot_problema.isVisible() else "escolher")
            self.rot_previsao.hide()
            return
        alvo = capa_de or self.selecionados[-1]["pdf"]
        self.canvas_inicio.definir_pagina(renderizar(alvo, 0))
        self.cartao.definir([(s["pdf"].name, s["info"]) for s in self.selecionados])
        self.canvas_inicio.definir_modo("livro", "ou arraste mais PDFs para a janela")
        self.canvas_inicio._posicionar_rodape()  # o cartão mudou de altura
        self._botao_principal("traduzir")
        paginas = sum(s["paginas"] or 0 for s in self.selecionados)
        self.rot_previsao.hide()
        self.cartao.previsao.setText(f"cerca de {duracao(paginas * SEGUNDOS_POR_PAGINA)}" if paginas else "")
        self.cartao.previsao.setToolTip(f"{paginas} páginas no total" if paginas else "")

    @staticmethod
    def _repolir(w: QWidget):
        w.style().unpolish(w)
        w.style().polish(w)

    def _botao_principal(self, papel: str):
        textos = {
            "escolher": "Escolher livro em PDF",
            "outro": "Escolher outro PDF",
            "traduzir": "Traduzir livro   →",
        }
        if papel == "traduzir" and len(self.selecionados) > 1:
            textos["traduzir"] = f"Traduzir {len(self.selecionados)} livros   →"
        self.bt_traduzir.setText(textos[papel])
        self.bt_traduzir.setEnabled(True)
        self._papel_principal = papel

    def _acao_principal(self):
        if getattr(self, "_papel_principal", "escolher") == "traduzir" and self.selecionados:
            self.traduzir()
        else:
            self.escolher_dialogo()

    def traduzir(self):
        """Manda os livros escolhidos para a fila; o executor começa o primeiro."""
        sumidos = [s["pdf"].name for s in self.selecionados if not s["pdf"].exists()]
        if sumidos:
            QMessageBox.warning(self, config.NOME_APP, "Estes arquivos não existem mais:\n" + "\n".join(sumidos))
            self.selecionados = [s for s in self.selecionados if s["pdf"].exists()]
            self._mostrar_selecao()
            return
        if not self.selecionados:
            self.escolher_dialogo()
            return
        self.prefs["origem"] = self.cb_origem.currentData()
        self.prefs["formato"] = self.seg_formato.valor()
        config.salvar(self.prefs)
        escolhidos, self.selecionados = self.selecionados, []
        self._lote = []
        self._inicio_lote = time.monotonic()
        # Fila segurada enquanto todos entram: senão o primeiro começa antes do
        # segundo existir e o título fica "LIVRO 1 DE 1".
        self.executor.segurando = True
        for s in escolhidos:
            self._pôr_na_fila(s["pdf"], s["paginas"], s["ocr"])
        self._mostrar_selecao()
        self.executor.continuar()

    def _pôr_na_fila(self, pdf: Path, paginas: int | None, ocr: bool) -> bool:
        item = self.executor.adicionar(
            pdf, self.pasta_saida(), origem=self.prefs["origem"], formato=self.prefs["formato"],
            ocr=ocr, paginas_livro=paginas,
        )
        if item and item.id not in self._lote:
            self._lote.append(item.id)
        return item is not None

    def _comecou(self, item: F.ItemFila, trabalho: Trabalho):
        """O executor começou um livro (o primeiro ou o próximo da fila)."""
        limpar_restos(Path(item.pasta_saida))
        self.pdf = Path(item.entrada)
        self._n_paginas = item.paginas_livro
        self._ocr = item.ocr
        self._mostrar_livro_nos_canvas(self.pdf)
        self.trabalho = trabalho
        trabalho.etapa.connect(self._etapa)
        trabalho.progresso.connect(self._progresso)
        trabalho.trechos.connect(self._novos_trechos)
        trabalho.aguardando.connect(self._aguardando)
        trabalho.pausado.connect(self._pausado_ok)
        # concluido / falhou / cancelado: quem escuta é o executor (terminou_item).
        if item.id not in self._lote:
            self._lote.append(item.id)

        fm = self.rot_livro.fontMetrics()
        self.rot_livro.setText(fm.elidedText(nome_curto(self.pdf.name), Qt.TextElideMode.ElideRight, LARGURA_ESQUERDA * 2 - 40))
        self.placar.definir(0.0, "calculando", "—")
        self._trechos: list[dict] = []
        self.canvas_prog.definir_trechos([])
        self._fase = -1
        self._etapa_texto = "Abrindo o tradutor…"
        self._detalhe_fase = ""
        self._pausado = False
        self.kicker_prog.setText(self._kicker("TRADUZINDO"))
        self.bt_cancelar.setEnabled(True)
        self.bt_cancelar.setText("Cancelar")
        self.bt_pausar.setEnabled(True)
        self.bt_pausar.setText("Pausar")
        self._sair_da_espera()
        self._inicio = time.monotonic()
        self._marco = None
        self._pct = 0.0
        self._fim_atual = None
        self._acompanhar_pagina(forcar=True)
        self._atualizar_terminal()
        self.paginas.setCurrentWidget(self.tela_progresso)

    def _kicker(self, texto: str) -> str:
        """"TRADUZINDO" ou "TRADUZINDO · LIVRO 2 DE 5" quando há fila."""
        self._kicker_texto = texto
        if not self.executor.atual:
            return texto
        n, total = self.executor.fila.posicao(self.executor.atual.id)
        feitos = sum(1 for i in self._lote if (it := self.executor.fila.item(i)) and it.situacao in F.FINAIS)
        total_lote = feitos + total
        return f"{texto} · LIVRO {feitos + n} DE {total_lote}" if total_lote > 1 else texto

    # -- página do progresso -----------------------------------------------------
    def _acompanhar_pagina(self, ev: dict | None = None, forcar: bool = False):
        """Capa do livro com a legenda do que está acontecendo de verdade.

        Medido em 2026-11-16: o motor não traduz os trechos na ordem das páginas
        (em 6 páginas, voltou atrás em 10 de 23 passos). Por isso a tela não
        aponta página nenhuma; diz só a fase e o "trecho X de Y" do livro todo.
        """
        c = self.canvas_prog
        if forcar or c.pagina is not self._capa:
            c.definir_pagina(self._capa)
        legendas = {
            0: "lendo o livro",
            1: "analisando o layout das páginas",
            2: "traduzindo o texto do livro todo",
            3: "montando o PDF em português",
        }
        legenda = legendas.get(self._fase, "preparando o tradutor")
        if self._fase in (0, 1, 2) and self._detalhe_fase:
            legenda += f" · {self._detalhe_fase}"  # contagem real da etapa, não página
        # Na fase de tradução: original e português lado a lado, com a página
        # vitrine (ver Canvas._desenhar_traducao). Antes e depois, a capa.
        # Cada fase com a sua animação (fase 1: folhear; 2: caixas do layout;
        # 3: original e português lado a lado). Antes, depois e na pausa, a capa.
        c.definir_vitrine(self._vitrine)
        modo = {0: "lendo", 1: "layout", 2: "traduzindo"}.get(self._fase, "livro")
        if modo == "lendo" and not c._folhas or modo in ("layout", "traduzindo") and not self._vitrine:
            modo = "livro"
        c.definir_modo(modo, legenda)

    # -- terminal ------------------------------------------------------------
    def _atualizar_terminal(self):
        n = self._n_paginas
        linhas = [("titulo", self.pdf.name if self.pdf else "", f"· {n} páginas" if n else "")]
        if self._fase < 0 and self._etapa_texto:
            linhas.append(("atual", self._etapa_texto.rstrip(".…"), ""))
        for i, fase in enumerate(FASES):
            if self._fase < 0 or i > self._fase:
                linhas.append(("pendente", fase, ""))
            elif i < self._fase:
                linhas.append(("feito", FEITO[fase], ""))
            elif self._pausado:
                linhas.append(("pendente", fase, ""))
            else:
                texto = "Traduzindo o texto" if fase == "Traduzir o texto" else fase
                linhas.append(("atual", texto, self._detalhe_fase))
        depois = self.executor.esperando()
        self.bt_ordem.setText(f"Mudar a ordem ({len(depois)} na fila)" if len(depois) > 1 else "Ver a fila")
        self.bt_ordem.setVisible(bool(depois))
        if self.trabalho:  # tirar um livro da fila muda o "LIVRO 2 DE 5"
            self.kicker_prog.setText(self._kicker(self._kicker_texto))
        if depois:
            # Os nomes estão na janelinha da fila; aqui vai quando acaba tudo.
            linhas.insert(1, ("pendente", f"Na fila: mais {len(depois)}", self._previsao_fila(depois)))
        tentativa = self.trabalho.estado.tentativas if self.trabalho else 1
        if tentativa > 1:
            linhas.append(("aviso", f"Tentativa {tentativa}", "continua de onde parou"))
        if self._pausado:
            linhas.append(("aviso", "Pausado", "o que já foi traduzido fica guardado"))
        self.terminal.definir(linhas)
        self._caber_explicacao()

    def _previsao_fila(self, depois: list[F.ItemFila]) -> str:
        """"tudo termina ~18:40": o livro atual pelo ritmo medido e os que
        esperam pelas páginas, no mesmo ritmo (ou no da tela inicial, antes de
        haver medida). Tempo de espera do Bing não entra: não dá para prever."""
        spp = self._seg_por_pagina or SEGUNDOS_POR_PAGINA
        agora = time.time()
        if self._fim_atual is not None:
            fim = max(self._fim_atual, agora)
        else:
            fim = agora + (self._n_paginas or 0) * spp * (1 - self._pct / 100)
        sem_paginas = [i for i in depois if not i.paginas_livro]
        fim += sum((i.paginas_livro or 0) * spp for i in depois)
        quando = time.localtime(fim)
        dias = (datetime.fromtimestamp(fim).date() - datetime.now().date()).days
        dia = "" if dias <= 0 else "amanhã " if dias == 1 else f"em {dias} dias, "
        texto = f"tudo termina ~{dia}{time.strftime('%H:%M', quando)}"
        return texto + ("+" if sem_paginas else "")  # algum sem contagem de páginas: no mínimo isso

    def _caber_explicacao(self):
        """A caixa "Por que demora?" só aparece se couber: o terminal cresce
        (pausa, tentativa) e, numa janela baixa, ela ficava por cima dele."""
        col = getattr(self, "col_prog", None)
        if col is None or col.parentWidget() is None:
            return
        disponivel = col.parentWidget().height()
        usado, n = 0, 0
        for i in range(col.count()):
            item = col.itemAt(i)
            w = item.widget()
            if w is self.rot_porque:
                continue
            if w is not None:
                if w.isVisibleTo(self):
                    # Placar e Terminal desenham à mão: sizeHint -1, altura fixa no mínimo.
                    alto = w.heightForWidth(LARGURA_ESQUERDA) if w.hasHeightForWidth() else w.sizeHint().height()
                    usado += max(alto, w.minimumHeight())
                    n += 1
            elif item.layout() is not None:
                usado += item.layout().sizeHint().height()
                n += 1
            else:
                usado += item.spacerItem().sizeHint().height() if item.spacerItem() else 0
        precisa = self.rot_porque.heightForWidth(LARGURA_ESQUERDA)
        cabe = usado + col.spacing() * n + precisa + col.spacing() <= disponivel
        self.rot_porque.setVisible(cabe)
        return cabe

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self._caber_explicacao()

    # -- retomada ------------------------------------------------------------
    def _oferecer_retomada(self):
        """Ao abrir: se a fila tem livros (ou ficou um Estado de antes da fila), oferece continuar."""
        fila = self.executor.fila
        # Estado pela metade que não está na fila (versão antiga, sem fila): entra no topo.
        conhecidos = {i.estado_id for i in fila.itens}
        for e in estado.todos_pendentes():
            if e.id not in conhecidos:
                fila.adicionar(e.entrada, e.pasta_saida, topo=True, origem=e.origem,
                               formato=e.formato, ocr=e.ocr, estado_id=e.id)
        ativos = fila.ativos()
        if not ativos:
            self._mostrar_livro_nos_canvas(None)
            self._mostrar_selecao()
            return
        primeiro = Path(ativos[0].entrada)
        self._mostrar_livro_nos_canvas(primeiro if primeiro.exists() else None)
        linhas = []
        for i in ativos[:6]:
            p = Path(i.entrada)
            quando = datetime.fromisoformat(i.adicionado_em).strftime("%d/%m às %H:%M")
            falta = "" if p.exists() else " — <i>arquivo não encontrado</i>"
            linhas.append(f"<b>{p.name}</b> · desde {quando}{falta}")
        if len(ativos) > 6:
            linhas.append(f"… e mais {len(ativos) - 6}")
        self.rot_retomar.setText("<br>".join(linhas))
        self.bt_continuar_pendente.setText("Continuar   →" if len(ativos) == 1 else f"Continuar os {len(ativos)} livros   →")
        self.bt_continuar_pendente.setEnabled(any(Path(i.entrada).exists() for i in ativos))
        self.paginas.setCurrentWidget(self.tela_retomar)

    def continuar_pendente(self):
        self._lote = [i.id for i in self.executor.fila.ativos()]
        self._inicio_lote = time.monotonic()
        self.executor.continuar()

    def descartar_pendente(self):
        for i in self.executor.fila.ativos():
            limpar_restos(Path(i.pasta_saida))
        self.executor.descartar_tudo()
        self._mostrar_livro_nos_canvas(None)
        self.recomecar()

    # -- traduzidos ------------------------------------------------------------
    def _contar_traduzidos(self):
        n = len(historico.listar())
        self.bt_traduzidos.setText(f"Traduzidos  {n}" if n else "Traduzidos")

    def mostrar_traduzidos(self):
        if self.paginas.currentWidget() is not self.tela_traduzidos:
            self._tela_anterior = self.paginas.currentWidget()
        while self.lista_lay.count():
            item = self.lista_lay.takeAt(0)
            if item.widget():
                item.widget().deleteLater()
        itens = historico.listar()
        if not itens:
            self.lista_lay.addWidget(rotulo("Os livros que você traduzir aparecem aqui.", "sub"))
        for i, it in enumerate(itens):
            self.lista_lay.addWidget(self._linha_traduzido(i, it))
        self.lista_lay.addStretch()
        self.paginas.setCurrentWidget(self.tela_traduzidos)

    def _linha_traduzido(self, indice: int, it: dict) -> QWidget:
        f = QFrame()
        f.setProperty("papel", "vidro")
        lay = QHBoxLayout(f)
        lay.setContentsMargins(18, 14, 14, 14)
        lay.setSpacing(12)
        lay.addWidget(IconePDF())
        col = QVBoxLayout()
        col.setSpacing(2)
        col.addWidget(rotulo(it.get("livro", "?"), "forte"))
        partes = []
        if it.get("quando"):
            partes.append(datetime.fromisoformat(it["quando"]).strftime("%d/%m/%Y às %H:%M"))
        if it.get("paginas"):
            partes.append(f"{it['paginas']} páginas")
        if it.get("falhas"):
            partes.append(f"{it['falhas']} trechos no original")
        principal = it.get("pt") or it.get("lado_a_lado")
        existe = bool(principal) and Path(principal).exists()
        if not existe:
            partes.append("arquivo não encontrado")
        col.addWidget(rotulo(" · ".join(partes), "suave"))
        lay.addLayout(col, 1)
        if existe:
            b = botao("Abrir")
            b.clicked.connect(lambda _=False, c=principal: self._abrir(c))
            lay.addWidget(b)
            lado = it.get("lado_a_lado")
            if it.get("pt") and lado and Path(lado).exists():
                b2 = botao("Lado a lado")
                b2.clicked.connect(lambda _=False, c=lado: self._abrir(c))
                lay.addWidget(b2)
            b3 = botao("Pasta", "fantasma")
            b3.clicked.connect(lambda _=False, c=principal: self._abrir(Path(c).parent))
            lay.addWidget(b3)
        else:
            b = botao("Tirar da lista", "fantasma")
            b.clicked.connect(lambda _=False, i=indice: self._tirar_da_lista(i))
            lay.addWidget(b)
        return f

    def _tirar_da_lista(self, indice: int):
        historico.remover(indice)
        self._contar_traduzidos()
        self.mostrar_traduzidos()

    def _voltar(self):
        self.paginas.setCurrentWidget(self._tela_anterior or self.tela_inicio)

    # -- pausa, espera e cancelamento ----------------------------------------
    def pausar_ou_continuar(self):
        if not self.trabalho:
            return
        if self._pausado:
            self._pausado = False
            self.bt_pausar.setText("Pausar")
            self.kicker_prog.setText(self._kicker("TRADUZINDO"))
            self._etapa_texto = "Retomando"
            self._fase = -1
            self._marco = None
            self._acompanhar_pagina(forcar=True)
            self._atualizar_terminal()
            self.executor.continuar()  # solta a fila também
        else:
            self.bt_pausar.setEnabled(False)
            self.bt_pausar.setText("Pausando…")
            self.executor.pausar()  # segura a fila: o próximo não começa sozinho

    def _pausado_ok(self):
        self._sair_da_espera()
        self._pausado = True
        self.bt_pausar.setEnabled(True)
        self.bt_pausar.setText("Continuar")
        self.kicker_prog.setText(self._kicker("PAUSADO"))
        self.placar.definir(faltam="pausado", termina="—")
        self.canvas_prog.definir_modo("livro")
        self._atualizar_terminal()
        self.setWindowTitle(f"Pausado · {config.NOME_APP}")
        self._atualizar_bandeja(f"{config.NOME_APP} · pausado")

    def _aguardando(self, texto: str, ate: float):
        self._espera_ate = ate
        self._espera_texto = texto
        self.kicker_prog.setText(self._kicker("EM ESPERA"))
        self.rot_espera.show()
        self.bt_agora.show()
        self.placar.definir(faltam="em espera", termina="—")
        self.canvas_prog.definir_modo("livro")
        self._atualizar_espera()
        self._relogio.start()
        self._avisar("Tradução em espera", texto)

    def _atualizar_espera(self):
        texto = self._espera_texto
        if self._espera_ate:
            falta = self._espera_ate - time.time()
            if falta > 0:
                texto += f"\nFaltam {duracao(falta)}."
        self.rot_espera.setText(texto)

    def _sair_da_espera(self):
        self._relogio.stop()
        self.rot_espera.hide()
        self.bt_agora.hide()
        self._marco = None

    def cancelar(self):
        if not self.trabalho:
            return
        depois = self.executor.esperando()
        caixa = QMessageBox(self)
        caixa.setWindowTitle(config.NOME_APP)
        caixa.setText("Cancelar a tradução?")
        caixa.setInformativeText(
            "O que já foi traduzido fica guardado: se traduzir o mesmo livro de novo, essa parte é rápida."
            + (f"\n\nHá mais {len(depois)} livro(s) na fila depois deste." if depois else "")
        )
        so_este = caixa.addButton("Cancelar este livro" if depois else "Cancelar", QMessageBox.ButtonRole.AcceptRole)
        tudo = caixa.addButton("Cancelar a fila toda", QMessageBox.ButtonRole.DestructiveRole) if depois else None
        caixa.addButton("Voltar", QMessageBox.ButtonRole.RejectRole)
        caixa.exec()
        if caixa.clickedButton() not in (so_este, tudo):
            return
        self.bt_cancelar.setEnabled(False)
        self.bt_pausar.setEnabled(False)
        self.bt_cancelar.setText("Cancelando…")
        if tudo is not None and caixa.clickedButton() is tudo:
            self.executor.cancelar_tudo()
        else:
            self.executor.segurando = False  # cancelar um pausado deixa a fila seguir
            self.executor.cancelar_atual()

    def recomecar(self):
        """Volta à tela inicial, com a seleção que houver (cartão e botão prontos)."""
        self._sair_da_espera()
        self.setWindowTitle(config.NOME_APP)
        self.selecionados = [s for s in self.selecionados if s["pdf"].exists()]
        self._mostrar_selecao()
        self.paginas.setCurrentWidget(self.tela_inicio)

    def traduzir_outro(self):
        self.selecionados = []
        self.rot_problema.hide()
        self.recomecar()

    # -- sinais do trabalho ---------------------------------------------------
    def _etapa(self, texto: str):
        if self.rot_espera.isVisible():
            self._sair_da_espera()
            self.kicker_prog.setText(self._kicker("TRADUZINDO"))
            self._acompanhar_pagina(forcar=True)
        self._etapa_texto = texto
        if texto.startswith(("Preparando", "Conferindo os arquivos", "Começando")):
            self._fase = -1
        self._atualizar_terminal()

    def _progresso(self, ev: dict):
        pct = max(0.0, min(100.0, ev["porcento"]))
        self._pct = pct
        self.placar.definir(pct / 100)
        if ev.get("fase", -1) >= 0:
            self._fase = ev["fase"]
        if ev["total"] > 1:
            unidade = "trecho " if self._fase == 2 else ""
            self._detalhe_fase = f"{unidade}{ev['atual']:,} de {ev['total']:,}".replace(",", ".")
        else:
            self._detalhe_fase = ""
        self._atualizar_terminal()
        self._acompanhar_pagina(ev)
        self.setWindowTitle(f"{pct:.0f}% · {config.NOME_APP}")
        self._atualizar_bandeja(f"{config.NOME_APP} · {self._kicker('').strip(' ·').lower() or 'traduzindo'} · {pct:.0f}% · {nome_curto(self.pdf.name) if self.pdf else ''}")

        # Estimativa pelo ritmo desde o primeiro progresso real (ignora a
        # preparação, que não tem relação com o tamanho do livro).
        agora = time.monotonic()
        if self._marco is None or pct < self._marco[1]:
            if pct > 0:
                self._marco = (agora, pct)
            return
        t0, p0 = self._marco
        if pct - p0 >= 1.0 and agora - t0 >= 20:
            restante = (agora - t0) / (pct - p0) * (100 - pct)
            self._fim_atual = time.time() + restante
            if self._n_paginas:
                self._seg_por_pagina = (agora - t0) / (pct - p0) * 100 / self._n_paginas
            fim = time.strftime("%H:%M", time.localtime(self._fim_atual))
            self.placar.definir(faltam=duracao(restante), termina=fim)
            self._atualizar_terminal()

    def _novos_trechos(self, novos: list):
        self._trechos = (self._trechos + novos)[-5:]
        self.canvas_prog.definir_trechos(self._trechos)
        if not self._pausado and not self.rot_espera.isVisible():
            self._acompanhar_pagina()

    def _item_terminou(self, item: F.ItemFila):
        """Um livro da fila saiu (pronto, falhou ou cancelado); a fila segue sozinha."""
        nome = nome_curto(Path(item.entrada).name)
        restam = len(self.executor.esperando())
        sufixo = f" Faltam {restam} na fila." if restam else ""
        if item.situacao == F.PRONTO:
            historico.adicionar(item.entrada, item.pt, item.lado_a_lado, item.paginas_livro, item.falhas)
            self._contar_traduzidos()
            self.resultado = {"pt": item.pt, "lado_a_lado": item.lado_a_lado, "falhas": item.falhas}
            if restam:
                self._avisar("Livro traduzido", f"{nome} está pronto.{sufixo}")
        elif item.situacao == F.FALHOU and restam:
            self._avisar("Um livro não foi traduzido", f"{nome}: {item.mensagem}{sufixo}")

    def _fila_acabou(self):
        """Nada mais na fila: a tela final mostra a rodada inteira."""
        itens = [i for i in (self.executor.fila.item(x) for x in self._lote) if i]
        self._lote = []
        self.trabalho = None
        prontos = [i for i in itens if i.situacao == F.PRONTO]
        falhos = [i for i in itens if i.situacao == F.FALHOU]
        if len(itens) == 1 and falhos:
            self._falhou(falhos[0].mensagem, falhos[0].log or "")
            return
        if not prontos and not falhos:
            self.recomecar()  # tudo cancelado
            return
        if len(itens) == 1:
            self._concluido(prontos[0])
            return
        self._concluido_varios(itens)
        self.executor.fila.limpar_finalizados()

    def _concluido(self, item: F.ItemFila):
        saida = {"pt": item.pt, "lado_a_lado": item.lado_a_lado, "falhas": item.falhas}
        self.resultado = saida
        self._atualizar_bandeja(f"{config.NOME_APP} · livro pronto")
        self._sair_da_espera()
        self.setWindowTitle(config.NOME_APP)
        principal = saida.get("pt") or saida.get("lado_a_lado")
        nomes = [Path(p).name for p in (saida.get("pt"), saida.get("lado_a_lado")) if p]
        self.rot_fim.setText(
            f"{nome_curto(Path(item.entrada).name)} em {duracao(time.monotonic() - self._inicio)}.\n"
            + "\n".join(f"• {n}" for n in nomes)
        )
        falhas = saida.get("falhas", 0)
        self.rot_parcial.setVisible(falhas > 0)
        if falhas:
            self.rot_parcial.setText(
                f"{falhas} trecho(s) ficaram no idioma original porque o tradutor não conseguiu "
                "traduzi-los. Traduzir o mesmo livro de novo tenta só esses trechos."
            )
        self.bt_abrir.setVisible(bool(principal))
        self.bt_abrir_lado.setVisible(bool(saida.get("pt") and saida.get("lado_a_lado")))
        # canvas: a mesma página, original atrás e traduzida na frente
        traduzida = renderizar(Path(saida["pt"]), self._vitrine.numero - 1) if self._vitrine and saida.get("pt") else None
        self.canvas_fim.definir_traduzida(traduzida)
        self.canvas_fim.definir_modo("pronto" if traduzida else "livro")
        self.executor.fila.limpar_finalizados()
        self.paginas.setCurrentWidget(self.tela_fim)
        self._avisar("Livro traduzido", f"{nome_curto(Path(item.entrada).name)} está pronto.")

    def _concluido_varios(self, itens: list[F.ItemFila]):
        """Fim de uma fila com vários livros: a lista do que saiu e do que não saiu."""
        prontos = [i for i in itens if i.situacao == F.PRONTO]
        ultimo = prontos[-1] if prontos else None
        if ultimo:
            self._concluido(ultimo)  # reaproveita canvas e botões do último pronto
        linhas = [f"{len(prontos)} de {len(itens)} livros em {duracao(time.monotonic() - self._inicio_lote)}."]
        for i in itens:
            nome = nome_curto(Path(i.entrada).name)
            if i.situacao == F.PRONTO:
                linhas.append(f"• {nome}" + (f" ({i.falhas} trechos no original)" if i.falhas else ""))
            elif i.situacao == F.FALHOU:
                linhas.append(f"✕ {nome}: {i.mensagem}")
            else:
                linhas.append(f"– {nome}: cancelado")
        self.rot_fim.setText("\n".join(linhas))
        self.rot_parcial.hide()
        self.paginas.setCurrentWidget(self.tela_fim)
        self._avisar("Fila terminada", linhas[0])

    def _pasta_do_resultado(self) -> Path:
        principal = self.resultado.get("pt") or self.resultado.get("lado_a_lado")
        return Path(principal).parent if principal else self.pasta_saida()

    def tentar_de_novo(self):
        """O livro que falhou volta para a fila (o cache faz a parte já traduzida passar rápido)."""
        if self.pdf and self.pdf.exists():
            self.selecionados = []
            self.escolher_pdf(self.pdf)
            self.traduzir()
        else:
            self.recomecar()

    def _falhou(self, mensagem: str, log: str):
        self._log_falha = log or None
        self._sair_da_espera()
        self.setWindowTitle(config.NOME_APP)
        self.rot_erro.setText(mensagem)
        self.rot_log.setText(f"Registro técnico: {log}")
        self.paginas.setCurrentWidget(self.tela_erro)
        self._avisar("A tradução parou", mensagem)

    def abrir_livro(self):
        self._abrir(self.resultado.get("pt") or self.resultado.get("lado_a_lado"))

    def _abrir(self, caminho):
        if caminho:
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(caminho)))

    def _avisar(self, titulo: str, texto: str):
        QApplication.alert(self)
        if self.isVisible() and self.isActiveWindow():
            return
        if self.bandeja:
            self.bandeja.show()
            self.bandeja.showMessage(titulo, texto, self.windowIcon(), 10000)

    # -- segundo plano -----------------------------------------------------------
    def _montar_bandeja(self):
        self._saindo = False
        if not self.bandeja:
            return
        menu = QMenu(self)
        menu.addAction("Mostrar o Tradutor de Livros", self.mostrar_janela)
        self._acao_pausar = menu.addAction("Pausar", self.pausar_ou_continuar)
        menu.addSeparator()
        menu.addAction("Sair", self.sair)
        self.bandeja.setContextMenu(menu)
        self.bandeja.setToolTip(config.NOME_APP)
        self.bandeja.activated.connect(
            lambda motivo: self.mostrar_janela()
            if motivo in (QSystemTrayIcon.ActivationReason.Trigger, QSystemTrayIcon.ActivationReason.DoubleClick)
            else None
        )
        self.bandeja.messageClicked.connect(self.mostrar_janela)

    def ir_para_segundo_plano(self):
        if not self.bandeja:
            self.showMinimized()  # sem área de notificação: só minimiza
            return
        self.bandeja.show()
        self.hide()
        self.bandeja.showMessage(
            "Traduzindo em segundo plano",
            "O Tradutor de Livros continua trabalhando. Clique no ícone para ver o andamento; "
            "o aviso chega quando terminar.",
            self.windowIcon(), 8000,
        )

    def receber_recado(self, recado: str):
        """Outra cópia do programa foi aberta (atalho, menu, "Abrir com…")."""
        self.mostrar_janela()
        if recado.startswith("abrir "):
            self._receber_pdfs([Path(recado[6:])])

    def _receber_pdfs(self, pdfs: list[Path]):
        """Livre: entram na seleção da tela inicial. Traduzindo: vão direto para a fila."""
        if self._livre():
            for p in pdfs:
                self.escolher_pdf(p)
            return
        novos = 0
        for p in pdfs:
            v = verificar_pdf(p)
            if v.ok and self._pôr_na_fila(p, v.paginas, v.ocr):
                novos += 1
        if novos:
            self._avisar("Adicionado à fila", f"{novos} livro(s) entram depois do atual.")
            self._atualizar_terminal()  # refaz também o "LIVRO 1 DE N" do topo

    def mostrar_janela(self):
        self.showNormal()
        self.raise_()
        self.activateWindow()
        if self.bandeja and not (self.trabalho and self.trabalho.ativo()):
            self.bandeja.hide()

    def sair(self):
        """Fecha de verdade. Uma tradução em andamento fica pausada para continuar depois."""
        self._saindo = True
        self.executor.encerrar()
        if self.bandeja:
            self.bandeja.hide()
        QApplication.quit()

    def _atualizar_bandeja(self, texto: str):
        if self.bandeja:
            self.bandeja.setToolTip(texto)
            if hasattr(self, "_acao_pausar"):
                self._acao_pausar.setText("Continuar" if self._pausado else "Pausar")
                self._acao_pausar.setEnabled(bool(self.trabalho and (self.trabalho.ativo() or self._pausado)))

    # -- arrastar para a janela ------------------------------------------------
    def _livre(self) -> bool:
        return not (self.trabalho and self.trabalho.ativo())

    @staticmethod
    def _pdfs_do_evento(evento) -> list[Path]:
        return [
            Path(url.toLocalFile()) for url in evento.mimeData().urls()
            if url.isLocalFile() and url.toLocalFile().lower().endswith(".pdf")
        ]

    def dragEnterEvent(self, e: QDragEnterEvent):
        if self._pdfs_do_evento(e):
            e.acceptProposedAction()
            if self._livre():
                self.canvas_inicio.destacar_arraste(True)

    def dragLeaveEvent(self, e):
        self.canvas_inicio.destacar_arraste(False)

    def dropEvent(self, e: QDropEvent):
        self.canvas_inicio.destacar_arraste(False)
        pdfs = self._pdfs_do_evento(e)
        if pdfs:
            self._receber_pdfs(pdfs)

    # -- sobre o projeto -------------------------------------------------------
    def mostrar_fila(self):
        DialogoFila(self.executor, self).exec()

    def mostrar_sobre(self):
        self._dialogo_sobre().exec()

    def _dialogo_sobre(self) -> QDialog:
        d = QDialog(self)
        d.setWindowTitle("Sobre o projeto")
        d.setObjectName("sobre")
        d.setFixedWidth(560)
        lay = QVBoxLayout(d)
        lay.setContentsMargins(32, 28, 32, 24)
        lay.setSpacing(12)
        topo = QHBoxLayout()
        topo.setSpacing(12)
        topo.addWidget(Marca(34))
        topo.addWidget(rotulo("Tradutor de Livros", "titulo3"))
        topo.addStretch()
        lay.addLayout(topo)
        lay.addSpacing(4)
        cor = tema.atual().destaque
        for titulo, texto in SOBRE:
            lay.addWidget(rotulo(titulo, "rotulo"))
            t = rotulo(texto.replace("<a href", f'<a style="color:{cor}; text-decoration:none" href'), "corpo")
            t.setTextFormat(Qt.TextFormat.RichText)
            t.setOpenExternalLinks(True)
            # Texto rico com quebra de linha: o Qt calcula a altura curta e corta
            # a última linha se ela não for fixada pela largura útil.
            t.setMinimumHeight(t.heightForWidth(d.width() - 64) + 2)
            lay.addWidget(t)
            lay.addSpacing(4)
        botoes = QHBoxLayout()
        ver = botao("Ver o PDFMathTranslate-next no GitHub  ↗")
        ver.clicked.connect(lambda: QDesktopServices.openUrl(QUrl(MOTOR_URL)))
        fechar = botao("Fechar", "fantasma")
        fechar.clicked.connect(d.accept)
        botoes.addWidget(ver)
        botoes.addStretch()
        botoes.addWidget(fechar)
        lay.addSpacing(6)
        lay.addLayout(botoes)
        return d

    # -- primeira execução e fechamento ---------------------------------------
    def aviso_primeira_vez(self):
        if self.prefs.get("aviso_visto"):
            return
        caixa = QMessageBox(self)
        caixa.setWindowTitle("Antes de começar")
        caixa.setTextFormat(Qt.TextFormat.RichText)
        caixa.setText(
            "<p><b>Como o programa traduz</b></p>"
            f"<p>{AVISO}</p>"
            "<p>A primeira tradução baixa uma vez os arquivos do tradutor (~340 MB).</p>"
            "<p>Use para traduzir livros que você já tem, para uso próprio.</p>"
        )
        caixa.addButton("Entendi", QMessageBox.ButtonRole.AcceptRole)
        caixa.exec()
        self.prefs["aviso_visto"] = True
        config.salvar(self.prefs)

    def closeEvent(self, e):
        if self._saindo or not (self.trabalho and self.trabalho.ativo()):
            e.accept()
            QApplication.quit()
            return
        caixa = QMessageBox(self)
        caixa.setWindowTitle(config.NOME_APP)
        caixa.setText("Uma tradução está em andamento.")
        if self.bandeja:
            caixa.setInformativeText(
                "Ela pode continuar em segundo plano, com o ícone perto do relógio, ou ficar "
                "pausada até você abrir o programa de novo."
            )
            fundo = caixa.addButton("Continuar em segundo plano", QMessageBox.ButtonRole.AcceptRole)
        else:
            caixa.setInformativeText("Se fechar, ela fica pausada até você abrir o programa de novo.")
            fundo = None
        pausar = caixa.addButton("Pausar e fechar", QMessageBox.ButtonRole.DestructiveRole)
        caixa.addButton("Voltar", QMessageBox.ButtonRole.RejectRole)
        caixa.setDefaultButton(fundo or pausar)
        caixa.exec()
        escolha = caixa.clickedButton()
        if fundo is not None and escolha is fundo:
            e.ignore()
            self.ir_para_segundo_plano()
        elif escolha is pausar:
            self.sair()
            e.accept()
        else:
            e.ignore()
