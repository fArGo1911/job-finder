@echo off
setlocal EnableDelayedExpansion
cd /d "%~dp0"
title Job Finder - Install
rem I15-04: the most common mistake is double-clicking Install.bat inside the zip, where requirements.txt and the other files are not beside it. Checked before anything is made.
if not exist "requirements.txt" goto :notallhere
rem INSTALL-02: a welcome screen (what is needed, size and source, "already on this PC"), where to install, and a Yes/No BEFORE anything is downloaded.
rem Install-Helper.ps1 does the talking; JF_INSTALL_IN_PLACE=1 skips it and installs where the files are (tests, the upgrade check); JF_WELCOMED=1 means a copy of this
rem script already asked (it was started again from the chosen folder).
if "%JF_WELCOMED%"=="1" goto :welcomed
if "%JF_INSTALL_IN_PLACE%"=="1" goto :welcomed
if not exist "%~dp0Install-Helper.ps1" goto :welcomed
call :findpy
set "JF_PYVER="
if defined PY for /f "delims=" %%v in ('call %PY% -c "import platform;print(platform.python_version())"') do set "JF_PYVER=%%v"
set "JF_OLD_HOME="
if exist "%LOCALAPPDATA%\Programs\Job Finder\Install.bat" set "JF_OLD_HOME=%LOCALAPPDATA%\Programs\Job Finder"
if not defined JF_OLD_HOME if exist "%ProgramFiles%\Job Finder\Install.bat" set "JF_OLD_HOME=%ProgramFiles%\Job Finder"
if not defined JF_OLD_HOME if exist "%LOCALAPPDATA%\Programs\JobFinder\Install.bat" set "JF_OLD_HOME=%LOCALAPPDATA%\Programs\JobFinder"
set "JF_HERE=%~dp0"
set "JF_TARGETFILE=%TEMP%\jf-install-target.txt"
if exist "%JF_TARGETFILE%" del "%JF_TARGETFILE%" >nul 2>&1
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0Install-Helper.ps1" -Mode welcome -Target "%JF_TARGETFILE%"
if errorlevel 1 (
    echo   Nothing was installed.
    if not defined JOBFINDER_NOPAUSE pause
    exit /b 0
)
if "%JF_INSTALL_DRYRUN%"=="1" goto :welcomed
if not exist "%JF_TARGETFILE%" goto :welcomed
set "JF_SCOPE=" & set "JF_DIR="
for /f "usebackq tokens=1,2 delims=|" %%a in ("%JF_TARGETFILE%") do ( set "JF_SCOPE=%%a" & set "JF_DIR=%%b" )
del "%JF_TARGETFILE%" >nul 2>&1
if not defined JF_DIR goto :welcomed
if /i "!JF_HERE:~0,-1!"=="!JF_DIR!" goto :welcomed
echo.
echo   Putting Job Finder in !JF_DIR! ...
if /i "!JF_SCOPE!"=="all" (
    echo   Windows will now ask for administrator permission.
    powershell -NoProfile -ExecutionPolicy Bypass -Command "try { $p = Start-Process cmd -Verb RunAs -Wait -PassThru -ArgumentList ('/c set JF_WELCOMED=1&& set JF_MOVED=1&& robocopy ""' + $env:JF_HERE + '.""  ""' + $env:JF_DIR + '"" /E /R:2 /W:1 /NFL /NDL /NJH /NJS /XD .venv __pycache__ >nul & if errorlevel 8 (exit /b 1) else (call ""' + $env:JF_DIR + '\Install.bat"")'); exit $p.ExitCode } catch { exit 1 }"
    if errorlevel 1 (
        echo   The installation for everyone did not run: administrator permission was refused, or the files could not be copied.
        echo   What to do: run Install.bat again and choose "Just for me", or say Yes when Windows asks.
        if not defined JOBFINDER_NOPAUSE pause
        exit /b 1
    )
    exit /b 0
)
robocopy "%~dp0." "!JF_DIR!" /E /R:2 /W:1 /NFL /NDL /NJH /NJS /XD .venv __pycache__ >nul
if errorlevel 8 (
    echo   Could not copy the files to !JF_DIR!. What to do: choose another folder, or run Install.bat again.
    if not defined JOBFINDER_NOPAUSE pause
    exit /b 1
)
set "JF_WELCOMED=1" & set "JF_MOVED=1"
call "!JF_DIR!\Install.bat"
exit /b %errorlevel%
:welcomed
rem I15-12: a folder that OneDrive syncs, or one that cannot be written to, is a poor home for a 200 MB environment of thousands of small files.
set "JF_HERE=%~dp0"
set "JF_BADHOME="
powershell -NoProfile -Command "$h=$env:JF_HERE; foreach($n in 'OneDrive','OneDriveConsumer','OneDriveCommercial'){$o=[Environment]::GetEnvironmentVariable($n); if($o -and $h.StartsWith($o,[StringComparison]::OrdinalIgnoreCase)){exit 1}}; exit 0" >nul 2>&1 || set "JF_BADHOME=1"
if not defined JF_BADHOME if not "%JF_INSTALL_DRYRUN%"=="1" ( 2>nul ( >".jf-write-test" echo x ) && del ".jf-write-test" >nul 2>&1 || set "JF_BADHOME=1" )
if defined JF_BADHOME if not "%JF_MOVED%"=="1" if not "%JF_WELCOMED%"=="1" goto :offermove
:afterhome
rem Re-runnable: running it twice changes nothing the second time. Nothing is downloaded or installed without you pressing a key
rem or a button in the setup wizard. Set JF_INSTALL_DRYRUN=1 to print the steps without creating or installing anything (tests).
echo Job Finder - installation (Windows only for now). It takes about 5 minutes.
echo ==========================================================
echo.

echo Step 1 of 7: checking Windows
if /i not "%PROCESSOR_ARCHITECTURE%"=="AMD64" if /i not "%PROCESSOR_ARCHITEW6432%"=="AMD64" (
    echo   Job Finder needs 64-bit Windows 10 or 11. This PC reports %PROCESSOR_ARCHITECTURE%.
    echo   What to do: use a 64-bit Windows PC.
    pause
    exit /b 1
)
echo   [OK] 64-bit Windows found.
echo.

echo Step 2 of 7: checking Python 3.12 or 3.13 (64-bit). About 1 minute if it has to be installed, a second if it is there.
set "PY="
call :findpy
if not defined PY (
    call :checkonline
    if defined JF_OFFLINE (
        echo   This PC cannot reach the internet right now.
        echo   What to do: connect, then run Install.bat again. On a work network that needs a proxy, ask your IT support for the proxy address.
        goto :stopoffline
    )
    echo   Python was not found: installing Python 3.12 for you, about 30 MB. No administrator rights are needed.
    call :getpython
    if "%JF_INSTALL_DRYRUN%"=="1" ( echo   [dry run] would then carry on with step 3. & exit /b 0 )
    call :findpy
)
if not defined PY (
    echo   Python 3.12 or newer could not be installed here.
    echo   What to do: open https://www.python.org/downloads/windows/ , download the 64-bit installer, tick "Add python.exe to PATH",
    echo   choose "Install Now" - no administrator rights are needed - then run Install.bat again.
    if not defined JOBFINDER_NOPAUSE start "" "https://www.python.org/downloads/windows/"
    if not defined JOBFINDER_NOPAUSE pause
    exit /b 1
)
for /f "delims=" %%v in ('call %PY% --version') do echo   [OK] Found %%v
for /f "delims=" %%v in ('call %PY% -c "import sys;print(sys.executable)"') do echo   It is at %%v
echo.

echo Step 3 of 7: checking free disk space
set "FREEGB="
rem I15-02: PY may be a quoted full path; `call` keeps cmd from stripping the outer quotes of the whole command.
for /f "usebackq delims=" %%g in (`call %PY% -c "import shutil;print(shutil.disk_usage('.').free//2**30)"`) do set "FREEGB=%%g"
if not defined FREEGB set "FREEGB=?"
echo   [OK] Free space on this drive: !FREEGB! GB.
echo !FREEGB!| findstr /r "^[0-9][0-9]*$" >nul && if !FREEGB! LSS 5 (
    echo   Less than 5 GB is free. Job Finder itself is small, but a local AI model needs several GB more.
    echo   What to do: free some space, or continue and skip the local AI later.
)
echo.

echo Step 4 of 7: creating the private Python environment, .venv. About 20 seconds; the window stays quiet while Windows copies the files.
if "%JF_INSTALL_DRYRUN%"=="1" ( echo   [dry run] would create .venv if missing. ) else (
    if not exist ".venv\Scripts\python.exe" (
        %PY% -m venv .venv
        if errorlevel 1 (
            echo   Could not create the environment. See the message above.
            echo   What to do: close other programs using this folder, then run Install.bat again.
            pause
            exit /b 1
        )
        echo   [OK] Environment created.
    ) else echo   [OK] Already there.
)
echo.

echo Step 5 of 7: installing the required packages
if "%JF_INSTALL_DRYRUN%"=="1" ( echo   [dry run] would run pip install -r requirements.txt. ) else (
    call :checkonline
    if defined JF_OFFLINE (
        echo   This PC cannot reach the internet right now.
        echo   What to do: connect, then run Install.bat again. On a work network that needs a proxy, ask your IT support for the proxy address.
        goto :stopoffline
    )
    echo   This takes 2 to 5 minutes and downloads about 200 MB. Please wait: the window is working, even when a line stays still.
    echo   The longest quiet part is at the end, while Windows unpacks the files; a "still working" line shows every 10 seconds.
    if exist "%~dp0Install-Helper.ps1" (
        powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0Install-Helper.ps1" -Mode beat -Exe ".venv\Scripts\python.exe" -ArgList "-m pip install --disable-pip-version-check --progress-bar on --no-color --log install-log.txt -r requirements.txt" -Label "the packages"
    ) else (
        ".venv\Scripts\python.exe" -m pip install --disable-pip-version-check --progress-bar on --no-color --log install-log.txt -r requirements.txt
    )
    if errorlevel 1 (
        echo   The packages could not be installed.
        for /f "delims=" %%e in ('powershell -NoProfile -Command "Get-Content -Tail 1 install-log.txt"') do echo   pip said: %%e
        echo   What to do: run Install.bat again. If you ask for help, send the file install-log.txt that is beside Install.bat.
        pause
        exit /b 1
    )
    echo   [OK] Packages installed.
)
echo.

echo Step 6 of 7: checking this PC. Nothing is installed or downloaded here.
if "%JF_INSTALL_DRYRUN%"=="1" ( echo   [dry run] would run jf.setup.install_report. ) else (
    ".venv\Scripts\python.exe" -m jf.setup.install_report
)
echo.
echo Step 7 of 7: putting a "Job Finder" shortcut on your desktop and in the Start menu. No administrator rights are needed.
if "%JF_INSTALL_DRYRUN%"=="1" ( echo   [dry run] would make the Job Finder desktop and Start menu shortcuts. ) else (
    set "JF_HERE=%~dp0"
    rem a file taken out of a downloaded zip carries the download mark; every launch from the shortcut would then ask "Open File - Security Warning" again, so the installed folder is unblocked here
    powershell -NoProfile -ExecutionPolicy Bypass -Command "try { Get-ChildItem -LiteralPath $env:JF_HERE -Recurse -File -Force | Unblock-File } catch {}" >nul 2>&1
    powershell -NoProfile -ExecutionPolicy Bypass -Command "try { $d=$env:JF_HERE.TrimEnd('\'); $w=New-Object -ComObject WScript.Shell; $ico=Join-Path $d 'jf\web\static\img\jobfinder.ico'; foreach ($p in @((Join-Path ([Environment]::GetFolderPath('Desktop')) 'Job Finder.lnk'), (Join-Path ([Environment]::GetFolderPath('Programs')) 'Job Finder.lnk'))) { if (Test-Path $p) { $old=$w.CreateShortcut($p).WorkingDirectory.TrimEnd('\'); if ($old -and $old -ne $d) { Write-Host ('  Your Job Finder shortcut now opens this copy (it opened ' + $old + ' before).') } }; $s=$w.CreateShortcut($p); $s.TargetPath=Join-Path $d 'Open Job Finder.bat'; $s.WorkingDirectory=$d; if (Test-Path $ico) { $s.IconLocation=$ico }; $s.Save() }; exit 0 } catch { exit 1 }" 2>nul
    if errorlevel 1 ( echo   The shortcut could not be made. Double-click "Open Job Finder.bat" in this folder instead. ) else ( echo   [OK] Shortcuts made. )
)
echo.
if not "%JF_INSTALL_DRYRUN%"=="1" if exist "%~dp0Install-Helper.ps1" powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0Install-Helper.ps1" -Mode summary -Folder "%~dp0."
echo Installation finished. Double-click "Open Job Finder.bat" (or the Job Finder shortcut on your desktop).
echo If your browser shows its own welcome page first, close that tab or choose "Start without your data". Job Finder is the tab named "Set up Job Finder".
echo Its setup wizard offers to install and set up the rest, one button at a time: the private AI program Ollama and a model,
echo and a browser for recruiter sites that need one. Every optional step can be skipped and done later.
echo.
if "%JF_INSTALL_DRYRUN%"=="1" ( echo [dry run] finished. & exit /b 0 )
if not defined JOBFINDER_NOPAUSE pause
exit /b 0

rem ---- subroutines (Step 2): find Python, and install it when it is missing ----
:findpy
set "PY="
if "%JF_PY_FORCE_MISSING%"=="1" goto :eof
py -3 -c "import sys;sys.exit(0 if (3,12)<=sys.version_info[:2]<=(3,13) and sys.maxsize>2**32 else 1)" >nul 2>&1 && set "PY=py -3"
if defined PY goto :eof
python -c "import sys;sys.exit(0 if (3,12)<=sys.version_info[:2]<=(3,13) and sys.maxsize>2**32 else 1)" >nul 2>&1 && set "PY=python"
if defined PY goto :eof
rem a Python installed a moment ago is not on PATH in this window yet: look where the per-user installer puts it
for %%d in ("%LOCALAPPDATA%\Programs\Python\Python313" "%LOCALAPPDATA%\Programs\Python\Python312") do (
    if not defined PY if exist "%%~d\python.exe" "%%~d\python.exe" -c "import sys;sys.exit(0 if (3,12)<=sys.version_info[:2]<=(3,13) and sys.maxsize>2**32 else 1)" >nul 2>&1 && set "PY="%%~d\python.exe""
)
if defined PY goto :eof
if exist "%LOCALAPPDATA%\Programs\Python\Launcher\py.exe" "%LOCALAPPDATA%\Programs\Python\Launcher\py.exe" -3.12 -c "import sys;sys.exit(0 if (3,12)<=sys.version_info[:2]<=(3,13) and sys.maxsize>2**32 else 1)" >nul 2>&1 && set "PY="%LOCALAPPDATA%\Programs\Python\Launcher\py.exe" -3.12"
goto :eof

:getpython
rem Python 3.12.10 is the last 3.12 release python.org ships a Windows installer for (later 3.12 releases are source only).
rem Checked by: the file's Authenticode signature (Valid, signed by Python Software Foundation) and its SHA-256, taken from the file python.org serves on 26 Nov 2026.
set "JF_PYURL=https://www.python.org/ftp/python/3.12.10/python-3.12.10-amd64.exe"
set "JF_PYSHA=67B5635E80EA51072B87941312D00EC8927C4DB9BA18938F7AD2D27B328B95FB"
set "JF_PYEXE=%TEMP%\jf-python-3.12.10-amd64.exe"
set "HAVEWINGET="
if not "%JF_PY_NO_WINGET%"=="1" where winget >nul 2>&1 && set "HAVEWINGET=1"
if "%JF_INSTALL_DRYRUN%"=="1" (
    if defined HAVEWINGET ( echo   [dry run] would install Python with winget: winget install --id Python.Python.3.12 --version 3.12.10 --scope user. ) else (
        echo   [dry run] would download %JF_PYURL%
        echo   [dry run] would check its signature ^(Python Software Foundation^) and SHA-256, then run it quietly for this user only.
    )
    goto :eof
)
if defined HAVEWINGET (
    echo   Using winget...
    winget install --id Python.Python.3.12 --version 3.12.10 -e --scope user --silent --accept-package-agreements --accept-source-agreements
    call :findpy
    if defined PY goto :eof
    echo   winget could not install Python. Trying the installer from python.org.
)
if exist "%JF_PYEXE%" del "%JF_PYEXE%" >nul 2>&1
echo   Downloading the Python installer from python.org...
if defined JF_PY_DOWNLOADER (
    call "%JF_PY_DOWNLOADER%" "%JF_PYURL%" "%JF_PYEXE%"
) else (
    powershell -NoProfile -ExecutionPolicy Bypass -Command "try { [Net.ServicePointManager]::SecurityProtocol=[Net.SecurityProtocolType]::Tls12; Invoke-WebRequest -UseBasicParsing -Uri $env:JF_PYURL -OutFile $env:JF_PYEXE; exit 0 } catch { exit 1 }" >nul 2>&1
)
if errorlevel 1 ( echo   The Python installer could not be downloaded. Is this PC online? & goto :eof )
if not exist "%JF_PYEXE%" ( echo   The Python installer could not be downloaded. Is this PC online? & goto :eof )
powershell -NoProfile -ExecutionPolicy Bypass -Command "$f=$env:JF_PYEXE; $s=Get-AuthenticodeSignature $f; if ($s.Status -eq 'Valid' -and $s.SignerCertificate.Subject -like '*O=Python Software Foundation*' -and (Get-FileHash $f -Algorithm SHA256).Hash -eq $env:JF_PYSHA) { exit 0 } else { exit 1 }" >nul 2>&1
if errorlevel 1 (
    echo   The downloaded file could not be verified as the Python installer, so it was not run.
    if exist "%JF_PYEXE%" del "%JF_PYEXE%" >nul 2>&1
    goto :eof
)
echo   Installing Python for this user...
"%JF_PYEXE%" /quiet InstallAllUsers=0 PrependPath=1 Include_launcher=1
if exist "%JF_PYEXE%" del "%JF_PYEXE%" >nul 2>&1
goto :eof

:checkonline
rem I15-09: one small look at pypi.org before any download. JF_FORCE_OFFLINE=1 stands in for no internet (tests).
set "JF_OFFLINE="
if "%JF_FORCE_OFFLINE%"=="1" ( set "JF_OFFLINE=1" & goto :eof )
if "%JF_INSTALL_DRYRUN%"=="1" goto :eof
powershell -NoProfile -Command "try { $r=Invoke-WebRequest -UseBasicParsing -Method Head -Uri 'https://pypi.org' -TimeoutSec 10; exit 0 } catch { exit 1 }" >nul 2>&1 || set "JF_OFFLINE=1"
goto :eof

:offermove
echo.
echo   This folder is synced by OneDrive or cannot be written to. A 200 MB environment of many small files does not belong there.
echo   Job Finder can go to %LOCALAPPDATA%\Programs\Job Finder instead (recommended).
if "%JF_INSTALL_DRYRUN%"=="1" ( echo   [dry run] would ask: Press Y to put Job Finder there instead. & goto :afterhome )
if defined JOBFINDER_NOPAUSE goto :afterhome
set "JF_ANS="
set /p "JF_ANS=  Press Y and Enter to put Job Finder there instead, or just Enter to stay here: "
if /i not "!JF_ANS!"=="Y" goto :afterhome
robocopy "%~dp0." "%LOCALAPPDATA%\Programs\Job Finder" /E /R:2 /W:1 /NFL /NDL /NJH /NJS /XD .venv __pycache__ >nul
set "JF_MOVED=1"
call "%LOCALAPPDATA%\Programs\Job Finder\Install.bat"
exit /b %errorlevel%


:stopoffline
if not defined JOBFINDER_NOPAUSE pause
exit /b 1

:notallhere
echo.
echo   Job Finder's files are not all here. Unzip the whole folder first: right-click the zip file, choose Extract All,
echo   open the new folder and double-click Install.bat there.
echo   Nothing was installed.
if not defined JOBFINDER_NOPAUSE pause
exit /b 1
