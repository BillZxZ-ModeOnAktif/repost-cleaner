@echo off
REM Creates the virtual environment on first use, then starts the app.
setlocal
cd /d "%~dp0"
if not exist .venv (
    python -m venv .venv || goto :error
    call .venv\Scripts\activate
    pip install -r requirements.txt || goto :error
) else (
    call .venv\Scripts\activate
)
python main.py
exit /b 0

:error
echo Setup failed - see the messages above.
exit /b 1
