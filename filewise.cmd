@echo off
rem Filewise launcher for Windows clones (no pip install needed):
rem   filewise.cmd size %USERPROFILE%\Downloads
py "%~dp0cleaner.py" %*
exit /b %ERRORLEVEL%
