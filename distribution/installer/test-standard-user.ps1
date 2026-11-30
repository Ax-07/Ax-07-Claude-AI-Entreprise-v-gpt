param([string]$Stage,[string]$ExpectedSid)
$ErrorActionPreference = 'Stop'
try {
 $id = [Security.Principal.WindowsIdentity]::GetCurrent()
 $principal = [Security.Principal.WindowsPrincipal]::new($id)
 if ($id.User.Value -ne $ExpectedSid -or $principal.IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)) { throw 'Not expected standard user' }
 $local = [Environment]::GetFolderPath([Environment+SpecialFolder]::LocalApplicationData)
 $desktop = [Environment]::GetFolderPath([Environment+SpecialFolder]::DesktopDirectory)
 $programs = [Environment]::GetFolderPath([Environment+SpecialFolder]::Programs)
 if (-not $local -or -not $desktop -or -not $programs) { throw 'Profile folders missing' }
 $env:LOCALAPPDATA = $local
 $env:APPDATA = [Environment]::GetFolderPath([Environment+SpecialFolder]::ApplicationData)
 $env:USERPROFILE = [Environment]::GetFolderPath([Environment+SpecialFolder]::UserProfile)
 $env:OPENAI_API_KEY = 'fixture-not-used'
 $env:ANTHROPIC_API_KEY = 'fixture-not-used'
 $app = Join-Path $local 'Programs\Command HQ Développement'
 $data = Join-Path $local 'CommandHQ-Development'
 $setup = Join-Path $Stage 'CommandHQ-Development-Setup.exe'
 $expected = Get-Content -LiteralPath (Join-Path $Stage 'build-manifest.json') -Raw | ConvertFrom-Json
 $sm = Get-Content -LiteralPath (Join-Path $Stage 'installer-manifest.json') -Raw | ConvertFrom-Json
 if ((Get-FileHash -LiteralPath $setup).Hash.ToLowerInvariant() -ne $sm.installer.sha256) { throw 'Setup hash mismatch' }
 $lnk1 = Join-Path $programs 'Command HQ Development.lnk'
 $lnk2 = Join-Path $desktop 'Command HQ Development.lnk'
 $reg = 'Software\Microsoft\Windows\CurrentVersion\Uninstall\{A42A7C74-24D4-45DC-9A92-754D08C82B16}_is1'
 $checks = [ordered]@{}
 function Invoke-Setup([string]$File,[string[]]$Arguments,[bool]$Success=$true) {
  $p = Start-Process -FilePath $File -ArgumentList $Arguments -PassThru
  if (-not $p.WaitForExit(120000)) { $p.Kill(); throw 'Installer timeout' }
  if ($Success -and $p.ExitCode -ne 0) { throw "Installer exit $($p.ExitCode)" }
  if (-not $Success -and $p.ExitCode -eq 0) { throw 'Forbidden install succeeded' }
 }
 function Install-App([string]$Name) {
  $log = Join-Path $Stage "$Name.log"
  Invoke-Setup $setup @('/VERYSILENT','/SUPPRESSMSGBOXES','/NORESTART','/LANG=english','/TASKS=desktopicon',('/LOG="' + $log + '"'))
 }
 function Assert-Installed {
  $exe = Join-Path $app 'CommandHQ-Development.exe'
  foreach ($f in $expected.files) {
   $p = Join-Path $app $f.path
   if (-not (Test-Path -LiteralPath $p -PathType Leaf)) { throw "Missing file $($f.path)" }
   if ((Get-FileHash -LiteralPath $p).Hash.ToLowerInvariant() -ne $f.sha256) { throw "Wrong hash $($f.path)" }
  }
  foreach ($n in @('build-manifest.json','build-sbom.cdx.json')) {
   if ((Get-FileHash -LiteralPath (Join-Path $app "distribution-provenance\$n")).Hash -ne (Get-FileHash -LiteralPath (Join-Path $Stage $n)).Hash) { throw 'Wrong provenance' }
  }
  $shell = New-Object -ComObject WScript.Shell
  foreach ($l in @($lnk1,$lnk2)) {
   if (-not (Test-Path -LiteralPath $l -PathType Leaf)) { throw 'Shortcut missing' }
   $s = $shell.CreateShortcut($l)
   if ($s.TargetPath -ne $exe -or $s.WorkingDirectory -ne $app) { throw 'Wrong shortcut' }
  }
  if (-not (Test-Path -LiteralPath ("HKCU:\" + $reg))) { throw 'HKCU uninstall key missing' }
  if (Test-Path -LiteralPath ("HKLM:\" + $reg)) { throw 'HKLM uninstall key present' }
  & $exe --self-test
  if ($LASTEXITCODE -ne 0) { throw 'Installed self-test failed' }
 }
 function Uninstall-App([string]$Name) {
  $u = @(Get-ChildItem -LiteralPath $app -Filter 'unins*.exe' -File)
  if ($u.Count -ne 1) { throw 'Uninstaller missing or ambiguous' }
  Invoke-Setup $u[0].FullName @('/VERYSILENT','/SUPPRESSMSGBOXES','/NORESTART',('/LOG="' + (Join-Path $Stage "$Name.log") + '"'))
  if ((Test-Path -LiteralPath (Join-Path $app 'CommandHQ-Development.exe')) -or (Test-Path -LiteralPath $lnk1) -or (Test-Path -LiteralPath $lnk2) -or (Test-Path -LiteralPath ("HKCU:\"+$reg))) { throw 'Uninstall incomplete' }
 }
 function Assert-Data([hashtable]$Hashes) {
  foreach ($rel in $Hashes.Keys) {
   if ((Get-FileHash -LiteralPath (Join-Path $data $rel)).Hash -ne $Hashes[$rel]) { throw "Data changed: $rel" }
  }
 }
 if ((Test-Path -LiteralPath $app) -or (Test-Path -LiteralPath $data)) { throw 'Profile not fresh' }
 Install-App 'install-first'
 Assert-Installed
 $checks.install_standard_user_unicode = $true
 $checks.shortcuts_and_hkcu = $true
 $fixture = Join-Path $data 'data\workspace\preuve-é.txt'
 New-Item -ItemType Directory -Path (Split-Path -Parent $fixture) -Force | Out-Null
 [IO.File]::WriteAllText($fixture,'Fictional test data only')
 $hashes = @{}
 foreach ($rel in @('data\studio.db','data\studio.db.development.sha256','data\workspace\preuve-é.txt')) {
  $hashes[$rel] = (Get-FileHash -LiteralPath (Join-Path $data $rel)).Hash
 }
 Uninstall-App 'uninstall-first'
 Assert-Data $hashes
 $checks.uninstall_preserves_data = $true
 Invoke-Setup $setup @('/VERYSILENT','/SUPPRESSMSGBOXES','/NORESTART','/LANG=english',('/DIR="' + $data + '"')) $false
 Assert-Data $hashes
 if (Test-Path -LiteralPath (Join-Path $data 'CommandHQ-Development.exe')) { throw 'Program in data dir' }
 $checks.refuses_data_directory = $true
 Install-App 'install-again'
 Assert-Installed
 Assert-Data $hashes
 $checks.reinstall_preserves_data = $true
 Uninstall-App 'uninstall-again'
 Assert-Data $hashes
 $checks.second_uninstall_preserves_data = $true
 [ordered]@{kind='development-installer-standard-user-test';commit=$expected.commit;standard_user=$true;checks=$checks;installed_files_verified=@($expected.files).Count;data_files_verified=$hashes.Count;production_approved=$false} | ConvertTo-Json -Depth 5 | Set-Content -LiteralPath (Join-Path $Stage 'installer-test-report.json') -Encoding utf8
 Write-Output 'COMMANDHQ INSTALLER STANDARD USER OK'
} catch {
 $_ | Out-String | Set-Content -LiteralPath (Join-Path $Stage 'installer-error.txt') -Encoding utf8
 exit 1
}
