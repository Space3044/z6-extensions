@echo off
chcp 65001 >nul
rem Fake Z6: PC advertises the Nikon DE00 service, a Bluetooth client connects to it,
rem everything the client sends is logged. Double-click to run.
setlocal
py -3 --version >nul 2>nul
if errorlevel 1 goto nopython
py -3 -c "import winrt.windows.devices.bluetooth.genericattributeprofile" 2>nul
if not errorlevel 1 goto ready
echo First run: installing bleak (brings the winrt packages), wait a bit...
py -3 -m pip install -r "%~dp0..\requirements.txt"
py -3 -c "import winrt.windows.devices.bluetooth.genericattributeprofile" 2>nul
if errorlevel 1 goto pipfailed
:ready
py -3 "%~dp0fake_z6.py" %*
if errorlevel 1 goto crashed
pause
exit /b 0
:nopython
echo Python 3 not found. Install it from https://www.python.org/downloads/
pause
exit /b 1
:pipfailed
echo Installing failed. The error above is the real pip error - screenshot it.
pause
exit /b 1
:crashed
echo.
echo Exited with an error. Screenshot the traceback above.
pause
exit /b 1
