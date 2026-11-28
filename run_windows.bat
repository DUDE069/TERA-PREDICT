@echo off
setlocal enabledelayedexpansion

echo ====================================================================
echo                   TERA-PREDICT - Route Ahead Assistant
echo            Terrain-Aware Electric Vehicle Energy Prediction
echo ====================================================================
echo.

where python >nul 2>nul
if %ERRORLEVEL% neq 0 (
    echo [ERROR] Python was not found in your PATH!
    echo Please install Python 3.10+ and add it to your PATH: https://www.python.org/
    pause
    exit /b 1
)

echo [INFO] Checking Python environment...
python --version

if not exist ".env" (
    echo [INFO] Initializing .env configuration from .env.example...
    copy .env.example .env >nul
)

if "%1"=="--test" (
    echo [INFO] Running TERA-PREDICT automated test suite...
    python tests/run_all_tests.py
    exit /b %ERRORLEVEL%
)

if "%1"=="--install" (
    echo [INFO] Installing required dependencies...
    pip install -r requirements.txt
    echo [INFO] Dependencies installed successfully.
    exit /b 0
)

echo [INFO] Starting TERA-PREDICT application...
if exist "app.py" (
    python app.py
) else (
    echo [INFO] Phase 1 Environment Ready.
    echo Running Phase 1 Physics verification tests...
    python tests/test_physics.py
)
