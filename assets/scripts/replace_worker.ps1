param(
    [Parameter(Mandatory=$true)][string]$Source,
    [Parameter(Mandatory=$true)][string]$ListFile,
    [Parameter(Mandatory=$true)][string]$Worker,
    [string]$LogCsv = '',
    [string]$Ff = '',
    [string]$Encoder = 'hevc_nvenc',
    [int]$Cq = 38,
    [double]$KeepThreshold = 0.95
)

$ErrorActionPreference = 'Continue'
$ProgressPreference = 'SilentlyContinue'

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
        if (-not (Test-Path -LiteralPath $stageExe) -or ((Get-Item -LiteralPath $stageExe).Length -ne (Get-Item -LiteralPath $bundled).Length)) {
            New-Item -ItemType Directory -Force -Path $stageDir | Out-Null
            Get-ChildItem -LiteralPath $bundledDir -File | Copy-Item -Destination $stageDir -Force
        }
        return $stageExe
    }
    $cmd = Get-Command ffmpeg.exe -ErrorAction SilentlyContinue
    if ($cmd) { return $cmd.Source }
    throw 'ffmpeg not found'
}

if (-not $LogCsv) {
    $logDir = Join-Path $env:TEMP 'video-compress\logs'
    New-Item -ItemType Directory -Force -Path $logDir | Out-Null
    $LogCsv = Join-Path $logDir 'progress.csv'
}
$ff = Resolve-Ffmpeg $Ff
$scripts = $PSScriptRoot

function Write-Row {
    param([string]$Status, [string]$Rel, [long]$SrcBytes, [long]$DstBytes, [double]$Seconds, [double]$Elapsed, [string]$Note)
    $line = '{0}|{1}|{2}|{3}|{4}|{5}|{6}|{7}' -f $Worker, $Status, $Rel, $SrcBytes, $DstBytes, [math]::Round($Seconds,2), [math]::Round($Elapsed,1), $Note
    for ($i = 0; $i -lt 5; $i++) {
        try { [System.IO.File]::AppendAllText($LogCsv, $line + "`r`n", [System.Text.Encoding]::UTF8); break }
        catch { Start-Sleep -Milliseconds (200 * ($i + 1)) }
    }
}

$list = Get-Content -LiteralPath $ListFile -Encoding UTF8 | Where-Object { $_.Trim().Length -gt 0 }
$total = $list.Count
$idx = 0
$swWorker = [Diagnostics.Stopwatch]::StartNew()
$srcTotal = 0L; $dstTotal = 0L; $kept = 0
$sourceAbs = (Resolve-Path -LiteralPath $Source).Path
$root = [System.IO.Path]::GetPathRoot($sourceAbs)

foreach ($rel in $list) {
    $idx++
    $srcPath = Join-Path $sourceAbs $rel
    if (-not (Test-Path -LiteralPath $srcPath)) {
        Write-Row 'MISSING' $rel 0 0 0 0 ''
        Write-Host "[$Worker $idx/$total] MISSING $rel"
        continue
    }
    if ($root -match '^[A-Za-z]:\\$') {
        try {
            $free = (New-Object System.IO.DriveInfo($root)).AvailableFreeSpace
            if ($free -lt 20GB) {
                Write-Host ("[{0}] LOW FREE SPACE on {1} {2:N1}GB - stopping" -f $Worker, $root, ($free/1GB))
                break
            }
        } catch { }
    }

    $srcItem = Get-Item -LiteralPath $srcPath
    $srcBytes = $srcItem.Length
    $srcWrite = $srcItem.LastWriteTime
    $srcCreate = $srcItem.CreationTime
    $tmpPath = $srcPath + '.tmp.mp4'
    if (Test-Path -LiteralPath $tmpPath) { Remove-Item -LiteralPath $tmpPath -Force -ErrorAction SilentlyContinue }

    $info = (& $ff -hide_banner -i $srcPath 2>&1) -join "`n"
    $srcSeconds = 0.0
    $m = [regex]::Match($info, 'Duration:\s*(\d+):(\d+):(\d+\.?\d*)')
    if ($m.Success) { $srcSeconds = [double]$m.Groups[1].Value * 3600 + [double]$m.Groups[2].Value * 60 + [double]$m.Groups[3].Value }
    $height = 0
    $mh = [regex]::Match($info, 'Video:[^\n]*?(\d{2,5})x(\d{2,5})')
    if ($mh.Success) { $height = [int]$mh.Groups[2].Value }
    $level = if ($height -ge 2160) { '6.1' } else { '5.1' }

    $encArgs = switch ($Encoder) {
        'hevc_nvenc' { @('-c:v', 'hevc_nvenc', '-preset', 'p5', '-tune', 'hq', '-rc', 'vbr', '-cq', "$Cq", '-b:v', '0', '-level', $level, '-bf', '3', '-spatial-aq', '1', '-temporal-aq', '1') }
        'hevc_qsv'   { @('-c:v', 'hevc_qsv', '-preset', 'medium', '-global_quality', "$Cq") }
        'hevc_amf'   { @('-c:v', 'hevc_amf', '-quality', '5', '-rc', 'cqp', '-qp_i', "$Cq", '-qp_p', "$Cq") }
        'hevc_mf'    { @('-c:v', 'hevc_mf', '-quality', [string][Math]::Max(1, [Math]::Min(100, 100 - 2 * $Cq))) }
        'libx265'    { @('-c:v', 'libx265', '-preset', 'medium', '-crf', "$Cq", '-x265-params', 'log-level=error') }
        default      { @() }
    }
    if (-not $encArgs -or $encArgs.Count -eq 0) {
        Write-Row 'FAIL' $rel $srcBytes 0 $srcSeconds 0 "unsupported encoder: $Encoder"
        continue
    }

    $ffArgs = @(
        '-hide_banner', '-nostdin', '-v', 'error', '-y',
        '-i', $srcPath,
        '-map', '0:v:0', '-map', '0:a?'
    ) + $encArgs + @(
        '-pix_fmt', 'yuv420p', '-profile:v', 'main', '-tag:v', 'hvc1',
        '-c:a', 'copy',
        '-map_metadata', '0', '-max_muxing_queue_size', '1024',
        $tmpPath
    )

    $sw = [Diagnostics.Stopwatch]::StartNew()
    $err = & $ff @ffArgs 2>&1 | Out-String
    $code = $LASTEXITCODE
    $sw.Stop()

    if ($code -ne 0 -or -not (Test-Path -LiteralPath $tmpPath)) {
        $note = ($err -replace '\s+', ' ')
        if ($note.Length -gt 300) { $note = $note.Substring($note.Length - 300) }
        Write-Row 'FAIL' $rel $srcBytes 0 $srcSeconds $sw.Elapsed.TotalSeconds $note
        Write-Host "[$Worker $idx/$total] FAIL $rel :: $note"
        Remove-Item -LiteralPath $tmpPath -Force -ErrorAction SilentlyContinue
        continue
    }

    # verify the temp file before touching the original (header probe, duration match, HEVC stream)
    $newBytes = (Get-Item -LiteralPath $tmpPath).Length
    $oinfo = (& $ff -hide_banner -i $tmpPath 2>&1) -join "`n"
    $dstSeconds = 0.0
    $m2 = [regex]::Match($oinfo, 'Duration:\s*(\d+):(\d+):(\d+\.?\d*)')
    if ($m2.Success) { $dstSeconds = [double]$m2.Groups[1].Value * 3600 + [double]$m2.Groups[2].Value * 60 + [double]$m2.Groups[3].Value }
    $badDur = ($srcSeconds -gt 1 -and [math]::Abs($dstSeconds - $srcSeconds) -gt 3)
    $badStream = ($oinfo -notmatch 'Video:\s*hevc')

    if ($badStream -or $badDur -or $newBytes -le 0) {
        $note = "verify failed stream=$($oinfo -match 'Video:') dur=$dstSeconds/$srcSeconds bytes=$newBytes"
        Write-Row 'FAIL' $rel $srcBytes 0 $srcSeconds $sw.Elapsed.TotalSeconds $note
        Write-Host "[$Worker $idx/$total] FAIL verify $rel"
        Remove-Item -LiteralPath $tmpPath -Force -ErrorAction SilentlyContinue
        continue
    }

    if ($newBytes -ge $srcBytes * $KeepThreshold) {
        Remove-Item -LiteralPath $tmpPath -Force -ErrorAction SilentlyContinue
        $kept++
        Write-Row 'KEEP' $rel $srcBytes $srcBytes $srcSeconds $sw.Elapsed.TotalSeconds 'encoded not smaller'
        Write-Host ("[{0} {1}/{2}] KEEP {3} ({4:N0}MB -> {5:N0}MB)" -f $Worker, $idx, $total, $rel, ($srcBytes/1MB), ($newBytes/1MB))
        continue
    }

    try {
        $bakPath = $srcPath + '.orig.mp4'
        if (Test-Path -LiteralPath $bakPath) { Remove-Item -LiteralPath $bakPath -Force }
        Move-Item -LiteralPath $srcPath -Destination $bakPath
        Move-Item -LiteralPath $tmpPath -Destination $srcPath
        Remove-Item -LiteralPath $bakPath -Force
        (Get-Item -LiteralPath $srcPath).LastWriteTime = $srcWrite
        (Get-Item -LiteralPath $srcPath).CreationTime = $srcCreate
    } catch {
        Write-Row 'FAIL' $rel $srcBytes $newBytes $srcSeconds $sw.Elapsed.TotalSeconds ("replace failed: " + $_.Exception.Message)
        Write-Host "[$Worker $idx/$total] FAIL replace $rel"
        continue
    }

    $srcTotal += $srcBytes; $dstTotal += $newBytes
    Write-Row 'OK' $rel $srcBytes $newBytes $srcSeconds $sw.Elapsed.TotalSeconds ''
    Write-Host ("[{0} {1}/{2}] OK {3} {4:N0}MB -> {5:N0}MB ({6:N0}%) {7:N0}s" -f $Worker, $idx, $total, $rel, ($srcBytes/1MB), ($newBytes/1MB), (100.0*$newBytes/[math]::Max($srcBytes,1)), $sw.Elapsed.TotalSeconds)
}

$swWorker.Stop()
Write-Host ("WORKER {0} DONE files={1} kept={2} saved_GB={3:N1} elapsed={4:N0}s" -f $Worker, $total, $kept, (($srcTotal-$dstTotal)/1GB), $swWorker.Elapsed.TotalSeconds)
