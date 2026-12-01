@echo off  
:: sets up run variables  
set "FILE_PATH=%~dp0"  
set "SCRIPT_PATH=%FILE_PATH%send_summary.py"  
set "VENV_PATH=%FILE_PATH%.venv"  
set "MAX_TRIES=4"  
set "ATTEMPT=1"  
set "EXITCODE=0"

:: run from the project folder so .env, preview.html, etc. resolve correctly  
cd /d "%FILE_PATH%"

:: activate the virtual environment  
call "%VENV_PATH%\Scripts\activate.bat"

:TRY_LOOP  
echo [%DATE% %TIME%] Attempt %ATTEMPT% of %MAX_TRIES%  
uv run "%SCRIPT_PATH%" --send  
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