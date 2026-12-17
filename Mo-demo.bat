@echo off
cd /d "%~dp0"
if not exist .venv\Scripts\python.exe (
    py -3 -m venv .venv || python -m venv .venv
    if errorlevel 1 goto failed
)
.venv\Scripts\python.exe -c "import shapely, numpy; from shapely import constrained_delaunay_triangles" >nul 2>&1
if errorlevel 1 (
    .venv\Scripts\python.exe -m pip install -r requirements.txt
    if errorlevel 1 goto failed
)
.venv\Scripts\python.exe -m ui.server --open
if errorlevel 1 goto failed
exit /b 0
:failed
echo Kiem tra Python 3.10+ va ket noi mang khi cai thu vien lan dau.
pause
