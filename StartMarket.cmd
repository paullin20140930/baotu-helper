@echo off
setlocal
cd /d "%~dp0"
set "PY=py -3.8-64"
%PY% -V >nul 2>&1
if errorlevel 1 set "PY=python"
%PY% -c "import sys,struct,tkinter;sys.exit(not(sys.version_info[:2]==(3,8) and struct.calcsize('P')==8))"
if errorlevel 1 goto python_missing
if exist ".market-env\Scripts\python.exe" goto local
%PY% -c "from mhxy.ocr import create_engine; create_engine()" >nul 2>&1
if errorlevel 1 goto install
%PY% -c "import subprocess,sys,pathlib; subprocess.Popen([str(pathlib.Path(sys.executable).with_name('pythonw.exe')), 'Market.pyw'])"
if errorlevel 1 goto failed
exit /b 0
:local
".market-env\Scripts\python.exe" -c "from mhxy.ocr import create_engine; create_engine()"
if not errorlevel 1 goto launch
:install
echo Installing market dependencies in .market-env ...
%PY% -m venv .market-env
if errorlevel 1 goto failed
set "SOURCE="
if exist "wheels\*.whl" set "SOURCE=--no-index --find-links=wheels"
".market-env\Scripts\python.exe" -m pip install %SOURCE% --only-binary=:all: -r requirements-desktop.txt
if errorlevel 1 goto failed
".market-env\Scripts\python.exe" -c "from mhxy.ocr import create_engine; create_engine()"
if errorlevel 1 goto failed
:launch
start "" ".market-env\Scripts\pythonw.exe" "Market.pyw"
exit /b 0
:python_missing
echo Install Python 3.8.10 x64 with Tcl/Tk and Python Launcher first.
echo https://www.python.org/downloads/release/python-3810/
pause
exit /b 1
:failed
echo Setup failed. Please check the error above.
pause
exit /b 1
