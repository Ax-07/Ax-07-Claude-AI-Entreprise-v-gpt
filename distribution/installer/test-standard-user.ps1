param([string]$Stage,[string]$ExpectedSid,[switch]$RequireSetup)
$ErrorActionPreference = 'Stop'
try {
 $id = [Security.Principal.WindowsIdentity]::GetCurrent()
 $principal = [Security.Principal.WindowsPrincipal]::new($id)
 if ($id.User.Value -ne $ExpectedSid -or $principal.IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)) { throw 'Not expected standard user' }
 [ordered]@{standard_user=$true;identity_verified=$true} | ConvertTo-Json | Set-Content -LiteralPath (Join-Path $Stage 'installer-started.json') -Encoding utf8
 function Progress-Step([string]$Step) { Add-Content -LiteralPath (Join-Path $Stage 'installer-progress.txt') -Value $Step -Encoding utf8 }
 Progress-Step 'standard user verified'
 # A fresh Windows user may have a loaded hive but no Desktop/Programs
 # folders yet. GetFolderPath defaults to returning empty for absent folders.
 $profile = [Environment]::GetFolderPath([Environment+SpecialFolder]::UserProfile,[Environment+SpecialFolderOption]::DoNotVerify)
 $registered = (Get-ItemProperty -LiteralPath ("HKLM:\SOFTWARE\Microsoft\Windows NT\CurrentVersion\ProfileList\" + $ExpectedSid) -Name ProfileImagePath).ProfileImagePath
 $registered = [Environment]::ExpandEnvironmentVariables($registered)
 if (-not $profile -or -not $registered -or [IO.Path]::GetFullPath($profile).TrimEnd('\') -ne [IO.Path]::GetFullPath($registered).TrimEnd('\')) { throw 'Profile SID mapping mismatch' }
 if (-not (Test-Path -LiteralPath $profile -PathType Container)) { throw 'Expected profile not loaded' }
 if (-not (Test-Path -LiteralPath ("Registry::HKEY_USERS\" + $ExpectedSid))) { throw 'Expected user hive not loaded' }
 # Start-Process -Credential may inherit the runner's environment even
 # when the target account's registry hive is loaded. Rebuild only the
 # fixture's profile-related environment before shell-folder resolution.
 $prefix = [IO.Path]::GetFullPath($registered).TrimEnd('\') + '\'
 # The parent now requests a native environment from this exact profile.
 # Fail before any registry or filesystem work if that environment is foreign.
 foreach ($variable in @('USERPROFILE','LOCALAPPDATA','APPDATA')) {
  $value = [Environment]::GetEnvironmentVariable($variable)
  if (-not $value) { throw "Native profile environment missing: $variable" }
  $full = [IO.Path]::GetFullPath($value).TrimEnd('\')
  if ($full -ne $prefix.TrimEnd('\') -and -not $full.StartsWith($prefix,[StringComparison]::OrdinalIgnoreCase)) { throw "Native profile environment outside fixture: $variable" }
 }
 Progress-Step 'native fixture environment verified'
 $env:USERPROFILE = $registered
 $env:HOME = $registered
 $env:HOMEDRIVE = [IO.Path]::GetPathRoot($registered).TrimEnd('\')
 $env:HOMEPATH = $registered.Substring($env:HOMEDRIVE.Length)
 $env:LOCALAPPDATA = Join-Path $registered 'AppData\Local'
 $env:APPDATA = Join-Path $registered 'AppData\Roaming'
 $env:TEMP = Join-Path $env:LOCALAPPDATA 'Temp'
 $env:TMP = $env:TEMP
 # Confirm HKCU maps to the fixture hive, using a unique, temporary
 # challenge written only through the SID-addressed registry path.
 $challengeName = 'CommandHQ-CI-' + [Guid]::NewGuid().ToString('N')
 $sidKey = "Registry::HKEY_USERS\$ExpectedSid\Software\$challengeName"
 $cuKey = "HKCU:\Software\$challengeName"
 try {
  New-Item -Path $sidKey -Force | Out-Null
  $challenge = [Guid]::NewGuid().ToString('N')
  New-ItemProperty -LiteralPath $sidKey -Name 'Challenge' -Value $challenge -PropertyType String | Out-Null
  if ((Get-ItemProperty -LiteralPath $cuKey -Name 'Challenge').Challenge -ne $challenge) { throw 'HKCU is not the fixture hive' }
 } finally {
  if (Test-Path -LiteralPath $sidKey) { Remove-Item -LiteralPath $sidKey }
 }
 Progress-Step 'fixture HKCU mapping verified'
 # The CI account has never logged on interactively. Its shell-folder
 # registry values can resolve outside the newly loaded profile. Initialize
 # the four standard folders only in this disposable SID's own hive.
 $folderValues = [ordered]@{
  'Local AppData' = (Join-Path $registered 'AppData\Local')
  'AppData' = (Join-Path $registered 'AppData\Roaming')
  'Desktop' = (Join-Path $registered 'Desktop')
  'Programs' = (Join-Path $registered 'AppData\Roaming\Microsoft\Windows\Start Menu\Programs')
  'Start Menu' = (Join-Path $registered 'AppData\Roaming\Microsoft\Windows\Start Menu')
 }
 foreach ($pair in $folderValues.GetEnumerator()) {
  $candidate = [IO.Path]::GetFullPath($pair.Value)
  if (-not $candidate.StartsWith($prefix,[StringComparison]::OrdinalIgnoreCase)) { throw 'Fixture folder escaped profile' }
  New-Item -ItemType Directory -Path $candidate -Force | Out-Null
 }
 foreach ($subkey in @('User Shell Folders','Shell Folders')) {
  $key = "Registry::HKEY_USERS\$ExpectedSid\Software\Microsoft\Windows\CurrentVersion\Explorer\$subkey"
  New-Item -Path $key -Force | Out-Null
  foreach ($pair in $folderValues.GetEnumerator()) {
   New-ItemProperty -LiteralPath $key -Name $pair.Key -Value $pair.Value -PropertyType String -Force | Out-Null
  }
 }
 New-Item -ItemType Directory -Path $env:TEMP -Force | Out-Null
 Progress-Step 'fixture shell folders initialized'
 # Native known-folder API uses the verified current account and its
 # initialized hive rather than .NET's cached folder resolution.
 Add-Type -TypeDefinition @'
using System;
using System.Runtime.InteropServices;
public static class CommandHQKnownFolder {
 [DllImport("shell32.dll")]
 public static extern int SHGetKnownFolderPath(ref Guid id, uint flags, IntPtr token, out IntPtr path);
 [DllImport("ole32.dll")]
 public static extern void CoTaskMemFree(IntPtr p);
}
'@
 function Resolve-ProfileFolder([string]$Name,[string]$FolderId) {
  $guid = [Guid]$FolderId
  $ptr = [IntPtr]::Zero
  try {
   $hr = [CommandHQKnownFolder]::SHGetKnownFolderPath([ref]$guid,0x4000,[IntPtr]::Zero,[ref]$ptr)
   if ($hr -ne 0 -or $ptr -eq [IntPtr]::Zero) { throw "Known folder resolution failed: $Name ($hr)" }
   $candidate = [IO.Path]::GetFullPath([Runtime.InteropServices.Marshal]::PtrToStringUni($ptr))
  } finally { if ($ptr -ne [IntPtr]::Zero) { [CommandHQKnownFolder]::CoTaskMemFree($ptr) } }
  if (-not $candidate.StartsWith($prefix,[StringComparison]::OrdinalIgnoreCase)) { throw "Known folder outside fixture profile after environment repair: $Name" }
  New-Item -ItemType Directory -Path $candidate -Force | Out-Null
  Progress-Step ("profile folder ready: " + $Name)
  return $candidate
 }
 $local = Resolve-ProfileFolder 'LocalApplicationData' 'F1B32785-6FBA-4FCF-9D55-7B8E7F157091'
 $desktop = Resolve-ProfileFolder 'Desktop' 'B4BFCC3A-DB2C-424C-B029-7FE99A87C641'
 $programs = Resolve-ProfileFolder 'Programs' 'A77F5D77-2E2B-44C3-A6A2-ABA601054A51'
 $roaming = Resolve-ProfileFolder 'RoamingApplicationData' '3EB685DB-65F9-4CF6-A03A-E3EF65729F3D'
 $env:LOCALAPPDATA = $local
 $env:APPDATA = $roaming
 $env:TEMP = Join-Path $local 'Temp'
 $env:TMP = $env:TEMP
 New-Item -ItemType Directory -Path $env:TEMP -Force | Out-Null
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
  Progress-Step ('setup invocation: ' + [IO.Path]::GetFileName($File))
  $p = Start-Process -FilePath $File -ArgumentList $Arguments -PassThru
  if (-not $p.WaitForExit(120000)) { $p.Kill(); throw 'Installer timeout' }
  if ($Success -and $p.ExitCode -ne 0) { throw "Installer exit $($p.ExitCode)" }
  if (-not $Success -and $p.ExitCode -eq 0) { throw 'Forbidden install succeeded' }
  if (-not $Success -and $p.ExitCode -ne 7) { throw "Refusal did not reach path policy: $($p.ExitCode)" }
 }
 function Install-App([string]$Name) {
  $log = Join-Path $Stage "$Name.log"
  Invoke-Setup $setup @('/VERYSILENT','/SUPPRESSMSGBOXES','/NORESTART','/SP-','/LANG=english','/TASKS=desktopicon',('/LOG="' + $log + '"'))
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
 # Use the actual installed executable, in the same standard-user profile.
 # No browser, no provider, no manufactured setup-state.json. Only the
 # already-reviewed redirected CI bootstrap pipe, then authenticated HTTP.
 function Invoke-InstalledSetup([bool]$FirstRun) {
  $step = 'launch'
  $process = $null
  $client = $null
  $handler = $null
  try {
   $info = [Diagnostics.ProcessStartInfo]::new()
   $info.FileName = Join-Path $app 'CommandHQ-Development.exe'
   $info.WorkingDirectory = $app
   $info.UseShellExecute = $false
   $info.CreateNoWindow = $true
   $info.RedirectStandardOutput = $true
   $info.RedirectStandardError = $true
   $info.StandardOutputEncoding = [Text.Encoding]::UTF8
   foreach ($arg in @('--data-dir',$data,'--no-browser','--ci-browser-pipe')) {
    $info.ArgumentList.Add($arg)
   }
   $process = [Diagnostics.Process]::Start($info)
   $stderrDrain = $process.StandardError.ReadToEndAsync()
   $line = $process.StandardOutput.ReadLineAsync()
   if (-not $line.Wait(30000)) { throw 'Bootstrap timeout' }
   $uri = [Uri]$line.Result
   if ($uri.Scheme -ne 'http' -or $uri.Host -ne '127.0.0.1' -or $uri.AbsolutePath -ne '/connect' -or $uri.Query -or $uri.UserInfo -or $uri.Fragment -notmatch '^#[A-Za-z0-9_-]+
  $u = @(Get-ChildItem -LiteralPath $app -Filter 'unins*.exe' -File)
  if ($u.Count -ne 1) { throw 'Uninstaller missing or ambiguous' }
  Invoke-Setup $u[0].FullName @('/VERYSILENT','/SUPPRESSMSGBOXES','/NORESTART',('/LOG="' + (Join-Path $Stage "$Name.log") + '"'))
  # Inno's detached cleanup process can outlive the original uninstaller.
  # Wait for the real removal, never delete residual program files ourselves.
  $deadline = [Diagnostics.Stopwatch]::StartNew()
  while ((Test-Path -LiteralPath $app) -or (Test-Path -LiteralPath $lnk1) -or (Test-Path -LiteralPath $lnk2) -or (Test-Path -LiteralPath ("HKCU:\"+$reg))) {
   if ($deadline.Elapsed.TotalSeconds -ge 30) { throw 'Uninstall incomplete after bounded cleanup wait' }
   Start-Sleep -Milliseconds 100
  }
  $logPath = Join-Path $Stage "$Name.log"
  if (-not (Select-String -LiteralPath $logPath -SimpleMatch 'Uninstallation process succeeded.' -Quiet)) { throw 'Uninstaller completion log missing' }
  Progress-Step 'uninstall cleanup verified'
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
 $dataNames = @('data\studio.db','data\studio.db.development.sha256','data\workspace\preuve-é.txt')
 if ($RequireSetup) {
  # Compare original DB/receipt/t witness across the confirmation itself.
  $beforeConfirmation = @{}
  foreach ($rel in $dataNames) { $beforeConfirmation[$rel] = (Get-FileHash -LiteralPath (Join-Path $data $rel)).Hash }
  Invoke-InstalledSetup $true
  Assert-Data $beforeConfirmation
  $checks.installed_setup_confirmed = $true
  $dataNames += 'setup-state.json'
 }
 foreach ($rel in $dataNames) {
  $hashes[$rel] = (Get-FileHash -LiteralPath (Join-Path $data $rel)).Hash
 }
 Uninstall-App 'uninstall-first'
 Assert-Data $hashes
 $checks.uninstall_preserves_data = $true
 Invoke-Setup $setup @('/VERYSILENT','/SUPPRESSMSGBOXES','/NORESTART','/SP-','/LANG=english',('/DIR="' + $data + '"'),('/LOG="' + (Join-Path $Stage 'refused-data.log') + '"')) $false
 Assert-Data $hashes
 if (Test-Path -LiteralPath (Join-Path $data 'CommandHQ-Development.exe')) { throw 'Program in data dir' }
 $checks.refuses_data_directory = $true
 # Exercise the actual fixed program path with an unrelated directory,
 # then a junction to a synthetic target. Never recurse into the junction.
 if (Test-Path -LiteralPath $app) { throw 'Program directory still present' }
 New-Item -ItemType Directory -Path $app -Force | Out-Null
 $unrelated = Join-Path $app 'unrelated-fixture.txt'
 [IO.File]::WriteAllText($unrelated,'Not owned by installer')
 $unrelatedHash = (Get-FileHash -LiteralPath $unrelated).Hash
 Invoke-Setup $setup @('/VERYSILENT','/SUPPRESSMSGBOXES','/NORESTART','/SP-','/LANG=english',('/LOG="' + (Join-Path $Stage 'refused-unmarked.log') + '"')) $false
 if ((Get-FileHash -LiteralPath $unrelated).Hash -ne $unrelatedHash -or (Test-Path -LiteralPath (Join-Path $app 'CommandHQ-Development.exe'))) { throw 'Unmarked directory modified' }
 Remove-Item -LiteralPath $unrelated
 [IO.Directory]::Delete($app)
 $target = Join-Path $local 'CommandHQ-CI-Junction-Target'
 New-Item -ItemType Directory -Path $target | Out-Null
 $sentinel = Join-Path $target 'program-marker.txt'
 [IO.File]::WriteAllText($sentinel,'COMMANDHQ-DEVELOPMENT-PROGRAM-V1')
 $targetHash = (Get-FileHash -LiteralPath $sentinel).Hash
 New-Item -ItemType Junction -Path $app -Target $target | Out-Null
 Invoke-Setup $setup @('/VERYSILENT','/SUPPRESSMSGBOXES','/NORESTART','/SP-','/LANG=english',('/LOG="' + (Join-Path $Stage 'refused-junction.log') + '"')) $false
 if ((Get-FileHash -LiteralPath $sentinel).Hash -ne $targetHash -or (Test-Path -LiteralPath (Join-Path $target 'CommandHQ-Development.exe'))) { throw 'Junction target modified' }
 [IO.Directory]::Delete($app)
 $checks.refuses_unmarked_directory = $true
 $checks.refuses_junction = $true
 Assert-Data $hashes
 Install-App 'install-again'
 Assert-Installed
 Assert-Data $hashes
 if ($RequireSetup) {
  # Must observe completed without confirming a second time.
  Invoke-InstalledSetup $false
  Assert-Data $hashes
  $checks.reinstalled_setup_persisted = $true
 }
 $checks.reinstall_preserves_data = $true
 Uninstall-App 'uninstall-again'
 Assert-Data $hashes
 $checks.second_uninstall_preserves_data = $true
 $afterHashes = [ordered]@{}
 foreach ($rel in $dataNames) { $afterHashes[$rel] = (Get-FileHash -LiteralPath (Join-Path $data $rel)).Hash }
 [ordered]@{kind='development-installer-standard-user-test';commit=$expected.commit;recipe_commit=$sm.recipe_commit;standard_user=$true;checks=$checks;installed_files_verified=@($expected.files).Count;data_files_verified=$hashes.Count;data_sha256_before=$hashes;data_sha256_after=$afterHashes;production_approved=$false} | ConvertTo-Json -Depth 5 | Set-Content -LiteralPath (Join-Path $Stage 'installer-test-report.json') -Encoding utf8
 Write-Output 'COMMANDHQ INSTALLER STANDARD USER OK'
} catch {
 $_ | Out-String | Set-Content -LiteralPath (Join-Path $Stage 'installer-error.txt') -Encoding utf8
 exit 1
}
) {
    throw 'Unexpected bootstrap target'
   }
   $origin = $uri.GetLeftPart([UriPartial]::Authority)
   $handler = [Net.Http.HttpClientHandler]::new()
   $handler.UseProxy = $false
   $handler.AllowAutoRedirect = $false
   $handler.CookieContainer = [Net.CookieContainer]::new()
   $client = [Net.Http.HttpClient]::new($handler)
   $client.Timeout = [TimeSpan]::FromSeconds(10)
   function Request-Setup([string]$Method,[string]$Path,[string]$Body,[string]$Header,[string]$HeaderValue,[bool]$Json) {
    $req = [Net.Http.HttpRequestMessage]::new([Net.Http.HttpMethod]::new($Method),($origin + $Path))
    try {
     if ($Method -eq 'POST') {
      [void]$req.Headers.TryAddWithoutValidation('Origin',$origin)
      [void]$req.Headers.TryAddWithoutValidation($Header,$HeaderValue)
      $req.Content = [Net.Http.ByteArrayContent]::new([Text.Encoding]::UTF8.GetBytes($Body))
      if ($Json) { $req.Content.Headers.ContentType = [Net.Http.Headers.MediaTypeHeaderValue]::new('application/json') }
     }
     $res = $client.SendAsync($req).GetAwaiter().GetResult()
     try {
      return @{code=[int]$res.StatusCode;body=$res.Content.ReadAsStringAsync().GetAwaiter().GetResult()}
     } finally { $res.Dispose() }
    } finally { $req.Dispose() }
   }
   $step = 'session'
   $bootstrap = @{token=$uri.Fragment.Substring(1)} | ConvertTo-Json -Compress
   $r = Request-Setup 'POST' '/session' $bootstrap 'X-CommandHQ-Bootstrap' '1' $true
   if ($r.code -ne 204) { throw 'Bootstrap refused' }
   $step = 'status'
   $r = Request-Setup 'GET' '/api/distribution/setup' '' '' '' $false
   if ($r.code -ne 200) { throw 'Setup status refused' }
   $s = $r.body | ConvertFrom-Json
   if ($s.version -ne 1 -or $s.profile -ne 'development-read-only' -or $s.completed -ne (-not $FirstRun)) { throw 'Unexpected setup state' }
   if ($FirstRun) {
    if (Test-Path -LiteralPath (Join-Path $data 'setup-state.json')) { throw 'Setup record already present' }
    $step = 'confirm'
    $r = Request-Setup 'POST' '/api/distribution/setup' '{"version":1,"profile":"development-read-only","acknowledged":true}' 'X-CommandHQ-Control' 'setup-confirm' $true
    if ($r.code -ne 200) { throw 'Setup confirmation refused' }
    $s = $r.body | ConvertFrom-Json
    if ($s.version -ne 1 -or $s.profile -ne 'development-read-only' -or $s.completed -ne $true) { throw 'Setup confirmation missing' }
   }
   $step = 'record'
   $record = Join-Path $data 'setup-state.json'
   $expectedRecord = '{"version":1,"profile":"development-read-only","completed":true}' + [char]10
   if ([IO.File]::ReadAllText($record,[Text.Encoding]::UTF8) -cne $expectedRecord) { throw 'Unexpected persistent setup record' }
   $step = 'zero-budget'
   $r = Request-Setup 'GET' '/api/status' '' '' '' $false
   if ($r.code -ne 200) { throw 'Runtime status refused' }
   $status = $r.body | ConvertFrom-Json
   if ($status.provider -ne 'disabled' -or $status.budget.day_limit -ne 0) { throw 'Unsafe runtime' }
   $step = 'stop'
   $r = Request-Setup 'POST' '/api/distribution/stop' '' 'X-CommandHQ-Control' 'stop' $false
   if ($r.code -ne 202 -or -not $process.WaitForExit(20000) -or $process.ExitCode -ne 0) { throw 'Installed process stop failed' }
   $state = Get-Content -LiteralPath (Join-Path $data 'desktop-state.json') -Raw | ConvertFrom-Json
   if ($state.state -ne 'stopped') { throw 'Installed process not stopped' }
   if ($FirstRun) { Progress-Step 'COMMANDHQ INSTALLED SETUP CONFIRM OK' }
   else { Progress-Step 'COMMANDHQ REINSTALLED SETUP PERSISTENCE OK' }
  } catch {
   # Never print raw exception, request, bootstrap URL, stdout or stderr.
   throw ('Installed setup recipe failed at ' + $step)
  } finally {
   if ($null -ne $client) { $client.Dispose() }
   elseif ($null -ne $handler) { $handler.Dispose() }
   if ($null -ne $process) {
    if (-not $process.HasExited) { $process.Kill(); [void]$process.WaitForExit(15000) }
    $process.Dispose()
   }
  }
 }
 function Uninstall-App([string]$Name) {
  $u = @(Get-ChildItem -LiteralPath $app -Filter 'unins*.exe' -File)
  if ($u.Count -ne 1) { throw 'Uninstaller missing or ambiguous' }
  Invoke-Setup $u[0].FullName @('/VERYSILENT','/SUPPRESSMSGBOXES','/NORESTART',('/LOG="' + (Join-Path $Stage "$Name.log") + '"'))
  # Inno's detached cleanup process can outlive the original uninstaller.
  # Wait for the real removal, never delete residual program files ourselves.
  $deadline = [Diagnostics.Stopwatch]::StartNew()
  while ((Test-Path -LiteralPath $app) -or (Test-Path -LiteralPath $lnk1) -or (Test-Path -LiteralPath $lnk2) -or (Test-Path -LiteralPath ("HKCU:\"+$reg))) {
   if ($deadline.Elapsed.TotalSeconds -ge 30) { throw 'Uninstall incomplete after bounded cleanup wait' }
   Start-Sleep -Milliseconds 100
  }
  $logPath = Join-Path $Stage "$Name.log"
  if (-not (Select-String -LiteralPath $logPath -SimpleMatch 'Uninstallation process succeeded.' -Quiet)) { throw 'Uninstaller completion log missing' }
  Progress-Step 'uninstall cleanup verified'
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
 Invoke-Setup $setup @('/VERYSILENT','/SUPPRESSMSGBOXES','/NORESTART','/SP-','/LANG=english',('/DIR="' + $data + '"'),('/LOG="' + (Join-Path $Stage 'refused-data.log') + '"')) $false
 Assert-Data $hashes
 if (Test-Path -LiteralPath (Join-Path $data 'CommandHQ-Development.exe')) { throw 'Program in data dir' }
 $checks.refuses_data_directory = $true
 # Exercise the actual fixed program path with an unrelated directory,
 # then a junction to a synthetic target. Never recurse into the junction.
 if (Test-Path -LiteralPath $app) { throw 'Program directory still present' }
 New-Item -ItemType Directory -Path $app -Force | Out-Null
 $unrelated = Join-Path $app 'unrelated-fixture.txt'
 [IO.File]::WriteAllText($unrelated,'Not owned by installer')
 $unrelatedHash = (Get-FileHash -LiteralPath $unrelated).Hash
 Invoke-Setup $setup @('/VERYSILENT','/SUPPRESSMSGBOXES','/NORESTART','/SP-','/LANG=english',('/LOG="' + (Join-Path $Stage 'refused-unmarked.log') + '"')) $false
 if ((Get-FileHash -LiteralPath $unrelated).Hash -ne $unrelatedHash -or (Test-Path -LiteralPath (Join-Path $app 'CommandHQ-Development.exe'))) { throw 'Unmarked directory modified' }
 Remove-Item -LiteralPath $unrelated
 [IO.Directory]::Delete($app)
 $target = Join-Path $local 'CommandHQ-CI-Junction-Target'
 New-Item -ItemType Directory -Path $target | Out-Null
 $sentinel = Join-Path $target 'program-marker.txt'
 [IO.File]::WriteAllText($sentinel,'COMMANDHQ-DEVELOPMENT-PROGRAM-V1')
 $targetHash = (Get-FileHash -LiteralPath $sentinel).Hash
 New-Item -ItemType Junction -Path $app -Target $target | Out-Null
 Invoke-Setup $setup @('/VERYSILENT','/SUPPRESSMSGBOXES','/NORESTART','/SP-','/LANG=english',('/LOG="' + (Join-Path $Stage 'refused-junction.log') + '"')) $false
 if ((Get-FileHash -LiteralPath $sentinel).Hash -ne $targetHash -or (Test-Path -LiteralPath (Join-Path $target 'CommandHQ-Development.exe'))) { throw 'Junction target modified' }
 [IO.Directory]::Delete($app)
 $checks.refuses_unmarked_directory = $true
 $checks.refuses_junction = $true
 Assert-Data $hashes
 Install-App 'install-again'
 Assert-Installed
 Assert-Data $hashes
 $checks.reinstall_preserves_data = $true
 Uninstall-App 'uninstall-again'
 Assert-Data $hashes
 $checks.second_uninstall_preserves_data = $true
 [ordered]@{kind='development-installer-standard-user-test';commit=$expected.commit;recipe_commit=$sm.recipe_commit;standard_user=$true;checks=$checks;installed_files_verified=@($expected.files).Count;data_files_verified=$hashes.Count;data_sha256_before=$hashes;data_sha256_after=([ordered]@{'data\studio.db'=(Get-FileHash -LiteralPath (Join-Path $data 'data\studio.db')).Hash;'data\studio.db.development.sha256'=(Get-FileHash -LiteralPath (Join-Path $data 'data\studio.db.development.sha256')).Hash;'data\workspace\preuve-é.txt'=(Get-FileHash -LiteralPath $fixture).Hash});production_approved=$false} | ConvertTo-Json -Depth 5 | Set-Content -LiteralPath (Join-Path $Stage 'installer-test-report.json') -Encoding utf8
 Write-Output 'COMMANDHQ INSTALLER STANDARD USER OK'
} catch {
 $_ | Out-String | Set-Content -LiteralPath (Join-Path $Stage 'installer-error.txt') -Encoding utf8
 exit 1
}
