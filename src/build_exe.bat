@echo off
setlocal
cd /d "%~dp0"
echo ==============================================
echo   Building ArkhamAudioStudio.exe  (one time)
echo ==============================================
set PY=
where py >nul 2>nul && set PY=py -3
if not defined PY ( where python >nul 2>nul && set PY=python )
if not defined PY (
  echo Python was not found. Trying to install it with winget...
  winget install -e --id Python.Python.3.12 --accept-package-agreements --accept-source-agreements
  echo.
  echo Close this window and run build_exe.bat again.
  pause
  exit /b 1
)
%PY% -m pip install --upgrade pip
%PY% -m pip install --upgrade pyinstaller miniaudio cffi pillow
if errorlevel 1 ( echo pip failed - check your internet connection. & pause & exit /b 1 )
%PY% -m PyInstaller --noconfirm --clean --onefile --windowed --name ArkhamAudioStudio --icon assets\icon.ico --add-data "assets;assets" --collect-all miniaudio --collect-all cffi --hidden-import _cffi_backend --hidden-import PIL._tkinter_finder ArkhamAudioStudio.py
if errorlevel 1 ( echo Build failed. & pause & exit /b 1 )
echo.
echo DONE:  %~dp0dist\ArkhamAudioStudio.exe
echo You can move that single file anywhere.
explorer "%~dp0dist"
pause
