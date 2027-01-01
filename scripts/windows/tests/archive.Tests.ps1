#Requires -Version 5.1
# Launcher contract only: synthetic paths, no Python, accounts or actual drives.
Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'
. (Join-Path $PSScriptRoot '..\common.ps1')
. (Join-Path $PSScriptRoot '..\archive-common.ps1')
Assert-WindowsHost
$repoRoot = [IO.Path]::GetFullPath((Join-Path $PSScriptRoot '..\..\..'))
$run = New-FreshDirectory (Join-Path $repoRoot ('.smoke\archive-launcher-tests-' + [guid]::NewGuid().ToString('N')))
$fixture = New-FreshDirectory (Join-Path $run 'checkout with spaces')
$release = New-FreshDirectory (Join-Path $fixture 'target\release')
[IO.File]::WriteAllText((Join-Path $release 'iarchive.exe'), 'not executed')
$script:captured = @()
$script:fail = $false
function Assert-UvVersion { }
function Get-ExternalDriveRoot {
    param([string]$Drive)
    Assert-Check ($Drive -in @('D:', 'E:')) 'Unexpected test drive.'
    return $Drive + '\'
}
function Invoke-ArchivePython {
    param([string[]]$ArgumentList)
    Assert-Check ($PWD.Path -eq $fixture) 'Wrong working directory.'
    Assert-Check ($env:UV_PROJECT_ENVIRONMENT -eq (Join-Path $fixture 'tools\cloud-probe\.venv')) 'Wrong locked environment.'
    Assert-Check ($env:UV_CACHE_DIR -eq (Join-Path $fixture '.windows-sandbox\uv-cache')) 'Cache escaped checkout.'
    Assert-Check ($env:PYTHONUTF8 -eq '1') 'Missing UTF-8 mode.'
    $script:captured = @($ArgumentList)
    if ($script:fail) { throw 'Synthetic archive failure.' }
}
$before = @{}
foreach ($name in @('PATH', 'CARGO_HOME', 'RUSTUP_HOME', 'UV_PROJECT_ENVIRONMENT', 'UV_CACHE_DIR', 'TEMP', 'PYTHONUTF8')) {
    $before[$name] = [Environment]::GetEnvironmentVariable($name, 'Process')
}
$location = $PWD.Path
$encoding = [Console]::OutputEncoding.CodePage
foreach ($mode in @('new', 'failure', 'resume')) {
    $script:fail = $mode -eq 'failure'
    $failed = $false
    try {
        if ($mode -eq 'resume') {
            Invoke-Archive -RepoRoot $fixture -Resume 'C:\checkout with spaces\.smoke\archive-example'
        } else {
            Invoke-Archive -RepoRoot $fixture -PrimaryDrive 'D:' -SecondaryDrive 'E:' -Album 'Synthetic album'
        }
    } catch {
        Assert-Check ($_.Exception.Message -eq 'Synthetic archive failure.') 'Unexpected launcher failure.'
        $failed = $true
    }
    Assert-Check ($failed -eq $script:fail) 'Wrong failure result.'
    Assert-Check ($script:captured -contains '--locked' -and $script:captured -contains 'tools/cloud-archive/archive.py') 'Wrong archive entry point.'
    Assert-Check ($script:captured -notcontains 'tools/cloud-cleanup/run.py') 'Archive invoked cleanup.'
    if ($mode -eq 'resume') {
        Assert-Check ($script:captured -contains '--resume' -and $script:captured -notcontains '--iarchive') 'Resume changed the saved scope.'
    } else {
        Assert-Check ($script:captured -contains 'Synthetic album' -and $script:captured -contains '--primary' -and
            $script:captured -contains '--secondary' -and $script:captured -contains 'PrimarySync') 'Missing archive scope.'
    }
    foreach ($name in $before.Keys) {
        Assert-Check ([Environment]::GetEnvironmentVariable($name, 'Process') -ceq $before[$name]) "Environment leaked: $name"
    }
    Assert-Check ($PWD.Path -eq $location -and [Console]::OutputEncoding.CodePage -eq $encoding) 'Location or encoding leaked.'
}
foreach ($invalid in @(@{ Resume = 'saved'; Album = 'changed' }, @{ Resume = 'saved'; PrimaryDrive = 'D:' },
    @{ Resume = 'saved'; Library = 'different' }, @{ PrimaryDrive = 'D:'; SecondaryDrive = 'D:' })) {
    $rejected = $false
    try { Invoke-Archive -RepoRoot $fixture @invalid } catch { $rejected = $true }
    Assert-Check $rejected 'Invalid archive options were accepted.'
}
Write-Host 'PASS: archive launcher scoping, failure recovery and saved scope. No accounts accessed.'
