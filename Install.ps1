[CmdletBinding()]
param(
  [switch]$Test,
  [switch]$DryRun,
  [switch]$NoPath,
  [switch]$NoAgentIntegration,
  [switch]$Setup,
  [switch]$Ask
)
# Finds Python, or brings it, and hands over to src\fivemforge\begin.py, which does and says the rest.
# -Setup also downloads the tools for scripts, -Ask asks which tools, -NoPath leaves the user PATH alone, -Test runs the whole test suite.
$ErrorActionPreference = 'Stop'
$root = $PSScriptRoot
if (-not $root) { $root = (Get-Location).Path }
$own = Join-Path $root '.forge\tools\python\python.exe'

# The official Python package of python.org for build machines: complete, signed, unpacked into this folder, nothing in the system.
$pyVersion = '3.14.11'
$pyUrl = "https://api.nuget.org/v3-flatcontainer/python/$pyVersion/python.$pyVersion.nupkg"
$pySha = '8a4fa1ea5416120d30b6488ac4757cd0ccca3f132e3b7da22d696ccad30090ae'

function Test-Python([string]$exe) {
  # A Windows without Python has a python.exe that only opens the Store; it fails here like one that is too old.
  # Outer double, inner single quotes: Windows PowerShell 5.1 strips inner double quotes from native arguments.
  if (-not $exe) { return $false }
  try { $ok = & $exe -I -c "import sys; print(int(sys.version_info >= (3, 12)))" 2>$null } catch { return $false }
  return "$ok".Trim() -eq '1'
}

function Find-Python {
  $names = @($own)
  foreach ($n in 'python', 'python3') { $names += @(Get-Command $n -All -CommandType Application -ErrorAction SilentlyContinue | ForEach-Object { $_.Source }) }
  if (Get-Command py -CommandType Application -ErrorAction SilentlyContinue) {
    try { $names += "$(& py -3 -I -c "import sys; print(sys.executable)" 2>$null)".Trim() } catch { }
  }
  foreach ($d in (Join-Path $env:LOCALAPPDATA 'Programs\Python'), $env:ProgramFiles) {
    if ($d) { $names += @(Get-ChildItem (Join-Path $d 'Python3*\python.exe') -ErrorAction SilentlyContinue | Sort-Object FullName -Descending | ForEach-Object { $_.FullName }) }
  }
  foreach ($n in $names) { if ($n -and (Test-Path -LiteralPath $n) -and (Test-Python $n)) { return $n } }
  return $null
}

function Get-OwnPython {
  Write-Host "This PC has no Python 3.12 or newer. Bringing Python $pyVersion from python.org's package, 16 MB, into $root\.forge ..."
  [Net.ServicePointManager]::SecurityProtocol = [Net.ServicePointManager]::SecurityProtocol -bor [Net.SecurityProtocolType]::Tls12
  $ProgressPreference = 'SilentlyContinue'
  $new = Join-Path $root ('.forge\tools\python.new-' + $PID)
  New-Item -ItemType Directory -Force -Path $new | Out-Null
  try {
    $zip = Join-Path $new 'python.zip'
    try { Invoke-WebRequest -UseBasicParsing -Uri $pyUrl -OutFile $zip }
    catch { throw "Python could not be downloaded ($($_.Exception.Message)). Install Python 3.12 or newer from https://www.python.org/downloads/ and start this again." }
    $got = (Get-FileHash -Algorithm SHA256 -LiteralPath $zip).Hash.ToLower()
    if ($got -ne $pySha) { throw "The Python download is not the file it should be (SHA-256 $got). Do not use it; try again later." }
    Add-Type -AssemblyName System.IO.Compression.FileSystem
    [IO.Compression.ZipFile]::ExtractToDirectory($zip, (Join-Path $new 'all'))
    $dest = Join-Path $root '.forge\tools\python'
    if (Test-Path -LiteralPath $dest) { Remove-Item -Recurse -Force -LiteralPath $dest }
    Move-Item -LiteralPath (Join-Path $new 'all\tools') -Destination $dest
  } finally { Remove-Item -Recurse -Force -LiteralPath $new -ErrorAction SilentlyContinue }
  if (-not (Test-Python $own)) { throw 'The Python that was unpacked does not start. Install Python 3.12 or newer from https://www.python.org/downloads/ and start this again.' }
  return $own
}

if (-not (Test-Path -LiteralPath (Join-Path $root 'src\start.py'))) { throw "The rest of FiveM-Forge is not beside this file. Unpack the whole zip into a folder first, then start it there." }
$python = Find-Python
if (-not $python -and $DryRun) {
  Write-Host "Dry run: nothing will be changed. This PC has no Python 3.12 or newer: Python $pyVersion (16 MB) would be unpacked into $root\.forge first."
  return
}
if (-not $python) { $python = Get-OwnPython }

$say = @('--begin')
if ($DryRun) { $say += '--dry-run' }
if ($NoPath) { $say += '--no-path' }
if ($NoAgentIntegration) { $say += '--no-skill' }
if ($Ask) { $say += '--ask' } elseif ($Setup) { $say += '--setup' }
if ($Test) { $say += '--test' }
& $python -X utf8 (Join-Path $root 'src\start.py') @say
exit $LASTEXITCODE
