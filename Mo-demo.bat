@echo off
cd /d "%~dp0"
if not exist .venv\Scripts\python.exe (
    py -3 -m venv .venv || python -m venv .venv
    if errorlevel 1 goto setup_failed
)
.venv\Scripts\python.exe -c "import shapely, numpy; from shapely import constrained_delaunay_triangles" >nul 2>&1
if errorlevel 1 (
    .venv\Scripts\python.exe -m pip install -r requirements.txt
    if errorlevel 1 goto setup_failed
)
.venv\Scripts\python.exe -m ui.server --open
if errorlevel 2 goto port_failed
if errorlevel 1 goto server_failed
exit /b 0
:setup_failed
echo Loi cai dat moi truong: kiem tra Python 3.10+ va ket noi mang khi cai thu vien lan dau.
pause
exit /b 1
:port_failed
echo Cong 8765 dang bi chiem boi tien trinh khac. Hay dong cua so demo cu hoac chay: .venv\Scripts\python.exe -m ui.server --port 8766 --open
pause
exit /b 2
:server_failed
echo May chu demo dung dot ngot. Xem thong bao loi phia tren de xu ly.
pause
exit /b 1
