@echo off
rem ============================================================================
rem  SS Neural - start the whole application with one double-click.
rem
rem  Opens three windows:
rem    1. ML Predictor  (LSTM model)   http://localhost:8001
rem    2. Backend       (FastAPI)      http://localhost:8000
rem    3. Frontend      (Vite/React)   http://localhost:5173
rem  then opens the Signals page in your browser.
rem
rem  First run: installs missing packages and, if no model is trained yet,
rem  offers to train it.  To stop everything, run stop_app.bat.
rem ============================================================================
setlocal
title SS Neural - Launcher

set "ROOT=%~dp0"
set "ML_DIR=%ROOT%ML_Model\api"
set "BACKEND_DIR=%ROOT%backend"
set "FRONTEND_DIR=%ROOT%frontend"
echo.
echo  ===============================================
echo    SS Neural - starting application
echo  ===============================================
echo.

rem ---------------------------------------------------------------------------
rem 1. Find your virtual environment
rem    Searched in this order, first match wins:
rem      a) VENV_DIR, if you set it, e.g.  set VENV_DIR=D:\envs\ssneural
rem      b) the venv that is active in this terminal (VIRTUAL_ENV)
rem      c) AI_Trading_Bot\.venv  or  AI_Trading_Bot\venv
rem      d) the folder above AI_Trading_Bot: ..\.venv  or  ..\venv
rem      e) backend\.venv
rem    The venv's python.exe is always called directly with "-m", so it works
rem    even if the venv folder was moved (its uvicorn.exe/pip.exe would not).
rem ---------------------------------------------------------------------------
set "VENV_PY="
if defined VENV_DIR call :try_venv "%VENV_DIR%"
if defined VIRTUAL_ENV call :try_venv "%VIRTUAL_ENV%"
call :try_venv "%ROOT%.venv"
call :try_venv "%ROOT%venv"
call :try_venv "%ROOT%..\.venv"
call :try_venv "%ROOT%..\venv"
call :try_venv "%BACKEND_DIR%\.venv"

if defined VENV_PY goto :venv_found
rem No venv anywhere: create backend\.venv with the global Python.
python --version >nul 2>&1 || goto :no_python
echo  No virtual environment found - creating backend\.venv ...
python -m venv "%BACKEND_DIR%\.venv" || goto :fail
set "VENV_PY=%BACKEND_DIR%\.venv\Scripts\python.exe"
:venv_found
echo  Virtual environment : %VENV_PY%
set "BACKEND_PY=%VENV_PY%"

rem ---------------------------------------------------------------------------
rem 2. Pick the Python for the ML predictor (it needs TensorFlow)
rem    Uses your venv if TensorFlow is installed in it, otherwise the global
rem    "python". Override with:  set ML_PYTHON=C:\path\to\python.exe
rem ---------------------------------------------------------------------------
if defined ML_PYTHON goto :ml_python_set
"%VENV_PY%" -c "import importlib.util,sys; sys.exit(0 if importlib.util.find_spec('tensorflow') else 1)" >nul 2>&1
if errorlevel 1 (set "ML_PYTHON=python") else (set "ML_PYTHON=%VENV_PY%")
:ml_python_set
echo  ML predictor Python : %ML_PYTHON%
if /I "%ML_PYTHON%"=="python" echo                        - TensorFlow is not in your venv, so the global Python is used
echo.

"%ML_PYTHON%" --version >nul 2>&1 || goto :no_python
where npm >nul 2>&1 || goto :no_node

rem ---------------------------------------------------------------------------
rem 2. Ports must be free (an old copy may still be running)
rem ---------------------------------------------------------------------------
call :port_busy 8001 && goto :ports_busy
call :port_busy 8000 && goto :ports_busy
call :port_busy 5173 && goto :ports_busy

rem ---------------------------------------------------------------------------
rem 3. ML predictor packages (global Python with TensorFlow)
rem ---------------------------------------------------------------------------
echo [1/5] Checking ML packages...
"%ML_PYTHON%" -c "import importlib.util as u,sys; m=[x for x in ('tensorflow','fastapi','uvicorn','sklearn','joblib','requests','pandas','numpy') if u.find_spec(x) is None]; print('       missing: '+' '.join(m) if m else '       OK'); sys.exit(1 if m else 0)"
if not errorlevel 1 goto :ml_pkgs_ok
choice /C YN /M "       Install the missing ML packages now"
if errorlevel 2 goto :fail
"%ML_PYTHON%" -m pip install tensorflow fastapi "uvicorn[standard]" scikit-learn joblib requests pandas numpy || goto :fail
:ml_pkgs_ok

rem ---------------------------------------------------------------------------
rem 4. Trained model
rem ---------------------------------------------------------------------------
echo [2/5] Checking trained model...
if exist "%ML_DIR%\models\production\lstm_current.keras" goto :model_ok
echo       No trained model in ML_Model\api\models\production.
choice /C YN /M "       Train it now with --bootstrap - this can take up to an hour"
if errorlevel 2 goto :model_skip
pushd "%ML_DIR%"
"%ML_PYTHON%" src\14_rolling_retrain.py --bootstrap
set "TRAIN_RC=%errorlevel%"
popd
if not "%TRAIN_RC%"=="0" goto :fail
goto :model_ok
:model_skip
echo       Continuing without a model - the ML card will show "Prediction unavailable".
goto :model_done
:model_ok
echo       OK
:model_done

rem ---------------------------------------------------------------------------
rem 5. Backend packages (installed into your venv if any are missing)
rem ---------------------------------------------------------------------------
echo [3/5] Checking backend packages in your venv...
"%BACKEND_PY%" -c "import fastapi, uvicorn, httpx, websockets, pandas, numpy" >nul 2>&1
if not errorlevel 1 goto :backend_ok
echo       Installing backend packages...
"%BACKEND_PY%" -m pip install -e "%BACKEND_DIR%" || goto :fail
:backend_ok
echo       OK

rem ---------------------------------------------------------------------------
rem 6. Frontend packages
rem ---------------------------------------------------------------------------
echo [4/5] Checking frontend packages...
if exist "%FRONTEND_DIR%\node_modules" goto :frontend_ok
echo       Running npm install (first time only)...
pushd "%FRONTEND_DIR%"
call npm install
set "NPM_RC=%errorlevel%"
popd
if not "%NPM_RC%"=="0" goto :fail
:frontend_ok
echo       OK

rem ---------------------------------------------------------------------------
rem 7. Launch the three services, each in its own window
rem ---------------------------------------------------------------------------
echo [5/5] Starting services...
set "PROJECT_ROOT=%ML_DIR%"

start "SS Neural - ML Predictor (8001)" /D "%ML_DIR%" cmd /k ""%ML_PYTHON%" -m uvicorn api.predictor:app --port 8001"
start "SS Neural - Backend (8000)" /D "%BACKEND_DIR%" cmd /k ""%BACKEND_PY%" -m uvicorn app.main:app --reload --port 8000"
start "SS Neural - Frontend (5173)" /D "%FRONTEND_DIR%" cmd /k "npm run dev"

rem Wait up to 60 s for the frontend, then open the Signals page.
echo       Waiting for the web app to come up...
set /a TRIES=0
:wait_frontend
timeout /t 2 /nobreak >nul
curl -s -o nul http://localhost:5173 && goto :open_browser
set /a TRIES+=1
if %TRIES% lss 30 goto :wait_frontend
echo       Frontend did not answer yet - check the "Frontend" window.
goto :done

:open_browser
start "" http://localhost:5173/signals

:done
echo.
echo  ===============================================
echo    SS Neural is running
echo      Web app   : http://localhost:5173
echo      API docs  : http://localhost:8000/docs
echo      Predictor : http://localhost:8001/predict
echo.
echo    To stop everything, run stop_app.bat
echo    or close the three service windows.
echo  ===============================================
echo.
pause
exit /b 0

rem ---------------------------------------------------------------------------
rem Helpers and error exits
rem ---------------------------------------------------------------------------
:try_venv
rem Sets VENV_PY to <folder>\Scripts\python.exe if it exists and none is set yet.
if defined VENV_PY exit /b 0
if exist "%~f1\Scripts\python.exe" set "VENV_PY=%~f1\Scripts\python.exe"
exit /b 0

:port_busy
rem Returns errorlevel 0 when something is LISTENING on port %1.
netstat -ano | findstr /R /C:":%1 .*LISTENING" >nul
exit /b %errorlevel%

:ports_busy
echo.
echo  [!] Port 8001, 8000 or 5173 is already in use - SS Neural may
echo      already be running. Run stop_app.bat first, then try again.
goto :fail

:no_python
echo.
echo  [!] "%ML_PYTHON%" was not found. Install Python 3.11-3.13 and tick
echo      "Add python.exe to PATH", or set ML_PYTHON to its full path.
goto :fail

:no_node
echo.
echo  [!] npm was not found. Install Node.js LTS from https://nodejs.org
goto :fail

:fail
echo.
echo  Startup stopped. Read the message above, fix it, and run again.
echo.
pause
exit /b 1
