param(
    [string]$ProjectRoot = (Resolve-Path (Join-Path $PSScriptRoot "..")),
    [string]$MemoryConfig = "config/classifier_memory_paths.yaml"
)

$ErrorActionPreference = "Stop"

$projectPath = [System.IO.Path]::GetFullPath($ProjectRoot)
$configPath = [System.IO.Path]::GetFullPath((Join-Path $projectPath $MemoryConfig))
$outputDirectory = Join-Path $projectPath "data\okf"
$outputDirectoryPath = [System.IO.Path]::GetFullPath($outputDirectory).TrimEnd('\')

if (-not (Test-Path -LiteralPath $configPath -PathType Leaf)) {
    throw "Die Konfiguration wurde nicht gefunden: $configPath"
}

$memoryPaths = @(
    Select-String -Path $configPath -Pattern '^[^#].*:\s*"([^"]*/Memory)"\s*$' |
        ForEach-Object { $_.Matches[0].Groups[1].Value }
)

# Zusätzlich werden Memory/okf-Paare direkt unterhalb des Projektverzeichnisses gefunden.
$memoryPaths += Get-ChildItem -LiteralPath $projectPath -Recurse -Directory -Filter "Memory" -ErrorAction SilentlyContinue |
    ForEach-Object { $_.FullName }

$okfDirectories = foreach ($memoryPath in ($memoryPaths | Sort-Object -Unique)) {
    $memoryDirectory = [System.IO.DirectoryInfo]$memoryPath
    if ($memoryDirectory.Name -ne "Memory" -or -not $memoryDirectory.Exists) {
        continue
    }

    $okfDirectory = Join-Path $memoryDirectory.Parent.FullName "okf"
    $resolvedOkfDirectory = [System.IO.Path]::GetFullPath($okfDirectory).TrimEnd('\')
    if ($resolvedOkfDirectory -eq $outputDirectoryPath) {
        continue
    }
    if (Test-Path -LiteralPath $resolvedOkfDirectory -PathType Container) {
        $resolvedOkfDirectory
    }
}

$okfDirectories = @($okfDirectories | Sort-Object -Unique)
if ($okfDirectories.Count -eq 0) {
    Write-Warning "Keine OKF-Ordner parallel zu einem Memory-Ordner gefunden."
    exit 0
}

$pythonCommand = Get-Command "python" -ErrorAction Stop
$pythonExecutable = $pythonCommand.Source
$referenceAgentExecutable = $pythonExecutable
$referenceAgentArguments = @(
    "-c",
    "from reference_agent.cli import main; raise SystemExit(main())"
)

# Nur die Moduldatei prüfen. Ein vollständiger Import kann bereits vor der
# Installation mit einem langen Python-Traceback abbrechen.
& $pythonExecutable -c "import importlib.util, sys; sys.exit(0 if importlib.util.find_spec('reference_agent') else 1)"
$referenceAgentModuleAvailable = ($LASTEXITCODE -eq 0)

if (-not $referenceAgentModuleAvailable) {
    Write-Host "reference-agent wird aus GitHub installiert ..."
    & $pythonExecutable -m pip install "git+https://github.com/open-knowledge-format/open-knowledge-format.git"
    if ($LASTEXITCODE -ne 0) {
        throw "Die Installation von reference-agent ist fehlgeschlagen."
    }
    & $pythonExecutable -c "import importlib.util, sys; sys.exit(0 if importlib.util.find_spec('reference_agent') else 1)"
    $referenceAgentModuleAvailable = ($LASTEXITCODE -eq 0)
}

if (-not $referenceAgentModuleAvailable) {
    throw "Der Befehl reference-agent ist nach der Installation nicht verfügbar."
}

New-Item -ItemType Directory -Path $outputDirectory -Force | Out-Null

$createdFiles = @()
foreach ($okfDirectory in $okfDirectories) {
    $bundleName = Split-Path -Leaf $okfDirectory
    $parentName = Split-Path (Split-Path $okfDirectory -Parent) -Leaf
    $safeName = "$parentName-$bundleName" -replace '[^\p{L}\p{Nd}._-]', "_"
    $outputFile = Join-Path $outputDirectory "$safeName.html"

    Write-Host "Visualisiere: $okfDirectory"
    & $referenceAgentExecutable @referenceAgentArguments visualize --bundle $okfDirectory --out $outputFile --name $parentName
    if ($LASTEXITCODE -ne 0) {
        Write-Warning "Visualisierung fehlgeschlagen: $okfDirectory"
        continue
    }
    $createdFiles += $outputFile
}

Write-Host ""
Write-Host ("Fertig. Erzeugte HTML-Seiten: {0}" -f $createdFiles.Count)
$createdFiles | ForEach-Object { Write-Host "  $_" }
