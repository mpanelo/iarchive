#Requires -Version 5.1
<#
.SYNOPSIS
Prepare a disposable review, run saved cleanup, or inspect read-only recovery.
Account access, downloads and removal require separate y/N confirmations.
#>
[CmdletBinding()]
param([switch]$Prepare, [switch]$Reopen, [switch]$Recover, [switch]$Inspect, [string]$Draft, [string]$Album, [string]$Run,
    [string]$PrimaryDrive, [string]$SecondaryDrive)

Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'
$PSNativeCommandUseErrorActionPreference = $false
. (Join-Path $PSScriptRoot 'common.ps1')
. (Join-Path $PSScriptRoot 'cloud-cleanup-common.ps1')
$repoRoot = [IO.Path]::GetFullPath((Join-Path $PSScriptRoot '..\..'))
try {
    Invoke-CloudCleanup -RepoRoot $repoRoot -Inspect:$Inspect -Reopen:$Reopen -Prepare:$Prepare -Recover:$Recover -Draft $Draft -Album $Album -Run $Run `
        -PrimaryDrive $PrimaryDrive -SecondaryDrive $SecondaryDrive
} catch {
    Write-Error $_.Exception.Message -ErrorAction Continue
    exit 1
}
exit 0
