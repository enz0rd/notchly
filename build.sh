#!/bin/bash
# Monta dist/Notchly-x86_64.AppImage e, com as mesmas peças, os pacotes
# dist/notchly_<versão>_amd64.deb e dist/notchly-<versão>-1.x86_64.rpm
# (instalam em /opt/notchly, com o comando "notchly" e atalho no menu).
#
# Requisitos de build: bash, curl, git, cmake, gcc/g++, mksquashfs (squashfs-tools) e
# libxcb-cursor (Fedora: xcb-util-cursor, Debian/Ubuntu: libxcb-cursor0), embutida para o Qt.
# Para os pacotes: dpkg-deb (.deb) e rpmbuild (.rpm); sem eles o pacote é pulado.
# Versão: última tag do git (v0.2.1 -> 0.2.1); para outra: VERSION=1.2.3 ./build.sh
# Só alguns formatos: FORMATS="appimage deb" ./build.sh
# Na primeira execução baixa para cache/ (versões fixas, com checksum quando possível):
#   - Python portátil (python-build-standalone 3.14)
#   - runtime type2 do AppImage
#   - código do whisper.cpp (commit fixo)
#   - modelos do openWakeWord (melspectrogram, embedding, VAD, hey_jarvis)
# Para usar cópias locais: WHISPER_SRC=/caminho/whisper.cpp OWW_MODELS=/pasta/modelos
# Para recompilar o whisper: REBUILD_WHISPER=1
set -euo pipefail

ROOT="$(cd "$(dirname "$0")" && pwd)"
SRC="$ROOT/src"
CACHE="$ROOT/cache"
BUILD="$ROOT/build"
APPDIR="$BUILD/AppDir"
OUT="$ROOT/dist/Notchly-x86_64.AppImage"
FORMATS="${FORMATS:-appimage deb rpm}"
VERSION="${VERSION:-$(git -C "$ROOT" describe --tags --abbrev=0 2>/dev/null | sed 's/^v//' || true)}"
VERSION="${VERSION:-0.0.0}"

PYTHON_URL="https://github.com/astral-sh/python-build-standalone/releases/download/20261201/cpython-3.14.10%2B20261201-x86_64-unknown-linux-gnu-install_only_stripped.tar.gz"
PYTHON_SHA256="5fb0ad8fb10728de5e0edc7d70b816263cbeed6760cea9d0bcd9846fd2039589"
RUNTIME_URL="https://github.com/AppImage/type2-runtime/releases/download/continuous/runtime-x86_64"
WHISPER_REPO="https://github.com/ggml-org/whisper.cpp.git"
WHISPER_COMMIT="197887742188b0ca0368e350b6815e57a80e1375"
OWW_URL="https://github.com/dscripka/openWakeWord/releases/download/v0.5.1"
declare -A OWW_SHA256=(
    [melspectrogram.onnx]=ba2b0e0f8b7b875369a2c89cb13360ff53bac436f2895cced9f479fa65eb176f
    [embedding_model.onnx]=70d164290c1d095d1d4ee149bc5e00543250a7316b59f31d056cff7bd3075c1f
    [silero_vad.onnx]=a35ebf52fd3ce5f1469b2a36158dba761bc47b973ea3382b3186ca15b1f5af28
    [hey_jarvis_v0.1.onnx]=94a13cfe60075b132f6a472e7e462e8123ee70861bc3fb58434a73712ee0d2cb
)

WHISPER_SRC="${WHISPER_SRC:-$CACHE/whisper.cpp}"
OWW_MODELS="${OWW_MODELS:-$CACHE/openwakeword}"

export PYTHONNOUSERSITE=1

fetch() {  # fetch URL DESTINO [SHA256]
    local url="$1" dest="$2" sum="${3:-}"
    if [ ! -s "$dest" ]; then
        echo "    baixando ${dest##*/}"
        curl -fsSL -o "$dest.part" "$url"
        mv -f "$dest.part" "$dest"
    fi
    if [ -n "$sum" ] && ! echo "$sum  $dest" | sha256sum -c --quiet -; then
        echo "Checksum inválido: $dest" >&2
        rm -f "$dest"
        exit 1
    fi
}

echo "==> Dependências de build"
mkdir -p "$CACHE"
fetch "$PYTHON_URL" "$CACHE/python.tar.gz" "$PYTHON_SHA256"
fetch "$RUNTIME_URL" "$CACHE/runtime-x86_64"
if [ ! -d "$WHISPER_SRC/.git" ] && [ ! -f "$WHISPER_SRC/CMakeLists.txt" ]; then
    git clone --quiet "$WHISPER_REPO" "$WHISPER_SRC"
    git -C "$WHISPER_SRC" checkout --quiet "$WHISPER_COMMIT"
fi
mkdir -p "$OWW_MODELS"
for model in "${!OWW_SHA256[@]}"; do
    fetch "$OWW_URL/$model" "$OWW_MODELS/$model" "${OWW_SHA256[$model]}"
done

whisper_build() {
    # -mtls-dialect=gnu: o GCC 15+ usa TLS "gnu2" por padrão, e as variantes
    # AVX2+ da ggml passam a exigir GLIBC_ABI_GNU2_TLS (glibc 2.42+). Sem isso,
    # em glibc mais velha (Ubuntu 24.04) só a variante sse42 carrega: ~20x mais lento.
    local flags="-include \"$SRC/build-support/glibc-compat.h\" -mtls-dialect=gnu"
    cmake -S "$WHISPER_SRC" -B "$BUILD/whisper" -DCMAKE_BUILD_TYPE=Release \
        -DGGML_NATIVE=OFF -DGGML_BACKEND_DL=ON -DGGML_CPU_ALL_VARIANTS=ON -DBUILD_SHARED_LIBS=ON \
        -DWHISPER_BUILD_TESTS=OFF -DWHISPER_BUILD_SERVER=OFF -DWHISPER_SDL2=OFF -DWHISPER_CURL=OFF \
        -DCMAKE_INSTALL_RPATH='$ORIGIN' -DCMAKE_BUILD_WITH_INSTALL_RPATH=ON \
        -DGGML_OPENMP=OFF \
        "-DCMAKE_C_FLAGS=$flags" "-DCMAKE_CXX_FLAGS=$flags"
    cmake --build "$BUILD/whisper" -j"$(nproc)" --target whisper-cli
}

echo "==> Limpando AppDir"
rm -rf "$APPDIR"
mkdir -p "$APPDIR/usr" "$ROOT/dist"

echo "==> Python portátil"
tar xzf "$CACHE/python.tar.gz" -C "$APPDIR/usr"
PY="$APPDIR/usr/python/bin/python3"
PIP=("$PY" -s -m pip install -q --no-warn-script-location --cache-dir "$CACHE/pip")
"${PIP[@]}" --only-binary=:all: -r "$SRC/requirements.txt"
# Sem dependências: openwakeword pede tflite-runtime (não usado, rodamos ONNX);
# vosk 0.3.45 pede pacotes só usados pelo servidor/transcritor;
# supertonic só precisa de numpy e onnxruntime (o download dos modelos é nosso);
# num2words só usa o docopt na linha de comando
"${PIP[@]}" --no-deps openwakeword==0.6.0 vosk==0.3.45 srt supertonic==1.3.1 num2words==0.5.14
# PySide6 para o notch Qt no GNOME e no X11 quando o sistema não tem o dele
# (o Ubuntu 24.04 não tem PySide6 no apt); sem as ferramentas de desenvolvimento
"${PIP[@]}" --only-binary=:all: PySide6-Essentials==6.12.1
QT_PY="$APPDIR/usr/python/lib/python3.14/site-packages/PySide6"
rm -rf "$QT_PY"/{assistant,designer,linguist,lrelease,lupdate,qmlformat,qmllint,qmlls,svgtoqml} \
       "$QT_PY"/{doc,glue,include,scripts,typesystems} "$QT_PY"/*.pyi \
       "$QT_PY"/QtDesigner.abi3.so "$QT_PY"/Qt/lib/libQt6Designer*.so.6 "$QT_PY"/Qt/plugins/designer \
       "$QT_PY"/Qt/translations "$QT_PY"/Qt/metatypes
# O plugin xcb do Qt 6.5+ exige a libxcb-cursor, que muitas distros não instalam por padrão.
# Para usar outra cópia: XCB_CURSOR=/caminho/libxcb-cursor.so.0
XCB_CURSOR="${XCB_CURSOR:-$(ldconfig -p | awk '$1=="libxcb-cursor.so.0" && /x86-64/ {print $NF; exit}')}"
if [ ! -f "$XCB_CURSOR" ]; then
    echo "ERRO: falta a libxcb-cursor.so.0 (Fedora: xcb-util-cursor, Debian/Ubuntu: libxcb-cursor0)" >&2
    exit 1
fi
cp -L "$XCB_CURSOR" "$QT_PY/Qt/lib/libxcb-cursor.so.0"
"$PY" -s -m pip uninstall -q -y pip
find "$APPDIR/usr/python" -name "__pycache__" -type d -prune -exec rm -rf {} +
rm -rf "$APPDIR/usr/python/lib/python3.14/test" "$APPDIR/usr/python/lib/python3.14/idlelib" \
       "$APPDIR/usr/python/lib/python3.14/tkinter" "$APPDIR/usr/python/lib/"{tcl,tk,itcl,thread}* "$APPDIR/usr/python/lib/"lib{tcl,tk}*.so 2>/dev/null || true

echo "==> Modelos do openWakeWord (hey jarvis, melspectrogram, embedding, VAD)"
OWW_DST="$APPDIR/usr/python/lib/python3.14/site-packages/openwakeword/resources/models"
mkdir -p "$OWW_DST"
for model in melspectrogram.onnx embedding_model.onnx silero_vad.onnx hey_jarvis_v0.1.onnx; do
    cp "$OWW_MODELS/$model" "$OWW_DST/"
done

echo "==> whisper.cpp"
[ -x "$BUILD/whisper/bin/whisper-cli" ] && [ -z "${REBUILD_WHISPER:-}" ] || { rm -rf "$BUILD/whisper"; whisper_build; }
mkdir -p "$APPDIR/usr/whisper"
cp -a "$BUILD/whisper/bin/whisper-cli" "$BUILD/whisper/bin/"*.so* "$APPDIR/usr/whisper/"
rm -f "$APPDIR/usr/whisper/"libggml.so "$APPDIR/usr/whisper/"libggml-base.so "$APPDIR/usr/whisper/"libwhisper.so
# Cópia da libstdc++/libgcc do build em compat/: o motor só a usa se a do
# sistema for antiga demais (a do sistema é preferida porque a cópia exige
# a glibc desta máquina de build). OpenMP fica desligado, sem libgomp.
mkdir -p "$APPDIR/usr/whisper/compat"
for lib in libstdc++.so.6 libgcc_s.so.1; do
    cp -L "$(ldconfig -p | awk -v l="$lib" '$1==l && /x86-64/ {print $NF; exit}')" "$APPDIR/usr/whisper/compat/"
done
strip --strip-unneeded "$APPDIR/usr/whisper/"*.so* "$APPDIR/usr/whisper/compat/"*.so* "$APPDIR/usr/whisper/whisper-cli" 2>/dev/null || true
if readelf -V "$APPDIR/usr/whisper/"*.so* "$APPDIR/usr/whisper/whisper-cli" 2>/dev/null | grep -q GLIBC_ABI_GNU2_TLS; then
    echo "ERRO: whisper.cpp exige GLIBC_ABI_GNU2_TLS (glibc 2.42+); recompile com REBUILD_WHISPER=1" >&2
    exit 1
fi

echo "==> Código do assistente"
mkdir -p "$APPDIR/usr/app"
cp -r "$SRC/notchly" "$SRC/run.py" "$APPDIR/usr/app/"
find "$APPDIR/usr/app" -name "__pycache__" -type d -prune -exec rm -rf {} +
chmod +x "$APPDIR/usr/app/notchly/"{notch,setup_wizard,tray}.py
# Versão embutida: o atualizador compara com a última release do GitHub
echo "$VERSION" > "$APPDIR/usr/app/notchly/VERSION"

echo "==> Metadados da AppImage"
install -m 755 "$SRC/AppRun" "$APPDIR/AppRun"
cp "$SRC/notchly.svg" "$APPDIR/notchly.svg"
ln -sf notchly.svg "$APPDIR/.DirIcon"
# Tema de ícones interno, usado pelo ícone na bandeja (IconThemePath)
mkdir -p "$APPDIR/usr/share/icons/hicolor/scalable/apps"
cp "$SRC/notchly.svg" "$APPDIR/usr/share/icons/hicolor/scalable/apps/notchly.svg"
# Cópia na raiz: a extensão AppIndicator do GNOME busca só no IconThemePath, e sem
# hicolor/index.theme só acha ícones soltos na raiz (senão o ícone fica invisível)
cp "$SRC/notchly.svg" "$APPDIR/usr/share/icons/notchly.svg"
cat > "$APPDIR/notchly.desktop" <<'EOF'
[Desktop Entry]
Type=Application
Name=Notchly
Comment=Assistente de voz local com IA (Ollama)
Exec=AppRun
Icon=notchly
Terminal=false
Categories=Utility;Accessibility;
EOF

echo "==> Teste rápido do Python embutido"
"$PY" -s -E -c "import numpy, scipy, onnxruntime, vosk, piper, supertonic, num2words, openwakeword.model, openwakeword.vad, PySide6.QtQml, PySide6.QtQuick, PySide6.QtWidgets; print('imports ok')"
# O notch Qt usa o plugin xcb: todas as dependências dele têm de existir
if ldd "$QT_PY/Qt/plugins/platforms/libqxcb.so" | grep -q "not found"; then
    ldd "$QT_PY/Qt/plugins/platforms/libqxcb.so" | grep "not found" >&2
    exit 1
fi

wants() { [[ " $FORMATS " == *" $1 "* ]]; }
DONE=()

if wants appimage; then
    echo "==> AppImage (SquashFS + runtime)"
    rm -f "$BUILD/app.squashfs"
    mksquashfs "$APPDIR" "$BUILD/app.squashfs" -root-owned -noappend -comp zstd -Xcompression-level 19 -quiet
    cat "$CACHE/runtime-x86_64" "$BUILD/app.squashfs" > "$OUT.tmp"
    chmod +x "$OUT.tmp"
    mv -f "$OUT.tmp" "$OUT"
    DONE+=("$OUT")
fi

# ---------- .deb e .rpm: o mesmo AppDir instalado em /opt/notchly ----------
SUMMARY="Assistente de voz local com IA (Ollama) e notch animado"
DESCRIPTION="Notchly ouve a frase de ativação, transcreve com whisper.cpp, responde com um
modelo local do Ollama em voz natural e executa ações no computador, inclusive
numa área de trabalho própria da IA. Tudo roda localmente."

stage() {  # stage DESTINO: monta a árvore de arquivos que os pacotes instalam
    local root="$1"
    rm -rf "$root"
    mkdir -p "$root/opt" "$root/usr/bin" "$root/usr/share/applications" \
             "$root/usr/share/icons/hicolor/scalable/apps"
    cp -a "$APPDIR" "$root/opt/notchly"
    rm -f "$root/opt/notchly/.DirIcon" "$root/opt/notchly/notchly.desktop"
    ln -s ../../opt/notchly/AppRun "$root/usr/bin/notchly"
    cp "$SRC/notchly.svg" "$root/usr/share/icons/hicolor/scalable/apps/notchly.svg"
    cat > "$root/usr/share/applications/notchly.desktop" <<'DESKTOP'
[Desktop Entry]
Type=Application
Name=Notchly
Comment=Assistente de voz local com IA (Ollama)
Exec=notchly
Icon=notchly
Terminal=false
Categories=Utility;Accessibility;
Actions=configure;manage;

[Desktop Action configure]
Name=Configurar Notchly
Exec=notchly --setup

[Desktop Action manage]
Name=Rotinas e agendas
Exec=notchly --manage
DESKTOP
}

if wants deb; then
    if command -v dpkg-deb >/dev/null; then
        echo "==> Pacote .deb"
        DEBROOT="$BUILD/deb"
        stage "$DEBROOT"
        mkdir -p "$DEBROOT/DEBIAN"
        cat > "$DEBROOT/DEBIAN/control" <<CONTROL
Package: notchly
Version: $VERSION
Architecture: amd64
Maintainer: Notchly <noreply@github.com>
Installed-Size: $(du -sk "$DEBROOT" | cut -f1)
Recommends: python3-gi, python3-gi-cairo, gir1.2-gtk-4.0, gir1.2-gtk4layershell-1.0, libgtk4-layer-shell0, pipewire-bin, xserver-xephyr
Suggests: python3-pyside6.qtqml, python3-pyside6.qtquick, python3-pyside6.qtwidgets, qml6-module-qtquick, qml6-module-qtquick-window, qml6-module-qtquick-layouts
Section: utils
Priority: optional
Homepage: https://github.com/enz0rd/notchly
Description: $SUMMARY
$(echo "$DESCRIPTION" | sed 's/^/ /')
CONTROL
        DEB="$ROOT/dist/notchly_${VERSION}_amd64.deb"
        dpkg-deb --root-owner-group -Zzstd -z19 --build "$DEBROOT" "$DEB" >/dev/null
        rm -rf "$DEBROOT"
        DONE+=("$DEB")
    else
        echo "==> .deb pulado: dpkg-deb não encontrado"
    fi
fi

if wants rpm; then
    if command -v rpmbuild >/dev/null; then
        echo "==> Pacote .rpm"
        RPMTOP="$BUILD/rpm"
        rm -rf "$RPMTOP"
        mkdir -p "$RPMTOP"/{SPECS,RPMS,BUILD,BUILDROOT}
        stage "$RPMTOP/tree"
        # Binários prontos (Python portátil, whisper.cpp): sem debuginfo, strip,
        # bytecompile nem dependências automáticas das bibliotecas embutidas
        cat > "$RPMTOP/SPECS/notchly.spec" <<SPEC
%global debug_package %{nil}
%global __os_install_post %{nil}
%global _build_id_links none
%global __arch_install_post %{nil}
%define _binary_payload w19.zstdio
%define source_date_epoch_from_changelog 0
Name:           notchly
Version:        $VERSION
Release:        1
Summary:        $SUMMARY
License:        GPL-3.0-only
URL:            https://github.com/enz0rd/notchly
BuildArch:      x86_64
AutoReqProv:    no
Recommends:     python3-gobject, gobject-introspection, gtk4, gtk4-layer-shell, pipewire-utils, xorg-x11-server-Xephyr
Suggests:       python3-pyside6

%description
$DESCRIPTION

%install
cp -a "$RPMTOP/tree/." "%{buildroot}/"

%files
/opt/notchly
/usr/bin/notchly
/usr/share/applications/notchly.desktop
/usr/share/icons/hicolor/scalable/apps/notchly.svg
SPEC
        rpmbuild --quiet -bb --define "_topdir $RPMTOP" "$RPMTOP/SPECS/notchly.spec"
        RPM="$ROOT/dist/notchly-${VERSION}-1.x86_64.rpm"
        mv -f "$RPMTOP"/RPMS/x86_64/notchly-*.rpm "$RPM"
        rm -rf "$RPMTOP"
        DONE+=("$RPM")
    else
        echo "==> .rpm pulado: rpmbuild não encontrado"
    fi
fi

echo
for file in "${DONE[@]}"; do du -h "$file"; done
echo "Pronto (versão $VERSION)."
