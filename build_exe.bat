@echo off
REM Builds dist\RepostCleaner\RepostCleaner.exe  (run from the project folder)
setlocal
cd /d "%~dp0"

if not exist .venv (
    echo [1/5] Creating virtual environment...
    python -m venv .venv || goto :error
)
call .venv\Scripts\activate || goto :error

echo [2/5] Installing dependencies...
python -m pip install --upgrade pip || goto :error
pip install -r requirements-dev.txt || goto :error

echo [3/5] Running automated tests...
python -m pytest || goto :error

echo [4/5] Building with PyInstaller...
pyinstaller RepostCleaner.spec --noconfirm --clean || goto :error

echo [5/5] Done.
echo Output: %cd%\dist\RepostCleaner\RepostCleaner.exe
exit /b 0

:error
echo.
echo BUILD FAILED - see the messages above.
exit /b 1
