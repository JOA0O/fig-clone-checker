@echo off
chcp 65001 >nul
cd /d "%~dp0"
echo [1/2] Building React + Vite frontend...
pushd frontend
call npm run build
if errorlevel 1 (
    popd
    echo Frontend build failed!
    pause
    exit /b 1
)
popd

echo [2/2] Packaging standalone Windows EXE with PyInstaller...
pyinstaller --noconfirm --clean FigCloneChecker.spec
if errorlevel 1 (
    echo PyInstaller build failed!
    pause
    exit /b 1
)
echo Done! Output: dist\FigCloneChecker-v1.2.0-win64.exe
pause
