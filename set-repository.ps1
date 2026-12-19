param(
    [Parameter(Mandatory=$true)][string]$Url
)
$ErrorActionPreference = 'Stop'
$pkgPath = Join-Path $PSScriptRoot 'package.json'
$pkg = Get-Content -LiteralPath $pkgPath -Raw -Encoding UTF8 | ConvertFrom-Json
$url = $Url.TrimEnd('/')
if ($url -notmatch '^https://github\.com/[^/]+/[^/]+$') {
    throw "URL must look like https://github.com/<owner>/<repo>"
}
$pkg | Add-Member -NotePropertyName repository -NotePropertyValue ([pscustomobject]@{ type = 'git'; url = "$url.git" }) -Force
$pkg | Add-Member -NotePropertyName homepage -NotePropertyValue "$url#readme" -Force
$pkg | Add-Member -NotePropertyName bugs -NotePropertyValue ([pscustomobject]@{ url = "$url/issues" }) -Force
$json = $pkg | ConvertTo-Json -Depth 10
[System.IO.File]::WriteAllText($pkgPath, $json + "`n", (New-Object System.Text.UTF8Encoding($false)))
Write-Host "repository set to $url"
