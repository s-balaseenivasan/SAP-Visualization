@echo off
setlocal EnableExtensions EnableDelayedExpansion

rem ==========================================================================
rem SAP Historical Data Platform - Application Runner (Frontend + Backend)
rem ==========================================================================
rem Usage:
rem   run.bat start   [all|backend|frontend]
rem   run.bat stop    [all|backend|frontend]
rem   run.bat restart [all|backend|frontend]
rem   run.bat status
rem   run.bat help
rem   run.bat         (interactive menu)
rem
rem Optional environment overrides:
rem   BACKEND_HOST    Default: 127.0.0.1
rem   BACKEND_PORT    Default: 8099
rem   FRONTEND_HOST   Default: 127.0.0.1
rem   FRONTEND_PORT   Default: 5173
rem   SAP_ENV_FILE    Explicit path to .env file for backend
rem ==========================================================================

set "ROOT_DIR=%~dp0"
if "%ROOT_DIR:~-1%"=="\" set "ROOT_DIR=%ROOT_DIR:~0,-1%"

if not defined BACKEND_HOST set "BACKEND_HOST=127.0.0.1"
if not defined BACKEND_PORT set "BACKEND_PORT=8099"
if not defined FRONTEND_HOST set "FRONTEND_HOST=127.0.0.1"
if not defined FRONTEND_PORT set "FRONTEND_PORT=5173"

set "TMP_DIR=%ROOT_DIR%\tmp"
set "BACKEND_DIR=%ROOT_DIR%\backend"
set "FRONTEND_DIR=%ROOT_DIR%\frontend"
set "BACKEND_PID_FILE=%TMP_DIR%\backend.pid"
set "FRONTEND_PID_FILE=%TMP_DIR%\frontend.pid"
set "BACKEND_LOG=%TMP_DIR%\backend.log"
set "FRONTEND_LOG=%TMP_DIR%\frontend.log"

set "ACTION=%~1"
set "TARGET=%~2"
if "%TARGET%"=="" set "TARGET=all"

if "%ACTION%"=="" goto :menu
if /I "%ACTION%"=="start" goto :validate_target
if /I "%ACTION%"=="stop" goto :validate_target
if /I "%ACTION%"=="restart" goto :validate_target
if /I "%ACTION%"=="status" goto :cmd_status
if /I "%ACTION%"=="help" goto :usage
if /I "%ACTION%"=="-h" goto :usage
if /I "%ACTION%"=="--help" goto :usage
if "%ACTION%"=="/?" goto :usage

echo ERROR: Unknown command "%ACTION%".
echo.
goto :usage_fail

:validate_target
if /I "%TARGET%"=="all" goto :dispatch
if /I "%TARGET%"=="backend" goto :dispatch
if /I "%TARGET%"=="frontend" goto :dispatch
echo ERROR: Unknown target "%TARGET%". Expected: all, backend, or frontend.
exit /b 2

:dispatch
if /I "%ACTION%"=="start" goto :cmd_start
if /I "%ACTION%"=="stop" goto :cmd_stop
if /I "%ACTION%"=="restart" goto :cmd_restart
goto :usage_fail

:menu
echo ======================================================================
echo SAP Historical Data Platform - Application Control
echo ======================================================================
echo   1^) Start   ^(backend + frontend^)
echo   2^) Restart ^(backend + frontend^)
echo   3^) Stop    ^(backend + frontend^)
echo   4^) Status
echo   5^) Exit
echo.
set "CHOICE="
set /p "CHOICE=Select an option [1-5]: "
if "%CHOICE%"=="1" (
    set "TARGET=all"
    goto :cmd_start
)
if "%CHOICE%"=="2" (
    set "TARGET=all"
    goto :cmd_restart
)
if "%CHOICE%"=="3" (
    set "TARGET=all"
    goto :cmd_stop
)
if "%CHOICE%"=="4" goto :cmd_status
if "%CHOICE%"=="5" exit /b 0
echo Invalid selection.
exit /b 2

:usage
echo Usage:
echo   %~nx0 start   [all^|backend^|frontend]
echo   %~nx0 stop    [all^|backend^|frontend]
echo   %~nx0 restart [all^|backend^|frontend]
echo   %~nx0 status
echo   %~nx0 help
exit /b 0

:usage_fail
call :usage
exit /b 2

rem ==========================================================================
rem Commands
rem ==========================================================================

:cmd_start
call :ensure_tmp
set "EXIT_CODE=0"
if /I "%TARGET%"=="all" (
    call :start_backend || set "EXIT_CODE=1"
    if "!EXIT_CODE!"=="0" (
        call :start_frontend || set "EXIT_CODE=1"
    )
) else if /I "%TARGET%"=="backend" (
    call :start_backend || set "EXIT_CODE=1"
) else if /I "%TARGET%"=="frontend" (
    call :start_frontend || set "EXIT_CODE=1"
)
if not "%EXIT_CODE%"=="0" exit /b %EXIT_CODE%
echo.
call :print_urls
exit /b 0

:cmd_stop
call :ensure_tmp
set "EXIT_CODE=0"
if /I "%TARGET%"=="all" (
    call :stop_frontend || set "EXIT_CODE=1"
    call :stop_backend || set "EXIT_CODE=1"
) else if /I "%TARGET%"=="frontend" (
    call :stop_frontend || set "EXIT_CODE=1"
) else if /I "%TARGET%"=="backend" (
    call :stop_backend || set "EXIT_CODE=1"
)
exit /b %EXIT_CODE%

:cmd_restart
call :ensure_tmp
call :cmd_stop
if errorlevel 1 exit /b 1
echo.
goto :cmd_start

:cmd_status
echo ======================================================================
echo SAP Historical Data Platform - Status
echo ======================================================================
call :status_service "backend" "%BACKEND_PORT%" "%BACKEND_PID_FILE%" "http://%BACKEND_HOST%:%BACKEND_PORT%/health/live"
call :status_service "frontend" "%FRONTEND_PORT%" "%FRONTEND_PID_FILE%" "http://%FRONTEND_HOST%:%FRONTEND_PORT%/app/"
echo.
echo Logs:
echo   Backend : %BACKEND_LOG%
echo   Frontend: %FRONTEND_LOG%
exit /b 0

rem ==========================================================================
rem Backend start / stop
rem ==========================================================================

:start_backend
call :get_port_pid "%BACKEND_PORT%" BE_PORT_PID
if defined BE_PORT_PID (
    echo [backend] Already running on http://%BACKEND_HOST%:%BACKEND_PORT% ^(PID %BE_PORT_PID%^).
    exit /b 0
)

call :resolve_python PY_EXE
if not defined PY_EXE (
    echo ERROR: Python was not found. Activate a venv or install Python ^>= 3.12.
    exit /b 1
)
"%PY_EXE%" -m uvicorn --version >nul 2>nul
if errorlevel 1 (
    echo ERROR: uvicorn is not available in "%PY_EXE%".
    exit /b 1
)

echo [backend] Starting FastAPI/Uvicorn on http://%BACKEND_HOST%:%BACKEND_PORT% ...
setlocal
call :load_backend_env || (
    endlocal
    exit /b 1
)

set "BE_CMD_SCRIPT=%TMP_DIR%\_launch_backend.cmd"
> "%BE_CMD_SCRIPT%" (
    echo @echo off
    echo "%PY_EXE%" -m uvicorn app.api.main:app --host %BACKEND_HOST% --port %BACKEND_PORT% --workers 1 ^> "%BACKEND_LOG%" 2^>^&1
)

call :launch_detached "%BE_CMD_SCRIPT%" "%BACKEND_DIR%" "%BACKEND_PID_FILE%"
set "LAUNCH_RC=%ERRORLEVEL%"
endlocal & set "LAUNCH_RC=%LAUNCH_RC%"
if not "%LAUNCH_RC%"=="0" (
    echo ERROR: Failed to launch backend process.
    exit /b 1
)

call :wait_http "backend" "%BACKEND_HOST%" "%BACKEND_PORT%" "http://%BACKEND_HOST%:%BACKEND_PORT%/health/live" "%BACKEND_PID_FILE%" "%BACKEND_LOG%" 30
exit /b %ERRORLEVEL%

:stop_backend
call :stop_service "backend" "%BACKEND_PORT%" "%BACKEND_PID_FILE%" "%TMP_DIR%\_launch_backend.cmd"
exit /b %ERRORLEVEL%

rem ==========================================================================
rem Frontend start / stop
rem ==========================================================================

:start_frontend
call :get_port_pid "%FRONTEND_PORT%" FE_PORT_PID
if defined FE_PORT_PID (
    echo [frontend] Already running on http://%FRONTEND_HOST%:%FRONTEND_PORT%/app/ ^(PID %FE_PORT_PID%^).
    exit /b 0
)

where npm >nul 2>nul
if errorlevel 1 (
    echo ERROR: npm was not found on PATH.
    exit /b 1
)
if not exist "%FRONTEND_DIR%\package.json" (
    echo ERROR: frontend\package.json not found at "%FRONTEND_DIR%".
    exit /b 1
)
if not exist "%FRONTEND_DIR%\node_modules" (
    echo ERROR: frontend\node_modules not found. Run "cd frontend && npm install" first.
    exit /b 1
)

echo [frontend] Starting Vite dev server on http://%FRONTEND_HOST%:%FRONTEND_PORT%/app/ ...
set "FE_CMD_SCRIPT=%TMP_DIR%\_launch_frontend.cmd"
> "%FE_CMD_SCRIPT%" (
    echo @echo off
    echo call npm run dev -- --host %FRONTEND_HOST% --port %FRONTEND_PORT% --strictPort ^> "%FRONTEND_LOG%" 2^>^&1
)

call :launch_detached "%FE_CMD_SCRIPT%" "%FRONTEND_DIR%" "%FRONTEND_PID_FILE%"
if errorlevel 1 (
    echo ERROR: Failed to launch frontend process.
    exit /b 1
)

call :wait_http "frontend" "%FRONTEND_HOST%" "%FRONTEND_PORT%" "http://%FRONTEND_HOST%:%FRONTEND_PORT%/app/" "%FRONTEND_PID_FILE%" "%FRONTEND_LOG%" 30
exit /b %ERRORLEVEL%

:stop_frontend
call :stop_service "frontend" "%FRONTEND_PORT%" "%FRONTEND_PID_FILE%" "%TMP_DIR%\_launch_frontend.cmd"
exit /b %ERRORLEVEL%

rem ==========================================================================
rem Helpers
rem ==========================================================================

:ensure_tmp
if not exist "%TMP_DIR%" mkdir "%TMP_DIR%" >nul 2>nul
exit /b 0

:resolve_python
set "%~1="
if exist "%BACKEND_DIR%\.venv\Scripts\python.exe" (
    set "%~1=%BACKEND_DIR%\.venv\Scripts\python.exe"
    exit /b 0
)
for /f "delims=" %%P in ('where python 2^>nul') do (
    "%%~P" -c "import uvicorn" >nul 2>nul
    if not errorlevel 1 (
        set "%~1=%%~P"
        exit /b 0
    )
)
where python >nul 2>nul
if not errorlevel 1 set "%~1=python"
exit /b 0

:load_backend_env
set "ENV_FILE="
if defined SAP_ENV_FILE (
    if exist "%SAP_ENV_FILE%" set "ENV_FILE=%SAP_ENV_FILE%"
)
if not defined ENV_FILE if defined APP_ENV (
    if exist "%ROOT_DIR%\config\env\.env.%APP_ENV%" set "ENV_FILE=%ROOT_DIR%\config\env\.env.%APP_ENV%"
)
if not defined ENV_FILE if exist "%ROOT_DIR%\config\env\.env" set "ENV_FILE=%ROOT_DIR%\config\env\.env"
if not defined ENV_FILE if exist "%ROOT_DIR%\config\env\.env.local" set "ENV_FILE=%ROOT_DIR%\config\env\.env.local"
if not defined ENV_FILE if exist "%ROOT_DIR%\config\env\.env.production" set "ENV_FILE=%ROOT_DIR%\config\env\.env.production"
if not defined ENV_FILE if exist "%ROOT_DIR%\config\env\.env.staging" set "ENV_FILE=%ROOT_DIR%\config\env\.env.staging"

if not defined ENV_FILE (
    echo [backend] WARNING: No env file found under config\env\; using current environment defaults.
    exit /b 0
)

echo [backend] Loading env: %ENV_FILE%
for /f "usebackq eol=# tokens=1,* delims==" %%A in ("%ENV_FILE%") do (
    if not "%%~A"=="" set "%%~A=%%~B"
)
exit /b 0

:launch_detached
set "LD_SCRIPT=%~1"
set "LD_CWD=%~2"
set "LD_PID_FILE=%~3"
if exist "%LD_PID_FILE%" del /q "%LD_PID_FILE%" >nul 2>nul
for /f "usebackq delims=" %%P in (`powershell -NoProfile -Command "$q = [char]34; $p = Start-Process -FilePath 'cmd.exe' -ArgumentList @('/c', ($q + $env:LD_SCRIPT + $q)) -WorkingDirectory $env:LD_CWD -WindowStyle Hidden -PassThru; $p.Id"`) do (
    > "%LD_PID_FILE%" echo %%P
)
if not exist "%LD_PID_FILE%" exit /b 1
exit /b 0

:get_port_pid
set "%~2="
for /f "usebackq delims=" %%P in (`powershell -NoProfile -Command "$c = Get-NetTCPConnection -LocalPort %~1 -State Listen -ErrorAction SilentlyContinue | Select-Object -First 1 -ExpandProperty OwningProcess; if ($c) { $c }"`) do (
    set "%~2=%%P"
)
exit /b 0

:wait_http
set "WH_NAME=%~1"
set "WH_HOST=%~2"
set "WH_PORT=%~3"
set "WH_URL=%~4"
set "WH_PID_FILE=%~5"
set "WH_LOG=%~6"
set "WH_TIMEOUT=%~7"
set "WH_PID="
if exist "%WH_PID_FILE%" set /p WH_PID=<"%WH_PID_FILE%"

powershell -NoProfile -Command ^
    "$deadline = (Get-Date).AddSeconds([int]$env:WH_TIMEOUT); " ^
    "while ((Get-Date) -lt $deadline) { " ^
    "  $listening = Get-NetTCPConnection -LocalPort ([int]$env:WH_PORT) -State Listen -ErrorAction SilentlyContinue; " ^
    "  if ($listening) { " ^
    "    try { " ^
    "      $r = Invoke-WebRequest -Uri $env:WH_URL -UseBasicParsing -TimeoutSec 2; " ^
    "      if ($r.StatusCode -ge 200 -and $r.StatusCode -lt 500) { exit 0 } " ^
    "    } catch { } " ^
    "  } " ^
    "  if ($env:WH_PID) { " ^
    "    if (-not (Get-Process -Id ([int]$env:WH_PID) -ErrorAction SilentlyContinue)) { exit 2 } " ^
    "  } " ^
    "  Start-Sleep -Milliseconds 500; " ^
    "} " ^
    "exit 1"
set "WH_RC=%ERRORLEVEL%"

if "%WH_RC%"=="0" (
    call :get_port_pid "%WH_PORT%" WH_LISTEN_PID
    echo [%WH_NAME%] Started ^(PID !WH_LISTEN_PID!^) -^> %WH_URL%
    exit /b 0
)

echo ERROR: [%WH_NAME%] failed to become ready within %WH_TIMEOUT%s.
if exist "%WH_LOG%" (
    echo --- Last 25 lines of %WH_LOG% ---
    powershell -NoProfile -Command "Get-Content -Path $env:WH_LOG -Tail 25"
    echo ----------------------------------
)
exit /b 1

:stop_service
set "SS_NAME=%~1"
set "SS_PORT=%~2"
set "SS_PID_FILE=%~3"
set "SS_CMD_SCRIPT=%~4"
set "SS_STOPPED=0"

if exist "%SS_PID_FILE%" (
    set "SS_PID="
    set /p SS_PID=<"%SS_PID_FILE%"
    if defined SS_PID (
        taskkill /T /F /PID !SS_PID! >nul 2>nul
        if not errorlevel 1 set "SS_STOPPED=1"
    )
    del /q "%SS_PID_FILE%" >nul 2>nul
)

if exist "%SS_CMD_SCRIPT%" del /q "%SS_CMD_SCRIPT%" >nul 2>nul

for /f "usebackq delims=" %%P in (`powershell -NoProfile -Command "Get-NetTCPConnection -LocalPort ([int]$env:SS_PORT) -State Listen -ErrorAction SilentlyContinue | Select-Object -ExpandProperty OwningProcess -Unique"`) do (
    taskkill /T /F /PID %%P >nul 2>nul
    if not errorlevel 1 set "SS_STOPPED=1"
)

powershell -NoProfile -Command ^
    "$deadline = (Get-Date).AddSeconds(10); " ^
    "while ((Get-Date) -lt $deadline) { " ^
    "  if (-not (Get-NetTCPConnection -LocalPort ([int]$env:SS_PORT) -State Listen -ErrorAction SilentlyContinue)) { exit 0 } " ^
    "  Start-Sleep -Milliseconds 250; " ^
    "} " ^
    "exit 1"
if errorlevel 1 (
    echo ERROR: [%SS_NAME%] Port %SS_PORT% is still in use after stop attempt.
    exit /b 1
)

if "%SS_STOPPED%"=="1" (
    echo [%SS_NAME%] Stopped ^(port %SS_PORT% released^).
) else (
    echo [%SS_NAME%] Not running.
)
exit /b 0

:status_service
set "ST_NAME=%~1"
set "ST_PORT=%~2"
set "ST_PID_FILE=%~3"
set "ST_URL=%~4"
call :get_port_pid "%ST_PORT%" ST_PID
if defined ST_PID (
    echo [%ST_NAME%] RUNNING  ^(PID %ST_PID%, port %ST_PORT%^) -^> %ST_URL%
) else (
    echo [%ST_NAME%] STOPPED  ^(port %ST_PORT%^)
)
exit /b 0

:print_urls
echo ======================================================================
echo URLs:
echo   Frontend ^(Vite Dev^): http://%FRONTEND_HOST%:%FRONTEND_PORT%/app/
echo   Backend  ^(API^):      http://%BACKEND_HOST%:%BACKEND_PORT%/api/v1
echo   Backend  ^(Health^):   http://%BACKEND_HOST%:%BACKEND_PORT%/health/ready
echo   Backend  ^(Built UI^): http://%BACKEND_HOST%:%BACKEND_PORT%/app
echo Logs:
echo   Backend : %BACKEND_LOG%
echo   Frontend: %FRONTEND_LOG%
echo ======================================================================
exit /b 0
