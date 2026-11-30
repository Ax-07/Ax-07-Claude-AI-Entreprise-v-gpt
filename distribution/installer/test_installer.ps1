param([switch]$RequireSetup)
$ErrorActionPreference = 'Stop'
$repo = (Resolve-Path (Join-Path $PSScriptRoot '..\..')).Path
$out = Join-Path $repo 'dist-installer'
$name = 'chqci' + ([Guid]::NewGuid().ToString('N').Substring(0,10))
$stage = Join-Path $env:PUBLIC ('CommandHQ-Installer-CI-' + [Guid]::NewGuid().ToString('N'))
$created = $false
try {
 New-Item -ItemType Directory -Path $stage | Out-Null
 Copy-Item -Path (Join-Path $out '*') -Destination $stage
 $password = ConvertTo-SecureString (([Guid]::NewGuid().ToString('N')) + 'aA1!') -AsPlainText -Force
 $account = New-LocalUser -Name $name -Password $password -AccountNeverExpires -PasswordNeverExpires -UserMayNotChangePassword
 $created = $true
 $sid = $account.SID.Value
 $users = [Security.Principal.SecurityIdentifier]::new('S-1-5-32-545')
 $admins = [Security.Principal.SecurityIdentifier]::new('S-1-5-32-544')
 if (-not (Get-LocalGroupMember -SID $users | Where-Object { $_.SID.Value -eq $sid })) { Add-LocalGroupMember -SID $users -Member $account }
 if (Get-LocalGroupMember -SID $admins | Where-Object { $_.SID.Value -eq $sid }) { throw 'Fixture user is admin' }
 & (Join-Path $env:SystemRoot 'System32\icacls.exe') $stage /grant ("*" + $sid + ':(OI)(CI)M') | Out-Null
 if ($LASTEXITCODE -ne 0) { throw 'Stage ACL failure' }
 $pwsh = Join-Path $env:ProgramFiles 'PowerShell\7\pwsh.exe'
 # CreateProcessWithLogonW limits its command line to 1024 characters.
 # Stage the reviewed script as a file, not a long encoded command.
 $script = Join-Path $stage 'test-standard-user.ps1'
 Copy-Item -LiteralPath (Join-Path $PSScriptRoot 'test-standard-user.ps1') -Destination $script
 # Fail before credential launch if the staged child cannot be parsed.
 $parseTokens = $null
 $parseErrors = $null
 [void][Management.Automation.Language.Parser]::ParseFile($script,[ref]$parseTokens,[ref]$parseErrors)
 if (@($parseErrors).Count -ne 0) {
  foreach ($e in $parseErrors) {
   Write-Output ("Fixture syntax error: line " + $e.Extent.StartLineNumber + " / " + $e.ErrorId)
  }
  throw 'Staged standard-user script syntax invalid'
 }
 Write-Output 'COMMANDHQ STANDARD USER RECIPE SYNTAX OK'
 $arguments = '-NoLogo -NoProfile -NonInteractive -File "' + $script + '" -Stage "' + $stage + '" -ExpectedSid "' + $sid + '"'
 if ($RequireSetup) { $arguments += ' -RequireSetup' }
 if (($pwsh.Length + $arguments.Length + 4) -ge 1024) { throw 'Credential launch command too long' }
 # Request Windows to create the account's own environment, rather than
 # passing the parent process environment through ProcessStartInfo.
 Add-Type -TypeDefinition @'
using System;
using System.Text;
using System.ComponentModel;
using System.Runtime.InteropServices;
public static class CommandHQFixtureLogon {
 [StructLayout(LayoutKind.Sequential, CharSet=CharSet.Unicode)]
 public struct STARTUPINFO {
  public uint cb;
  public string lpReserved, lpDesktop, lpTitle;
  public uint dwX, dwY, dwXSize, dwYSize, dwXCountChars, dwYCountChars, dwFillAttribute, dwFlags;
  public ushort wShowWindow, cbReserved2;
  public IntPtr lpReserved2, hStdInput, hStdOutput, hStdError;
 }
 [StructLayout(LayoutKind.Sequential)]
 public struct PROCESS_INFORMATION {
  public IntPtr hProcess, hThread;
  public uint dwProcessId, dwThreadId;
 }
 [DllImport("advapi32.dll", CharSet=CharSet.Unicode, SetLastError=true)]
 static extern bool CreateProcessWithLogonW(string user, string domain, string password, uint logonFlags,
  string application, StringBuilder command, uint creationFlags, IntPtr environment, string directory,
  ref STARTUPINFO startup, out PROCESS_INFORMATION process);
 [DllImport("kernel32.dll", SetLastError=true)]
 static extern uint WaitForSingleObject(IntPtr handle, uint timeout);
 [DllImport("kernel32.dll", SetLastError=true)]
 static extern bool GetExitCodeProcess(IntPtr process, out uint exitCode);
 [DllImport("kernel32.dll", SetLastError=true)]
 static extern bool TerminateProcess(IntPtr process, uint exitCode);
 [DllImport("kernel32.dll")]
 static extern bool CloseHandle(IntPtr handle);
 public static uint Run(string user, string domain, string password, string exe, string arguments, string directory) {
  var command = new StringBuilder("\"" + exe + "\" " + arguments, 1024);
  if (command.Length >= 1024) throw new ArgumentException("Fixture command too long");
  var startup = new STARTUPINFO();
  startup.cb = (uint)Marshal.SizeOf<STARTUPINFO>();
  PROCESS_INFORMATION process;
  // LOGON_WITH_PROFILE, CREATE_UNICODE_ENVIRONMENT, lpEnvironment=NULL.
  if (!CreateProcessWithLogonW(user,domain,password,1,exe,command,0x400,IntPtr.Zero,directory,ref startup,out process))
   throw new Win32Exception(Marshal.GetLastWin32Error(),"Fixture logon creation failed");
  try {
   uint wait = WaitForSingleObject(process.hProcess,360000);
   if (wait == 258) {
    TerminateProcess(process.hProcess,1);
    WaitForSingleObject(process.hProcess,15000);
    throw new TimeoutException("Fixture process timed out");
   }
   if (wait != 0) throw new Win32Exception(Marshal.GetLastWin32Error(),"Fixture wait failed");
   uint code;
   if (!GetExitCodeProcess(process.hProcess,out code)) throw new Win32Exception(Marshal.GetLastWin32Error(),"Fixture exit status unavailable");
   return code;
  } finally { CloseHandle(process.hThread); CloseHandle(process.hProcess); }
 }
}
'@
 $credential = [Management.Automation.PSCredential]::new("$env:COMPUTERNAME\$name",$password)
 $plain = $credential.GetNetworkCredential().Password
 $launchMethod = 'native-logon-profile-environment'
 try {
  $code = [CommandHQFixtureLogon]::Run($name,$env:COMPUTERNAME,$plain,$pwsh,$arguments,$stage)
 } finally { Remove-Variable plain -ErrorAction SilentlyContinue }
 $startedPath = Join-Path $stage 'installer-started.json'
 if ($code -ne 0) { throw "Standard user process exit $code" }
 if (-not (Test-Path -LiteralPath $startedPath)) { throw 'Missing standard user identity observation' }
 Write-Output "COMMANDHQ RECIPE LAUNCH $launchMethod"
 $report = Join-Path $stage 'installer-test-report.json'
 $r = Get-Content -LiteralPath $report -Raw | ConvertFrom-Json
 $expectedChecks = @('install_standard_user_unicode','shortcuts_and_hkcu','uninstall_preserves_data','refuses_data_directory','refuses_unmarked_directory','refuses_junction','reinstall_preserves_data','second_uninstall_preserves_data')
 if ($RequireSetup) { $expectedChecks += @('installed_setup_confirmed','reinstalled_setup_persisted') }
 if (@($r.checks.PSObject.Properties.Name | Where-Object { $_ -notin $expectedChecks }).Count -ne 0) { throw 'Unexpected check names' }
 $expectedData = @('data\studio.db','data\studio.db.development.sha256','data\workspace\preuve-é.txt')
 if ($RequireSetup) { $expectedData += 'setup-state.json' }
 if ($r.data_files_verified -ne $expectedData.Count -or @($r.data_sha256_before.PSObject.Properties).Count -ne $expectedData.Count -or @($r.data_sha256_after.PSObject.Properties).Count -ne $expectedData.Count) { throw 'Incomplete data evidence' }
 foreach ($rel in $expectedData) {
  $before = $r.data_sha256_before.PSObject.Properties[$rel].Value
  $after = $r.data_sha256_after.PSObject.Properties[$rel].Value
  if ($before -notmatch '^[0-9A-Fa-f]{64}$' -or $before -ne $after) { throw 'Invalid data preservation evidence' }
 }
 $payloadManifest = Get-Content -LiteralPath (Join-Path $out 'build-manifest.json') -Raw | ConvertFrom-Json
 if ($r.installed_files_verified -ne @($payloadManifest.files).Count) { throw 'Incomplete installed file evidence' }
 if ($r.standard_user -ne $true -or $r.production_approved -ne $false -or @($r.checks.PSObject.Properties).Count -ne $expectedChecks.Count -or ($r.checks.PSObject.Properties | Where-Object { $_.Value -ne $true })) { throw 'Incomplete report' }
 Copy-Item -LiteralPath $report -Destination $out
 $mp = Join-Path $out 'installer-manifest.json'
 $m = Get-Content -LiteralPath $mp -Raw | ConvertFrom-Json
 if ($r.commit -ne $m.commit -or $r.recipe_commit -ne $m.recipe_commit) { throw 'Report commit mismatch' }
 $hashes = @{'CommandHQ-Development-Setup.exe'=$m.installer.sha256;'build-manifest.json'=$m.input_manifest_sha256;'build-sbom.cdx.json'=$m.input_sbom_sha256}
 foreach ($n in $hashes.Keys) { if ((Get-FileHash -LiteralPath (Join-Path $out $n)).Hash.ToLowerInvariant() -ne $hashes[$n]) { throw 'Evidence changed' } }
 $m | Add-Member -NotePropertyName recipe_launch_method -NotePropertyValue $launchMethod
 $m | Add-Member -NotePropertyName standard_user_test_sha256 -NotePropertyValue ((Get-FileHash -LiteralPath (Join-Path $out 'installer-test-report.json')).Hash.ToLowerInvariant())
 $m | ConvertTo-Json -Depth 6 | Set-Content -LiteralPath $mp -Encoding utf8
 if ($RequireSetup) { Write-Output 'COMMANDHQ INSTALLER SETUP CONFIRM AND REINSTALL PERSISTENCE OK' }
 Write-Output 'COMMANDHQ INSTALLER STANDARD USER OK'
} catch {
 # Only bounded fixture diagnostics; no credentials, environment dump or task XML.
 foreach ($n in @('installer-error.txt','installer-progress.txt','install-first.log','refused-data.log','refused-unmarked.log','refused-junction.log','uninstall-first.log','install-again.log','uninstall-again.log')) {
  $log = Join-Path $stage $n
  if (Test-Path -LiteralPath $log) {
   Write-Output "Fixture diagnostic: $n"
   Get-Content -LiteralPath $log -Tail 35 | Write-Output
  }
 }
 throw
} finally {
 if ($created) { Remove-LocalUser -Name $name }
}
