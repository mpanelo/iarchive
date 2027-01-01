# Dot-sourcing defines helpers only. Downloads require explicit interactive consent.
function Invoke-ArchivePython {
    param([string[]]$ArgumentList)
    & uv @ArgumentList
    if ($LASTEXITCODE -ne 0) { throw 'Archive stopped. Keep the printed run and both drive folders; see the diagnostic above.' }
}

function Invoke-Archive {
    param([string]$RepoRoot, [string]$PrimaryDrive, [string]$SecondaryDrive, [string]$Album,
        [string]$Library = 'PrimarySync', [string]$Resume)
    if ($Resume -and ($PrimaryDrive -or $SecondaryDrive -or $Album -or $Library -ne 'PrimarySync')) {
        throw 'Use -Resume alone; the saved album and paths cannot change.'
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
        $arguments = @('run', '--locked', '--project', 'tools/cloud-probe', '--python', '3.12', 'python', 'tools/cloud-archive/archive.py')
        if ($Resume) {
            $arguments += @('--resume', $Resume)
        } else {
            $exe = Join-Path (Assert-SafeDirectory (Join-Path $RepoRoot 'target\release')) 'iarchive.exe'
            Assert-Check (Test-Path -LiteralPath $exe -PathType Leaf) 'Run setup.ps1 and test.ps1 first.'
            Assert-Check (-not ((Get-Item -LiteralPath $exe -Force).Attributes -band [IO.FileAttributes]::ReparsePoint)) 'Unsafe verifier executable.'
            if (-not $PrimaryDrive) { $PrimaryDrive = Read-Host 'Primary drive (for example D:; Enter cancels)' }
            if (-not $SecondaryDrive) { $SecondaryDrive = Read-Host 'Secondary drive (for example E:; Enter cancels)' }
            if (-not $PrimaryDrive -or -not $SecondaryDrive) { return }
            $primary = Get-ExternalDriveRoot $PrimaryDrive
            $secondary = Get-ExternalDriveRoot $SecondaryDrive
            Assert-Check ($primary -ne $secondary) 'Choose two different drive roots.'
            $arguments += @('--primary', $primary, '--secondary', $secondary, '--iarchive', $exe, '--library', $Library)
            if ($Album) { $arguments += @('--album', $Album) }
        }
        Invoke-ArchivePython $arguments
    } finally {
        Restore-ProjectEnvironment $environment
        [Console]::OutputEncoding = $oldEncoding
        $env:PYTHONUTF8 = $oldPythonUtf8
        Pop-Location
    }
}
