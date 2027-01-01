# PowerShell orchestration for Windows, macOS and Linux.
param(
    [switch]$UseDotNet,
    [string]$Python = "python",
    [switch]$FailOnQuarantine
)
$ErrorActionPreference = "Stop"
Push-Location (Join-Path $PSScriptRoot "..")
try {
    $pipelineArgs = @("-m", "datatrust")
    if ($UseDotNet) {
        & dotnet run --project dotnet/DataTrust.Extractor -- fixtures run/stage.json
        if ($LASTEXITCODE -ne 0) { throw "Extraction failed ($LASTEXITCODE)" }
        $pipelineArgs += @("--stage", "run/stage.json")
    }
    if ($FailOnQuarantine) { $pipelineArgs += "--fail-on-quarantine" }
    & $Python @pipelineArgs
    $result = $LASTEXITCODE
    if ($result -ne 0) { exit $result }
} finally { Pop-Location }
