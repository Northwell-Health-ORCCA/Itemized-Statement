@echo off  
REM Builds the Printing Itemized Statement Dashboard (last 30 days ending yesterday).  
REM Extra arguments are passed through, e.g.:  run-dashboard.bat --end-date 2026-11-30  
cd /d "%~dp0"  
uv run itemized-dashboard %*  
exit /b %ERRORLEVEL%  