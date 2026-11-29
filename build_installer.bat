@echo off
REM Optional: build the installer locally (needs Python 3.12+ and Inno Setup 6 installed).
REM Easier alternative: let GitHub build it - see README ("Installer").
setlocal
cd /d "%~dp0"
if not exist .venv ( python -m venv .venv || goto :error )
call .venv\Scripts\activate || goto :error
pip install -r requirements-dev.txt || goto :error
pyinstaller RepostCleaner.spec --noconfirm --clean || goto :error
set ISCC="%ProgramFiles(x86)%\Inno Setup 6\ISCC.exe"
if not exist %ISCC% set ISCC="%LocalAppData%\Programs\Inno Setup 6\ISCC.exe"
if not exist %ISCC% ( echo Inno Setup 6 not found. Install it from https://jrsoftware.org/isdl.php & goto :error )
%ISCC% installer\RepostCleaner.iss || goto :error
echo Installer: %cd%\installer\Output
exit /b 0
:error
echo BUILD FAILED - see the messages above.
exit /b 1
