@echo off
setlocal

rem ------------------------------------------------------------
rem  archimateapi.bat - install, run and use the ArchiMate API
rem
rem  Usage:
rem    archimateapi.bat install                      create .venv, install packages, .env, migrate, start
rem    archimateapi.bat deploy C:\Apps\ArchiMateAPI [start]
rem                                                     from an unzipped package: install into that folder,
rem                                                     or update the installation there (deploy.ps1)
rem    archimateapi.bat migrate                      alembic upgrade head (after installing a new version)
rem    archimateapi.bat start                        normal run: python -m app (HOST/PORT from .env)
rem    archimateapi.bat run                          development run with auto-reload
rem    archimateapi.bat import input_model.xml       import a model
rem    archimateapi.bat import input_model.xml new   import a copy of a model that is there already
rem    archimateapi.bat update input_model.xml [id]  replace the model with the file's identifier by the file;
rem                                                     [id] says which one when several models have it
rem    archimateapi.bat check input_model.xml [id]   say what import/update would do; store nothing
rem    archimateapi.bat export output_model.xml [id] export a model (id defaults to 1)
rem    archimateapi.bat export output_model.xml [id] omit-open-lines
rem                                                     export without lines that lack an end
rem    archimateapi.bat models                       list the models
rem    archimateapi.bat link model.archimate [minutes] import an .archimate or .xml file on the server and link
rem                                                     the model to it; update it every [minutes]
rem    archimateapi.bat refresh id [force]           update a linked model from its file now
rem    archimateapi.bat unlink id                    unlink a model; it can be changed again
rem    archimateapi.bat keys ...                     users and their keys (python -m app.keys; "keys help")
rem    archimateapi.bat skills                       install or update the skills for Claude (the SQL skill)
rem                                                     in %USERPROFILE%\.claude\skills (deploy does it too)
rem
rem  import, update and check also take .archimate files, and export writes one
rem  when the file name ends with .archimate; Archi converts them on the server.
rem
rem  The script may sit in the project folder or next to it (in the folder
rem  that holds ArchiMateAPI\).
rem
rem  Settings, each taken from the environment, else from .env, else the default:
rem    HOST, PORT      address of the server (default 127.0.0.1, 8000)
rem    ARCHI_API_KEY   key for import/export/models (default: API_KEY of .env)
rem    ARCHI_API_URL   root URL for import/export/models (default http://HOST:PORT)
rem ------------------------------------------------------------

set "ACTION=%~1"
set "FILE=%~f2"
set "MODEL_ID=%~3"
set "OMIT="
if /i "%~3"=="omit-open-lines" (set "MODEL_ID=" & set "OMIT=1")
if /i "%~4"=="omit-open-lines" set "OMIT=1"

rem Find the project folder: this folder, or ArchiMateAPI\ next to the script
set "ROOT=%~dp0"
if not exist "%ROOT%requirements.txt" if exist "%~dp0ArchiMateAPI\requirements.txt" set "ROOT=%~dp0ArchiMateAPI\"
if not exist "%ROOT%requirements.txt" (
    echo ERROR: Could not find the ArchiMateAPI folder or requirements.txt.
    exit /b 1
)
cd /d "%ROOT%"

if "%ACTION%"=="" goto :usage
if /i "%ACTION%"=="help" goto :usage
if /i "%ACTION%"=="install" goto :do_install
if /i "%ACTION%"=="deploy" goto :do_deploy
if /i "%ACTION%"=="migrate" goto :do_migrate
if /i "%ACTION%"=="start" goto :do_start
if /i "%ACTION%"=="run" goto :do_run
if /i "%ACTION%"=="import" goto :do_import
if /i "%ACTION%"=="update" goto :do_update
if /i "%ACTION%"=="check" goto :do_check
if /i "%ACTION%"=="export" goto :do_export
if /i "%ACTION%"=="models" goto :do_models
if /i "%ACTION%"=="link" goto :do_link
if /i "%ACTION%"=="refresh" goto :do_refresh
if /i "%ACTION%"=="unlink" goto :do_unlink
if /i "%ACTION%"=="keys" goto :do_keys
if /i "%ACTION%"=="skills" goto :do_skills
echo ERROR: Unknown command: %ACTION%
echo.
goto :usage

rem ============================================================
:do_install
if not exist ".venv\Scripts\activate.bat" (
    echo [1/5] Creating virtual environment...
    python -m venv .venv
    if errorlevel 1 goto :install_failed
) else (
    echo [1/5] Virtual environment already exists, skipping.
)

echo [2/5] Activating virtual environment...
call .venv\Scripts\activate.bat
if errorlevel 1 goto :install_failed

echo [3/5] Installing dependencies...
python -m pip install -r requirements.txt
if errorlevel 1 goto :install_failed

rem Never overwrite an existing .env
if exist ".env" goto :install_env_kept
echo [4/5] Creating .env from .env.example...
copy .env.example .env >nul
if errorlevel 1 goto :install_failed
echo.
echo  IMPORTANT: set API_KEY in .env to something real before
echo  exposing this beyond localhost.
echo  Opening .env in Notepad - save and close it to continue.
echo.
notepad .env
goto :install_migrate
:install_env_kept
echo [4/5] .env already exists, leaving it untouched.

:install_migrate
echo [5/5] Running database migrations...
python -m alembic upgrade head
if errorlevel 1 goto :install_failed

echo.
echo Installation complete. Starting server...
echo.
goto :do_start

:install_failed
echo.
echo Installation failed. See the messages above.
pause
exit /b 1

rem ============================================================
:do_migrate
call :venv || exit /b 1
python -m alembic upgrade head
exit /b %errorlevel%

rem ============================================================
:do_deploy
rem Install into a fixed folder, or update the installation there, from this
rem package: backup, files, packages, migration. See deploy.ps1.
if "%~2"=="" goto :usage
set "TARGET=%FILE%"
if "%TARGET:~-1%"=="\" set "TARGET=%TARGET:~0,-1%"
set "DEPLOY_START="
if /i "%~3"=="start" set "DEPLOY_START=-Start"
powershell -NoProfile -ExecutionPolicy Bypass -File "%ROOT%deploy.ps1" -Target "%TARGET%" %DEPLOY_START%
exit /b %errorlevel%

rem ============================================================
:do_keys
rem Users and their keys in the database (3.11.0); works with the API stopped too.
call :venv || exit /b 1
python -m app.keys %2 %3 %4 %5 %6 %7 %8 %9
exit /b %errorlevel%

rem ============================================================
:do_skills
rem 3.23.0: the skills of this folder (skills\, the SQL skill archimate-db-sql) copied to the
rem user's Claude skills, replacing the copies there. deploy does it after an update.
if exist "%ROOT%skills\install.ps1" goto :skills_found
echo ERROR: No skills\install.ps1 in this folder.
exit /b 1
:skills_found
powershell -NoProfile -ExecutionPolicy Bypass -File "%ROOT%skills\install.ps1" %2 %3
exit /b %errorlevel%

rem ============================================================
:do_start
rem Normal run: python -m app reads HOST and PORT from .env and, for a
rem loopback HOST, listens on 127.0.0.1 and ::1.
call :venv || exit /b 1
python -m app
exit /b %errorlevel%

rem ============================================================
:do_run
rem Development run with auto-reload, IPv4 only.
call :venv || exit /b 1
call :settings
python -m uvicorn app.main:app --host %HOST% --port %PORT% --reload --reload-dir app --reload-exclude .venv
exit /b %errorlevel%

rem ============================================================
:do_import
if "%~2"=="" goto :usage
if not exist "%FILE%" (
    echo ERROR: File not found: %FILE%
    exit /b 1
)
set "QUERY="
if /i "%~3"=="new" set "QUERY=?asNew=true"
call :client || exit /b 1
curl -sS --fail-with-body -H "X-API-Key: %ARCHI_API_KEY%" -F "file=@%FILE%;type=application/xml" "%ARCHI_API_URL%/api/v2/models/import%QUERY%"
if errorlevel 1 (
    echo.
    echo ERROR: Import request failed. A model that is there already: update it, or add "new" to import a copy.
    exit /b 1
)
echo.
exit /b 0

rem ============================================================
:do_update
rem Replaces the model that has the file's xmiIdentifier in one transaction;
rem without such a model the file is imported as a new one. When several
rem models have the identifier, the id says which one.
if "%~2"=="" goto :usage
if not exist "%FILE%" (
    echo ERROR: File not found: %FILE%
    exit /b 1
)
set "QUERY="
if not "%MODEL_ID%"=="" set "QUERY=&modelId=%MODEL_ID%"
call :client || exit /b 1
curl -sS --fail-with-body -H "X-API-Key: %ARCHI_API_KEY%" -F "file=@%FILE%;type=application/xml" "%ARCHI_API_URL%/api/v2/models/import?replace=true%QUERY%"
if errorlevel 1 (
    echo.
    echo ERROR: Update request failed. The model was not changed. Several models with the file's identifier:
    echo        add the id of the one to replace, see "candidates" above.
    exit /b 1
)
echo.
exit /b 0

rem ============================================================
:do_check
rem A dry run of update: the import runs and is rolled back. The answer has
rem the warnings and, for an existing model, what would change.
if "%~2"=="" goto :usage
if not exist "%FILE%" (
    echo ERROR: File not found: %FILE%
    exit /b 1
)
set "QUERY="
if not "%MODEL_ID%"=="" set "QUERY=&modelId=%MODEL_ID%"
call :client || exit /b 1
curl -sS --fail-with-body -H "X-API-Key: %ARCHI_API_KEY%" -F "file=@%FILE%;type=application/xml" "%ARCHI_API_URL%/api/v2/models/import?replace=true&dryRun=true%QUERY%"
if errorlevel 1 (
    echo.
    echo ERROR: The check failed. See the answer above; nothing was changed.
    exit /b 1
)
echo.
exit /b 0

rem ============================================================
:do_export
if "%~2"=="" goto :usage
if "%MODEL_ID%"=="" set "MODEL_ID=1"
call :client || exit /b 1
set "QUERY="
if defined OMIT set "QUERY=?omitOpenLines=true"
if /i "%~x2"==".archimate" (
    if defined OMIT (set "QUERY=?omitOpenLines=true&format=archimate") else (set "QUERY=?format=archimate")
)
set "HEADERS=%TEMP%\archimateapi_export_%RANDOM%.txt"
curl -sS -f -H "X-API-Key: %ARCHI_API_KEY%" "%ARCHI_API_URL%/api/v2/models/%MODEL_ID%/export%QUERY%" -D "%HEADERS%" -o "%FILE%"
if errorlevel 1 (
    echo ERROR: Export of model %MODEL_ID% failed.
    if exist "%FILE%" del "%FILE%"
    if exist "%HEADERS%" del "%HEADERS%"
    exit /b 1
)
rem X-Open-Lines: lines without ends; the XSD allows them, Archi refuses to import them
set "OPEN_LINES=0"
for /f "tokens=2 delims=: " %%n in ('findstr /i /b /c:"X-Open-Lines:" "%HEADERS%"') do set "OPEN_LINES=%%n"
del "%HEADERS%"
echo Model %MODEL_ID% exported to %FILE%
if "%OPEN_LINES%"=="0" exit /b 0
if defined OMIT (
    echo Left out %OPEN_LINES% line^(s^) without ends, and the connections that end on them.
) else (
    echo WARNING: The file has %OPEN_LINES% line^(s^) without ends. It is valid, but Archi cannot import it.
    echo          Export again with omit-open-lines to leave them out; they are listed by
    echo          %ARCHI_API_URL%/api/v2/models/%MODEL_ID%/export/check
)
exit /b 0

rem ============================================================
:do_link
rem The server reads the file: the path must be one the server can see, below a
rem folder of its LINKED_FILES_DIRS. The model is then read-only.
if "%~2"=="" goto :usage
call :client || exit /b 1
set "JSON_PATH=%FILE:\=\\%"
set "INTERVAL=null"
if not "%~3"=="" set "INTERVAL=%~3"
curl -sS --fail-with-body -H "X-API-Key: %ARCHI_API_KEY%" -H "Content-Type: application/json" -d "{\"path\": \"%JSON_PATH%\", \"intervalMinutes\": %INTERVAL%}" "%ARCHI_API_URL%/api/v2/models/linked"
if errorlevel 1 (
    echo.
    echo ERROR: Linking failed. See the answer above.
    exit /b 1
)
echo.
exit /b 0

rem ============================================================
:do_refresh
if "%~2"=="" goto :usage
call :client || exit /b 1
set "QUERY="
if /i "%~3"=="force" set "QUERY=?force=true"
curl -sS --fail-with-body -X POST -H "X-API-Key: %ARCHI_API_KEY%" "%ARCHI_API_URL%/api/v2/models/%~2/link/update%QUERY%"
if errorlevel 1 (
    echo.
    echo ERROR: The update failed. See the answer above; the model was not changed.
    exit /b 1
)
echo.
exit /b 0

rem ============================================================
:do_unlink
if "%~2"=="" goto :usage
call :client || exit /b 1
curl -sS --fail-with-body -X DELETE -H "X-API-Key: %ARCHI_API_KEY%" "%ARCHI_API_URL%/api/v2/models/%~2/link"
if errorlevel 1 (
    echo.
    echo ERROR: Unlinking failed. See the answer above.
    exit /b 1
)
echo Model %~2 is no longer linked; it can be changed again.
exit /b 0

rem ============================================================
:do_models
call :client || exit /b 1
curl -sS --fail-with-body -H "X-API-Key: %ARCHI_API_KEY%" "%ARCHI_API_URL%/api/v2/models"
if errorlevel 1 (
    echo.
    echo ERROR: Listing the models failed.
    exit /b 1
)
echo.
exit /b 0

rem ============================================================
rem  Helpers
rem ============================================================

:venv
rem The project's .venv; without one, the Python on the PATH if it has the packages
if exist ".venv\Scripts\activate.bat" (
    call .venv\Scripts\activate.bat
    exit /b 0
)
python -c "import fastapi, sqlalchemy, alembic, uvicorn" 2>nul
if errorlevel 1 (
    echo ERROR: Virtual environment not found. Run "%~nx0 install" first.
    exit /b 1
)
exit /b 0

:settings
rem HOST and PORT: environment, else .env, else the defaults
if not defined HOST call :read_env HOST HOST
if not defined PORT call :read_env PORT PORT
if not defined HOST set "HOST=127.0.0.1"
if not defined PORT set "PORT=8000"
exit /b 0

:client
rem Key and URL for import/export/models
call :settings
if not defined ARCHI_API_KEY call :read_env API_KEY ARCHI_API_KEY
if not defined ARCHI_API_KEY (
    echo ERROR: No API key found. Set ARCHI_API_KEY or API_KEY in .env.
    exit /b 1
)
if defined ARCHI_API_URL exit /b 0
rem A server listening on all interfaces is reached through the loopback address
set "CLIENT_HOST=%HOST%"
if "%HOST%"=="0.0.0.0" set "CLIENT_HOST=127.0.0.1"
if "%HOST%"=="::" set "CLIENT_HOST=127.0.0.1"
set "ARCHI_API_URL=http://%CLIENT_HOST%:%PORT%"
exit /b 0

:read_env
rem :read_env NAME VARIABLE - sets VARIABLE to the value of NAME in .env
if not exist ".env" exit /b 0
for /f "usebackq eol=# tokens=1,* delims==" %%A in (".env") do (
    if /i "%%A"=="%~1" set "%~2=%%~B"
)
exit /b 0

:usage
echo Usage:
echo   %~nx0 install                       create .venv, install packages, create .env, migrate, start
echo   %~nx0 deploy folder [start]         from an unzipped package: install into that folder, or update
echo                                       the installation there ^(backup, files, packages, migration^)
echo   %~nx0 migrate                       bring the database schema up to date
echo   %~nx0 start                         start the API (python -m app)
echo   %~nx0 run                           start the API with auto-reload, for development
echo   %~nx0 import input_model.xml [new]  import a model; new: a copy of a model that is there already
echo   %~nx0 update input_model.xml [id]   replace the model with the file's identifier; [id]: which one,
echo                                       when several models have it
echo   %~nx0 check input_model.xml [id]    what update would do, without storing anything
echo   %~nx0 export output_model.xml [id]  export a model; id defaults to 1
echo   %~nx0 export output_model.xml [id] omit-open-lines
echo                                       export without the lines that lack an end ^(Archi refuses them^)
echo   %~nx0 models                        list the models
echo   %~nx0 link model.archimate [minutes] import an .archimate or .xml file on the server and link the model
echo                                       to it ^(read-only^); update it every [minutes]
echo   %~nx0 refresh id [force]            update a linked model from its file now
echo   %~nx0 unlink id                     unlink a model; it can be changed again
echo   %~nx0 keys ...                      users and their keys: users, add-user, add-key, rotate, revoke,
echo                                       disable, enable, set-role, import; "keys help" says more
echo   %~nx0 skills                        install or update the skills for Claude ^(the SQL skill^) in
echo                                       %%USERPROFILE%%\.claude\skills; deploy does it too
echo.
echo   import, update and check also take .archimate files; export writes one when the
echo   file name ends with .archimate. Archi converts them on the server.
echo.
echo   HOST and PORT come from the environment or .env (default 127.0.0.1:8000).
echo   import, update, check, export, models, link, refresh and unlink use ARCHI_API_KEY, else API_KEY of .env,
echo   and ARCHI_API_URL, else http://HOST:PORT.
exit /b 1
