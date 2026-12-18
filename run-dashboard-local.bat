@echo off  
:: Builds the dashboard and saves it next to this .bat file (repo root).  
:: For manual runs. Prompts for the end date and the window length.  
setlocal

:: sets up run variables  
set "FILE_PATH=%~dp0"  
set "VENV_PATH=%FILE_PATH%.venv"  
set "EXITCODE=0"

:: run from the project folder so .env and reporting\logs resolve correctly  
cd /d "%FILE_PATH%"

:: activate the virtual environment  
call "%VENV_PATH%\Scripts\activate.bat"

:ASK  
echo.  
:: clear first: set /p keeps the old value if Enter is pressed  
set "END_DATE="  
set "WINDOW_DAYS="  
set /p "END_DATE=End date (YYYY-MM-DD), or press Enter for yesterday: "  
set /p "WINDOW_DAYS=Window length in days (1-365), or press Enter for 30: "

:: Only pass the options that were filled in; the script uses its defaults for the rest  
set "DATE_ARG="  
set "WINDOW_ARG="  
if defined END_DATE set "DATE_ARG=--end-date %END_DATE%"  
if defined WINDOW_DAYS set "WINDOW_ARG=--window-days %WINDOW_DAYS%"

echo [%DATE% %TIME%] Building dashboard...  
:: "%FILE_PATH%." - the trailing dot stops \" from being read as an escaped quote  
uv run itemized-dashboard %DATE_ARG% %WINDOW_ARG% --output-dir "%FILE_PATH%."  
set "EXITCODE=%ERRORLEVEL%"

:: Exit code 2 = an input was rejected: ask again  
if %EXITCODE% EQU 2 (  
    echo That date or window length was not recognized.  
    echo Use YYYY-MM-DD for the date, e.g. 2026-11-30, and a whole number from 1 to 365 for the window.  
    goto ASK  
)

if %EXITCODE% NEQ 0 (  
    echo [%DATE% %TIME%] Build failed with exit code %EXITCODE%. See reporting\logs for details.  
    goto END  
)

:: Success: offer to open the newest dashboard in this folder  
choice /c YN /m "Open the dashboard now"  
if errorlevel 2 goto END  
for /f "delims=" %%F in ('dir /b /o-d "Printing_Itemized_Statement_Dashboard_*.html" 2^>nul') do (  
    start "" "%%F"  
    goto END  
)

:END  
echo.  
echo Finished with exit code %EXITCODE%.  
pause  
endlocal & exit /b %EXITCODE%  