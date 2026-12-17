param([string]$Python="$PSScriptRoot\..\.venv\Scripts\python.exe")
$ErrorActionPreference='Stop'
Push-Location "$PSScriptRoot\.."
try {
    if(Test-Path 'build/app'){throw 'Use a fresh build directory to avoid including old files.'}
    & $Python -B download_models.py
    if($LASTEXITCODE){throw 'Model verification failed'}
    & $Python -B installer/stage.py
    if($LASTEXITCODE){throw 'Staging failed'}
    & .\installer\artwork.ps1
    & "$env:WINDIR\Microsoft.NET\Framework64\v4.0.30319\csc.exe" /nologo /target:winexe /platform:x64 /optimize+ /win32icon:build\broVMS.ico /out:build\app\broVMS.exe installer\Tray.cs
    if($LASTEXITCODE){throw 'Launcher compilation failed'}
    & $Python -B installer/check_runtime.py build/app
    if($LASTEXITCODE){throw 'Runtime import failed'}
    & "${env:ProgramFiles(x86)}\Inno Setup 6\ISCC.exe" /Qp installer\broVMS.iss
    if($LASTEXITCODE){throw 'Installer compilation failed'}
    Get-FileHash dist\*.exe
}finally{Pop-Location}
