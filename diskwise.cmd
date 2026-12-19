@echo off
rem Diskwise launcher for Windows clones (no pip install needed):
rem   diskwise.cmd size %USERPROFILE%\Downloads
py "%~dp0cleaner.py" %*
exit /b %ERRORLEVEL%
