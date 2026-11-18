"""Processo de tradução: roda o pdf2zh_next e devolve o progresso em JSON.

Uso (o app chama sozinho; à mão serve para diagnóstico):
  python -m app.worker --entrada livro.pdf --saida pasta/ [--origem en]
                       [--formato pt|lado_a_lado|ambos] [--paginas 1-5] [--sem-sumario]

O stdout fica reservado para o protocolo JSON (ver eventos.py). Tudo o que o
motor imprime vai para o stderr, que o app grava no log.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import sys
import traceback

from app.worker import correcoes, eventos, vigia

# Vale também no processo filho do motor (no Windows ele reimporta este módulo).
vigia.instalar()

_canal = None


def _preparar_saida() -> None:
    """Grupo de processos próprio e stdout reservado para o JSON.

    - setsid (Linux, macOS) / Job Object (Windows): ao cancelar, morrem
      também os processos filhos que o motor cria.
    - O motor e as bibliotecas escrevem no stdout (inclusive os filhos). Uma
      cópia do stdout verdadeiro fica para o JSON, e o descritor 1 passa a
      apontar para o stderr, que o app grava no log.
    """
    global _canal
    if hasattr(os, "setsid"):
        try:
            os.setsid()
        except OSError:
            pass
    if sys.platform == "win32":
        _job_que_leva_os_filhos()
    _canal = os.fdopen(os.dup(1), "w", buffering=1, encoding="utf-8")
    os.dup2(2, 1)
    sys.stdout = sys.stderr


_job = None  # o handle precisa viver enquanto o processo vive


def _job_que_leva_os_filhos() -> None:
    """Windows: põe este processo num Job Object com KILL_ON_JOB_CLOSE.

    Os filhos que o motor cria entram no mesmo job. Quando o app encerra este
    processo (QProcess.kill = TerminateProcess), o único handle do job fecha e o
    Windows encerra todos os membros. Sem isto o filho do motor ficaria rodando
    escondido depois de "Cancelar", ainda mandando trechos ao Bing.
    """
    global _job
    import ctypes
    from ctypes import wintypes

    class Basico(ctypes.Structure):
        _fields_ = [
            ("PerProcessUserTimeLimit", ctypes.c_int64),
            ("PerJobUserTimeLimit", ctypes.c_int64),
            ("LimitFlags", wintypes.DWORD),
            ("MinimumWorkingSetSize", ctypes.c_size_t),
            ("MaximumWorkingSetSize", ctypes.c_size_t),
            ("ActiveProcessLimit", wintypes.DWORD),
            ("Affinity", ctypes.c_size_t),
            ("PriorityClass", wintypes.DWORD),
            ("SchedulingClass", wintypes.DWORD),
        ]

    class ContadoresIO(ctypes.Structure):
        _fields_ = [(n, ctypes.c_uint64) for n in (
            "ReadOperationCount", "WriteOperationCount", "OtherOperationCount",
            "ReadTransferCount", "WriteTransferCount", "OtherTransferCount")]

    class Estendido(ctypes.Structure):
        _fields_ = [
            ("BasicLimitInformation", Basico),
            ("IoInfo", ContadoresIO),
            ("ProcessMemoryLimit", ctypes.c_size_t),
            ("JobMemoryLimit", ctypes.c_size_t),
            ("PeakProcessMemoryUsed", ctypes.c_size_t),
            ("PeakJobMemoryUsed", ctypes.c_size_t),
        ]

    k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    k32.CreateJobObjectW.restype = wintypes.HANDLE
    k32.CreateJobObjectW.argtypes = [ctypes.c_void_p, wintypes.LPCWSTR]
    k32.SetInformationJobObject.argtypes = [wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD]
    k32.GetCurrentProcess.restype = wintypes.HANDLE
    k32.AssignProcessToJobObject.argtypes = [wintypes.HANDLE, wintypes.HANDLE]

    job = k32.CreateJobObjectW(None, None)
    if not job:
        return
    info = Estendido()
    info.BasicLimitInformation.LimitFlags = 0x2000  # JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
    ok = k32.SetInformationJobObject(job, 9, ctypes.byref(info), ctypes.sizeof(info))  # 9 = ExtendedLimitInformation
    if ok and k32.AssignProcessToJobObject(job, k32.GetCurrentProcess()):
        _job = job
    else:
        print(f"Job Object não aplicado (erro {ctypes.get_last_error()})", file=sys.stderr)


def emitir(evento: dict) -> None:
    _canal.write(json.dumps(evento, ensure_ascii=False) + "\n")
    _canal.flush()


def _folga_no_httpx() -> None:
    """Timeout maior e poucas conexões: o Bing derruba conexões lentas (igual ao run.py)."""
    import httpx

    original = httpx.AsyncClient.__init__

    def com_folga(self, *args, **kwargs):
        kwargs.setdefault("timeout", httpx.Timeout(120.0, connect=60.0))
        kwargs.setdefault("limits", httpx.Limits(max_connections=6, max_keepalive_connections=6))
        original(self, *args, **kwargs)

    httpx.AsyncClient.__init__ = com_folga


def _argumentos_do_motor(a: argparse.Namespace, saida: str | None = None) -> list[str]:
    args = [
        "pdf2zh_next",
        a.entrada,
        f"--{a.motor}",
        "--lang-in", a.origem,
        "--lang-out", "pt",
        "--output", saida or a.saida,
        "--qps", "1",
        "--pool-max-workers", "1",
        "--no-auto-extract-glossary",
        "--split-short-lines",
        "--watermark-output-mode", "no_watermark",
    ]
    if a.ocr:
        # PDF escaneado com OCR (texto invisível sobre a foto da página). Sem
        # isto o motor recusa ("Scanned PDF detected"); com o modo automático
        # (--auto-enable-ocr-workaround) ele traduz, mas a tradução fica
        # invisível debaixo da foto (medido em 2026-11-16). O modo forçado põe
        # o texto traduzido em preto sobre fundo branco.
        args.append("--ocr-workaround")
    if a.formato == "pt":
        args.append("--no-dual")
    elif a.formato == "lado_a_lado":
        args.append("--no-mono")
    if a.paginas:
        args += ["--pages", a.paginas]
    return args


async def _rodar_motor(argv: list[str], entrada: str, falhas: str, ao_progresso=None):
    """Uma rodada do motor. Devolve o translate_result, ou o evento de erro (dict)."""
    from pdf2zh_next.config import ConfigManager
    from pdf2zh_next.high_level import do_translate_async_stream

    open(falhas, "w").close()
    os.environ[vigia.VARIAVEL] = falhas  # herdado pelo processo filho do motor
    sys.argv = argv
    settings = ConfigManager().initialize_config()
    settings.basic.input_files = set()
    async for ev in do_translate_async_stream(settings, entrada):
        tipo = ev.get("type")
        if tipo in ("progress_start", "progress_update", "progress_end"):
            if ao_progresso:
                ao_progresso(ev)
        elif tipo == "finish":
            return ev["translate_result"]
        elif tipo == "error":
            return ev
    return None


async def corrigir_sumario(a: argparse.Namespace, r) -> int:
    """Traduz cada página de sumário sozinha e troca no resultado (ver core/sumario.py).

    Nunca derruba o livro: se algo der errado, fica a página da tradução
    principal, que tem o texto certo e só as linhas grudadas. Página avulsa com
    trecho que falhou também não entra, para não trocar português por inglês.
    """
    from app.core import sumario

    try:
        paginas = sumario.paginas_de_sumario(a.entrada, a.paginas)
    except Exception as e:  # noqa: BLE001
        print(f"sumário: não deu para procurar ({e})", file=sys.stderr)
        return 0
    if not paginas:
        return 0
    try:  # nomes que o Bing manteve na tradução principal
        with open(os.path.join(a.saida, ".nomes-registro.txt"), encoding="utf-8") as f:
            nomes = correcoes.nomes_mantidos(f)
        caminho = os.path.join(a.saida, ".nomes.txt")
        with open(caminho, "w", encoding="utf-8") as f:
            f.write("\n".join(sorted(nomes)))
        os.environ[correcoes.VARIAVEL_NOMES] = caminho
        print(f"sumário: nomes protegidos {sorted(nomes)}", file=sys.stderr)
    except OSError as e:
        print(f"sumário: sem registro de nomes ({e})", file=sys.stderr)
    alvos = {"mono": r.mono_pdf_path, "dual": r.dual_pdf_path}
    trocas: dict[str, dict[int, str]] = {"mono": {}, "dual": {}}
    for k, n in enumerate(paginas, 1):
        emitir({"tipo": "etapa", "texto": f"Arrumando o sumário (página {k} de {len(paginas)})..."})
        pasta = os.path.join(a.saida, f".sumario-{n}")
        os.makedirs(pasta, exist_ok=True)
        argv = _argumentos_do_motor(a, pasta)
        if "--pages" in argv:  # tira o intervalo da tradução principal
            i = argv.index("--pages")
            del argv[i:i + 2]
        argv += [
            "--pages", str(n), "--only-include-translated-page",
            "--short-line-split-factor", str(sumario.FATOR),
        ]
        try:
            res = await _rodar_motor(argv, a.entrada, os.path.join(pasta, ".falhas.txt"))
        except Exception as e:  # noqa: BLE001
            print(f"sumário: página {n} falhou ({type(e).__name__} {e})", file=sys.stderr)
            continue
        if res is None or isinstance(res, dict):
            print(f"sumário: página {n} sem resultado ({res})", file=sys.stderr)
            continue
        if vigia.ler_falhas(os.path.join(pasta, ".falhas.txt")):
            print(f"sumário: página {n} teve trecho sem tradução; fica a versão principal", file=sys.stderr)
            continue
        if res.mono_pdf_path:
            trocas["mono"][n] = str(res.mono_pdf_path)
        if res.dual_pdf_path:
            trocas["dual"][n] = str(res.dual_pdf_path)
    feitas = 0
    for chave, alvo in alvos.items():
        if alvo and trocas[chave]:
            try:
                feitas = max(feitas, sumario.trocar_paginas(alvo, trocas[chave]))
            except Exception as e:  # noqa: BLE001
                print(f"sumário: não deu para trocar as páginas em {alvo} ({e})", file=sys.stderr)
    print(f"sumário: páginas {paginas}, trocadas {feitas}", file=sys.stderr)
    return feitas


async def traduzir(a: argparse.Namespace) -> int:
    emitir({"tipo": "etapa", "texto": "Preparando o tradutor..."})
    _folga_no_httpx()

    from babeldoc.assets.assets import async_warmup
    from pdf2zh_next.config import ConfigManager
    from pdf2zh_next.high_level import do_translate_async_stream

    # Na primeira vez baixa o modelo de layout e as fontes; depois é instantâneo.
    emitir({"tipo": "etapa", "texto": "Conferindo os arquivos do tradutor (na primeira vez baixa ~200 MB)..."})
    await async_warmup()

    falhas = os.path.join(a.saida, ".falhas.txt")
    trechos = 0
    try:  # palavras do livro, para reconhecer pedaço de palavra (ver correcoes.py)
        vocab = os.path.join(a.saida, ".vocabulario.txt")
        correcoes.gravar_vocabulario(a.entrada, vocab)
        os.environ[correcoes.VARIAVEL_VOCABULARIO] = vocab
    except Exception as e:  # noqa: BLE001 — sem vocabulário, só não apaga pedaços
        print(f"vocabulário: {e}", file=sys.stderr)

    def ao_progresso(ev: dict) -> None:
        nonlocal trechos
        if ev.get("stage") == "Translate Paragraphs":
            trechos = max(trechos, int(ev.get("stage_total") or 0))
        emitir(eventos.de_progresso(ev))

    os.environ[correcoes.VARIAVEL_TRECHOS] = os.path.join(a.saida, ".trechos.jsonl")  # para a tela
    registro = os.path.join(a.saida, ".nomes-registro.txt")
    os.environ[correcoes.VARIAVEL_REGISTRO] = registro  # ver correcoes.py, "nomes próprios"

    emitir({"tipo": "etapa", "texto": "Começando..."})
    r = await _rodar_motor(_argumentos_do_motor(a), a.entrada, falhas, ao_progresso)
    os.environ.pop(correcoes.VARIAVEL_REGISTRO, None)
    if isinstance(r, dict):
        emitir(eventos.de_erro(f"{r.get('error', '')} {r.get('details', '')}"))
        return 1
    if r is not None:
        tipos = vigia.ler_falhas(falhas)
        # Só vale arrumar o sumário de um resultado que vai ser entregue: com
        # muitas falhas o app espera e tenta de novo, e esta etapa se repetiria.
        if a.sumario and vigia.poucas(len(tipos), trechos):
            await corrigir_sumario(a, r)
        emitir({
            "tipo": "concluido",
            "pt": str(r.mono_pdf_path) if r.mono_pdf_path else None,
            "lado_a_lado": str(r.dual_pdf_path) if r.dual_pdf_path else None,
            # Trechos que ficaram no idioma original (ver vigia.py).
            "falhas": len(tipos),
            "trechos": trechos,
            "tipos_falha": sorted(set(tipos)),
        })
        return 0
    emitir({"tipo": "erro", "classe": "outro", "mensagem": "A tradução terminou sem gerar o PDF.", "detalhe": ""})
    return 1


def main() -> int:
    p = argparse.ArgumentParser(prog="app.worker")
    p.add_argument("--entrada", required=True)
    p.add_argument("--saida", required=True)
    p.add_argument("--origem", default="en")
    p.add_argument("--formato", choices=["pt", "lado_a_lado", "ambos"], default="ambos")
    p.add_argument("--motor", choices=["bing", "google"], default="bing")
    p.add_argument("--paginas", default=None)
    p.add_argument("--ocr", action="store_true", help="PDF escaneado com OCR (ver verificar.py)")
    p.add_argument("--sem-sumario", dest="sumario", action="store_false",
                   help="não refazer as páginas de sumário (ver core/sumario.py)")
    a = p.parse_args()
    _preparar_saida()
    try:
        return asyncio.run(traduzir(a))
    except Exception as e:  # noqa: BLE001 — qualquer falha vira mensagem para a pessoa
        detalhe = "".join(traceback.format_exception(e))
        print(detalhe, file=sys.stderr)
        erro = eventos.de_erro(f"{type(e).__name__} {e}")
        erro["detalhe"] = detalhe
        emitir(erro)
        return 1


if __name__ == "__main__":
    sys.exit(main())
