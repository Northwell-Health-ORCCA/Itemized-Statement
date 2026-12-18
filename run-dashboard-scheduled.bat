@echo off  
:: Builds the dashboard for the previous 90 days (ending yesterday) into DASHBOARD_OUTPUT_DIR (from .env),  
:: then overwrites Printing_Itemized_Statement_Dashboard_Latest.html in DASHBOARD_COPY_DIR (OneDrive).  
:: No prompts. Retries up to 4 times, 15 minutes apart, if the build or copy fails.

:: sets up run variables  
set "FILE_PATH=%~dp0"  
set "VENV_PATH=%FILE_PATH%.venv"  
set "MAX_TRIES=4"  
set "ATTEMPT=1"  
set "EXITCODE=0"

:: run from the project folder so .env and reporting\logs resolve correctly  
cd /d "%FILE_PATH%"

:: activate the virtual environment  
call "%VENV_PATH%\Scripts\activate.bat"

:TRY_LOOP  
echo [%DATE% %TIME%] Attempt %ATTEMPT% of %MAX_TRIES%  
:: --window-days 90: previous 90 days ending yesterday. No --output-dir: saves to DASHBOARD_OUTPUT_DIR  
:: --copy: also saves *_Latest.html to each folder in DASHBOARD_COPY_DIR (overwritten each run)  
uv run itemized-dashboard --window-days 90 --copy  
set "EXITCODE=%ERRORLEVEL%"

:: Success: stop here, do not retry  
if %EXITCODE% EQU 0 goto END

:: Failure: check whether we have hit the maximum number of tries  
if %ATTEMPT% GEQ %MAX_TRIES% (  
    echo [%DATE% %TIME%] Reached maximum attempts - %MAX_TRIES%. Giving up.  
    goto END  
)

:: Increment attempt counter  
set /a ATTEMPT+=1

echo [%DATE% %TIME%] Failed with exit code %EXITCODE%. Waiting 15 minutes before retry...  
:: 900 seconds = 15 minutes  
timeout /t 900 /nobreak >nul

:: Loop back to try again  
goto TRY_LOOP

:END  
echo.  
echo Finished with exit code %EXITCODE%. Closing in 5 seconds...  
timeout /t 5 /nobreak  
exit /b %EXITCODE%  