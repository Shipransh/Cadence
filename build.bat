@echo off
echo Building ShiftScheduler.exe ...
pip install pyinstaller --quiet
pyinstaller build.spec --clean
echo.
echo Done. Executable is in dist\ShiftScheduler\ShiftScheduler.exe
echo Copy the dist\ShiftScheduler\ folder to your Box Drive team folder.
pause
