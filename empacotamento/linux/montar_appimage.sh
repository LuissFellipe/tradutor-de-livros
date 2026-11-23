#!/usr/bin/env bash
# Monta o AppImage a partir da pasta do PyInstaller. Na raiz do projeto:
#
#   uv run pyinstaller empacotamento/tradutor.spec --noconfirm
#   empacotamento/linux/montar_appimage.sh dist/TradutorDeLivros 0.1.0
#
# Sai em dist/TradutorDeLivros-<versão>-x86_64.AppImage. Um arquivo só: a
# pessoa marca como executável e abre com dois cliques, sem instalar nada.
#
# Monte numa distribuição antiga (o CI usa Ubuntu 22.04): o AppImage leva as
# bibliotecas do app, mas usa a glibc do computador, e só roda onde a glibc é
# igual ou mais nova que a da máquina que montou.
#
# O appimagetool é baixado numa versão fixa e conferido pelo SHA-256. Para usar
# outro, aponte APPIMAGETOOL para ele.
set -euo pipefail

PASTA="${1:?uso: montar_appimage.sh <pasta do PyInstaller> <versão>}"
VERSAO="${2:?uso: montar_appimage.sh <pasta do PyInstaller> <versão>}"
RECEITA="$(cd "$(dirname "$0")" && pwd)"
RAIZ="$(cd "$RECEITA/../.." && pwd)"
SAIDA="$RAIZ/dist/TradutorDeLivros-$VERSAO-x86_64.AppImage"

FERRAMENTA_VERSAO="1.9.1"
FERRAMENTA_SHA256="ed4ce84f0d9caff66f50bcca6ff6f35aae54ce8135408b3fa33abfc3cb384eb0"

[ -x "$PASTA/TradutorDeLivros" ] && [ -x "$PASTA/motor" ] || {
    echo "Faltam TradutorDeLivros e motor em $PASTA (rode o PyInstaller antes)." >&2
    exit 1
}

TMP="$(mktemp -d)"
trap 'rm -rf "$TMP"' EXIT

if [ -z "${APPIMAGETOOL:-}" ]; then
    APPIMAGETOOL="$TMP/appimagetool"
    curl -fsSL -o "$APPIMAGETOOL" \
        "https://github.com/AppImage/appimagetool/releases/download/$FERRAMENTA_VERSAO/appimagetool-x86_64.AppImage"
    echo "$FERRAMENTA_SHA256  $APPIMAGETOOL" | sha256sum -c -
    chmod +x "$APPIMAGETOOL"
fi

# AppDir: AppRun, .desktop e ícone na raiz; o app em usr/lib.
APPDIR="$TMP/AppDir"
mkdir -p "$APPDIR/usr/lib" "$APPDIR/usr/share/applications" \
         "$APPDIR/usr/share/icons/hicolor/256x256/apps"
cp -a "$PASTA" "$APPDIR/usr/lib/tradutor-de-livros"
install -m 755 "$RECEITA/AppRun" "$APPDIR/AppRun"
install -m 644 "$RECEITA/tradutor-de-livros.desktop" "$APPDIR/tradutor-de-livros.desktop"
install -m 644 "$RECEITA/tradutor-de-livros.desktop" "$APPDIR/usr/share/applications/"
install -m 644 "$RAIZ/app/recursos/icone.png" "$APPDIR/tradutor-de-livros.png"
install -m 644 "$RAIZ/app/recursos/icone.png" "$APPDIR/usr/share/icons/hicolor/256x256/apps/tradutor-de-livros.png"
ln -s tradutor-de-livros.png "$APPDIR/.DirIcon"

# --appimage-extract-and-run: roda o appimagetool sem FUSE (o CI não tem).
mkdir -p "$(dirname "$SAIDA")"
ARCH=x86_64 "$APPIMAGETOOL" --appimage-extract-and-run --no-appstream "$APPDIR" "$SAIDA"
ls -lh "$SAIDA"
