#!/bin/bash
# Monta dist/Notchly-x86_64.AppImage.
#
# Requisitos de build: bash, curl, git, cmake, gcc/g++, mksquashfs (squashfs-tools).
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
    local flags="-include \"$SRC/build-support/glibc-compat.h\""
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
"$PY" -s -m pip uninstall -q -y pip
find "$APPDIR/usr/python" -name "__pycache__" -type d -prune -exec rm -rf {} +
rm -rf "$APPDIR/usr/python/lib/python3.14/test" "$APPDIR/usr/python/lib/python3.14/idlelib" \
       "$APPDIR/usr/python/lib/python3.14/tkinter" "$APPDIR/usr/python/lib/"{tcl,tk,itcl,thread}* 2>/dev/null || true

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

echo "==> Código do assistente"
mkdir -p "$APPDIR/usr/app"
cp -r "$SRC/notchly" "$SRC/run.py" "$APPDIR/usr/app/"
find "$APPDIR/usr/app" -name "__pycache__" -type d -prune -exec rm -rf {} +
chmod +x "$APPDIR/usr/app/notchly/"{notch,setup_wizard,tray}.py

echo "==> Metadados da AppImage"
install -m 755 "$SRC/AppRun" "$APPDIR/AppRun"
cp "$SRC/notchly.svg" "$APPDIR/notchly.svg"
ln -sf notchly.svg "$APPDIR/.DirIcon"
# Tema de ícones interno, usado pelo ícone na bandeja (IconThemePath)
mkdir -p "$APPDIR/usr/share/icons/hicolor/scalable/apps"
cp "$SRC/notchly.svg" "$APPDIR/usr/share/icons/hicolor/scalable/apps/notchly.svg"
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
"$PY" -s -E -c "import numpy, scipy, onnxruntime, vosk, piper, supertonic, num2words, openwakeword.model, openwakeword.vad; print('imports ok')"

echo "==> SquashFS + runtime"
rm -f "$BUILD/app.squashfs"
mksquashfs "$APPDIR" "$BUILD/app.squashfs" -root-owned -noappend -comp zstd -Xcompression-level 19 -quiet
cat "$CACHE/runtime-x86_64" "$BUILD/app.squashfs" > "$OUT.tmp"
chmod +x "$OUT.tmp"
mv -f "$OUT.tmp" "$OUT"
du -h "$OUT"
echo "Pronto: $OUT"
