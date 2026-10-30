# Secure Gallery: one-command setup and self-check on Windows.
#
#   powershell -ExecutionPolicy Bypass -File scripts\setup.ps1
#
# 1. checks Git and Docker   
# 2. creates .env with random secrets (only if missing)
# 3. builds and starts the containers   
# 4. runs pytest in a throwaway Python container
# 5. runs the database security checks in a throwaway Postgres container
# Output is also written to .git\setup.log (inside .git, so it's never committed).

$ErrorActionPreference = 'Continue'
$Root = Split-Path -Parent $PSScriptRoot
Set-Location $Root
$Log = Join-Path $Root '.git\setup.log'
Set-Content -Path $Log -Value "setup.ps1 run at $(Get-Date -Format s) on $env:COMPUTERNAME" -Encoding UTF8

function Say([string]$m) { Write-Host $m; Add-Content -Path $Log -Value $m -Encoding UTF8 }
function Run([string]$exe, [string[]]$a) {
    Say "> $exe $($a -join ' ')"
    & $exe @a 2>&1 | ForEach-Object { Say "$_" }
    return $LASTEXITCODE
}
function New-Secret {
    $b = New-Object 'byte[]' 32
    [Security.Cryptography.RandomNumberGenerator]::Create().GetBytes($b)
    ($b | ForEach-Object { $_.ToString('x2') }) -join ''
}
$results = [ordered]@{}

# 1. Tools ---------------------------------------------------------------
Say "`n== 1. Tools"
foreach ($t in 'git', 'docker') {
    $c = Get-Command $t -ErrorAction SilentlyContinue
    if ($c) { Say "found $t at $($c.Source)" } else { Say "MISSING: $t" }
}
if (-not (Get-Command docker -ErrorAction SilentlyContinue)) {
    Say @"
Docker is not installed. In an ADMIN PowerShell run:
    wsl --install                              (then restart Windows)
    winget install -e --id Docker.DockerDesktop
Start Docker Desktop, accept the terms, wait for 'Engine running', then run this script again.
"@
    exit 1
}
docker info *> $null
if ($LASTEXITCODE -ne 0) { Say "Docker is installed but not running. Start Docker Desktop, wait for 'Engine running', then rerun."; exit 1 }
Run git @('--version') | Out-Null
Run docker @('--version') | Out-Null
Run docker @('compose', 'version') | Out-Null
Run git @('log', '--oneline', '-5') | Out-Null

# 2. .env ----------------------------------------------------------------
Say "`n== 2. .env"
$envFile = Join-Path $Root '.env'
if (Test-Path $envFile) {
    Say ".env already exists - keeping it (secrets not shown)."
} else {
    $text = @(
        "POSTGRES_PASSWORD=$(New-Secret)",
        "APP_DB_PASSWORD=$(New-Secret)",
        "SECRET_KEY=$(New-Secret)",
        "COOKIE_SECURE=true",
        "LOGIN_RATE_LIMIT=10 per minute"
    ) -join "`n"
    [IO.File]::WriteAllText($envFile, "$text`n")   # UTF-8, no BOM, LF line endings
    Say "created .env with three random 256-bit hex secrets"
}
$tracked = git ls-files .env
if ($tracked) { Say "WARNING: .env is tracked by Git!" } else { Say ".env is not tracked by Git (good, SR-13)" }

# 3. Containers ----------------------------------------------------------
Say "`n== 3. docker compose up --build"
$code = Run docker @('compose', 'up', '--build', '-d')
$healthy = $false
if ($code -eq 0) {
    for ($i = 0; $i -lt 40; $i++) {
        try {
            $r = Invoke-WebRequest -UseBasicParsing -TimeoutSec 3 'http://127.0.0.1:8000/health-flag'
            if ($r.StatusCode -eq 200) { $healthy = $true; break }
        } catch { }
        Start-Sleep -Seconds 3
    }
}
Run docker @('compose', 'ps') | Out-Null
$results['Containers up, /health-flag = ok (web reaches db)'] = $healthy
if (-not $healthy) { Run docker @('compose', 'logs', '--tail', '40') | Out-Null }

# 4. pytest --------------------------------------------------------------
Say "`n== 4. pytest (throwaway python:3.12-slim container)"
$code = Run docker @('run', '--rm', '-e', 'PYTHONDONTWRITEBYTECODE=1', '-v', "${Root}:/repo", '-w', '/repo', 'python:3.12-slim',
    'sh', '-c', 'pip install -q --root-user-action=ignore -r src/backend/requirements-dev.txt && pytest -q -p no:cacheprovider')
$results['pytest suite passes'] = ($code -eq 0)

# 5. Database security checks ---------------------------------------------
Say "`n== 5. Database security checks (throwaway postgres:16-alpine)"
docker rm -f pgtest *> $null
Run docker @('run', '--rm', '-d', '--name', 'pgtest', '-e', 'POSTGRES_PASSWORD=scratch', 'postgres:16-alpine') | Out-Null
for ($i = 0; $i -lt 30; $i++) {
    docker exec pgtest pg_isready -h 127.0.0.1 -U postgres -q *> $null
    if ($LASTEXITCODE -eq 0) { break }
    Start-Sleep -Seconds 2
}
Run docker @('exec', 'pgtest', 'psql', '-U', 'postgres', '-q', '-c', "CREATE ROLE gallery_app LOGIN PASSWORD 'scratch'") | Out-Null
foreach ($f in @('database/schema.sql', 'database/seed.sql', 'tests/security/schema_checks.sql')) {
    docker cp $f "pgtest:/tmp/$(Split-Path -Leaf $f)" *> $null
}
Run docker @('exec', 'pgtest', 'psql', '-U', 'postgres', '-q', '-v', 'ON_ERROR_STOP=1', '-f', '/tmp/schema.sql') | Out-Null
Run docker @('exec', 'pgtest', 'psql', '-U', 'postgres', '-v', 'ON_ERROR_STOP=1', '-f', '/tmp/seed.sql') | Out-Null
$out = & docker exec pgtest psql -U postgres -q -f /tmp/schema_checks.sql 2>&1 | ForEach-Object { "$_" }
$out | ForEach-Object { Say $_ }
$pass = @($out | Where-Object { $_ -match 'PASS:' }).Count
$fail = @($out | Where-Object { $_ -match 'FAIL:|ERROR:' }).Count
docker stop pgtest *> $null
Say "database checks: $pass PASS, $fail FAIL/ERROR"
$results["Database security checks ($pass PASS)"] = ($pass -gt 0 -and $fail -eq 0)

# Summary ------------------------------------------------------------------
Say "`n== Summary"
foreach ($k in $results.Keys) { Say ("[{0}] {1}" -f $(if ($results[$k]) { 'OK  ' } else { 'FAIL' }), $k) }
if ($healthy) { Say "`nOpen http://127.0.0.1:8000" }
Say "Stop: docker compose down     Reset the database too: docker compose down -v"
