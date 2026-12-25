<#
.SYNOPSIS
  Inventario SOMENTE LEITURA do acervo misto: conta e pesa por formato e por
  faixa de tamanho, acha duplicados de mesmo nome em formatos diferentes e
  gera inventario.csv + resumo-inventario.txt na pasta atual.
  Nao converte, nao move, nao apaga nada.

.EXAMPLE
  powershell -ExecutionPolicy Bypass -File .\inventario-acervo-2026-12-17.ps1 -Source 'E:\PASTA_DO_ACERVO'
#>
[CmdletBinding()]
param(
    [Parameter(Mandatory = $true)]
    [string]$Source,
    [string]$OutDir = (Get-Location).Path,
    [switch]$SemSubpastas   # so arquivos da raiz da pasta, ignora subdiretorios
)
$ErrorActionPreference = 'Stop'
if (-not (Test-Path -LiteralPath $Source)) { throw "Pasta nao existe: $Source" }
$srcFull = (Resolve-Path -LiteralPath $Source).Path.TrimEnd('\')

$files = if ($SemSubpastas) { @(Get-ChildItem -LiteralPath $srcFull -File) }
         else { @(Get-ChildItem -LiteralPath $srcFull -Recurse -File) }
Write-Host "Arquivos encontrados: $($files.Count)"

$rows = foreach ($f in $files) {
    $ext = $f.Extension.ToLowerInvariant().TrimStart('.')
    if (-not $ext) { $ext = '(sem extensao)' }
    $mb = $f.Length / 1MB
    $faixa = if     ($mb -lt 0.1) { 'a. <100KB' }
             elseif ($mb -lt 0.5) { 'b. 100-500KB' }
             elseif ($mb -lt 1)   { 'c. 500KB-1MB' }
             elseif ($mb -lt 2)   { 'd. 1-2MB' }
             elseif ($mb -lt 4)   { 'e. 2-4MB' }
             elseif ($mb -lt 7)   { 'f. 4-7MB' }
             else                 { 'g. >7MB' }
    [pscustomobject]@{
        Relativo = $f.FullName.Substring($srcFull.Length).TrimStart('\')
        Nome     = $f.Name
        Base     = [IO.Path]::GetFileNameWithoutExtension($f.Name)
        Pasta    = [IO.Path]::GetDirectoryName($f.FullName.Substring($srcFull.Length).TrimStart('\'))
        Ext      = $ext
        KB       = [Math]::Round($f.Length / 1KB, 1)
        Faixa    = $faixa
        Modificado = $f.LastWriteTime.ToString('yyyy-MM-dd HH:mm:ss')
    }
}

# duplicados: mesmo nome-base na mesma pasta, formatos diferentes
$dupKeys = @{}
$rows | Group-Object { "$($_.Pasta)|$($_.Base.ToLowerInvariant())" } |
    Where-Object { $_.Count -gt 1 } | ForEach-Object { $dupKeys[$_.Name] = $_.Count }
foreach ($r in $rows) {
    $k = "$($r.Pasta)|$($r.Base.ToLowerInvariant())"
    $r | Add-Member -NotePropertyName Duplicado -NotePropertyValue ($dupKeys.ContainsKey($k))
}

$csvPath = Join-Path $OutDir 'inventario.csv'
$rows | Export-Csv -LiteralPath $csvPath -NoTypeInformation -Encoding UTF8

$txt = [System.Collections.Generic.List[string]]::new()
$txt.Add("Inventario de $srcFull em $(Get-Date -Format 'yyyy-MM-dd HH:mm:ss')")
$txt.Add("Total: $($rows.Count) arquivos, $([Math]::Round(($rows | Measure-Object KB -Sum).Sum / 1MB, 2)) GB")
$txt.Add('')
$txt.Add('== Por formato ==')
$rows | Group-Object Ext | Sort-Object { ($_.Group | Measure-Object KB -Sum).Sum } -Descending |
    ForEach-Object {
        $gb = [Math]::Round(($_.Group | Measure-Object KB -Sum).Sum / 1MB, 2)
        $med = [Math]::Round(($_.Group | Measure-Object KB -Average).Average, 0)
        $txt.Add(("{0,-14} {1,7} arquivos  {2,8} GB  media {3} KB" -f $_.Name, $_.Count, $gb, $med))
    }
$txt.Add('')
$txt.Add('== Por formato x faixa de tamanho (arquivos / GB) ==')
foreach ($g in ($rows | Group-Object Ext | Sort-Object Count -Descending)) {
    $txt.Add("-- $($g.Name) ($($g.Count))")
    $g.Group | Group-Object Faixa | Sort-Object Name | ForEach-Object {
        $gb = [Math]::Round(($_.Group | Measure-Object KB -Sum).Sum / 1MB, 2)
        $txt.Add(("   {0,-14} {1,7} arquivos  {2,8} GB" -f $_.Name, $_.Count, $gb))
    }
}
$dupCount = @($rows | Where-Object Duplicado).Count
$txt.Add('')
$txt.Add("== Duplicados de mesmo nome em formatos diferentes: $dupCount arquivos em $($dupKeys.Count) grupos ==")
$rows | Where-Object Duplicado | Sort-Object Pasta, Base |
    Select-Object -First 30 | ForEach-Object { $txt.Add("   $($_.Relativo)  ($($_.KB) KB)") }
if ($dupCount -gt 30) { $txt.Add("   ... lista completa no inventario.csv (coluna Duplicado)") }
$txt.Add('')
$txt.Add('== 20 maiores arquivos ==')
$rows | Sort-Object KB -Descending | Select-Object -First 20 |
    ForEach-Object { $txt.Add("   $($_.KB) KB  $($_.Relativo)") }

$txtPath = Join-Path $OutDir 'resumo-inventario.txt'
$txt | Set-Content -LiteralPath $txtPath -Encoding UTF8
$txt | ForEach-Object { Write-Host $_ }
Write-Host "`nDetalhe completo em $csvPath"
