@echo off
cd /d "%~dp0"
where py >nul 2>nul && (py -3 -m pip install -q miniaudio cffi pillow & py -3 ArkhamAudioStudio.py & goto :eof)
where python >nul 2>nul && (python -m pip install -q miniaudio cffi pillow & python ArkhamAudioStudio.py & goto :eof)
echo Python 3.10 or newer is required. Install it from https://www.python.org/downloads/ (tick "Add python.exe to PATH").
pause
