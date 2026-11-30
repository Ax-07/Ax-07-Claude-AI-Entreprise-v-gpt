param([Parameter(Mandatory=$true)][string]$Commit)
$ErrorActionPreference = 'Stop'
if ($Commit -notmatch '^[0-9a-f]{40}$') { throw 'Expected full commit' }
$repo = (Resolve-Path (Join-Path $PSScriptRoot '..\..')).Path
$dist = Join-Path $repo 'dist'
$out = Join-Path $repo 'dist-installer'
$manifest = Join-Path $dist 'build-manifest.json'
$sbom = Join-Path $dist 'build-sbom.cdx.json'
$inputManifest = Get-Content -LiteralPath $manifest -Raw | ConvertFrom-Json
if ($inputManifest.commit -ne $Commit) { throw 'Wrong build commit' }
if (Test-Path -LiteralPath $out) { throw 'Installer output already exists' }
New-Item -ItemType Directory -Path $out | Out-Null
$compiler = Join-Path ([Environment]::GetEnvironmentVariable('ProgramFiles(x86)')) 'Inno Setup 6\ISCC.exe'
if (-not (Test-Path -LiteralPath $compiler -PathType Leaf)) { throw 'Runner compiler missing; no automatic download' }
# ISCC.exe may report 0.0.0.0 in PE ProductVersion. Verify the
# compiler's own banner instead; do not broaden the allowed version.
$banner = (& $compiler '/?' 2>&1 | Out-String)
Write-Output $banner
if ($banner -notmatch '(?im)^\s*Compiler engine version:\s*(?:Inno Setup\s+)?(6\.7\.1)(?![\d.])' -and
    $banner -notmatch '(?im)^\s*Inno Setup\s+(6\.7\.1)(?![\d.])') {
 throw 'Compiler banner does not attest reviewed Inno Setup 6.7.1'
}
$version = '6.7.1'
$sig = Get-AuthenticodeSignature -LiteralPath $compiler
& $compiler (Join-Path $PSScriptRoot 'commandhq-development.iss')
if ($LASTEXITCODE -ne 0) { throw 'Inno compilation failed' }
$setup = Join-Path $out 'CommandHQ-Development-Setup.exe'
Copy-Item -LiteralPath $manifest -Destination $out
Copy-Item -LiteralPath $sbom -Destination $out
$record = [ordered]@{
 kind='development-not-for-production'; commit=$Commit
 compiler=@{name='Inno Setup';version=$version;sha256=(Get-FileHash -LiteralPath $compiler).Hash.ToLowerInvariant();authenticode=[string]$sig.Status}
 installer=@{path='CommandHQ-Development-Setup.exe';size=(Get-Item -LiteralPath $setup).Length;sha256=(Get-FileHash -LiteralPath $setup).Hash.ToLowerInvariant()}
 input_manifest_sha256=(Get-FileHash -LiteralPath $manifest).Hash.ToLowerInvariant()
 input_sbom_sha256=(Get-FileHash -LiteralPath $sbom).Hash.ToLowerInvariant()
 production_approved=$false
}
$record | ConvertTo-Json -Depth 6 | Set-Content -LiteralPath (Join-Path $out 'installer-manifest.json') -Encoding utf8
Write-Output "COMMANDHQ INNO SETUP BUILD OK $version"
