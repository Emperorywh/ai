[CmdletBinding()]
param(
  [Parameter(Mandatory=$true)][string[]]$Video,
  [string]$Script,
  [string]$Project,
  [string]$Runtime,
  [switch]$Analyze,
  [switch]$Demo
)
$ErrorActionPreference='Stop'
$defaults=Get-Content -LiteralPath (Join-Path $PSScriptRoot '..\assets\defaults.json') -Raw -Encoding UTF8 | ConvertFrom-Json
if (!$Runtime) { $Runtime = if ($env:KOUBO_RUNTIME) { $env:KOUBO_RUNTIME } else { $defaults.runtime } }
$Runtime=(Resolve-Path -LiteralPath $Runtime).Path
$py=Join-Path $Runtime 'python\python.exe'
if (!(Test-Path -LiteralPath $py -PathType Leaf)) {throw "Koubo runtime missing in $Runtime"}
$par=@('--runtime',$Runtime)
foreach ($inputPath in $Video) { $par+=@('--video',(Resolve-Path -LiteralPath $inputPath).Path) }
if ($Demo) { $par+='--demo' }
if ($Script) { $par+=@('--script',(Resolve-Path -LiteralPath $Script).Path) }
if ($Project) { $par+=@('--project',$ExecutionContext.SessionState.Path.GetUnresolvedProviderPathFromPSPath($Project)) }
if ($Analyze) { $par+='--analyze' }
& $py -I -B -X utf8 (Join-Path $PSScriptRoot 'new_project.py') @par
if ($LASTEXITCODE -ne 0) {throw "Koubo init failed ($LASTEXITCODE). See the previous message."}
