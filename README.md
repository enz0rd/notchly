<p align="center"><img src="src/notchly.svg" width="96" alt="Notchly"></p>

# Notchly

**Assistente de voz local para Linux, com um notch animado no topo da tela.**
Você dá um nome para a IA e a chama em voz alta. Ela escuta até você terminar de
falar, pensa com um modelo local do [Ollama](https://ollama.com) e responde falando.
Também abre aplicativos, pesquisa na internet e faz tarefas no computador.

*Local voice assistant for Linux with an animated top-of-screen notch. Custom wake
name, multilingual, runs on your own machine with Ollama, Whisper and Piper TTS.*

## Recursos

- **Nome e frase de ativação personalizados**: "Ei Sofia", "Hey Atlas", "Hey Jarvis"…
- **Responde só depois que você termina de falar** (detecção de voz com Silero VAD).
- **Interrompe a resposta por voz**: chame a frase de ativação novamente para fazer outro pedido.
- **Notch animado** estilo iPhone, com waveform da sua voz e da resposta.
- **Ícone na bandeja**: pausar a escuta, trocar nome e idioma a qualquer momento, sair.
- **Seis idiomas**: português, inglês, espanhol, francês, alemão e italiano.
- **Ações por voz**: abrir/fechar apps, pesquisar na web, abrir sites e pastas, volume,
  controle de mídia, captura de tela, bloquear a tela e comandos no terminal
  (sempre com confirmação por voz).
- **Pesquisa em etapas**: encontra páginas, canais e vídeos antes de abrir o resultado exato.
- **Vozes Piper locais** para português, inglês, espanhol, francês, alemão e italiano.
- **Criação e edição de código**: grava arquivos no projeto, pergunta a pasta e confirma as alterações;
  quando solicitado, abre o projeto em um editor instalado.
- **Cursor visual animado** durante criação, edição e abertura de buscas no navegador; ele não controla o mouse nem intercepta cliques.
  O cursor, como o notch, requer um compositor Wayland com layer-shell.
- **Processamento local**: reconhecimento (whisper.cpp), IA (Ollama) e síntese de voz
  rodam na sua máquina. A pesquisa web e o download inicial dos modelos usam a internet;
  depois de baixados, os modelos de voz funcionam offline.

## Instalar

Baixe a AppImage na página de [Releases](../../releases) e rode:

```bash
chmod +x Notchly-x86_64.AppImage
./Notchly-x86_64.AppImage
```

Na primeira vez abre o instalador, que pergunta nome, frase de ativação, idioma, voz,
microfone, modelo do Ollama e precisão do reconhecimento. Ele baixa os modelos,
copia a AppImage para `~/.local/share/notchly/` e cria o atalho no menu e o início automático.

> Se você usa o AppImageLauncher, escolha **executar uma vez** em vez de integrar: o
> instalador já cria o atalho no menu.

Opções de linha de comando: `--setup` (todas as configurações), `--quick` (nome e
idioma), `--demo` (notch e cursor visual sem microfone ou controle real do mouse), `--run` (segundo plano),
`--engine` (no terminal, para depurar), `--stop`, `--uninstall`.

Arquivos do usuário:

| | |
|---|---|
| configuração | `~/.config/notchly/config.json` |
| modelos | `~/.local/share/notchly/models/` |
| log | `~/.local/state/notchly/notchly.log` |

## Requisitos

- x86_64 com **glibc 2.34+ e libstdc++ do GCC 13.2+**, ou glibc 2.38+.
  Na prática: Ubuntu 24.04+, Debian 13+, Fedora 39+, Arch e derivados.
- PipeWire (`pw-record`/`pw-play`) ou PulseAudio (`parec`/`paplay`).
- Python do sistema com GTK4 para o instalador e PyGObject para a bandeja:
  - Fedora: `sudo dnf install python3-gobject gtk4 gtk4-layer-shell`
  - Ubuntu/Debian: `sudo apt install python3-gi gir1.2-gtk-4.0 gir1.2-gtk4layershell-1.0`
  - Arch: `sudo pacman -S python-gobject gtk4 gtk4-layer-shell`
- Notch e cursor visual: `gtk4-layer-shell` e um compositor Wayland com layer-shell
  (KDE Plasma, Hyprland, Sway…). No GNOME ambos ficam desligados; o resto funciona.
- [Ollama](https://ollama.com) (o instalador oferece instalar).

## Como funciona

| Etapa | Tecnologia |
|---|---|
| Frase "hey jarvis" | modelo dedicado do [openWakeWord](https://github.com/dscripka/openWakeWord) |
| Qualquer outra frase | [Vosk](https://alphacephei.com/vosk/) com gramática restrita (o instalador confere o vocabulário) |
| Fim da fala | Silero VAD |
| Fala → texto | [whisper.cpp](https://github.com/ggml-org/whisper.cpp) |
| Resposta e ações | Ollama com *tool calling* |
| Texto → fala | [Piper](https://github.com/OHF-Voice/piper1-gpl) |
| Notch e instalador | GTK4 + gtk4-layer-shell |
| Bandeja | StatusNotifierItem + DBusMenu via Gio |

Em português "hey" não existe no vocabulário do Vosk, então a frase padrão é
"ei &lt;nome&gt;".

## Build

```bash
./build.sh
```

Precisa de `bash`, `curl`, `git`, `cmake`, `gcc`/`g++` e `mksquashfs`. Na primeira
execução baixa para `cache/` o Python portátil
([python-build-standalone](https://github.com/astral-sh/python-build-standalone)),
o runtime do AppImage, o whisper.cpp (commit fixo) e os modelos do openWakeWord,
conferindo os checksums. O whisper.cpp é compilado com todas as variantes de CPU
(escolhidas em tempo de execução) e com `src/build-support/glibc-compat.h` para não
exigir uma glibc nova.

Para usar cópias locais: `WHISPER_SRC=/caminho/whisper.cpp OWW_MODELS=/pasta ./build.sh`.

## Estrutura

```
src/AppRun                ponto de entrada da AppImage
src/run.py                entrada do Python embutido (motor e helpers)
src/notchly/engine.py     laço principal: ativação, escuta, Whisper, Ollama, voz
src/notchly/actions.py    ferramentas expostas ao Ollama
src/notchly/wake.py       detectores (openWakeWord e Vosk)
src/notchly/audio.py      microfone e saída via PipeWire/PulseAudio
src/notchly/notch.py      notch animado (Python do sistema, GTK4)
src/notchly/tray.py       ícone na bandeja (Python do sistema, Gio)
src/notchly/setup_wizard.py  instalador e configurações (GTK4)
src/notchly/catalog.py    idiomas, vozes, modelos e textos
```

## Licença

Notchly é software livre, distribuído sob a
[GNU General Public License v3.0](LICENSE).

## Licenças de terceiros

Os modelos `hey_jarvis` do openWakeWord embutidos na AppImage são
**CC BY-NC-SA 4.0**: a AppImage só pode ser redistribuída para uso não comercial.
Os demais componentes seguem suas próprias licenças (whisper.cpp MIT, Vosk Apache 2.0,
Piper GPL-3.0, ONNX Runtime MIT, Python PSF).
