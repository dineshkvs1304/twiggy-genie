[CmdletBinding()]
param(
    [string]$Destination = 'D:\Projects\twiggy-genie-25d',
    [ValidatePattern('^[0-9a-f]{40}$')][string]$Revision,
    [switch]$NoEditor
)

$ErrorActionPreference = 'Stop'
if (Test-Path -LiteralPath $Destination) {
    throw "Destination already exists. Choose another -Destination to preserve your files."
}
$null = Get-Command git -ErrorAction Stop
$repository = 'https://github.com/dineshkvs1304/twiggy-genie.git'
git clone --branch main -- $repository $Destination
if ($LASTEXITCODE -ne 0) { throw 'Clone failed. The previous project was not modified.' }
if ($Revision) {
    git -C $Destination switch -c local-review $Revision
    if ($LASTEXITCODE -ne 0) { throw 'Could not check out the requested revision.' }
}
Push-Location -LiteralPath $Destination
try {
    git log -1 --oneline
    if ($LASTEXITCODE -ne 0) { throw 'Could not verify checkout.' }
    foreach ($file in 'backend/app/genie.py', 'frontend/index.html', 'data/raw/intents.json') {
        if (-not (Test-Path -LiteralPath $file -PathType Leaf)) { throw "Missing $file" }
    }
    Write-Output "Fresh copy in $Destination. Your original files and private configuration were left untouched."
    if (-not $NoEditor) {
        if (Get-Command code -ErrorAction SilentlyContinue) { code --new-window . }
        else { Write-Output 'Use File > Open Folder in VS Code to open this folder.' }
    }
} finally {
    Pop-Location
}
