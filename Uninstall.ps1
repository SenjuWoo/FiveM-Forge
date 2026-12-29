[CmdletBinding()]
param([switch]$RemoveCache, [switch]$KeepSkill, [switch]$NoPath)
# Removes the launcher, its PATH entry and the skill copies. -RemoveCache also deletes the downloaded tools and caches in .forge\.
$ErrorActionPreference = 'Stop'
$say = @('uninstall')
if ($KeepSkill) { $say += '--no-skill' }
if ($NoPath) { $say += '--no-path' }
$launcher = Join-Path $PSScriptRoot 'fivemforge.cmd'
if ($RemoveCache) { & $launcher clean everything --yes }
& $launcher @say
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
Write-Host 'uninstall done (this folder is untouched, delete it when you like)'
