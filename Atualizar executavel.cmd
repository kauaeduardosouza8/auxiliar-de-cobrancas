@echo off
chcp 65001 >nul
cd /d "%~dp0"
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0atualizar_executavel_automatico.ps1"
echo.
if errorlevel 1 (
    echo A atualizacao nao foi concluida.
) else (
    echo A atualizacao foi concluida com sucesso.
)
pause
