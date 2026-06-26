#!/usr/bin/env pwsh
<#
Runs the same steps as .github/workflows/tests.yml locally, against
whichever `python` is on PATH (CI matrixes 3.9/3.12; this just checks one
interpreter at a time - rerun under a different interpreter to cover both).
#>

$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location $root

function Run-Step {
    param([string]$Name, [string[]]$Command)
    Write-Host "==> $Name" -ForegroundColor Cyan
    & $Command[0] $Command[1..($Command.Length - 1)]
    if ($LASTEXITCODE -ne 0) {
        Write-Host "FAILED: $Name" -ForegroundColor Red
        exit $LASTEXITCODE
    }
}

Write-Host "Using $(python --version)" -ForegroundColor Yellow

Run-Step "Install lint/type-check tools" @('python', '-m', 'pip', 'install', '-q', 'pyflakes', 'mypy')
Run-Step "Lint (pyflakes)" @('python', '-m', 'pyflakes', 'assembler.py', 'disassembler.py', 'opcodes.py', 'tests')
Run-Step "Type check (mypy)" @('python', '-m', 'mypy', 'assembler.py', 'disassembler.py', 'opcodes.py')
Run-Step "Golden-file example tests" @('python', 'tests/run_tests.py')
Run-Step "Unit tests (errors, round-trip)" @('python', '-m', 'unittest', 'discover', '-s', 'tests', '-p', 'test_*.py', '-v')

Write-Host "All CI steps passed." -ForegroundColor Green
