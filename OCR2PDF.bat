@echo off
title OCR2PDF Application
echo.
echo ========================================
echo    OCR2PDF - PDF Text Extraction
echo ========================================
echo.
echo Starting application...
echo.

REM Change to the script directory
cd /d "%~dp0"

REM Check if Python is available
python --version >nul 2>&1
if errorlevel 1 (
    echo ERROR: Python is not installed or not in PATH
    echo Please install Python first.
    pause
    exit /b 1
)

REM Check if required packages are installed
python -c "import streamlit" >nul 2>&1
if errorlevel 1 (
    echo Installing required packages...
    pip install -r requirements.txt
)

REM Start the Streamlit application
echo Starting OCR2PDF Application...
echo The application will open in your browser automatically.
echo To stop the application, close this window or press Ctrl+C
echo.

start "" "http://localhost:8501"
python -m streamlit run app.py --server.port 8501 --server.headless true --browser.gatherUsageStats false

echo.
echo Application has been closed.
pause