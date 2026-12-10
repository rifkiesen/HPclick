@echo off
REM PlotSend - pencereli arayuzu baslatir. Ilk calistirmada gerekli paketleri kurar.
cd /d "%~dp0"
python -c "import pymupdf, PIL" 2>NUL || python -m pip install -r requirements.txt
python -m hpsend gui
