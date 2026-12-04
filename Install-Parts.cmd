@echo off
rem Setup.exe step 2 and 3 (S0 E8): Job Finder's own copy of Python, then exactly the packages in uv.lock.
rem Run by the installer from the program folder; safe to run again (a second run changes nothing). Needs the uv program the installer
rem put in the "uv" folder next to this file. Nothing here touches the user's data folder or any system-wide Python.
rem Why a scheduled task: on a clean Windows 11 VM (30 Nov 2026) uv failed 5 of 5 times with "untrusted mount point" (os error 448) when it
rem was started by Setup.exe, and passed from any normal process. So the work below is started by Task Scheduler, outside Setup's process tree,
rem and this launcher waits for it and returns its exit code (0 = done, 2 helper missing, 3 Python, 4 packages, 5 task could not be started).
rem This file keeps LF line endings (repository rule), so it has no labels or goto: cmd can misread labels in a file without CRLF.
setlocal
cd /d "%~dp0"
set "UV=%CD%\uv\uv.exe"
set "UV_PYTHON_INSTALL_DIR=%CD%\python"
set "UV_CACHE_DIR=%CD%\uv\cache"
set "UV_PROJECT_ENVIRONMENT=%CD%\.venv"
set "LOG=%CD%\install-parts.log"
set "RC=%CD%\install-parts.rc"
set "TASK=JobFinderInstallParts"
if /i "%~1"=="work" (
    echo %date% %time% work start >> "%LOG%"
    "%UV%" python install 3.12 --no-progress --no-bin --no-registry >> "%LOG%" 2>&1
    if errorlevel 1 (
        echo %date% %time% python install failed >> "%LOG%"
        >"%RC%" echo 3
        exit /b 3
    )
    "%UV%" sync --frozen --no-progress >> "%LOG%" 2>&1
    if errorlevel 1 (
        echo %date% %time% package install failed >> "%LOG%"
        >"%RC%" echo 4
        exit /b 4
    )
    echo %date% %time% done >> "%LOG%"
    >"%RC%" echo 0
    exit /b 0
)
if not exist "%UV%" (
    echo The installer's helper program is missing: %UV%
    exit /b 2
)
del "%RC%" 2>nul
echo %date% %time% launcher start > "%LOG%"
set "STARTED="
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0Install-Helper.ps1" -Mode parts-task -Label "%TASK%" >> "%LOG%" 2>&1
if not errorlevel 1 (
    schtasks /run /tn "%TASK%" >> "%LOG%" 2>&1
    if not errorlevel 1 set "STARTED=1"
)
if not defined STARTED (
    schtasks /delete /tn "%TASK%" /f >nul 2>&1
    echo %date% %time% task could not be started, running here >> "%LOG%"
    call "%~f0" work
    exit /b
)
rem wait up to 30 minutes for the task to write its exit code
set "DONE="
for /l %%i in (1,1,360) do (
    if not defined DONE (
        if exist "%RC%" (set "DONE=1") else ping -n 6 127.0.0.1 >nul
    )
)
schtasks /delete /tn "%TASK%" /f >nul 2>&1
if not defined DONE (
    echo %date% %time% gave up waiting >> "%LOG%"
    exit /b 5
)
set /p CODE=<"%RC%"
exit /b %CODE%
