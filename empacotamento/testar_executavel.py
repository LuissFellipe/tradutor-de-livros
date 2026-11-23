"""Testa o motor empacotado (dist/TradutorDeLivros/motor) de verdade.

  uv run python empacotamento/testar_executavel.py [pasta do app]

Roda no CI depois do PyInstaller, porque no Windows há coisas que só o
executável mostra e que não dá para testar do Linux:

1. **Tradução de 1 página** com um PDF gerado aqui. Confere que veio
   "concluido" com 0 falhas, que o texto saiu em português, e que o
   `.trechos.jsonl` foi escrito. Esse arquivo é escrito pelo processo FILHO do
   motor, então ele só existe se os remendos (vigia/correções) valeram lá. No
   Windows o filho é o `motor.exe` relançado por `multiprocessing` (ver
   empacotamento/entrada.py).
2. **Pasta do motor**: modelos e cache vão para o HOME/USERPROFILE indicado, e
   não para a pasta do usuário de verdade.
3. **Cancelar**: encerra só o processo do worker, como o app faz, e confere que
   o filho morreu junto (Job Object no Windows, grupo de processos no Linux).

Sai com código 1 se algo falhar.
"""

from __future__ import annotations

import json
import os
import signal
import subprocess
import sys
import tempfile
import time
from pathlib import Path

TEXTO = (
    "Chapter 1. Getting Started\n\n"
    "This book teaches you how to read and understand technical documents. "
    "Every chapter starts with a short introduction and ends with exercises. "
    "The examples were written to be simple, so that anyone can follow them."
)
PALAVRAS_PT = ("capítulo", "livro", "exercícios", "exemplos")


def gerar_pdf(destino: Path, paginas: int = 1) -> None:
    import pymupdf

    doc = pymupdf.open()
    for _ in range(paginas):
        pg = doc.new_page()
        pg.insert_textbox(pymupdf.Rect(72, 72, 520, 760), TEXTO * 3, fontsize=12)
    doc.save(destino)


def ambiente(home: Path) -> dict:
    env = dict(os.environ)
    env["HOME"] = str(home)
    env["USERPROFILE"] = str(home)  # o Path.home() do Windows lê este
    env["PYTHONUNBUFFERED"] = "1"
    env["PYTHONIOENCODING"] = "utf-8"
    env["PYTHONUTF8"] = "1"
    return env


def motor(app: Path) -> Path:
    return app / ("motor.exe" if sys.platform == "win32" else "motor")


def processos_motor(app: Path) -> int:
    """Quantos processos do motor empacotado estão vivos."""
    if sys.platform == "win32":
        saida = subprocess.run(["tasklist", "/FI", "IMAGENAME eq motor.exe", "/NH"],
                               capture_output=True, text=True).stdout
        return sum(1 for linha in saida.splitlines() if linha.lower().startswith("motor.exe"))
    saida = subprocess.run(["pgrep", "-f", f"{motor(app)} --motor"], capture_output=True, text=True).stdout
    return len(saida.split())


def traduzir(app: Path, pasta: Path) -> list[str]:
    erros = []
    home = pasta / "home com espaço e acentuação"
    saida = pasta / "saída"
    saida.mkdir(parents=True)
    pdf = pasta / "Livro de Teste.pdf"
    gerar_pdf(pdf)
    inicio = time.time()
    r = subprocess.run(
        [str(motor(app)), "--motor", "--entrada", str(pdf), "--saida", str(saida), "--formato", "pt"],
        capture_output=True, env=ambiente(home), timeout=1800,
    )
    print(f"tradução: {time.time() - inicio:.0f} s, código {r.returncode}")
    eventos = [json.loads(linha) for linha in r.stdout.decode("utf-8").splitlines() if linha.strip().startswith("{")]
    final = next((e for e in reversed(eventos) if e.get("tipo") in ("concluido", "erro")), None)
    if not final or final["tipo"] != "concluido":
        print(r.stderr.decode("utf-8", "replace")[-6000:])
        return [f"o motor não concluiu: {final}"]
    if final["falhas"]:
        erros.append(f"{final['falhas']} trechos falharam: {final['tipos_falha']}")
    trechos = saida / ".trechos.jsonl"
    if not trechos.is_file() or not trechos.stat().st_size:
        erros.append("o .trechos.jsonl não foi escrito: os remendos não valeram no processo filho do motor")

    import pymupdf

    texto = pymupdf.open(final["pt"])[0].get_text().lower()
    print("texto traduzido:", texto[:200].replace("\n", " "))
    if not any(p in texto for p in PALAVRAS_PT):
        erros.append("o PDF de saída não parece estar em português")
    if not (home / ".cache" / "babeldoc").is_dir():
        erros.append(f"os modelos não foram para a pasta indicada ({home})")
    return erros


def cancelar(app: Path, pasta: Path) -> list[str]:
    """Encerra só o worker, no meio da tradução, como o app faz."""
    home = pasta / "home com espaço e acentuação"  # reaproveita os modelos já baixados
    saida = pasta / "saída-cancelar"
    saida.mkdir(parents=True)
    pdf = pasta / "Livro longo.pdf"
    gerar_pdf(pdf, paginas=40)
    extra = {"start_new_session": True} if sys.platform != "win32" else {}
    p = subprocess.Popen(
        [str(motor(app)), "--motor", "--entrada", str(pdf), "--saida", str(saida), "--formato", "pt", "--sem-sumario"],
        stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, env=ambiente(home), **extra,
    )
    # Espera o processo filho existir (o primeiro "progresso" vem dele).
    limite = time.time() + 600
    for linha in p.stdout:
        if b'"progresso"' in linha or time.time() > limite:
            break
    time.sleep(3)
    antes = processos_motor(app)
    if sys.platform == "win32":
        p.kill()  # TerminateProcess, igual ao QProcess.kill do app
    else:
        os.killpg(p.pid, signal.SIGKILL)  # o app encerra o grupo (ver trabalho.py)
    p.wait()
    time.sleep(5)
    depois = processos_motor(app)
    print(f"cancelar: {antes} processos do motor antes, {depois} depois")
    erros = []
    if antes < 2:
        erros.append(f"esperava worker + filho rodando, havia {antes}")
    if depois:
        erros.append(f"{depois} processos do motor continuaram vivos depois de cancelar")
    return erros


def main() -> int:
    app = Path(sys.argv[1] if len(sys.argv) > 1 else "dist/TradutorDeLivros").resolve()
    with tempfile.TemporaryDirectory(prefix="teste-tradutor-") as tmp:
        pasta = Path(tmp)
        erros = traduzir(app, pasta)
        erros += cancelar(app, pasta)
    for e in erros:
        print("FALHOU:", e)
    print("ok" if not erros else f"{len(erros)} problema(s)")
    return 1 if erros else 0


if __name__ == "__main__":
    sys.exit(main())
