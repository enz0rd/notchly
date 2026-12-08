@echo off
setlocal
cd /d "%~dp0"

set "PY="
for %%v in (3.14 3.13 3.12) do (
  if not defined PY (
    py -%%v -c "import sys, platform; sys.exit(0 if platform.machine() == 'AMD64' else 1)" >nul 2>&1 && set "PY=py -%%v"
  )
)
if not defined PY (
  echo Instale o Python 3.13 de 64 bits ^(x64^) em https://www.python.org/downloads/windows/
  echo e rode este arquivo de novo.
  pause
  exit /b 1
)

echo Criando o ambiente em .venv ...
%PY% -m venv .venv || goto erro
echo Instalando as bibliotecas. Pode demorar alguns minutos.
.venv\Scripts\python -m pip install -r requirements.txt || goto erro
.venv\Scripts\python -m pip install --no-deps openwakeword==0.6.0 vosk==0.3.45 srt supertonic==1.3.1 num2words==0.5.14 || goto erro

echo Abrindo o instalador ...
.venv\Scripts\python -s app\run.py setup || goto erro
exit /b 0

:erro
echo.
echo Algo falhou. Copie as mensagens acima.
pause
exit /b 1
