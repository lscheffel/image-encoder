<#
.SYNOPSIS
  Conversao em lote RESUMIVEL para AVIF ou WebP (PowerShell 5.1+).
  Mantem originais e estrutura de pastas. Pode interromper (Ctrl+C, fechar,
  desligar) e rodar de novo: o que ja foi convertido e pulado.

.EXAMPLE
  # AVIF q60 speed 6 (o ponto medido na amostra de 10)
  powershell -ExecutionPolicy Bypass -File .\converter-lote-resumivel-2026-12-17.ps1 `
      -Source 'E:\imgconv' -Dest 'E:\imgconv_avif' -Format avif -Quality 60

  # WebP q85 metodo 4 (alternativa rapida)
  powershell -ExecutionPolicy Bypass -File .\converter-lote-resumivel-2026-12-17.ps1 `
      -Source 'E:\imgconv' -Dest 'E:\imgconv_webp' -Format webp -Quality 85

  # Teste com 10 fotos antes do lote inteiro
  ... -Limit 10

.NOTAS
  - Resumivel de verdade: cada foto e codificada para um arquivo temporario
    .partial e so vira o arquivo final (rename) quando termina inteira.
    Arquivo final existente = foto pronta, nunca e refeita (salvo -Force).
  - Parciais orfaos de uma rodada interrompida sao limpos na rodada seguinte.
  - Trava contra duas instancias ao mesmo tempo no mesmo destino.
  - Falhas individuais nao param o lote: vao para falhas.csv no destino e
    sao tentadas de novo na proxima rodada.
  - Originais nunca sao tocados. Apagar original e decisao manual, depois
    de conferir contagem e amostras.
#>
[CmdletBinding()]
param(
    [string]$Source  = 'E:\imgconv',
    [string]$Dest    = 'E:\imgconv_avif',
    [ValidateSet('avif','webp')]
    [string]$Format  = 'avif',
    [int]$Quality    = 60,     # avif: 60 = ponto medido | webp: use 85
    [int]$Speed      = 6,      # avif: cpu-used (menor = menor arquivo, mais lento)
    [int]$Method     = 4,      # webp: compression_level (4 = mesmo tamanho do 6, mais rapido)
    [int]$Jobs       = 6,      # fotos em paralelo
    [int]$Limit      = 0,      # 0 = todas; >0 = so as N primeiras (teste)
    [int]$Universe   = 15000,  # total do acervo, so para projecao no resumo
    [switch]$Force,            # re-codifica mesmo se a saida ja existir
    [switch]$SemExif,          # nao copiar EXIF/XMP/GPS do original (padrao: copia)
    [switch]$SemSubpastas,     # so arquivos da raiz da origem, ignora subdiretorios
    [switch]$ModoMisto,        # PNG converte; JPG/WebP/MP4 copia como esta; duplicado nao-PNG com PNG gemeo e pulado
    [switch]$DryRun            # so mostra o que faria
)

$ErrorActionPreference = 'Stop'

# ---------- validacao ----------
if (-not (Test-Path -LiteralPath $Source)) { throw "Pasta de origem nao existe: $Source" }
$srcFull = (Resolve-Path -LiteralPath $Source).Path.TrimEnd('\')
New-Item -ItemType Directory -Force -Path $Dest | Out-Null
$dstFull = (Resolve-Path -LiteralPath $Dest).Path.TrimEnd('\')
if ($dstFull.Equals($srcFull, [StringComparison]::OrdinalIgnoreCase) -or
    $dstFull.StartsWith($srcFull + '\', [StringComparison]::OrdinalIgnoreCase)) {
    throw "Destino nao pode ficar dentro da origem (risco de reprocessar a propria saida)."
}
$ffmpeg = Get-Command ffmpeg -ErrorAction SilentlyContinue
if (-not $ffmpeg) { throw "ffmpeg nao encontrado. Instale: winget install --id Gyan.FFmpeg -e" }
$exiftool = $null
if (-not $SemExif) {
    $exiftool = Get-Command exiftool -ErrorAction SilentlyContinue
    if (-not $exiftool) { throw "exiftool nao encontrado (necessario p/ preservar EXIF). Instale: winget install --id OliverBetz.ExifTool -e  (ou rode com -SemExif)" }
}
$exifManifest = Join-Path $Dest '.exif-aplicado.txt'
$exifDone = @{}
if (-not $SemExif -and (Test-Path -LiteralPath $exifManifest)) {
    foreach ($line in Get-Content -LiteralPath $exifManifest) { if ($line) { $exifDone[$line] = $true } }
}

# trava: uma instancia por destino
$lockPath = Join-Path $dstFull '.conversao-em-andamento.lock'
if ((Test-Path -LiteralPath $lockPath) -and -not $DryRun) {
    $lockInfo = Get-Content -LiteralPath $lockPath -Raw -ErrorAction SilentlyContinue
    $lockPid = $null
    if ($lockInfo -match 'PID\s+(\d+)') { $lockPid = [int]$Matches[1] }
    if ($lockPid -and (Get-Process -Id $lockPid -ErrorAction SilentlyContinue)) {
        throw "Ja existe uma conversao rodando neste destino (PID $lockPid). Espere terminar ou interrompa aquela janela."
    }
    Write-Host "Trava orfa de rodada interrompida encontrada e removida. Retomando de onde parou."
    Remove-Item -LiteralPath $lockPath -Force
}
if (-not $DryRun) {
    "PID $PID iniciado em $(Get-Date -Format 'yyyy-MM-dd HH:mm:ss') formato=$Format qualidade=$Quality" |
        Set-Content -LiteralPath $lockPath -Encoding UTF8
}

try {
    # limpa parciais orfaos de rodada interrompida
    $stale = Get-ChildItem -LiteralPath $dstFull -Recurse -File -Filter '*.partial*' -ErrorAction SilentlyContinue
    if ($stale -and -not $DryRun) {
        Write-Host "Limpando $($stale.Count) arquivo(s) parcial(is) de rodada anterior..."
        $stale | Remove-Item -Force
    }

    # ---------- inventario ----------
    $exts = if ($ModoMisto) { @('.png', '.jpg', '.jpeg', '.webp', '.mp4', '.tif', '.tiff', '.bmp') }
            else { @('.png', '.jpg', '.jpeg', '.tif', '.tiff', '.bmp') }
    $all = @(Get-ChildItem -LiteralPath $srcFull -File -Recurse:(-not $SemSubpastas) |
             Where-Object { $exts -contains $_.Extension.ToLowerInvariant() } |
             Sort-Object FullName)
    if ($all.Count -eq 0) { throw "Nenhuma imagem encontrada em $srcFull" }
    if ($Limit -gt 0) { $all = @($all | Select-Object -First $Limit) }

    # monta tarefas, resolvendo colisao de nome (foto.png e foto.jpg -> mesmo foto.avif)
    $seen = @{}
    $pngBases = @{}
    if ($ModoMisto) { foreach ($f in $all) { if ($f.Extension -ieq '.png') { $pngBases[[IO.Path]::GetFileNameWithoutExtension($f.Name).ToLowerInvariant()] = $true } } }
    $dupSkipped = 0
    $tasks = [System.Collections.Generic.List[object]]::new()
    $skipped = 0
    foreach ($file in $all) {
        $rel = $file.FullName.Substring($srcFull.Length).TrimStart('\')
        if ($ModoMisto -and $file.Extension -ine '.png') {
            $baseKey = [IO.Path]::GetFileNameWithoutExtension($file.Name).ToLowerInvariant()
            if ($file.Extension -in @('.jpg', '.jpeg', '.webp') -and $pngBases.ContainsKey($baseKey)) {
                $dupSkipped++; continue   # gemeo do PNG que sera convertido
            }
            $outCopy = Join-Path $dstFull $rel
            if (-not $Force -and (Test-Path -LiteralPath $outCopy) -and (Get-Item -LiteralPath $outCopy).Length -gt 0) { $skipped++; continue }
            $tasks.Add([pscustomobject]@{ In = $file.FullName; Out = $outCopy; Rel = $rel; RelOut = $rel; Bytes = $file.Length; Mtime = $file.LastWriteTime; Mode = 'copy' })
            continue
        }
        $relOut = [IO.Path]::ChangeExtension($rel, $Format)
        if ($seen.ContainsKey($relOut.ToLowerInvariant())) {
            $relOut = [IO.Path]::Combine(
                [IO.Path]::GetDirectoryName($rel),
                [IO.Path]::GetFileNameWithoutExtension($rel) + '_' +
                $file.Extension.TrimStart('.').ToLowerInvariant() + '.' + $Format)
        }
        $seen[$relOut.ToLowerInvariant()] = $true
        $out = Join-Path $dstFull $relOut
        if (-not $Force -and (Test-Path -LiteralPath $out) -and (Get-Item -LiteralPath $out).Length -gt 0) {
            # ja convertida em rodada anterior: garante a data do original nela tambem
            if (-not $DryRun) { try { (Get-Item -LiteralPath $out).LastWriteTime = $file.LastWriteTime } catch { } }
            if (-not $SemExif -and -not $exifDone.ContainsKey($relOut)) {
                # convertida antes da preservacao de EXIF: so aplica os metadados
                $tasks.Add([pscustomobject]@{ In = $file.FullName; Out = $out; Rel = $rel; RelOut = $relOut; Bytes = $file.Length; Mtime = $file.LastWriteTime; Mode = 'exif' })
            } else { $skipped++ }
            continue
        }
        $tasks.Add([pscustomobject]@{ In = $file.FullName; Out = $out; Rel = $rel; RelOut = $relOut; Bytes = $file.Length; Mtime = $file.LastWriteTime; Mode = 'full' })
    }

    Write-Host ("Formato {0} q{1} | universo {2} | ja prontas (puladas) {3} | duplicados pulados {4} | a processar {5} | {6} em paralelo" -f `
        $Format, $Quality, $all.Count, $skipped, $dupSkipped, $tasks.Count, $Jobs)
    if ($DryRun) { Write-Host "DryRun: nada foi convertido."; return }
    if ($tasks.Count -eq 0) { Write-Host "Nada a fazer: lote ja completo."; return }

    # ---------- worker (roda em runspaces paralelos) ----------
    $worker = {
        param($Ffmpeg, $Exiftool, $Format, $Quality, $Speed, $Method, $In, $Out, $Mtime, $Mode)
        $tmp = $null
        try {
            if ($Mode -eq 'copy') {
                $dir = [IO.Path]::GetDirectoryName($Out)
                if (-not (Test-Path -LiteralPath $dir)) { New-Item -ItemType Directory -Force -Path $dir | Out-Null }
                $tmp = $Out + '.' + [Guid]::NewGuid().ToString('N').Substring(0,8) + '.partial'
                Copy-Item -LiteralPath $In -Destination $tmp
                Move-Item -LiteralPath $tmp -Destination $Out -Force
                try { (Get-Item -LiteralPath $Out).LastWriteTime = $Mtime } catch { }
                return @{ Ok = $true; OutBytes = 0; Erro = '' }
            }
            if ($Mode -eq 'exif') {
                & $Exiftool -m -q -q -overwrite_original -tagsFromFile $In `
                    '-EXIF:All' '-GPS:All' '-XMP:All' '--EXIF:Orientation' `
                    '--EXIF:ThumbnailImage' '--EXIF:ThumbnailLength' '--EXIF:ThumbnailOffset' $Out 2>$null
                if ($LASTEXITCODE -ne 0) { throw "exiftool exit $LASTEXITCODE" }
                try { (Get-Item -LiteralPath $Out).LastWriteTime = $Mtime } catch { }
                return @{ Ok = $true; OutBytes = 0; Erro = '' }
            }
            $dir = [IO.Path]::GetDirectoryName($Out)
            if (-not (Test-Path -LiteralPath $dir)) { New-Item -ItemType Directory -Force -Path $dir | Out-Null }
            $tmp = Join-Path $dir ([IO.Path]::GetFileNameWithoutExtension($Out) + '.' +
                   [Guid]::NewGuid().ToString('N').Substring(0,8) + '.partial.' + $Format)
            if ($Format -eq 'avif') {
                $crf = [int][Math]::Round((100 - $Quality) * 0.63)
                & $Ffmpeg -v error -y -i $In -c:v libaom-av1 -still-picture 1 `
                    -crf $crf -cpu-used $Speed -threads 1 -pix_fmt yuv420p $tmp 2>$null
            } else {
                & $Ffmpeg -v error -y -i $In -c:v libwebp -quality $Quality `
                    -compression_level $Method -preset picture $tmp 2>$null
            }
            if ($LASTEXITCODE -ne 0 -or -not (Test-Path -LiteralPath $tmp) -or (Get-Item -LiteralPath $tmp).Length -eq 0) {
                throw "ffmpeg exit $LASTEXITCODE"
            }
            if ($Exiftool) {
                & $Exiftool -m -q -q -overwrite_original -tagsFromFile $In `
                    '-EXIF:All' '-GPS:All' '-XMP:All' '--EXIF:Orientation' `
                    '--EXIF:ThumbnailImage' '--EXIF:ThumbnailLength' '--EXIF:ThumbnailOffset' $tmp 2>$null
                if ($LASTEXITCODE -ne 0) { throw "exiftool exit $LASTEXITCODE" }
            }
            Move-Item -LiteralPath $tmp -Destination $Out -Force
            # ffmpeg nao leva EXIF para o AVIF: sem isto, a data da foto morre
            # junto com o PNG. Carimba a data do original no arquivo de saida.
            try { (Get-Item -LiteralPath $Out).LastWriteTime = $Mtime } catch { }
            return @{ Ok = $true; OutBytes = (Get-Item -LiteralPath $Out).Length; Erro = '' }
        } catch {
            if ($tmp -and (Test-Path -LiteralPath $tmp)) { Remove-Item -LiteralPath $tmp -Force -ErrorAction SilentlyContinue }
            return @{ Ok = $false; OutBytes = 0; Erro = $_.Exception.Message }
        }
    }

    # ---------- execucao com throttle ----------
    $pool = [runspacefactory]::CreateRunspacePool(1, $Jobs)
    $pool.Open()
    $active = [System.Collections.Generic.List[object]]::new()
    $idx = 0; $done = 0; $failed = 0; $converted = 0; $outBytesTotal = 0L
    $failures = [System.Collections.Generic.List[object]]::new()
    $sw = [Diagnostics.Stopwatch]::StartNew()
    try {
        while ($idx -lt $tasks.Count -or $active.Count -gt 0) {
            while ($idx -lt $tasks.Count -and $active.Count -lt $Jobs) {
                $t = $tasks[$idx]; $idx++
                $ps = [powershell]::Create()
                $ps.RunspacePool = $pool
                $exifPath = if ($exiftool) { $exiftool.Source } else { $null }
                [void]$ps.AddScript($worker).AddArgument($ffmpeg.Source).AddArgument($exifPath).AddArgument($Format).
                    AddArgument($Quality).AddArgument($Speed).AddArgument($Method).
                    AddArgument($t.In).AddArgument($t.Out).AddArgument($t.Mtime).AddArgument($t.Mode)
                $active.Add([pscustomobject]@{ PS = $ps; Handle = $ps.BeginInvoke(); Task = $t })
            }
            Start-Sleep -Milliseconds 200
            foreach ($a in @($active | Where-Object { $_.Handle.IsCompleted })) {
                try { $res = $a.PS.EndInvoke($a.Handle) | Select-Object -First 1 }
                catch { $res = @{ Ok = $false; OutBytes = 0; Erro = $_.Exception.Message } }
                if (-not $res) { $res = @{ Ok = $false; OutBytes = 0; Erro = 'worker sem retorno' } }
                $a.PS.Dispose()
                [void]$active.Remove($a)
                $done++
                if ($res.Ok) {
                    if ($a.Task.Mode -eq 'full') { $converted++; $outBytesTotal += [long]$res.OutBytes }
                    if (-not $SemExif -and $a.Task.Mode -ne 'copy') { Add-Content -LiteralPath $exifManifest -Value $a.Task.RelOut -Encoding UTF8 }
                }
                else {
                    $failed++
                    $failures.Add([pscustomobject]@{
                        Arquivo = $a.Task.Rel; Erro = $res.Erro
                        Quando  = Get-Date -Format 'yyyy-MM-dd HH:mm:ss' })
                    Write-Warning "Falhou: $($a.Task.Rel) - $($res.Erro)"
                }
                if ($done % 25 -eq 0 -or $done -eq $tasks.Count) {
                    $rate = $done / [Math]::Max($sw.Elapsed.TotalSeconds, 0.001)
                    $etaH = ($tasks.Count - $done) / [Math]::Max($rate, 0.0001) / 3600
                    Write-Host ("{0}/{1} ({2:N1}%) | falhas {3} | {4:N2} fotos/s | ETA {5:N2} h" -f `
                        $done, $tasks.Count, (100.0 * $done / $tasks.Count), $failed, $rate, $etaH)
                }
            }
        }
    } finally {
        $pool.Close(); $pool.Dispose()
    }
    $sw.Stop()

    if ($failures.Count -gt 0) {
        $failures | Export-Csv -LiteralPath (Join-Path $dstFull 'falhas.csv') `
            -NoTypeInformation -Encoding UTF8 -Append
    }
    Write-Host ("`nConcluido: {0} convertidas, {1} falhas, {2} ja estavam prontas. Saida desta rodada: {3:N1} MB em {4:N2} h." -f `
        ($done - $failed), $failed, $skipped, ($outBytesTotal / 1MB), $sw.Elapsed.TotalHours)
    $okCount = $converted
    if ($okCount -gt 0) {
        $avgKB = ($outBytesTotal / 1KB) / $okCount
        $projGB = ($avgKB * $Universe) / 1MB
        $rateH = $okCount / [Math]::Max($sw.Elapsed.TotalHours, 0.0001)
        Write-Host ("Media {0:N0} KB/foto | projecao {1} fotos: {2:N1} GB | ritmo {3:N0} fotos/h, lote inteiro ~{4:N1} h neste ritmo" -f `
            $avgKB, $Universe, $projGB, $rateH, ($Universe / [Math]::Max($rateH, 0.001)))
    }
    if ($failed -gt 0) {
        Write-Host "Falhas em falhas.csv. Rode o mesmo comando de novo: so as que faltam sao tentadas."
    }
    Write-Host "Originais intactos em $srcFull"
}
finally {
    if (-not $DryRun -and (Test-Path -LiteralPath $lockPath)) {
        Remove-Item -LiteralPath $lockPath -Force -ErrorAction SilentlyContinue
    }
}
