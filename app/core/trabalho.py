"""Lança o processo de tradução, lê o progresso e decide o que fazer quando falha.

Duas camadas:

- `Tentativa`: uma rodada do motor (um subprocesso), do início ao fim.
- `Trabalho`: o livro inteiro. Grava o estado em disco, pausa, espera e
  tenta de novo. Retomar é rodar outra tentativa: o que já foi traduzido sai do
  cache do motor na hora, e só os trechos que faltam vão ao serviço.

"Terminou" significa terminou SEM trechos faltando. O motor deixa no idioma
original, sem avisar, o trecho que não conseguiu traduzir (ver worker/vigia.py),
então o resultado só é entregue quando a contagem de falhas zera, ou quando ela
para de cair e sobra pouco.
"""

from __future__ import annotations

import json
import os
import shutil
import signal
import socket
import sys
import tempfile
import threading
import time
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from PySide6.QtCore import QObject, QProcess, QProcessEnvironment, QTimer, Signal

from app import motor
from app.core import config
from app.core.estado import Estado
from app.core.nomes import nome_curto
from app.worker.vigia import POUCAS_FALHAS, poucas  # noqa: F401 — POUCAS_FALHAS reexportado

ESPERA_LIMITE = 30 * 60  # o serviço limitou: mesma pausa do pipeline em shell
ESPERA_CURTA = 60  # sobraram poucos trechos: tenta logo
INTERVALO_CONEXAO = 20  # sem internet: confere a cada 20 s
MAX_TENTATIVAS = 6  # tentativas que esbarram no serviço antes de desistir


def nome_livre(pasta: Path, nome: str) -> Path:
    """Não sobrescreve: se "Livro (PT).pdf" existe, usa "Livro (PT) 2.pdf"."""
    alvo = pasta / f"{nome}.pdf"
    n = 2
    while alvo.exists():
        alvo = pasta / f"{nome} {n}.pdf"
        n += 1
    return alvo


def limpar_restos(pasta: Path) -> None:
    """Apaga pastas temporárias de uma tradução interrompida à força
    (computador desligou, programa fechado pelo sistema)."""
    if not pasta.is_dir():
        return
    for resto in pasta.glob(".traduzindo-*"):
        if resto.is_dir():
            shutil.rmtree(resto, ignore_errors=True)


def tem_internet(timeout: float = 5.0) -> bool:
    for host in ("www.bing.com", "www.google.com", "1.1.1.1"):
        try:
            socket.create_connection((host, 443), timeout=timeout).close()
            return True
        except OSError:
            continue
    return False


# --- política (pura, testada em tests/test_politica.py) -------------------------
@dataclass
class Decisao:
    acao: str  # entregar | esperar | esperar_conexao | falhar
    segundos: int = 0
    motivo: str = ""


def decidir(resultado: dict, anteriores: list[int], tentativas: int, internet: bool) -> Decisao:
    """O que fazer depois de uma tentativa.

    resultado: evento final do worker ("concluido" ou "erro").
    anteriores: trechos que falharam nas tentativas anteriores a esta.
    tentativas: quantas tentativas já rodaram, contando esta.
    """
    if resultado.get("tipo") == "concluido":
        f = int(resultado.get("falhas", 0))
        trechos = int(resultado.get("trechos", 0))
        if f == 0:
            return Decisao("entregar")
        if not internet:
            return Decisao("esperar_conexao", motivo="rede")
        # Não caiu desde a última vez e sobrou pouco: são trechos que o serviço
        # não traduz (não adianta insistir). Entrega avisando.
        if anteriores and f >= anteriores[-1] and poucas(f, trechos):
            return Decisao("entregar")
        if tentativas >= MAX_TENTATIVAS:
            return Decisao("entregar")  # entrega o que tem, com o aviso de quantos faltaram
        if poucas(f, trechos):
            return Decisao("esperar", ESPERA_CURTA, "poucas")
        return Decisao("esperar", ESPERA_LIMITE, "limite")

    classe = resultado.get("classe", "outro")
    if classe in ("rede", "limite"):
        if not internet:
            return Decisao("esperar_conexao", motivo="rede")
        if tentativas >= MAX_TENTATIVAS:
            return Decisao("falhar", motivo=resultado.get("mensagem", ""))
        return Decisao("esperar", ESPERA_LIMITE, "limite")
    return Decisao("falhar", motivo=resultado.get("mensagem", ""))


# --- uma rodada do motor ---------------------------------------------------------
def ler_trechos(caminho: Path, posicao: int) -> tuple[list[dict], int]:
    """Linhas completas novas de .trechos.jsonl a partir de `posicao` (bytes)."""
    try:
        with open(caminho, "rb") as f:
            f.seek(posicao)
            bloco = f.read()
    except OSError:
        return [], posicao
    fim = bloco.rfind(b"\n") + 1  # linha ainda sendo escrita fica para a próxima leitura
    trechos = []
    for linha in bloco[:fim].splitlines():
        try:
            ev = json.loads(linha)
        except (json.JSONDecodeError, UnicodeDecodeError):
            continue
        if isinstance(ev, dict) and ev.get("en") and ev.get("pt"):
            trechos.append({"en": str(ev["en"]), "pt": str(ev["pt"])})
    return trechos, posicao + fim


class Tentativa(QObject):
    etapa = Signal(str)
    progresso = Signal(dict)
    trechos = Signal(list)  # [{"en", "pt"}], os mais recentes por último
    terminou = Signal(dict)  # evento final: concluido | erro | {"tipo": "interrompida"}

    def __init__(self, estado: Estado, log: Path, parent: QObject | None = None):
        super().__init__(parent)
        self.estado = estado
        self.log = log
        self._proc = QProcess(self)
        self._buffer = b""
        self._final: dict | None = None
        self._interrompendo = False
        self._pid = 0
        self.tmp: Path | None = None
        self._pos_trechos = 0
        self._leitor = QTimer(self)
        self._leitor.setInterval(1500)
        self._leitor.timeout.connect(self._ler_trechos)

    def iniciar(self) -> None:
        e = self.estado
        saida = Path(e.pasta_saida)
        saida.mkdir(parents=True, exist_ok=True)
        # O motor grava numa pasta temporária ao lado do destino; no fim os
        # arquivos são renomeados (mesmo disco, então é instantâneo).
        self.tmp = Path(tempfile.mkdtemp(prefix=".traduzindo-", dir=saida))
        args = [
            "--entrada", e.entrada,
            "--saida", str(self.tmp),
            "--origem", e.origem,
            "--formato", e.formato,
        ]
        if e.paginas:
            args += ["--paginas", e.paginas]
        if e.ocr:
            args.append("--ocr")

        env = QProcessEnvironment.systemEnvironment()
        # O motor guarda modelos, fontes e o cache de traduções em ~/.cache e
        # ~/.config (Path.home()). Apontar o HOME dele para a pasta de dados
        # junta tudo ali. No Windows o Path.home() lê USERPROFILE, não HOME:
        # sem isto, ~340 MB iriam para C:\Users\<pessoa>\.cache.
        env.insert("HOME", str(config.pasta_motor()))
        if sys.platform == "win32":
            env.insert("USERPROFILE", str(config.pasta_motor()))
        env.insert("PYTHONUNBUFFERED", "1")
        env.insert("PYTHONIOENCODING", "utf-8")
        env.insert("PYTHONUTF8", "1")  # open() sem encoding em UTF-8 também no Windows
        self._proc.setProcessEnvironment(env)
        self._proc.setWorkingDirectory(motor.pasta_de_trabalho())
        self._proc.setStandardErrorFile(str(self.log), QProcess.OpenModeFlag.Append)
        self._proc.readyReadStandardOutput.connect(self._ler)
        self._proc.finished.connect(self._fim)
        self._proc.errorOccurred.connect(self._erro_ao_iniciar)
        self._proc.started.connect(lambda: setattr(self, "_pid", self._proc.processId()))
        self._proc.start(*motor.comando(args))
        self._leitor.start()

    def _ler_trechos(self) -> None:
        if not self.tmp:
            return
        novos, self._pos_trechos = ler_trechos(self.tmp / ".trechos.jsonl", self._pos_trechos)
        if novos:
            self.trechos.emit(novos[-5:])

    def rodando(self) -> bool:
        return self._proc.state() != QProcess.ProcessState.NotRunning

    def interromper(self) -> None:
        if not self.rodando():
            return
        self._interrompendo = True
        self._sinal(signal.SIGTERM)
        QTimer.singleShot(5000, lambda: self._sinal(signal.SIGKILL))

    def esperar_fim(self, ms: int) -> None:
        self._proc.waitForFinished(ms)

    def _sinal(self, sig: int) -> None:
        pid = self._proc.processId()
        if not pid or not self.rodando():
            return
        if sys.platform == "win32":
            # O worker se põe num Job Object que mata os filhos quando ele
            # morre (ver worker/__main__.py), então basta encerrar ele.
            self._proc.kill()
            return
        try:
            # O worker abre um grupo de processos próprio (os.setsid), então
            # isto derruba também os processos filhos que o motor cria.
            os.killpg(pid, sig)
        except (ProcessLookupError, PermissionError):
            os.kill(pid, sig)  # ainda não abriu o grupo: encerra só o processo

    def _matar_restos(self) -> None:
        """Depois que o processo principal saiu, garante que nenhum filho ficou."""
        if sys.platform == "win32" or not self._pid:
            return
        try:
            os.killpg(self._pid, signal.SIGKILL)
        except (ProcessLookupError, PermissionError):
            pass

    def _ler(self) -> None:
        self._buffer += bytes(self._proc.readAllStandardOutput())
        *linhas, self._buffer = self._buffer.split(b"\n")
        for linha in linhas:
            if not linha.strip():
                continue
            try:
                ev = json.loads(linha)
            except json.JSONDecodeError:
                continue
            tipo = ev.get("tipo")
            if tipo == "etapa":
                self.etapa.emit(ev.get("texto", ""))
            elif tipo == "progresso":
                self.progresso.emit(ev)
            elif tipo in ("concluido", "erro"):
                self._final = ev

    def _erro_ao_iniciar(self, erro: QProcess.ProcessError) -> None:
        if erro == QProcess.ProcessError.FailedToStart:
            self.terminou.emit({"tipo": "erro", "classe": "outro", "mensagem": "Não foi possível iniciar o tradutor."})

    def _fim(self, codigo: int, status: QProcess.ExitStatus) -> None:
        self._leitor.stop()
        self._ler()
        self._matar_restos()
        if self._interrompendo:
            self.terminou.emit({"tipo": "interrompida"})
        elif self._final:
            self.terminou.emit(self._final)
        else:
            self.terminou.emit({
                "tipo": "erro", "classe": "outro",
                "mensagem": "O tradutor fechou sem terminar.",
            })

    def limpar(self) -> None:
        if self.tmp and self.tmp.exists():
            shutil.rmtree(self.tmp, ignore_errors=True)
        self.tmp = None


# --- o livro inteiro -------------------------------------------------------------
class Trabalho(QObject):
    etapa = Signal(str)
    progresso = Signal(dict)
    trechos = Signal(list)  # últimos pares traduzidos, para a tela
    aguardando = Signal(str, float)  # texto para a pessoa, instante (time.time) da próxima tentativa; 0 = sem hora
    concluido = Signal(dict)  # {"pt": Path|None, "lado_a_lado": Path|None, "falhas": int}
    falhou = Signal(str, str)  # mensagem para a pessoa, caminho do log
    pausado = Signal()
    cancelado = Signal()

    def __init__(self, estado: Estado, parent: QObject | None = None, checar_internet=tem_internet):
        super().__init__(parent)
        self.estado = estado
        self._checar_internet = checar_internet
        self._tentativa: Tentativa | None = None
        self._depois: str | None = None  # o que fazer quando a tentativa atual for interrompida
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.timeout.connect(self._acordar)
        self._esperando_conexao = False
        self._ultimo: dict = {}
        carimbo = datetime.now().strftime("%Y-%m-%d %H-%M-%S")
        self.log = config.pasta_logs() / f"{carimbo} {Path(estado.entrada).stem[:60]}.log"

    # -- comandos da interface ---------------------------------------------------
    def iniciar(self) -> None:
        self._nova_tentativa()

    def pausar(self) -> None:
        self._timer.stop()
        self._esperando_conexao = False
        if self._tentativa and self._tentativa.rodando():
            self._depois = "pausar"
            self._tentativa.interromper()
        else:
            self._pausado()

    def continuar(self) -> None:
        self._timer.stop()
        self._esperando_conexao = False
        if not self.rodando():
            self._nova_tentativa()

    def cancelar(self) -> None:
        self._timer.stop()
        self._esperando_conexao = False
        if self._tentativa and self._tentativa.rodando():
            self._depois = "cancelar"
            self._tentativa.interromper()
        else:
            self._cancelado()

    def rodando(self) -> bool:
        return bool(self._tentativa and self._tentativa.rodando())

    def ativo(self) -> bool:
        """Rodando ou esperando para tentar de novo."""
        return self.rodando() or self._timer.isActive() or self._esperando_conexao

    def encerrar(self, ms: int = 6000) -> None:
        """Fechando o programa: interrompe sem apagar o estado (dá para continuar depois)."""
        self._timer.stop()
        self._esperando_conexao = False
        if self._tentativa and self._tentativa.rodando():
            self._depois = "pausar"
            self._tentativa.interromper()
            self._tentativa.esperar_fim(ms)
            if self._tentativa.tmp:
                self._tentativa.limpar()
        if self.estado.situacao in ("em_andamento", "aguardando"):
            self.estado.situacao = "pausado"
            self.estado.salvar()

    # -- ciclo das tentativas -----------------------------------------------------
    def _nova_tentativa(self) -> None:
        self.estado.tentativas += 1
        self.estado.situacao = "em_andamento"
        self.estado.salvar()
        with open(self.log, "a", encoding="utf-8") as f:
            f.write(f"\n===== tentativa {self.estado.tentativas} · {datetime.now():%Y-%m-%d %H:%M:%S} =====\n")
        t = Tentativa(self.estado, self.log, self)
        t.etapa.connect(self.etapa)
        t.progresso.connect(self.progresso)
        t.trechos.connect(self.trechos)
        t.terminou.connect(self._tentativa_terminou)
        self._tentativa = t
        t.iniciar()

    def _tentativa_terminou(self, resultado: dict) -> None:
        t = self._tentativa
        if resultado.get("tipo") == "interrompida":
            t.limpar()
            depois, self._depois = self._depois, None
            (self._cancelado if depois == "cancelar" else self._pausado)()
            return
        self._ultimo = resultado
        # A conexão só é conferida quando a decisão depende dela.
        precisa = resultado.get("tipo") == "erro" or resultado.get("falhas", 0) > 0
        if not precisa:
            self._decidir(True)
            return
        self.etapa.emit("Conferindo a conexão…")
        threading.Thread(target=self._decidir_na_thread, daemon=True).start()

    def _decidir_na_thread(self) -> None:
        ok = self._checar_internet()
        QTimer.singleShot(0, self, lambda: self._decidir(ok))

    def _decidir(self, internet: bool) -> None:
        r = self._ultimo
        t = self._tentativa
        anteriores = list(self.estado.falhas)
        if r.get("tipo") == "concluido":
            self.estado.falhas.append(int(r.get("falhas", 0)))
        d = decidir(r, anteriores, self.estado.tentativas, internet)

        if d.acao == "entregar":
            try:
                saida = self._mover_resultado(r)
            except OSError as e:
                t.limpar()
                self._falhar(f"A tradução terminou, mas não deu para salvar o PDF: {e}")
                return
            t.limpar()
            self.estado.situacao = "concluido"
            self.estado.apagar()
            saida["falhas"] = int(r.get("falhas", 0))
            self.concluido.emit(saida)
            return

        t.limpar()
        if d.acao == "falhar":
            self._falhar(d.motivo or "A tradução não terminou.")
            return

        self.estado.situacao = "aguardando"
        self.estado.salvar()
        if d.acao == "esperar_conexao":
            self._esperando_conexao = True
            self.aguardando.emit("Sem internet. A tradução continua sozinha quando a conexão voltar.", 0.0)
            self._timer.start(INTERVALO_CONEXAO * 1000)
            return
        ate = time.time() + d.segundos
        if d.motivo == "poucas":
            texto = f"Faltaram {r.get('falhas', 0)} trechos. Tentando de novo em instantes."
        else:
            texto = (
                "O serviço de tradução pediu uma pausa. "
                f"A tradução continua sozinha às {time.strftime('%H:%M', time.localtime(ate))}; "
                "o que já foi traduzido não se perde."
            )
        self.aguardando.emit(texto, ate)
        self._timer.start(d.segundos * 1000)

    def _acordar(self) -> None:
        if self._esperando_conexao:
            threading.Thread(target=self._conferir_conexao, daemon=True).start()
            return
        self._nova_tentativa()

    def _conferir_conexao(self) -> None:
        ok = self._checar_internet()
        QTimer.singleShot(0, self, lambda: self._conexao_conferida(ok))

    def _conexao_conferida(self, ok: bool) -> None:
        if not self._esperando_conexao:
            return  # pausado ou cancelado enquanto conferia
        if ok:
            self._esperando_conexao = False
            self._nova_tentativa()
        else:
            self._timer.start(INTERVALO_CONEXAO * 1000)

    # -- desfechos ------------------------------------------------------------------
    def _mover_resultado(self, r: dict) -> dict:
        nome = nome_curto(Path(self.estado.entrada).name)
        pasta = Path(self.estado.pasta_saida)
        saida: dict[str, Path | None] = {"pt": None, "lado_a_lado": None}
        for chave, sufixo in (("pt", "(PT)"), ("lado_a_lado", "(PT e original)")):
            if r.get(chave):
                destino = nome_livre(pasta, f"{nome} {sufixo}")
                shutil.move(r[chave], destino)
                saida[chave] = destino
        return saida

    def _falhar(self, mensagem: str) -> None:
        self.estado.situacao = "falhou"
        self.estado.apagar()
        self.falhou.emit(mensagem, str(self.log))

    def _pausado(self) -> None:
        self.estado.situacao = "pausado"
        self.estado.salvar()
        self.pausado.emit()

    def _cancelado(self) -> None:
        self.estado.apagar()
        self.cancelado.emit()
