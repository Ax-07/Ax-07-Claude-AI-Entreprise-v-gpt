param([Parameter(Mandatory=$true)][string]$InputJson,
      [Parameter(Mandatory=$true)][string]$OutputJson)
$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'
Import-Module Microsoft.PowerShell.Security -ErrorAction Stop
$paths = Get-Content -LiteralPath $InputJson -Raw -Encoding UTF8 | ConvertFrom-Json
$result = @{}
foreach ($p in $paths.PSObject.Properties) {
    $s = Get-AuthenticodeSignature -LiteralPath ([string]$p.Value)
    $signer = ''
    $thumbprint = ''
    if ($null -ne $s.SignerCertificate) {
        $signer = [string]$s.SignerCertificate.Subject
        $thumbprint = [string]$s.SignerCertificate.Thumbprint
    }
    $result[[string]$p.Name] = @{
        status = [string]$s.Status
        signer = $signer
        thumbprint = $thumbprint
    }
}
$result | ConvertTo-Json -Depth 4 | Set-Content -LiteralPath $OutputJson -Encoding UTF8
