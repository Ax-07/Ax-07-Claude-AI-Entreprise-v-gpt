$ErrorActionPreference = 'Stop'
$repo = (Resolve-Path (Join-Path $PSScriptRoot '..\..')).Path
$out = Join-Path $repo 'dist-installer'
$name = 'chqci' + ([Guid]::NewGuid().ToString('N').Substring(0,10))
$stage = Join-Path $env:PUBLIC ('CommandHQ-Installer-CI-' + [Guid]::NewGuid().ToString('N'))
$created = $false
$task = 'CommandHQ-CI-' + [Guid]::NewGuid().ToString('N')
$taskCreated = $false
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
 $arguments = '-NoLogo -NoProfile -NonInteractive -File "' + $script + '" -Stage "' + $stage + '" -ExpectedSid "' + $sid + '"'
 if (($pwsh.Length + $arguments.Length + 4) -ge 1024) { throw 'Credential launch command too long' }
 $credential = [Management.Automation.PSCredential]::new("$env:COMPUTERNAME\$name",$password)
 $process = $null
 try {
  $process = Start-Process -FilePath $pwsh -Credential $credential -LoadUserProfile -WorkingDirectory $stage -ArgumentList $arguments -PassThru
 } catch {
  Write-Output ("Short credential launch unavailable: " + $_.Exception.Message)
 }
 $reportPath = Join-Path $stage 'installer-test-report.json'
 $errorPath = Join-Path $stage 'installer-error.txt'
 $startedPath = Join-Path $stage 'installer-started.json'
 if ($null -ne $process) {
  $launchMethod = 'credential-short-file'
  if (-not $process.WaitForExit(360000)) {
   $process.Kill()
   throw 'Standard user process timeout'
  }
  if ($process.ExitCode -ne 0) { throw "Standard user process exit $($process.ExitCode)" }
 } else {
  # Fallback only when direct creation failed, never after a test failure.
  $launchMethod = 'limited-task-short-file'
  $action = New-ScheduledTaskAction -Execute $pwsh -Argument $arguments -WorkingDirectory $stage
  $settings = New-ScheduledTaskSettingsSet -ExecutionTimeLimit (New-TimeSpan -Minutes 6) -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries
  $plain = $credential.GetNetworkCredential().Password
  try {
   Register-ScheduledTask -TaskName $task -Action $action -Settings $settings -User $credential.UserName -Password $plain -RunLevel Limited | Out-Null
   $taskCreated = $true
  } finally { Remove-Variable plain -ErrorAction SilentlyContinue }
  Start-ScheduledTask -TaskName $task
  $startDeadline = [DateTime]::UtcNow.AddSeconds(60)
  $deadline = [DateTime]::UtcNow.AddMinutes(6)
  do {
   Start-Sleep -Seconds 2
   $state = (Get-ScheduledTask -TaskName $task).State
   $info = Get-ScheduledTaskInfo -TaskName $task
   if (Test-Path -LiteralPath $errorPath) { throw 'Standard user recipe failed' }
   if ($state -ne 'Running' -and (Test-Path -LiteralPath $reportPath)) { break }
   if (-not (Test-Path -LiteralPath $startedPath) -and [DateTime]::UtcNow -gt $startDeadline) {
    throw "Standard user task did not start: state=$state result=$($info.LastTaskResult)"
   }
   if ($state -ne 'Running' -and (Test-Path -LiteralPath $startedPath)) {
    throw "Standard user task ended without report: $($info.LastTaskResult)"
   }
  } while ([DateTime]::UtcNow -lt $deadline)
  $info = Get-ScheduledTaskInfo -TaskName $task
  if (-not (Test-Path -LiteralPath $reportPath) -or $state -eq 'Running' -or $info.LastTaskResult -ne 0) { throw "Standard user task failed or timed out: $($info.LastTaskResult)" }
 }
 if (-not (Test-Path -LiteralPath $startedPath)) { throw 'Missing standard user identity observation' }
 Write-Output "COMMANDHQ RECIPE LAUNCH $launchMethod"
 $report = Join-Path $stage 'installer-test-report.json'
 $r = Get-Content -LiteralPath $report -Raw | ConvertFrom-Json
 $expectedChecks = @('install_standard_user_unicode','shortcuts_and_hkcu','uninstall_preserves_data','refuses_data_directory','refuses_unmarked_directory','refuses_junction','reinstall_preserves_data','second_uninstall_preserves_data')
 if (@($r.checks.PSObject.Properties.Name | Where-Object { $_ -notin $expectedChecks }).Count -ne 0) { throw 'Unexpected check names' }
 $expectedData = @('data\studio.db','data\studio.db.development.sha256','data\workspace\preuve-é.txt')
 if ($r.data_files_verified -ne 3 -or @($r.data_sha256_before.PSObject.Properties).Count -ne 3 -or @($r.data_sha256_after.PSObject.Properties).Count -ne 3) { throw 'Incomplete data evidence' }
 foreach ($rel in $expectedData) {
  $before = $r.data_sha256_before.PSObject.Properties[$rel].Value
  $after = $r.data_sha256_after.PSObject.Properties[$rel].Value
  if ($before -notmatch '^[0-9A-Fa-f]{64}$' -or $before -ne $after) { throw 'Invalid data preservation evidence' }
 }
 $payloadManifest = Get-Content -LiteralPath (Join-Path $out 'build-manifest.json') -Raw | ConvertFrom-Json
 if ($r.installed_files_verified -ne @($payloadManifest.files).Count) { throw 'Incomplete installed file evidence' }
 if ($r.standard_user -ne $true -or $r.production_approved -ne $false -or @($r.checks.PSObject.Properties).Count -ne 8 -or ($r.checks.PSObject.Properties | Where-Object { $_.Value -ne $true })) { throw 'Incomplete report' }
 Copy-Item -LiteralPath $report -Destination $out
 $mp = Join-Path $out 'installer-manifest.json'
 $m = Get-Content -LiteralPath $mp -Raw | ConvertFrom-Json
 if ($r.commit -ne $m.commit -or $r.recipe_commit -ne $m.recipe_commit) { throw 'Report commit mismatch' }
 $hashes = @{'CommandHQ-Development-Setup.exe'=$m.installer.sha256;'build-manifest.json'=$m.input_manifest_sha256;'build-sbom.cdx.json'=$m.input_sbom_sha256}
 foreach ($n in $hashes.Keys) { if ((Get-FileHash -LiteralPath (Join-Path $out $n)).Hash.ToLowerInvariant() -ne $hashes[$n]) { throw 'Evidence changed' } }
 $m | Add-Member -NotePropertyName recipe_launch_method -NotePropertyValue $launchMethod
 $m | Add-Member -NotePropertyName standard_user_test_sha256 -NotePropertyValue ((Get-FileHash -LiteralPath (Join-Path $out 'installer-test-report.json')).Hash.ToLowerInvariant())
 $m | ConvertTo-Json -Depth 6 | Set-Content -LiteralPath $mp -Encoding utf8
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
 if ($taskCreated) {
  Stop-ScheduledTask -TaskName $task -ErrorAction SilentlyContinue
  Unregister-ScheduledTask -TaskName $task -Confirm:$false
 }
 if ($created) { Remove-LocalUser -Name $name }
}
