# Builds the Android app and signs it with your own key. Run it from the project folder:
#   powershell -ExecutionPolicy Bypass -File android\release.ps1
# The first time, it makes the key and asks you to choose a password. The password is typed into
# Java's own tools, and is never saved or passed on.
param([string]$Key = "$HOME\PoliticianStatTracker-key.jks")

$ErrorActionPreference = "Stop"
$root = Split-Path $PSScriptRoot
$alias = "politicianstattracker"

function Assert-Success([string]$step) {
    if ($LASTEXITCODE -ne 0) { throw "$step did not finish, so there is no release file." }
}

# Java 17 or 21, which Android's tools need
$java = @($env:JAVA_HOME) + @(Get-ChildItem "$env:ProgramFiles\Eclipse Adoptium", "$env:ProgramFiles\Java" `
    -Directory -ErrorAction SilentlyContinue | ForEach-Object FullName) | Where-Object {
    $_ -and (Test-Path "$_\bin\keytool.exe") -and (Test-Path "$_\release") -and
    ((Get-Content "$_\release") -match '^JAVA_VERSION="(17|21)\.')
} | Select-Object -First 1
if (-not $java) { throw "Java 17 or 21 was not found. Set JAVA_HOME to its folder." }
$env:JAVA_HOME = $java

$line = Get-Content "$PSScriptRoot\local.properties" | Where-Object { $_ -match '^sdk\.dir=' }
$sdk = ($line -replace '^sdk\.dir=', '') -replace '\\(.)', '$1'
$tools = Get-ChildItem "$sdk\build-tools" -Directory | Sort-Object { [version]($_.Name -replace '-.*') } |
    Select-Object -Last 1
$version = [regex]::Match((Get-Content -Raw "$root\src\politician_stat_tracker\__init__.py"),
    '__version__ = "([\d.]+)"').Groups[1].Value

if ([IO.Path]::GetFullPath($Key).StartsWith([IO.Path]::GetFullPath($root) + "\")) {
    throw "Keep the key outside the project folder, so that it cannot end up on GitHub."
}

Write-Host "Building version $version..."
Push-Location $PSScriptRoot
try {
    & .\gradlew.bat :app:assembleRelease --console=plain -q
    Assert-Success "The build"
} finally { Pop-Location }

if (-not (Test-Path $Key)) {
    Write-Host "`nMaking your signing key: $Key"
    Write-Host "Choose a password and keep it safe. Nothing shows while you type it.`n"
    & "$java\bin\keytool.exe" -genkeypair -keystore $Key -alias $alias -keyalg RSA -keysize 4096 `
        -validity 10000 -dname "CN=Politician Stat Tracker"
    Assert-Success "Making the key"
    Write-Host "`nBack up this file and its password in two places. Without them you cannot update the app."
}

New-Item -ItemType Directory -Force "$root\dist" | Out-Null
$result = "$root\dist\PoliticianStatTracker-$version.apk"
Write-Host "`nSigning. Type the key's password when asked."
& "$($tools.FullName)\apksigner.bat" sign --ks $Key --ks-key-alias $alias --v4-signing-enabled false `
    --out $result "$PSScriptRoot\app\build\outputs\apk\release\app-release-unsigned.apk"
Assert-Success "Signing"
& "$($tools.FullName)\apksigner.bat" verify $result
Assert-Success "Checking the signature"
Write-Host "`nDone: $result"
