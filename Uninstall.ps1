[CmdletBinding()]
param([switch]$RemoveCache, [switch]$KeepSkill, [switch]$NoPath)
# Removes the launcher, its PATH entry and the skill copies. -RemoveCache also deletes .forge\ (tools, downloads, test servers).
$ErrorActionPreference = 'Stop'
$root = $PSScriptRoot
$home_ = Join-Path $env:LOCALAPPDATA 'FiveMForge'
$binDir = Join-Path $home_ 'bin'
$userPath = [Environment]::GetEnvironmentVariable('Path', 'User')
if ($userPath -and -not $NoPath) {
  $parts = $userPath -split ';' | Where-Object { $_ -and ($_ -ne $binDir) }
  [Environment]::SetEnvironmentVariable('Path', ($parts -join ';'), 'User')
}
if (Test-Path $home_) { Remove-Item -Recurse -Force $home_ }
Write-Host 'launcher and PATH entry removed'
if (-not $KeepSkill) {
  foreach ($t in @((Join-Path $env:USERPROFILE '.claude\skills\fivem-forge'), (Join-Path $env:USERPROFILE '.agents\skills\fivem-forge'))) {
    if (Test-Path $t) { Remove-Item -Recurse -Force $t; Write-Host "skill removed: $t" }
  }
}
$cache = Join-Path $root '.forge'
if ($RemoveCache -and (Test-Path $cache)) { Remove-Item -Recurse -Force $cache; Write-Host 'tools, downloads and test servers removed' }
Write-Host 'uninstall done (source folder untouched)'
