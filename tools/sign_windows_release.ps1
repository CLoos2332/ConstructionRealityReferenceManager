# Sign every Windows executable AFTER embedding icon resources and BEFORE
# SHA-256 manifest creation. Requires a publisher-owned publicly trusted
# Authenticode code-signing certificate, not a self-signed test certificate.
# The private signing key stays in Windows certificate storage / secure key provider.
param([Parameter(Mandatory=$true)][string]$CertificateThumbprint)
$ErrorActionPreference='Stop'
$root=(Resolve-Path (Join-Path $PSScriptRoot '..')).Path
$thumb=$CertificateThumbprint.Replace(' ','').Trim().ToUpperInvariant()
if($thumb -notmatch '^[0-9A-F]{40}$'){ throw 'A 40-character certificate thumbprint is required.' }
$cert=Get-Item -LiteralPath ("Cert:\CurrentUser\My\"+$thumb) -ErrorAction Stop
if(-not $cert.HasPrivateKey){ throw 'Publisher certificate has no accessible private signing key.' }
if(-not ($cert.EnhancedKeyUsageList | Where-Object { $_.ObjectId -eq '1.3.6.1.5.5.7.3.3' })){ throw 'Certificate is not authorized for code signing.' }
if($cert.NotAfter -lt (Get-Date)){ throw 'Publisher certificate has expired.' }
$signTool=(Get-Command signtool.exe -ErrorAction SilentlyContinue).Source
if(-not $signTool){
    # Windows hosted agents have Windows SDK SignTool installed, but it is
    # not guaranteed to be on PATH in an ordinary PowerShell step.
    $kitBin=Join-Path ${env:ProgramFiles(x86)} 'Windows Kits\10\bin'
    if(Test-Path -LiteralPath $kitBin){
        $candidate=Get-ChildItem -LiteralPath $kitBin -Filter signtool.exe -File -Recurse -ErrorAction SilentlyContinue |
          Where-Object { $_.FullName -match '[\\/]x64[\\/]signtool\.exe
$exes=@('Construction Reality Reference Manager.exe','CRRM Update Helper.exe','CRRM Offline Repair.exe')
foreach($name in $exes){
    $file=Join-Path $root $name
    if(-not (Test-Path -LiteralPath $file -PathType Leaf)){ throw "Missing Windows binary: $name" }
    & $signTool sign /sha1 $thumb /fd SHA256 /td SHA256 /tr http://timestamp.digicert.com /v $file
    if($LASTEXITCODE -ne 0){ throw "Signing failed for $name" }
    $signature=Get-AuthenticodeSignature -LiteralPath $file
    if($signature.Status -ne 'Valid'){ throw "Untrusted Authenticode status for $name : $($signature.Status)" }
    if($signature.SignerCertificate.Thumbprint -ne $thumb){ throw "Unexpected publisher certificate for $name" }
    Write-Host "Verified Authenticode signature: $name"
}
Write-Host 'Three Windows binaries signed and locally verified. This reduces unknown publisher warnings but SmartScreen reputation is not guaranteed.'
 } |
          Sort-Object FullName -Descending | Select-Object -First 1
        if($candidate){ $signTool=$candidate.FullName }
    }
}
if(-not $signTool){ throw 'Microsoft Windows SDK x64 SignTool is unavailable. Install the Windows SDK.' }
$exes=@('Construction Reality Reference Manager.exe','CRRM Update Helper.exe','CRRM Offline Repair.exe')
foreach($name in $exes){
    $file=Join-Path $root $name
    if(-not (Test-Path -LiteralPath $file -PathType Leaf)){ throw "Missing Windows binary: $name" }
    & $signTool sign /sha1 $thumb /fd SHA256 /td SHA256 /tr http://timestamp.digicert.com /v $file
    if($LASTEXITCODE -ne 0){ throw "Signing failed for $name" }
    $signature=Get-AuthenticodeSignature -LiteralPath $file
    if($signature.Status -ne 'Valid'){ throw "Untrusted Authenticode status for $name : $($signature.Status)" }
    if($signature.SignerCertificate.Thumbprint -ne $thumb){ throw "Unexpected publisher certificate for $name" }
    Write-Host "Verified Authenticode signature: $name"
}
Write-Host 'Three Windows binaries signed and locally verified. This reduces unknown publisher warnings but SmartScreen reputation is not guaranteed.'
