$root = Split-Path -Parent $PSScriptRoot
$port = if ($env:STUB_PORT) { $env:STUB_PORT } else { "8000" }
Start-Process powershell -ArgumentList "-NoExit", "-Command", "Set-Location '$root'; python scripts\stub_api.py --port $port"
Start-Process powershell -ArgumentList "-NoExit", "-Command", "Set-Location '$root\web'; `$env:API_ORIGIN='http://127.0.0.1:$port'; npm run dev"

