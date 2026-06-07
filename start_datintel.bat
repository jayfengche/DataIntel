@echo off
setlocal EnableExtensions EnableDelayedExpansion

pushd "%~dp0" >nul 2>nul
if errorlevel 1 (
    echo [ERROR] Failed to switch to the project directory.
    pause
    exit /b 1
)

set "ROOT_DIR=%~dp0"
set "VENV_DIR=%ROOT_DIR%.venv"
set "VENV_PYTHON=%VENV_DIR%\Scripts\python.exe"
set "HASH_FILE=%VENV_DIR%\pyproject.sha256"
set "BOOTSTRAP_PYTHON="
set "BOOTSTRAP_ARGS="
set "VENV_CREATED=0"
set "NEEDS_INSTALL=0"

where py >nul 2>nul
if !ERRORLEVEL!==0 (
    set "BOOTSTRAP_PYTHON=py"
    set "BOOTSTRAP_ARGS=-3"
) else (
    where python >nul 2>nul
    if !ERRORLEVEL!==0 (
        set "BOOTSTRAP_PYTHON=python"
    )
)

if not defined BOOTSTRAP_PYTHON (
    echo [ERROR] Python 3.10+ was not found.
    echo Install Python first, then run this script again.
    pause
    exit /b 1
)

echo [INFO] Checking Python version...
%BOOTSTRAP_PYTHON% %BOOTSTRAP_ARGS% -c "import sys; raise SystemExit(0 if sys.version_info >= (3, 10) else 1)"
if errorlevel 1 (
    echo [ERROR] Python 3.10 or newer is required.
    pause
    exit /b 1
)

if exist "%VENV_PYTHON%" (
    "%VENV_PYTHON%" -c "import sys; raise SystemExit(0 if sys.version_info >= (3, 10) else 1)" >nul 2>nul
    if errorlevel 1 (
        echo [INFO] Recreating virtual environment with a supported Python version...
        rmdir /s /q "%VENV_DIR%"
        if exist "%VENV_DIR%" (
            echo [ERROR] Failed to remove the old virtual environment.
            pause
            exit /b 1
        )
    )
)

if not exist "%VENV_PYTHON%" (
    echo [INFO] Creating virtual environment...
    %BOOTSTRAP_PYTHON% %BOOTSTRAP_ARGS% -m venv "%VENV_DIR%"
    if errorlevel 1 (
        echo [ERROR] Failed to create virtual environment.
        pause
        exit /b 1
    )
    set "VENV_CREATED=1"
)

for /f "usebackq delims=" %%H in (`powershell -NoProfile -Command "(Get-FileHash -Algorithm SHA256 'pyproject.toml').Hash"`) do set "PROJECT_HASH=%%H"
if not defined PROJECT_HASH (
    echo [ERROR] Failed to read pyproject.toml hash.
    pause
    exit /b 1
)

if not exist "%HASH_FILE%" set "NEEDS_INSTALL=1"

"%VENV_PYTHON%" -m pip show datintel >nul 2>nul
if errorlevel 1 set "NEEDS_INSTALL=1"

"%VENV_PYTHON%" -c "import streamlit" >nul 2>nul
if errorlevel 1 set "NEEDS_INSTALL=1"

if exist "%HASH_FILE%" (
    set /p STORED_HASH=<"%HASH_FILE%"
    if /I not "!PROJECT_HASH!"=="!STORED_HASH!" set "NEEDS_INSTALL=1"
)

if "%NEEDS_INSTALL%"=="1" (
    echo [INFO] Ensuring project dependencies are installed...
    if "%VENV_CREATED%"=="1" (
        "%VENV_PYTHON%" -m pip install --upgrade pip
        if errorlevel 1 (
            echo [ERROR] Failed to upgrade pip.
            pause
            exit /b 1
        )
    )

    "%VENV_PYTHON%" -m pip install -e .
    if errorlevel 1 (
        echo [ERROR] Failed to install project dependencies.
        pause
        exit /b 1
    )

    >"%HASH_FILE%" echo !PROJECT_HASH!
) else (
    echo [INFO] Using existing virtual environment.
)

echo [INFO] Starting DataIntel on http://localhost:8501 ...
"%VENV_PYTHON%" run_streamlit.py
set "APP_EXIT=%ERRORLEVEL%"

if not "%APP_EXIT%"=="0" (
    echo [ERROR] DataIntel exited with code %APP_EXIT%.
    pause
)

popd
exit /b %APP_EXIT%