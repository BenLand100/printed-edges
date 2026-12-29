@echo off
setlocal
echo Building standalone PrintedEdges.exe for Windows...

if not exist .venv (
    python -m venv .venv
)
call .venv\Scripts\activate.bat
python -m pip install --upgrade pip
pip install ".[dev]"
pyinstaller --clean --noconfirm printed_edges.spec

echo.
echo Build complete! Output is in dist\PrintedEdges.exe
endlocal
