param([Parameter(Position=0,ValueFromRemainingArguments=$true)][string[]]$Stage=@("inspect"))
$ErrorActionPreference='Stop'
$project=Get-Content -Encoding UTF8 -LiteralPath (Join-Path $PSScriptRoot 'project.json') -Raw | ConvertFrom-Json
$rt=[IO.Path]::GetFullPath($project.runtime)
$cache=[IO.Path]::GetFullPath($project.cache)
$python=Join-Path $rt 'python\python.exe'
if (!(Test-Path -LiteralPath $python)) {throw "Runtime missing: $python"}
$keys=@('PYTHONUTF8','PYTHONPATH','PYTHONNOUSERSITE','PYTHONDONTWRITEBYTECODE','PATH','TMP','TEMP')
$before=@{}
foreach($k in $keys) { $before[$k]=[Environment]::GetEnvironmentVariable($k,'Process') }
try {
    $env:PYTHONUTF8='1'
    $env:PYTHONPATH=Join-Path $rt 'extras'
    $env:PYTHONNOUSERSITE='1'
    $env:PYTHONDONTWRITEBYTECODE='1'
    $env:PATH=(Join-Path $rt 'bin')+';'+$env:PATH
    $env:TMP=$cache
    $env:TEMP=$cache
    & $python -u (Join-Path $PSScriptRoot 'run.py') @Stage
    if ($LASTEXITCODE -ne 0) { throw "Stage failed ($LASTEXITCODE)" }
} finally {
    foreach($k in $keys) { [Environment]::SetEnvironmentVariable($k,$before[$k],'Process') }
}
