[CmdletBinding()]
param(
    [string]$Python = 'python',
    [string]$Iscc,
    [string]$BuildDir,
    [string]$OutputDir,
    [ValidatePattern('^\d+\.\d+\.\d+$')]
    [string]$Version = '1.5.0'
)
$ErrorActionPreference = 'Stop'
$root = Split-Path $PSScriptRoot -Parent
if (!$BuildDir) { $BuildDir = Join-Path $root 'build/windows' }
if (!$OutputDir) { $OutputDir = Join-Path $root 'dist' }
$BuildDir = (New-Item -ItemType Directory -Force -Path $BuildDir).FullName
$OutputDir = (New-Item -ItemType Directory -Force -Path $OutputDir).FullName
if (!$Iscc) {
    $Iscc = (Get-Command 'ISCC.exe' -ErrorAction SilentlyContinue).Source
    foreach ($location in @("${env:ProgramFiles(x86)}\Inno Setup 6", "$env:LOCALAPPDATA\Programs\Inno Setup 6")) {
        if ($Iscc) { break }
        $candidate = Join-Path $location 'ISCC.exe'
        if (Test-Path -LiteralPath $candidate) { $Iscc = $candidate }
    }
}
if (!$Iscc) { throw 'Inno Setup 6.3+ is required. Pass -Iscc with the path to ISCC.exe.' }

$integration = Join-Path $root 'integration'
$assets = Get-ChildItem -LiteralPath $integration -File -Recurse | Where-Object {
    $_.Extension -in '.ps1', '.lua', '.xml', '.json', '.ini', '.txt'
}
$versionTemplate = [IO.File]::ReadAllText((Join-Path $PSScriptRoot 'app-version.txt.in'))
$versionTuple = (($Version -split '\.') -join ', ') + ', 0'
$versionText = $versionTemplate.Replace('@VERSION_TUPLE@', $versionTuple).Replace('@VERSION@', $Version)
$versionPath = Join-Path $BuildDir 'app-version.txt'
[IO.File]::WriteAllText($versionPath, $versionText, [Text.UTF8Encoding]::new($false))
$pyArguments = @(
    '-m', 'PyInstaller', '--noconfirm', '--clean', '--noupx', '--windowed', '--onedir',
    '--name', 'CivVLobbyNotes', '--paths', $root, '--icon', (Join-Path $PSScriptRoot 'lobby.ico'),
    '--version-file', $versionPath,
    '--add-data', "$(Join-Path $PSScriptRoot 'lobby.ico');.",
    '--workpath', (Join-Path $BuildDir 'cache'), '--distpath', (Join-Path $BuildDir 'bundle'),
    '--specpath', $BuildDir
)
foreach ($asset in $assets) {
    $relativeDir = $asset.DirectoryName.Substring($root.Length + 1)
    $pyArguments += @('--add-data', "$($asset.FullName);$relativeDir")
}
$pyArguments += (Join-Path $PSScriptRoot 'launch.py')
& $Python @pyArguments
if ($LASTEXITCODE -ne 0) { throw "PyInstaller exited with $LASTEXITCODE" }

$bundle = Join-Path $BuildDir 'bundle\CivVLobbyNotes'
$csc = Join-Path $env:WINDIR 'Microsoft.NET\Framework64\v4.0.30319\csc.exe'
$watcher = Join-Path $bundle 'CivVLobbyWatcher.exe'
$watcherVersion = Join-Path $BuildDir 'watcher-version.cs'
[IO.File]::WriteAllText($watcherVersion, ('[assembly: System.Reflection.AssemblyVersion("{0}.0")]' -f $Version))
& $csc '/nologo' '/target:winexe' '/platform:x64' '/optimize+' "/out:$watcher" "/win32icon:$(Join-Path $PSScriptRoot 'lobby.ico')" $watcherVersion (Join-Path $PSScriptRoot 'CivVLobbyWatcher.cs')
if ($LASTEXITCODE -ne 0) { throw "Game watcher compilation exited with $LASTEXITCODE" }
$licenses = (New-Item -ItemType Directory -Force -Path (Join-Path $bundle 'licenses')).FullName
Copy-Item -LiteralPath (Join-Path $root 'LICENSE') -Destination (Join-Path $licenses 'CivVLobbyNotes.txt')
$runtimeLicense = & $Python -c "import sys; from pathlib import Path; print(Path(sys.base_prefix) / 'LICENSE.txt')"
$loaderLicense = & $Python -c "from importlib.metadata import distribution; d = distribution('PyInstaller'); print(next(d.locate_file(f) for f in d.files if f.name == 'COPYING.txt'))"
Copy-Item -LiteralPath $runtimeLicense -Destination (Join-Path $licenses 'Python.txt')
Copy-Item -LiteralPath $loaderLicense -Destination (Join-Path $licenses 'PyInstaller.txt')
& $Iscc '/Qp' "/DBundle=$bundle" "/DAppVersion=$Version" "/O$OutputDir" (Join-Path $PSScriptRoot 'installer.iss')
if ($LASTEXITCODE -ne 0) { throw "Inno Setup exited with $LASTEXITCODE" }
Get-Item -LiteralPath (Join-Path $OutputDir 'CivVLobbyNotes-Setup.exe')
