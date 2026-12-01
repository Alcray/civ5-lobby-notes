[CmdletBinding()]
param([string]$GamePath, [string]$UserPath, [switch]$Uninstall)
$ErrorActionPreference = 'Stop'
[Console]::OutputEncoding = [Text.UTF8Encoding]::new($false)

function Find-Game {
    $steam = (Get-ItemProperty 'HKCU:\Software\Valve\Steam' -ErrorAction SilentlyContinue).SteamPath
    if (!$steam) { $steam = Join-Path ${env:ProgramFiles(x86)} 'Steam' }
    $libraries = @($steam)
    $catalog = Join-Path $steam 'steamapps\libraryfolders.vdf'
    if ([IO.File]::Exists($catalog)) {
        foreach ($entry in [regex]::Matches([IO.File]::ReadAllText($catalog), '(?m)"path"\s+"([^"]+)"')) {
            $libraries += $entry.Groups[1].Value.Replace('\\', '\')
        }
    }
    foreach ($library in $libraries | Select-Object -Unique) {
        $manifest = Join-Path $library 'steamapps\appmanifest_8930.acf'
        if ([IO.File]::Exists($manifest)) {
            $m = [regex]::Match([IO.File]::ReadAllText($manifest), '"installdir"\s+"([^"]+)"')
            if ($m.Success) {
                $candidate = Join-Path (Join-Path $library 'steamapps\common') $m.Groups[1].Value
                if ([IO.File]::Exists((Join-Path $candidate 'CivilizationV.exe'))) { return $candidate }
            }
        }
    }
    throw 'Не найдена Steam-версия Civilization V. Выберите папку с CivilizationV.exe.'
}

# Latin-1 is a byte-preserving mapping. Only ASCII substrings in a stock file
# are touched, preserving the BOM, original encoding and all modded content.
$bytes = [Text.Encoding]::GetEncoding(28591)
$changes = New-Object System.Collections.ArrayList
function Plan-File([string]$path, [AllowNull()][object]$content, [AllowNull()][object]$expected) {
    if ($PSBoundParameters.ContainsKey('expected')) { $before = $expected; $present = $null -ne $before }
    else {
        $present = [IO.File]::Exists($path)
        $before = if ($present) { $bytes.GetString([IO.File]::ReadAllBytes($path)) }
    }
    if (!$present -and $null -eq $content) { return }
    if ($present -and $null -ne $content -and $before -ceq $content) { return }
    [void]$changes.Add([PSCustomObject]@{Path=$path; Before=$before; After=$content})
}

function Plan-Layout([string]$path, [string]$id) {
    $original = $bytes.GetString([IO.File]::ReadAllBytes($path))
    $element = '<!-- Civ5LedgerBridge v1 --><LuaContext FileName="Assets/UI/Civ5LedgerBridge" ID="' + $id + '"/>'
    $snippet = $element + "`r`n"
    if ($original.Contains('Civ5LedgerBridge') -and !$original.Contains($element)) {
        throw "Изменён фрагмент оверлея в $path"
    }
    if ($Uninstall) {
        $changed = [regex]::Replace($original, [regex]::Escape($element) + '(?:\r\n|\n)?', '')
    } elseif ($original.Contains($element)) {
        return
    } else {
        $end = [regex]::Match($original, '(?i)</Context\s*>\s*\z')
        if (!$end.Success) { throw "Не распознан интерфейс Civ V в $path" }
        $changed = $original.Insert($end.Index, $snippet)
    }
    Plan-File $path $changed $original
}

function Plan-Config([string]$path) {
    # Civ V can rewrite config.ini and remove custom comments. Keep ownership
    # in a separate, per-profile file and restore only the flag we changed.
    $state = Join-Path ([IO.Path]::GetDirectoryName($path)) 'Civ5LedgerBridge.logging'
    $flag = 'Civ5LedgerBridge v1 set LoggingEnabled from 0 to 1.'
    $owned = [IO.File]::Exists($state)
    if ($owned -and $bytes.GetString([IO.File]::ReadAllBytes($state)) -cne $flag) {
        throw "Неизвестное содержимое $state"
    }
    if (![IO.File]::Exists($path)) {
        if ($Uninstall) { Plan-File $state $null; return }
        throw 'Не найден config.ini. Запустите Civilization V один раз или выберите папку профиля игры.'
    }
    $original = $bytes.GetString([IO.File]::ReadAllBytes($path))
    $pattern = '(?im)^([ \t]*LoggingEnabled[ \t]*=[ \t]*)([01])(?=[ \t]*(?:;[^\r\n]*)?\r?$)'
    $matchesFound = [regex]::Matches($original, $pattern)
    if ($Uninstall -and !$owned) { return }
    if ($matchesFound.Count -ne 1) {
        throw 'Не удалось однозначно определить LoggingEnabled в config.ini.'
    }
    if ($Uninstall) {
        $value = '0'
    } elseif ($matchesFound[0].Groups[2].Value -eq '0') {
        Plan-File $state $flag
        $value = '1'
    } else { return }
    $valuePosition = $matchesFound[0].Groups[2].Index
    $changed = $original.Remove($valuePosition, 1).Insert($valuePosition, $value)
    Plan-File $path $changed $original
    if ($Uninstall) { Plan-File $state $null }
}

function Get-BytesHash([byte[]]$data) {
    $sha = [Security.Cryptography.SHA256]::Create()
    try { return [BitConverter]::ToString($sha.ComputeHash($data)).Replace('-', '') }
    finally { $sha.Dispose() }
}

function Plan-Payload([string]$ui) {
    $names = @('Civ5LedgerBridge.xml', 'Civ5LedgerBridge.lua')
    $manifest = Join-Path $ui 'Civ5LedgerBridge.files'
    $owned = @{}
    $initialManifest = $null
    if ([IO.File]::Exists($manifest)) {
        $initialManifest = $bytes.GetString([IO.File]::ReadAllBytes($manifest))
        $lines = $initialManifest.TrimEnd("`r", "`n") -split '\r?\n'
        if ($lines.Count -ne 3 -or $lines[0] -cne 'Civ5LedgerBridge files v1') {
            throw "Неизвестный формат $manifest"
        }
        foreach ($line in $lines[1..2]) {
            $fields = $line.Split(' ')
            if ($fields.Count -lt 2 -or $fields.Count -gt 3 -or $fields[0] -cnotin $names -or $owned.ContainsKey($fields[0])) {
                throw "Повреждён список файлов в $manifest"
            }
            $hashes = @($fields[1..($fields.Count-1)])
            if (@($hashes | Where-Object { $_ -cnotmatch '^[0-9A-F]{64}$' }).Count -gt 0) { throw "Повреждён SHA-256 в $manifest" }
            $owned[$fields[0]] = $hashes
        }
    }
    $nextManifest = @('Civ5LedgerBridge files v1')
    $payload = @{}
    $installed = @{}
    foreach ($name in $names) {
        $destination = Join-Path $ui $name
        $installedHash = $null
        if ([IO.File]::Exists($destination)) {
            $data = [IO.File]::ReadAllBytes($destination)
            $installedHash = Get-BytesHash $data
            $installed[$name] = $bytes.GetString($data)
            if (!$owned.ContainsKey($name) -or $installedHash -cnotin $owned[$name]) {
                throw "Файл $destination был изменён отдельно от оверлея. Сохраните его в другой папке и повторите настройку."
            }
        }
        if (!$Uninstall) {
            $source = Join-Path $PSScriptRoot $name
            $data = [IO.File]::ReadAllBytes($source)
            $newHash = Get-BytesHash $data
            $payload[$name] = $bytes.GetString($data)
            $line = "$name $newHash"
            # Write the manifest first. A restart during an upgrade can then
            # validate and finish replacing either the old or the new resource.
            if ($installedHash -and $installedHash -cne $newHash) { $line += " $installedHash" }
            elseif ($owned.ContainsKey($name) -and $owned[$name].Count -eq 2 -and $owned[$name][0] -ceq $newHash) {
                $line += ' ' + $owned[$name][1]
            }
            $nextManifest += $line
        }
    }
    if (!$Uninstall) { Plan-File $manifest (($nextManifest -join "`n") + "`n") $initialManifest }
    foreach ($name in $names) { Plan-File (Join-Path $ui $name) $payload[$name] $installed[$name] }
    if ($Uninstall) { Plan-File $manifest $null $initialManifest }
}

function Apply-Changes {
    $completed = New-Object System.Collections.ArrayList
    try {
        foreach ($file in $changes) {
            $present = [IO.File]::Exists($file.Path)
            $current = if ($present) { $bytes.GetString([IO.File]::ReadAllBytes($file.Path)) }
            if ($present -ne ($null -ne $file.Before) -or ($present -and $current -cne $file.Before)) {
                throw "Файл изменился во время настройки: $($file.Path)"
            }
            $temporary = $file.Path + '.' + [guid]::NewGuid().ToString('N') + '.tmp'
            $backup = $file.Path + '.' + [guid]::NewGuid().ToString('N') + '.bak'
            try {
                if ($null -eq $file.After) { [IO.File]::Move($file.Path, $backup) }
                else {
                    [IO.File]::WriteAllBytes($temporary, $bytes.GetBytes([string]$file.After))
                    if ($present) { [IO.File]::Replace($temporary, $file.Path, $backup, $true) }
                    else { [IO.File]::Move($temporary, $file.Path) }
                }
                [void]$completed.Add([PSCustomObject]@{Path=$file.Path; Backup=$backup; Existed=$present})
            } finally {
                if ([IO.File]::Exists($temporary)) { [IO.File]::Delete($temporary) }
            }
        }
    } catch {
        for ($i=$completed.Count-1; $i -ge 0; $i--) {
            $done = $completed[$i]
            if ([IO.File]::Exists($done.Path)) { [IO.File]::Delete($done.Path) }
            if ($done.Existed) { [IO.File]::Move($done.Backup, $done.Path) }
        }
        throw
    }
    foreach ($done in $completed) {
        if ([IO.File]::Exists($done.Backup)) { [IO.File]::Delete($done.Backup) }
    }
}

$mutex = [Threading.Mutex]::new($false, 'Local\Civ5LedgerInstallBridge')
$locked = $false
$result = 0
try {
    try { $locked = $mutex.WaitOne(0) } catch [Threading.AbandonedMutexException] { $locked = $true }
    if (!$locked) { throw 'Настройка интеграции уже выполняется.' }
    if (!$GamePath) { $GamePath = Find-Game }
    if (!$UserPath) { $UserPath = Join-Path ([Environment]::GetFolderPath('MyDocuments')) "My Games\Sid Meier's Civilization 5" }
    $GamePath = (Get-Item -LiteralPath $GamePath).FullName
    $ui = Join-Path $GamePath 'Assets\UI'
    if (![IO.File]::Exists((Join-Path $GamePath 'CivilizationV.exe'))) { throw 'Выберите папку с CivilizationV.exe.' }
    foreach ($process in Get-Process -Name CivilizationV,CivilizationV_DX11,CivilizationV_Tablet,CivilizationV_Vulkan -ErrorAction SilentlyContinue) {
        if (!$process.Path -or [IO.Path]::GetDirectoryName($process.Path) -ieq $GamePath) {
            throw 'Закройте Civilization V и повторите настройку интеграции.'
        }
    }
    Plan-Payload $ui
    Plan-Layout (Join-Path $ui 'FrontEnd\Multiplayer\StagingRoom.xml') 'LedgerLobby'
    Plan-Layout (Join-Path $ui 'InGame\InGame.xml') 'LedgerGame'
    foreach ($dlc in @('Expansion','Expansion2')) {
        $screen = Join-Path $GamePath "Assets\DLC\$dlc\UI\InGame\InGame.xml"
        if ([IO.File]::Exists($screen)) { Plan-Layout $screen 'LedgerGame' }
    }
    Plan-Config (Join-Path $UserPath 'config.ini')
    Apply-Changes
    if ($Uninstall) { Write-Output 'Интеграция отключена.' }
    else { Write-Output "Интеграция включена. Журнал: $(Join-Path $UserPath 'Logs\Lua.log')" }
} catch {
    Write-Output $_.Exception.Message
    $result = 1
} finally {
    if ($locked) { $mutex.ReleaseMutex() }
    $mutex.Dispose()
}
exit $result
