param([Parameter(Mandatory=$true)][string]$Commit,[string]$RecipeCommit=$Commit,[string]$InputArchiveSha256='')
$ErrorActionPreference = 'Stop'
if ($Commit -notmatch '^[0-9a-f]{40} { throw 'Expected full commit' }
$repo = (Resolve-Path (Join-Path $PSScriptRoot '..\..')).Path
$checkout = (& git -C $repo rev-parse HEAD).Trim()
if ($LASTEXITCODE -ne 0 -or $checkout -ne $RecipeCommit) { throw 'Wrong installer source checkout' }
if ($RecipeCommit -ne $Commit -and $InputArchiveSha256 -notmatch '^[0-9a-f]{64}
$out = Join-Path $repo 'dist-installer'
$manifest = Join-Path $dist 'build-manifest.json'
$sbom = Join-Path $dist 'build-sbom.cdx.json'
$inputManifest = Get-Content -LiteralPath $manifest -Raw | ConvertFrom-Json
if ($inputManifest.commit -ne $Commit) { throw 'Wrong build commit' }
if (Test-Path -LiteralPath $out) { throw 'Installer output already exists' }
New-Item -ItemType Directory -Path $out | Out-Null
$compiler = Join-Path ([Environment]::GetEnvironmentVariable('ProgramFiles(x86)')) 'Inno Setup 6\ISCC.exe'
if (-not (Test-Path -LiteralPath $compiler -PathType Leaf)) { throw 'Runner compiler missing; no automatic download' }
# ISCC 6 help does not load the compiler engine. Capture the actual
# compilation banner and fail closed before any execution or artifact upload.
$sig = Get-AuthenticodeSignature -LiteralPath $compiler
$compileOutput = & $compiler (Join-Path $PSScriptRoot 'commandhq-development.iss') 2>&1
$code = $LASTEXITCODE
$banner = $compileOutput | Out-String
Write-Output $banner
if ($code -ne 0) { throw "Inno compilation failed ($code)" }
if ($banner -notmatch '(?im)^\s*Compiler engine version:\s*(?:Inno Setup\s+)?(6\.7\.1)(?![\d.])') {
 throw 'Compilation did not attest reviewed Inno Setup 6.7.1; no execution or upload'
}
$version = '6.7.1'
$setup = Join-Path $out 'CommandHQ-Development-Setup.exe'
Copy-Item -LiteralPath $manifest -Destination $out
Copy-Item -LiteralPath $sbom -Destination $out
$record = [ordered]@{
 kind='development-not-for-production'; commit=$Commit; recipe_commit=$RecipeCommit; input_archive_sha256=$InputArchiveSha256
 compiler=@{name='Inno Setup';version=$version;sha256=(Get-FileHash -LiteralPath $compiler).Hash.ToLowerInvariant();authenticode=[string]$sig.Status}
 installer=@{path='CommandHQ-Development-Setup.exe';size=(Get-Item -LiteralPath $setup).Length;sha256=(Get-FileHash -LiteralPath $setup).Hash.ToLowerInvariant()}
 input_manifest_sha256=(Get-FileHash -LiteralPath $manifest).Hash.ToLowerInvariant()
 input_sbom_sha256=(Get-FileHash -LiteralPath $sbom).Hash.ToLowerInvariant()
 production_approved=$false
}
$record | ConvertTo-Json -Depth 6 | Set-Content -LiteralPath (Join-Path $out 'installer-manifest.json') -Encoding utf8
Write-Output "COMMANDHQ INNO SETUP BUILD OK $version"
 -or $RecipeCommit -notmatch '^[0-9a-f]{40} { throw 'Expected full commit' }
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
# ISCC 6 help does not load the compiler engine. Capture the actual
# compilation banner and fail closed before any execution or artifact upload.
$sig = Get-AuthenticodeSignature -LiteralPath $compiler
$compileOutput = & $compiler (Join-Path $PSScriptRoot 'commandhq-development.iss') 2>&1
$code = $LASTEXITCODE
$banner = $compileOutput | Out-String
Write-Output $banner
if ($code -ne 0) { throw "Inno compilation failed ($code)" }
if ($banner -notmatch '(?im)^\s*Compiler engine version:\s*(?:Inno Setup\s+)?(6\.7\.1)(?![\d.])') {
 throw 'Compilation did not attest reviewed Inno Setup 6.7.1; no execution or upload'
}
$version = '6.7.1'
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
) { throw 'Expected full commit' }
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
# ISCC 6 help does not load the compiler engine. Capture the actual
# compilation banner and fail closed before any execution or artifact upload.
$sig = Get-AuthenticodeSignature -LiteralPath $compiler
$compileOutput = & $compiler (Join-Path $PSScriptRoot 'commandhq-development.iss') 2>&1
$code = $LASTEXITCODE
$banner = $compileOutput | Out-String
Write-Output $banner
if ($code -ne 0) { throw "Inno compilation failed ($code)" }
if ($banner -notmatch '(?im)^\s*Compiler engine version:\s*(?:Inno Setup\s+)?(6\.7\.1)(?![\d.])') {
 throw 'Compilation did not attest reviewed Inno Setup 6.7.1; no execution or upload'
}
$version = '6.7.1'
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
) { throw 'Separate payload requires pinned input archive' }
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
# ISCC 6 help does not load the compiler engine. Capture the actual
# compilation banner and fail closed before any execution or artifact upload.
$sig = Get-AuthenticodeSignature -LiteralPath $compiler
$compileOutput = & $compiler (Join-Path $PSScriptRoot 'commandhq-development.iss') 2>&1
$code = $LASTEXITCODE
$banner = $compileOutput | Out-String
Write-Output $banner
if ($code -ne 0) { throw "Inno compilation failed ($code)" }
if ($banner -notmatch '(?im)^\s*Compiler engine version:\s*(?:Inno Setup\s+)?(6\.7\.1)(?![\d.])') {
 throw 'Compilation did not attest reviewed Inno Setup 6.7.1; no execution or upload'
}
$version = '6.7.1'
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
 -or $RecipeCommit -notmatch '^[0-9a-f]{40} { throw 'Expected full commit' }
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
# ISCC 6 help does not load the compiler engine. Capture the actual
# compilation banner and fail closed before any execution or artifact upload.
$sig = Get-AuthenticodeSignature -LiteralPath $compiler
$compileOutput = & $compiler (Join-Path $PSScriptRoot 'commandhq-development.iss') 2>&1
$code = $LASTEXITCODE
$banner = $compileOutput | Out-String
Write-Output $banner
if ($code -ne 0) { throw "Inno compilation failed ($code)" }
if ($banner -notmatch '(?im)^\s*Compiler engine version:\s*(?:Inno Setup\s+)?(6\.7\.1)(?![\d.])') {
 throw 'Compilation did not attest reviewed Inno Setup 6.7.1; no execution or upload'
}
$version = '6.7.1'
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
) { throw 'Expected full commit' }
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
# ISCC 6 help does not load the compiler engine. Capture the actual
# compilation banner and fail closed before any execution or artifact upload.
$sig = Get-AuthenticodeSignature -LiteralPath $compiler
$compileOutput = & $compiler (Join-Path $PSScriptRoot 'commandhq-development.iss') 2>&1
$code = $LASTEXITCODE
$banner = $compileOutput | Out-String
Write-Output $banner
if ($code -ne 0) { throw "Inno compilation failed ($code)" }
if ($banner -notmatch '(?im)^\s*Compiler engine version:\s*(?:Inno Setup\s+)?(6\.7\.1)(?![\d.])') {
 throw 'Compilation did not attest reviewed Inno Setup 6.7.1; no execution or upload'
}
$version = '6.7.1'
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
