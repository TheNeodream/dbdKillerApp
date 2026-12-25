@echo off
rem Builds DbdKillerApp.exe into this folder.
cd /d "%~dp0"
python -m PyInstaller --noconfirm --onefile --windowed --name DbdKillerApp ^
  --icon "%~dp0assets\icon.ico" ^
  --add-data "%~dp0assets\icon.ico;assets" ^
  --add-data "%~dp0data\gamedata.json;data" ^
  --distpath . --workpath build --specpath build main.py
if errorlevel 1 (echo. & echo Build failed. & pause & exit /b 1)
echo.
echo Done: DbdKillerApp.exe
