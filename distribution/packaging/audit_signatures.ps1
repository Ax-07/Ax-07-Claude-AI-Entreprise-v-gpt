param([Parameter(Mandatory=$true)][string]$InputJson,
      [Parameter(Mandatory=$true)][string]$OutputJson)
$ErrorActionPreference = 'Stop'
$paths = Get-Content -LiteralPath $InputJson -Raw -Encoding UTF8 | ConvertFrom-Json
$result = @{}
foreach ($p in $paths.PSObject.Properties) {
    $s = Get-AuthenticodeSignature -LiteralPath ([string]$p.Value)
    $result[$p.Name] = @{
        status = [string]$s.Status
        signer = if ($s.SignerCertificate) { [string]$s.SignerCertificate.Subject } else { '' }
        thumbprint = if ($s.SignerCertificate) { [string]$s.SignerCertificate.Thumbprint } else { '' }
    }
}
$result | ConvertTo-Json -Depth 4 | Set-Content -LiteralPath $OutputJson -Encoding UTF8
