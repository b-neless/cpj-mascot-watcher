@echo off
rem Publish a new version: bump APP_VERSION in cpj_mascot_watcher.pyw first,
rem then run this. GitHub builds it and puts it on the Releases page.
cd /d "%~dp0"
git add -A
git commit -m "New version"
git push
echo.
echo Done - GitHub is building it now. It appears on the Releases page in about 5 minutes.
pause
