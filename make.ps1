# Windows equivalent of the Makefile. Usage: powershell -File make.ps1 <target>
# Targets: check (default), lint, test, scan, names, emails, numbers, generate, calibrate,
#          extraction, preflight, costs, heldout, roundtrip, site, site-check
param([string]$Target = "check")
$ErrorActionPreference = "Stop"

function Invoke-Step([string[]]$Cmd) {
    & $Cmd[0] $Cmd[1..($Cmd.Length - 1)]
    if ($LASTEXITCODE) { exit $LASTEXITCODE }
}

$targets = @{
    lint      = { Invoke-Step uv, run, --locked, ruff, check, .
                  Invoke-Step uv, run, --locked, ruff, format, --check, . }
    test      = { Invoke-Step uv, run, --locked, pytest }
    scan      = { Invoke-Step uv, run, --locked, python, scripts/scan_personal.py, --history }
    names     = { Invoke-Step uv, run, --locked, python, scripts/check_real_names.py, --history }
    emails    = { Invoke-Step uv, run, --locked, python, scripts/check_commit_emails.py }
    numbers   = { Invoke-Step uv, run, --locked, python, scripts/check_numbers.py }
    generate  = { Invoke-Step uv, run, --locked, partsdb, generate }
    calibrate = { Invoke-Step uv, run, --locked, --group, calibrate, python, calibrate/measure.py }
    extraction = { Invoke-Step uv, run, --locked, partsdb, extraction }
    preflight = { Invoke-Step uv, run, --locked, partsdb, preflight }
    costs     = { Invoke-Step uv, run, --locked, partsdb, costs }
    heldout   = { Invoke-Step uv, run, --locked, partsdb, heldout }
    roundtrip = { Invoke-Step uv, run, --locked, partsdb, roundtrip }
    site      = { Invoke-Step uv, run, --locked, partsdb, site }
    "site-check" = { Invoke-Step uv, run, --locked, python, scripts/check_site_offline.py }
}

if ($Target -eq "check") {
    foreach ($t in "lint", "test", "scan", "names", "emails", "numbers") { & $targets[$t] }
} elseif ($targets.ContainsKey($Target)) {
    & $targets[$Target]
} else {
    Write-Error "Unknown target '$Target'. Use: check, $($targets.Keys -join ', ')"
}
