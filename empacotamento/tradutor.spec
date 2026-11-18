# Monta o app em modo pasta (onedir). Na raiz do projeto:
#
#   uv sync --group empacotamento
#   uv run pyinstaller empacotamento/tradutor.spec --noconfirm
#
# Sai em dist/TradutorDeLivros/, com dois executáveis que dividem as mesmas
# bibliotecas (ver empacotamento/entrada.py e app/motor.py):
#   TradutorDeLivros(.exe)  a janela (aplicativo gráfico, sem console)
#   motor(.exe)             o processo de tradução (console, lançado sem janela)
#
# Pasta, e não arquivo único: o onefile descompacta tudo a cada abertura
# (lento com centenas de MB) e é o formato que os antivírus mais marcam.
#
# Modelos e fontes do motor (~340 MB) NÃO vão no pacote: o BabelDOC baixa na
# primeira tradução para a pasta de dados (config.pasta_motor()).

import sys
from pathlib import Path

from PyInstaller.utils.hooks import collect_data_files, collect_submodules

RAIZ = Path(SPECPATH).parent
WINDOWS = sys.platform == "win32"

datas = [(str(RAIZ / "app" / "recursos"), "app/recursos")]
datas += collect_data_files("babeldoc")  # esquema do formato intermediário (.rng/.xsd)
datas += collect_data_files("pdf2zh_next")


def modulos(pacote: str) -> list[str]:
    """Todos os módulos do pacote, lendo os arquivos .py.

    O motor importa tradutores e etapas por nome (`importlib`), que o
    PyInstaller não enxerga. E o `collect_submodules` não desce em pasta sem
    `__init__.py` (pacote de namespace): `pdf2zh_next.translator.translator_impl`,
    onde mora o tradutor do Bing, é uma, e o motor empacotado parava com
    "No module named ...translator_impl".
    """
    import importlib.util

    base = Path(importlib.util.find_spec(pacote).origin).parent
    nomes = []
    for py in base.rglob("*.py"):
        partes = py.relative_to(base.parent).with_suffix("").parts
        if partes[-1] == "__init__":
            partes = partes[:-1]
        nomes.append(".".join(partes))
    return nomes


excluir = ("pdf2zh_next.gui", "pdf2zh_next.i18n")
hiddenimports = [m for m in modulos("pdf2zh_next") + modulos("babeldoc") if not m.startswith(excluir)]
hiddenimports += ["tiktoken_ext.openai_public", "tiktoken_ext"]
hiddenimports += collect_submodules("app")

excludes = [
    # Interface web do pdf2zh_next: o app não usa (169 MB).
    "gradio", "gradio_client", "gradio_i18n", "pdf2zh_next.gui", "pdf2zh_next.i18n",
    # Partes do Qt que o app não usa (só QtCore, QtGui, QtWidgets, QtNetwork).
    "PySide6.QtWebEngineCore", "PySide6.QtWebEngineWidgets", "PySide6.QtWebEngineQuick",
    "PySide6.QtWebChannel", "PySide6.QtWebSockets", "PySide6.QtQml", "PySide6.QtQuick",
    "PySide6.QtQuick3D", "PySide6.QtQuickWidgets", "PySide6.Qt3DCore", "PySide6.Qt3DRender",
    "PySide6.QtCharts", "PySide6.QtDataVisualization", "PySide6.QtGraphs",
    "PySide6.QtMultimedia", "PySide6.QtMultimediaWidgets", "PySide6.QtPdf", "PySide6.QtPdfWidgets",
    "PySide6.QtSql", "PySide6.QtTest", "PySide6.QtDesigner", "PySide6.QtHelp",
    "PySide6.QtOpenGL", "PySide6.QtOpenGLWidgets", "PySide6.QtBluetooth", "PySide6.QtPositioning",
    "PySide6.QtLocation", "PySide6.QtSensors", "PySide6.QtSerialPort", "PySide6.QtRemoteObjects",
    "PySide6.QtScxml", "PySide6.QtSpatialAudio", "PySide6.QtTextToSpeech", "PySide6.QtUiTools",
    "PySide6.QtSvgWidgets", "PySide6.QtXml", "PySide6.QtNfc", "PySide6.QtHttpServer",
    # Bibliotecas de desenvolvimento.
    "tkinter", "pytest", "IPython", "matplotlib",
]


def pastas_delvewheel() -> list[tuple[str, str]]:
    """Windows: as DLLs que o delvewheel põe em `<pacote>.libs/`, ao lado do pacote.

    O pacote registra essa pasta ao ser importado (os.add_dll_directory), e o
    PyInstaller não a copia. Sem ela o motor.exe parava no import do hyperscan
    (glossário do BabelDOC): "DLL load failed while importing _hs_ext" (CI,
    2026-11-18). Leva todas, porque outros pacotes podem vir no mesmo formato.
    """
    if not WINDOWS:
        return []
    import sysconfig

    site = Path(sysconfig.get_paths()["purelib"])
    return [(str(dll), pasta.name) for pasta in site.glob("*.libs") if pasta.is_dir() for dll in pasta.glob("*.dll")]


a = Analysis(
    [str(RAIZ / "empacotamento" / "entrada.py")],
    pathex=[str(RAIZ)],
    binaries=pastas_delvewheel(),
    datas=datas,
    hiddenimports=hiddenimports,
    excludes=excludes,
    noarchive=False,
)
pyz = PYZ(a.pure)

icone = str(RAIZ / "app" / "recursos" / ("icone.ico" if WINDOWS else "icone.png"))

janela = EXE(
    pyz, a.scripts, [],
    exclude_binaries=True,
    name="TradutorDeLivros",
    console=False,
    icon=icone,
    upx=False,
)
motor = EXE(
    pyz, a.scripts, [],
    exclude_binaries=True,
    name="motor",
    console=True,
    icon=icone,
    upx=False,
)
COLLECT(
    janela, motor,
    a.binaries, a.datas,
    name="TradutorDeLivros",
    upx=False,
)
