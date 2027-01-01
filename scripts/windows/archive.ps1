#Requires -Version 5.1
<#
.SYNOPSIS
Download one album into a new archive cycle, replicate it and verify both drives.
No cloud removal, pruning or changes to earlier archive cycles.
#>
[CmdletBinding()]
param([string]$PrimaryDrive, [string]$SecondaryDrive, [string]$Album, [string]$Library = 'PrimarySync', [string]$Resume)

Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'
$PSNativeCommandUseErrorActionPreference = $false
. (Join-Path $PSScriptRoot 'common.ps1')
. (Join-Path $PSScriptRoot 'archive-common.ps1')
$repoRoot = [IO.Path]::GetFullPath((Join-Path $PSScriptRoot '..\..'))
try {
    Invoke-Archive -RepoRoot $repoRoot -PrimaryDrive $PrimaryDrive -SecondaryDrive $SecondaryDrive -Album $Album -Library $Library -Resume $Resume
} catch {
    Write-Error $_.Exception.Message -ErrorAction Continue
    exit 1
}
exit 0
