@echo off
rem Publish a new version: bump APP_VERSION in cpj_mascot_watcher.pyw first.
cd /d "%~dp0"
for /f "tokens=2 delims==" %%v in ('findstr /b "APP_VERSION" cpj_mascot_watcher.pyw') do set VER=%%~v
set VER=%VER: =%
set VER=%VER:"=%
echo Releasing v%VER% ...
git add -A && git commit -m "Release v%VER%" & git tag v%VER% && git push && git push origin v%VER%
echo.
echo Done - GitHub is building it now. It appears on the Releases page in about 5 minutes.
pause
