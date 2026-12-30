# Sign native CRRM executables only with a trusted publisher certificate.
# Run after icon embedding and before creating a SHA-256 release manifest.
# Never store publisher private keys or PFX files in this repository.
param([Parameter(Mandatory=$true)][string]$CertificateThumbprint)
$ErrorActionPreference='Stop'
$root=(Resolve-Path (Join-Path $PSScriptRoot '..')).Path
$thumb=$CertificateThumbprint.Replace(' ','').Trim().ToUpperInvariant()
if($thumb -notmatch '^[0-9A-F]{40}$'){ throw 'A 40-character certificate thumbprint is required.' }
$cert=Get-Item -LiteralPath ("Cert:\CurrentUser\My\"+$thumb) -ErrorAction Stop
if(-not $cert.HasPrivateKey){ throw 'Publisher certificate has no accessible private signing key.' }
if(-not ($cert.EnhancedKeyUsageList | Where-Object { $_.ObjectId -eq '1.3.6.1.5.5.7.3.3' })){ throw 'Certificate is not authorized for code signing.' }
if($cert.NotAfter -lt (Get-Date) -or $cert.NotBefore -gt (Get-Date)){ throw 'Publisher certificate is outside its validity period.' }
$signTool=(Get-Command signtool.exe -ErrorAction SilentlyContinue).Source
if(-not $signTool){
    # GitHub Windows runners install the SDK, but do not always put SignTool on PATH.
    $kitRoot=Join-Path ([Environment]::GetFolderPath('ProgramFilesX86')) 'Windows Kits\10\bin'
    if(Test-Path -LiteralPath $kitRoot){
        $candidate=Get-ChildItem -LiteralPath $kitRoot -Filter signtool.exe -File -Recurse -ErrorAction SilentlyContinue |
          Where-Object { (Split-Path $_.DirectoryName -Leaf) -eq 'x64' } |
          Sort-Object FullName -Descending | Select-Object -First 1
        if($candidate){ $signTool=$candidate.FullName }
    }
}
if(-not $signTool){ throw 'Microsoft Windows SDK x64 SignTool is not installed or cannot be found.' }
$exes=@('Construction Reality Reference Manager.exe','CRRM Update Helper.exe','CRRM Offline Repair.exe')
foreach($name in $exes){
    $file=Join-Path $root $name
    if(-not (Test-Path -LiteralPath $file -PathType Leaf)){ throw "Missing Windows binary: $name" }
    & $signTool sign /sha1 $thumb /fd SHA256 /td SHA256 /tr http://timestamp.digicert.com /v $file
    if($LASTEXITCODE -ne 0){ throw "Signing failed for $name" }
    $signature=Get-AuthenticodeSignature -LiteralPath $file
    if($signature.Status -ne 'Valid'){ throw "Untrusted Authenticode status for $name : $($signature.Status)" }
    if($signature.SignerCertificate.Thumbprint -ne $thumb){ throw "Unexpected publisher certificate for $name" }
    Write-Host "Verified trusted publisher signature: $name"
}
Write-Host 'All three executables signed and verified. SmartScreen reputation may still require time to establish.'
