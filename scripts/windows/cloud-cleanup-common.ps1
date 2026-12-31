# Shared launcher implementation. Dot-sourcing this file launches nothing.
function Invoke-CloudPython {
    param([string[]]$ArgumentList)
    # Keep the console attached for getpass, MFA, y/N prompts and Ctrl+C.
    & uv @ArgumentList
    if ($LASTEXITCODE -ne 0) {
        if ($ArgumentList -contains 'tools/cloud-cleanup/inspect_cleanup.py') { throw 'Local inspection stopped. See the diagnostic above.' }
        throw "Cleanup stopped with exit code $LASTEXITCODE. Inspect its retained records before proceeding."
    }
}

function Invoke-CloudCleanup {
    param([string]$RepoRoot, [switch]$Prepare, [switch]$Reopen, [switch]$Recover, [switch]$Inspect, [string]$Draft, [string]$Album, [string]$Run,
        [string]$PrimaryDrive, [string]$SecondaryDrive)
    if (($Reopen -and ($Prepare -or $Recover -or $Album -or $Run)) -or ($Prepare -and ($Recover -or $Draft -or $Run)) -or ($Recover -and ($Draft -or $Album)) -or
        ($Inspect -and ($Prepare -or $Reopen -or $Recover -or $Draft -or $Album)) -or
        ($Run -and -not ($Recover -or $Inspect)) -or (($PrimaryDrive -or $SecondaryDrive) -and -not $Prepare)) {
        throw 'Use -Inspect or -Recover with optional -Run, -Reopen for a local review, -Prepare for five disposable album items, or cleanup with -Draft/-Album.'
    }
    $environment = $null
    $oldEncoding = [Console]::OutputEncoding
    $oldPythonUtf8 = $env:PYTHONUTF8
    Push-Location $RepoRoot
    try {
        Assert-WindowsHost
        [Console]::OutputEncoding = [Text.UTF8Encoding]::new($false)
        $env:PYTHONUTF8 = '1'
        $environment = Enter-ProjectEnvironment $RepoRoot
        Assert-UvVersion
        $env:UV_PROJECT_ENVIRONMENT = Assert-SafeDirectory (Join-Path $RepoRoot 'tools\cloud-probe\.venv')
        $arguments = @('run', '--locked', '--project', 'tools/cloud-probe', '--python', '3.12',
            'python', 'tools/cloud-cleanup/run.py')
        if ($Inspect) {
            $arguments[-1] = 'tools/cloud-cleanup/inspect_cleanup.py'
            if ($Run) { $arguments += @('--run', $Run) }
        } elseif ($Reopen) {
            $arguments[-1] = 'tools/cloud-cleanup/prepare_review.py'
            $arguments += '--reopen'
            if ($Draft) { $arguments += @('--resume', $Draft) }
        } elseif ($Prepare) {
            $exe = Join-Path (Assert-SafeDirectory (Join-Path $RepoRoot 'target\release')) 'iarchive.exe'
            Assert-Check (Test-Path -LiteralPath $exe -PathType Leaf) 'Run setup.ps1 and test.ps1 first.'
            Assert-Check (-not ((Get-Item -LiteralPath $exe -Force).Attributes -band [IO.FileAttributes]::ReparsePoint)) 'Unsafe verifier executable.'
            if (-not $PrimaryDrive) { $PrimaryDrive = Read-Host 'Primary drive (for example D:; Enter cancels)' }
            if (-not $SecondaryDrive) { $SecondaryDrive = Read-Host 'Secondary drive (for example E:; Enter cancels)' }
            if (-not $PrimaryDrive -or -not $SecondaryDrive) { return }
            $primary = Get-ExternalDriveRoot $PrimaryDrive
            $secondary = Get-ExternalDriveRoot $SecondaryDrive
            Assert-Check ($primary -ne $secondary) 'Choose two different drive roots.'
            $id = [guid]::NewGuid().ToString('N')
            $first = Get-DriveTestDirectory $primary $id
            $second = Get-DriveTestDirectory $secondary $id
            $arguments += @('--prepare', '--iarchive', $exe, '--primary-run', $first, '--secondary-run', $second)
            if ($Album) { $arguments += @('--album', $Album) }
        } elseif ($Recover) {
            $arguments += '--recover'
            if ($Run) { $arguments += @('--run', $Run) }
        } else {
            $arguments += @('--iarchive', (Join-Path $RepoRoot 'target\release\iarchive.exe'))
            if ($Draft) { $arguments += @('--draft', $Draft) }
            if ($Album) { $arguments += @('--album', $Album) }
        }
        Invoke-CloudPython $arguments
    } finally {
        Restore-ProjectEnvironment $environment
        [Console]::OutputEncoding = $oldEncoding
        $env:PYTHONUTF8 = $oldPythonUtf8
        Pop-Location
    }
}
