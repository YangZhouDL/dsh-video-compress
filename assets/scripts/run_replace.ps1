param(
    [Parameter(Mandatory=$true)][string]$Source,
    [string]$Tools = '',
    [int]$Workers = 4,
    [int]$Cq = 38,
    [string]$Ff = '',
    [string]$Encoder = '',
    [double]$MinMbps = 4.0,
    [double]$KeepThreshold = 0.95
)

$ErrorActionPreference = 'Continue'

# Resolve ffmpeg: explicit path > bundled copy staged to %TEMP% > PATH.
# Staging matters: on some machines ffmpeg started from inside a sandboxed workspace
# is denied writes to other drives, while a copy under %TEMP% works.
function Resolve-Ffmpeg([string]$explicit) {
    if ($explicit) {
        if (Test-Path -LiteralPath $explicit) { return (Resolve-Path -LiteralPath $explicit).Path }
        throw "ffmpeg not found: $explicit"
    }
    $bundledDir = Join-Path (Split-Path -Parent $PSScriptRoot) 'bin'
    $bundled = Join-Path $bundledDir 'ffmpeg.exe'
    if (Test-Path -LiteralPath $bundled) {
        $stageDir = Join-Path $env:TEMP 'video-compress\bin'
        $stageExe = Join-Path $stageDir 'ffmpeg.exe'
        $needCopy = $true
        if (Test-Path -LiteralPath $stageExe) {
            $a = (Get-Item -LiteralPath $stageExe).Length
            $b = (Get-Item -LiteralPath $bundled).Length
            if ($a -eq $b) { $needCopy = $false }
        }
        if ($needCopy) {
            New-Item -ItemType Directory -Force -Path $stageDir | Out-Null
            Get-ChildItem -LiteralPath $bundledDir -File | Copy-Item -Destination $stageDir -Force
        }
        return $stageExe
    }
    $cmd = Get-Command ffmpeg.exe -ErrorAction SilentlyContinue
    if ($cmd) { return $cmd.Source }
    throw 'ffmpeg not found: bundled bin missing and no ffmpeg.exe on PATH'
}

function Select-Encoder([string]$ff, [string]$prefer) {
    $candidates = if ($prefer) { @($prefer) } else { @('hevc_nvenc', 'hevc_qsv', 'hevc_amf', 'hevc_mf', 'libx265') }
    foreach ($enc in $candidates) {
        $extra = switch ($enc) {
            'hevc_nvenc' { @('-preset', 'p5') }
            'hevc_qsv'   { @('-preset', 'medium') }
            'hevc_amf'   { @('-quality', '5') }
            'libx265'    { @('-preset', 'medium', '-x265-params', 'log-level=error') }
            default      { @() }
        }
        $null = & $ff -hide_banner -v error -f lavfi -i 'color=c=black:s=256x256:d=0.2' -frames:v 3 -c:v $enc @extra -pix_fmt yuv420p -f null - 2>&1
        if ($LASTEXITCODE -eq 0) { return $enc }
    }
    return ''
}

$ff = Resolve-Ffmpeg $Ff
$enc = Select-Encoder $ff $Encoder
if (-not $enc) {
    Write-Host 'ERROR: no usable HEVC encoder (tried hevc_nvenc, hevc_qsv, hevc_amf, hevc_mf, libx265).'
    exit 1
}
Write-Host ("ffmpeg={0} encoder={1}" -f $ff, $enc)

if ($Tools) {
    $work = Join-Path $Tools 'work'
    $logs = Join-Path $Tools 'logs'
} else {
    $work = Join-Path $env:TEMP 'video-compress\work'
    $logs = Join-Path $env:TEMP 'video-compress\logs'
}
$script = Join-Path $PSScriptRoot 'replace_worker.ps1'
$logCsv = Join-Path $logs 'progress.csv'
New-Item -ItemType Directory -Force -Path $work, $logs | Out-Null

# pick videos worth re-encoding (skip already tiny ones)
$candidates = New-Object System.Collections.ArrayList
$skipped = New-Object System.Collections.ArrayList
foreach ($f in (Get-ChildItem -LiteralPath $Source -Recurse -File -Filter *.mp4 | Sort-Object Length -Descending)) {
    $i = (& $ff -hide_banner -i $f.FullName 2>&1) -join "`n"
    $m = [regex]::Match($i, 'bitrate:\s*(\d+)\s*kb/s')
    $kbps = if ($m.Success) { [int]$m.Groups[1].Value } else { 0 }
    if ($kbps -gt 0 -and $kbps -le ($MinMbps * 1000)) { [void]$skipped.Add($f.FullName.Substring($Source.Length).TrimStart('\')) }
    else { [void]$candidates.Add($f) }
}
Write-Host ("candidates={0} skipped_low_bitrate={1}" -f $candidates.Count, $skipped.Count)
if ($candidates.Count -eq 0) { Write-Host 'nothing to encode'; exit 0 }

# shards: greedy balance by bytes
$lists = @(); for ($i = 0; $i -lt $Workers; $i++) { $lists += ,(New-Object System.Collections.ArrayList) }
$loads = @(0) * $Workers
foreach ($f in $candidates) {
    $min = 0
    for ($i = 1; $i -lt $Workers; $i++) { if ($loads[$i] -lt $loads[$min]) { $min = $i } }
    [void]$lists[$min].Add($f)
    $loads[$min] += $f.Length
}
$encUtf8 = New-Object System.Text.UTF8Encoding($false)
for ($i = 0; $i -lt $Workers; $i++) {
    $rels = $lists[$i] | ForEach-Object { $_.FullName.Substring($Source.Length).TrimStart('\') }
    [System.IO.File]::WriteAllLines((Join-Path $work ("shard_{0}.txt" -f ($i + 1))), $rels, $encUtf8)
    Write-Host ("shard_{0}: files={1} GB={2:N1}" -f ($i + 1), $rels.Count, ($loads[$i] / 1GB))
}

$procs = @()
for ($i = 1; $i -le $Workers; $i++) {
    $outLog = Join-Path $logs ("worker_{0}.out" -f $i)
    $argList = @('-NoProfile', '-ExecutionPolicy', 'Bypass', '-File', $script,
                 '-Source', $Source,
                 '-ListFile', (Join-Path $work ("shard_{0}.txt" -f $i)),
                 '-Worker', ("h{0}" -f $i), '-Cq', "$Cq",
                 '-LogCsv', $logCsv, '-Ff', $ff,
                 '-Encoder', $enc, '-KeepThreshold', "$KeepThreshold")
    $p = Start-Process -FilePath 'powershell.exe' -ArgumentList $argList -PassThru -NoNewWindow -RedirectStandardOutput $outLog
    $procs += $p
    Write-Host ("started worker {0} pid {1}" -f $i, $p.Id)
}

foreach ($p in $procs) { try { Wait-Process -Id $p.Id -ErrorAction Stop } catch { } }

Get-ChildItem -LiteralPath $Source -Recurse -File -Filter '*.tmp.mp4' -Force -ErrorAction SilentlyContinue | Remove-Item -Force -ErrorAction SilentlyContinue

Write-Host 'ALL WORKERS FINISHED'
foreach ($i in 1..$Workers) {
    $outLog = Join-Path $logs ("worker_{0}.out" -f $i)
    if (Test-Path -LiteralPath $outLog) {
        Write-Host ("--- worker {0} tail ---" -f $i)
        Get-Content -LiteralPath $outLog -Tail 2 | ForEach-Object { Write-Host $_ }
    }
}
