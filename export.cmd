@echo off
rem Exports the project that's open in TIA Portal V21 into one zip for your AI. Read-only: it never changes the project.
rem Double-click it, or:  export.cmd "part of the project name"   when more than one project is open.
setlocal
title TIA export
set "TOOL=%~dp0tools\TiaExport"
set "EXE=%TOOL%\bin\Release\net48\TiaExport.exe"
set "SEEN=%TOOL%\bin\built-from"
set "ZIPS=%USERPROFILE%\Openness\Reviews"

if not exist "%TOOL%\TiaExport.csproj" goto notool
if not exist "%EXE%" goto build
set "OLD="
for %%f in (Program.cs Settings.cs Hmi.cs TiaExport.csproj) do (
  fc /b "%TOOL%\%%f" "%SEEN%\%%f" >nul 2>nul
  if errorlevel 1 set "OLD=1"
)
if defined OLD goto build
goto run

:build
for %%d in (dotnet.exe) do if "%%~$PATH:d"=="" goto nodotnet
echo Getting the export tool ready. Only the first time and after an update...
dotnet build "%TOOL%\TiaExport.csproj" -c Release -t:Rebuild -nologo -v quiet
if errorlevel 1 goto nobuild
if not exist "%SEEN%" mkdir "%SEEN%"
for %%f in (Program.cs Settings.cs Hmi.cs TiaExport.csproj) do copy /y "%TOOL%\%%f" "%SEEN%\%%f" >nul
echo.

:run
"%EXE%" %*
set "CODE=%ERRORLEVEL%"
echo.
if "%CODE%"=="0" goto show
if "%CODE%"=="2" goto partly
echo Nothing was exported. Check these:
echo   1. TIA Portal V21 is open with your project in it.
echo   2. You clicked "Yes to all" in TIA. The question can hide behind other windows.
echo   3. Your Windows user is in the group "Siemens TIA Openness". Log off and on after it's added.
echo Still stuck? Copy everything in this window to your AI.
goto end

:partly
echo Some items didn't export, see FAIL above. Usual fix: in TIA, compile the PLC with Software (rebuild all), then run this again.
echo The zip still has everything else.

:show
set "ZIP="
for /f "delims=" %%z in ('dir /b /a-d /o-d "%ZIPS%\*.zip" 2^>nul') do if not defined ZIP set "ZIP=%%z"
if not defined ZIP goto end
echo The folder with your zip opens now. Give this file to your AI:
echo   %ZIP%
if not defined NO_WINDOW start "" explorer.exe /select,"%ZIPS%\%ZIP%"
goto end

:notool
echo Can't find tools\TiaExport next to this file. Unzip the whole repo first, then run export.cmd from inside it.
set "CODE=1"
goto end
:nodotnet
echo The .NET SDK isn't installed. Get it from https://dotnet.microsoft.com/download then run this again.
set "CODE=1"
goto end
:nobuild
echo The export tool didn't build. Usual reason: TIA Portal V21 isn't installed on this PC, or not with the Openness option.
echo Copy everything in this window to your AI.
set "CODE=1"

:end
echo.
if not defined NO_WINDOW pause
exit /b %CODE%
