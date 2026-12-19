@echo off
chcp 65001 >nul
rem Z6 PC Bluetooth test tool, Chinese GUI.
rem Double-click to run. First run installs bleak automatically.
rem
rem Deliberately uses py -3, NOT pyw -3: this is a debug tool, so the
rem console stays open behind the window. If Bluetooth or a library
rem blows up outside the GUI's own log, the real traceback is visible
rem here instead of the window just vanishing. Closing this console
rem window also closes the tool - close the tool window instead.
rem
rem Quoting: "%~dp0z6_bluetooth_remote.py" is safe (a bare "%~dp0" is not,
rem because the trailing backslash escapes the closing quote).
rem Spaces and Chinese characters in the folder path stay inside quotes.
setlocal
py -3 --version >nul 2>nul
if errorlevel 1 goto nopython
py -3 -c "import tkinter" 2>nul
if errorlevel 1 goto notkinter
py -3 -c "import bleak" 2>nul
if not errorlevel 1 goto ready
echo First run: installing bleak (Bluetooth library), wait a bit...
py -3 -m pip install -r "%~dp0..\requirements.txt"
py -3 -c "import bleak" 2>nul
if errorlevel 1 goto pipfailed
:ready
echo Z6 Bluetooth test tool starting. Keep this console open;
echo close the tool window when you are done, not this one.
echo.
py -3 "%~dp0z6_bluetooth_remote.py"
if errorlevel 1 goto crashed
exit /b 0
:nopython
echo Python 3 not found. Install it from https://www.python.org/downloads/
echo and keep the "py launcher" and "tcl/tk" options checked, then run this again.
echo.
pause
exit /b 1
:notkinter
echo This Python has no tkinter (the window library).
echo Re-run the Python installer, choose Modify, and tick "tcl/tk and IDLE".
echo.
pause
exit /b 1
:pipfailed
echo.
echo Installing bleak failed. Check the network / proxy, then run this again.
echo The error above is the real pip error - screenshot it if stuck.
echo.
pause
exit /b 1
:crashed
echo.
echo The tool exited with an error. The traceback above is the real one -
echo screenshot it, or copy the log from the tool window if it got that far.
echo.
pause
exit /b 1
