@echo off
setlocal
title Video Downloader
cd /d "%~dp0"

if not exist "app.py" (
  echo Please extract the whole zip first, then open Start.bat from the extracted folder.
  pause
  exit /b 1
)
if exist "env\ready.txt" goto update

echo First time setup. This takes a few minutes, please leave this window open.
echo.
set "PY="
for %%V in (3.12 3.13 3.11) do (
  if not defined PY py -%%V -c "import sys" >nul 2>&1 && set "PY=py -%%V"
)
if defined PY goto make
set "LOCALPY=%LocalAppData%\Programs\Python\Python312\python.exe"
if not exist "%LOCALPY%" (
  echo Installing Python 3.12...
  winget install -e --id Python.Python.3.12 --scope user --accept-package-agreements --accept-source-agreements
)
if not exist "%LOCALPY%" (
  echo.
  echo Python could not be installed. Get Python 3.12 from python.org, then open Start.bat again.
  pause
  exit /b 1
)
set PY="%LOCALPY%"

:make
%PY% -m venv env
if errorlevel 1 goto failed
env\Scripts\python.exe -m pip install --disable-pip-version-check -r requirements.txt
if errorlevel 1 goto failed
echo ok> "env\ready.txt"
goto run

:update
echo Checking for updates...
env\Scripts\python.exe -m pip install --disable-pip-version-check -q -U "yt-dlp[default]" deno
if errorlevel 1 echo Could not update, starting anyway.

:run
start "" "env\Scripts\pythonw.exe" app.py
exit /b 0

:failed
echo.
echo Setup did not finish. Send a picture of this window to get help.
pause
exit /b 1
