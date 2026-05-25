@echo off
chcp 65001 >nul
cls

echo ===================================
echo   KAZI AI - Setup
echo ===================================
echo.

python --version >nul 2>&1
if errorlevel 1 (
    echo ERROR: Python not found!
    echo Please install Python from https://python.org
    echo Make sure to check "Add to PATH" during install.
    pause
    exit /b 1
)

echo Python found. Installing packages...
echo.

python -m pip install --upgrade pip --quiet
python -m pip install fastapi "uvicorn[standard]" groq requests psutil pyautogui Pillow pywin32

echo.
echo ===================================
echo   Setup complete!
echo ===================================
echo.
echo NEXT: Open config.json with Notepad
echo and replace YOUR_GROQ_API_KEY_HERE
echo with your real Groq API key.
echo.
pause
