@echo off
chcp 65001 >nul
rem Z6 pixel-shift merge, Chinese GUI.
rem Usage 1: drag the NEF folder onto this bat - it opens that folder.
rem Usage 2: double-click, then pick a folder in the window.
rem First run installs rawpy numpy pillow tifffile automatically.
rem
rem Quoting notes (learned the hard way):
rem - "%~dp0z6_pixel_merge.py" is safe; a bare "%~dp0" is not, because
rem   the trailing backslash escapes the closing quote for Python.
rem - A dragged folder may end in a backslash, so the argument is
rem   de-quoted with %~1, the trailing backslash is stripped (a drive
rem   root like D:\ becomes D:\. instead), then it is re-quoted once.
rem   Spaces, Chinese characters and & in the path stay inside quotes.
rem - No delayed expansion: ! in a folder name must survive.
setlocal
py -3 --version >nul 2>nul
if errorlevel 1 goto nopython
py -3 -c "import rawpy,numpy,PIL,tifffile" 2>nul
if not errorlevel 1 goto ready
echo First run: installing rawpy numpy pillow tifffile, wait a bit...
py -3 -m pip install rawpy numpy pillow tifffile
py -3 -c "import rawpy,numpy,PIL,tifffile" 2>nul
if errorlevel 1 goto pipfailed
:ready
set "TARGET=%~1"
if not defined TARGET goto noarg
if "%TARGET:~-1%"=="\" if not "%TARGET:~-2,1%"==":" set "TARGET=%TARGET:~0,-1%"
if "%TARGET:~-1%"=="\" set "TARGET=%TARGET%."
pyw -3 "%~dp0z6_pixel_merge.py" "%TARGET%"
if errorlevel 1 py -3 "%~dp0z6_pixel_merge.py" "%TARGET%"
exit /b 0
:noarg
pyw -3 "%~dp0z6_pixel_merge.py"
if errorlevel 1 py -3 "%~dp0z6_pixel_merge.py"
exit /b 0
:nopython
echo Python 3 not found. Install it from https://www.python.org/downloads/
echo and keep the "py launcher" option checked, then run this again.
echo.
pause
exit /b 1
:pipfailed
echo.
echo Installing the libraries failed. Check the network, then run this again.
echo The error above is the real pip error - screenshot it if stuck.
echo.
pause
exit /b 1
