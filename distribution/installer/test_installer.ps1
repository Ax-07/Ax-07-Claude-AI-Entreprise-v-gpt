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
 $body = Get-Content -LiteralPath (Join-Path $PSScriptRoot 'test-standard-user.ps1') -Raw -Encoding utf8
 $command = "& { " + $body + " } -Stage '" + $stage.Replace("'","''") + "' -ExpectedSid '" + $sid + "'"
 $encoded = [Convert]::ToBase64String([Text.Encoding]::Unicode.GetBytes($command))
 # Start-Process -Credential is rejected by this CI runner. Use a
 # temporary password-logon task with Limited run level, never SYSTEM.
 $action = New-ScheduledTaskAction -Execute $pwsh -Argument ("-NoProfile -NonInteractive -EncodedCommand " + $encoded) -WorkingDirectory $stage
 $settings = New-ScheduledTaskSettingsSet -ExecutionTimeLimit (New-TimeSpan -Minutes 10)
 $credential = [Management.Automation.PSCredential]::new("$env:COMPUTERNAME\$name",$password)
 $plain = $credential.GetNetworkCredential().Password
 try {
  Register-ScheduledTask -TaskName $task -Action $action -Settings $settings -User $credential.UserName -Password $plain -RunLevel Limited | Out-Null
  $taskCreated = $true
 } finally { Remove-Variable plain -ErrorAction SilentlyContinue }
 Start-ScheduledTask -TaskName $task
 $deadline = [DateTime]::UtcNow.AddMinutes(10)
 $reportPath = Join-Path $stage 'installer-test-report.json'
 $errorPath = Join-Path $stage 'installer-error.txt'
 do {
  Start-Sleep -Seconds 2
  $state = (Get-ScheduledTask -TaskName $task).State
  if (Test-Path -LiteralPath $errorPath) { Get-Content -LiteralPath $errorPath; throw 'Standard user recipe failed' }
  if ((Test-Path -LiteralPath $reportPath) -and $state -ne 'Running') { break }
 } while ([DateTime]::UtcNow -lt $deadline)
 $info = Get-ScheduledTaskInfo -TaskName $task
 if (-not (Test-Path -LiteralPath $reportPath) -or $state -eq 'Running' -or $info.LastTaskResult -ne 0) { throw "Standard user task failed or timed out: $($info.LastTaskResult)" }
 $report = Join-Path $stage 'installer-test-report.json'
 $r = Get-Content -LiteralPath $report -Raw | ConvertFrom-Json
 if ($r.standard_user -ne $true -or $r.production_approved -ne $false -or @($r.checks.PSObject.Properties).Count -ne 6 -or ($r.checks.PSObject.Properties | Where-Object { $_.Value -ne $true })) { throw 'Incomplete report' }
 Copy-Item -LiteralPath $report -Destination $out
 $mp = Join-Path $out 'installer-manifest.json'
 $m = Get-Content -LiteralPath $mp -Raw | ConvertFrom-Json
 if ($r.commit -ne $m.commit) { throw 'Report commit mismatch' }
 $hashes = @{'CommandHQ-Development-Setup.exe'=$m.installer.sha256;'build-manifest.json'=$m.input_manifest_sha256;'build-sbom.cdx.json'=$m.input_sbom_sha256}
 foreach ($n in $hashes.Keys) { if ((Get-FileHash -LiteralPath (Join-Path $out $n)).Hash.ToLowerInvariant() -ne $hashes[$n]) { throw 'Evidence changed' } }
 $m | Add-Member -NotePropertyName standard_user_test_sha256 -NotePropertyValue ((Get-FileHash -LiteralPath (Join-Path $out 'installer-test-report.json')).Hash.ToLowerInvariant())
 $m | ConvertTo-Json -Depth 6 | Set-Content -LiteralPath $mp -Encoding utf8
 Write-Output 'COMMANDHQ INSTALLER STANDARD USER OK'
} finally {
 if ($taskCreated) {
  Stop-ScheduledTask -TaskName $task -ErrorAction SilentlyContinue
  Unregister-ScheduledTask -TaskName $task -Confirm:$false
 }
 if ($created) { Remove-LocalUser -Name $name }
}
