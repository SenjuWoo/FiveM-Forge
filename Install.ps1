[CmdletBinding()]
param(
  [switch]$Test,
  [switch]$DryRun,
  [switch]$NoPath,
  [switch]$NoAgentIntegration,
  [switch]$Setup
)
# Installs the launcher (on the user PATH) and the agent skill. Tools and caches stay in this folder's .forge\.
# -Test also runs the whole test suite (minutes). -NoPath leaves the user PATH alone.
# -Setup also downloads and builds the default components (test engine, framework libraries, data).
$ErrorActionPreference = 'Stop'
$root = $PSScriptRoot
if (-not $root) { $root = (Get-Location).Path }
$binDir = Join-Path $env:LOCALAPPDATA 'FiveMForge\bin'
$launcher = Join-Path $binDir 'fivemforge.cmd'
$shLauncher = Join-Path $binDir 'fivemforge'
$skillSrc = Join-Path $root 'skills\fivem-forge'
$skillTargets = @(
  (Join-Path $env:USERPROFILE '.claude'),
  (Join-Path $env:USERPROFILE '.agents'),
  (Join-Path $env:LOCALAPPDATA 'hermes')
) | Where-Object { Test-Path $_ } | ForEach-Object { Join-Path $_ 'skills' }

Write-Host '== FiveM-Forge install =='
Write-Host "root: $root"

$py = Get-Command python -ErrorAction SilentlyContinue
if (-not $py) { throw 'python not found on PATH. Install Python 3.12 or newer from https://www.python.org/downloads/, open a new shell and run this again.' }
# Outer double, inner single quotes: Windows PowerShell 5.1 strips inner double quotes from native arguments.
$probe = & $py.Source -c "import sys; print(getattr(sys, '_base_executable', sys.executable)); print(int(sys.version_info >= (3, 12)))"
if ($LASTEXITCODE -ne 0 -or -not $probe) { throw "python probe failed with $($py.Source) (exit $LASTEXITCODE)" }
if (([string]$probe[1]).Trim() -ne '1') { throw 'Python 3.12 or newer is needed' }
$basePy = ([string]$probe[0]).Trim()
if (-not (Test-Path -LiteralPath $basePy)) { $basePy = $py.Source }
Write-Host "base python: $basePy"

if ($DryRun) {
  Write-Host 'Dry run: nothing will be changed.'
  Write-Host "  venv:     $root\.venv (standard library only, no packages)"
  Write-Host "  launcher: $launcher (added to the user PATH)"
  if (-not $NoAgentIntegration) { foreach ($t in $skillTargets) { Write-Host "  agent skill: $t\fivem-forge" } }
  return
}

& $basePy -m venv --without-pip (Join-Path $root '.venv')
if ($LASTEXITCODE -ne 0) { throw 'could not create the virtual environment' }
New-Item -ItemType Directory -Force -Path $binDir | Out-Null
$ascii = [Text.Encoding]::ASCII
$cmdText = "@echo off`r`ncall `"$root\fivemforge.cmd`" %*`r`nexit /b %ERRORLEVEL%`r`n"
if ($root -match '[^\x00-\x7F]') { $cmdText = "@echo off`r`nchcp 65001 >nul`r`ncall `"$root\fivemforge.cmd`" %*`r`nexit /b %ERRORLEVEL%`r`n"; $ascii = New-Object Text.UTF8Encoding($false) }
[IO.File]::WriteAllText($launcher, $cmdText, $ascii)
# Git Bash cannot pass quoted arguments through a .cmd, so it gets the shell launcher.
$shText = "#!/bin/sh`nexec sh '" + $root.Replace('\', '/').Replace("'", "'\''") + "/fivemforge' " + '"$@"' + "`n"
[IO.File]::WriteAllText($shLauncher, $shText, (New-Object Text.UTF8Encoding($false)))
# What was just made has to answer, called from a folder that is not this one.
Push-Location $binDir
try { $answer = & $launcher --version } finally { Pop-Location }
if ($LASTEXITCODE -ne 0 -or "$answer" -notmatch '^\d+\.\d+\.\d+') { throw "the installed launcher does not work: $launcher" }
Write-Host "launcher works: $answer"
$userPath = [string][Environment]::GetEnvironmentVariable('Path', 'User')
if (-not $NoPath -and ($userPath -split ';') -notcontains $binDir) {
  [Environment]::SetEnvironmentVariable('Path', ($userPath.TrimEnd(';') + ';' + $binDir).TrimStart(';'), 'User')
  Write-Host "added $binDir to the user PATH (restart the shell)"
}
if (-not $NoAgentIntegration) {
  if (-not $skillTargets) {
    Write-Host "no agent skills folder found. Copy $skillSrc into your agent's skills folder, or for Hermes register the MCP server: command 'python', args '$root\forge_mcp.py' (stdio; see README.md 'For AI agents')."
  }
  foreach ($t in $skillTargets) {
    $dst = Join-Path $t 'fivem-forge'
    if (Test-Path $dst) {
      # Back up the installed copy, then replace it: copying a folder onto an existing one nests it.
      $bak = Join-Path $env:TEMP ('fivemforge-skill-backup-' + (Get-Date -Format 'yyyyMMdd-HHmmss-fff'))
      Copy-Item -Recurse -Force $dst $bak
      Remove-Item -Recurse -Force $dst
    }
    New-Item -ItemType Directory -Force -Path $dst | Out-Null
    Copy-Item -Recurse -Force (Join-Path $skillSrc '*') $dst
    Write-Host "skill installed: $dst"
  }
}
if ($Setup) {
  & (Join-Path $root 'fivemforge.cmd') setup
  if ($LASTEXITCODE -ne 0) { Write-Host 'some components are not ready; see: fivemforge doctor' }
}
if ($Test) {
  & (Join-Path $root '.venv\Scripts\python.exe') (Join-Path $root 'tests\run_tests.py')
  if ($LASTEXITCODE -ne 0) { throw 'installed, but tests failed' }
}
Write-Host 'done. Open a new shell, then: fivemforge doctor'
