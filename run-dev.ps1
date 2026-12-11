# Starts the backend (port 8472) and frontend (port 5173) together.
# Press Ctrl+C to stop both.
$root = $PSScriptRoot
$backend = Start-Process -PassThru -NoNewWindow -WorkingDirectory "$root\backend" `
    -FilePath "$root\backend\.venv\Scripts\python.exe" -ArgumentList "manage.py", "runserver", "8472"
$frontend = Start-Process -PassThru -NoNewWindow -WorkingDirectory "$root\frontend" `
    -FilePath "cmd.exe" -ArgumentList "/c", "npm run dev"

Write-Host "Backend:  http://127.0.0.1:8472"
Write-Host "Frontend: http://localhost:5173   (open this one)"
try {
    Wait-Process -Id $backend.Id, $frontend.Id
} finally {
    foreach ($p in $backend, $frontend) {
        if (-not $p.HasExited) { taskkill /PID $p.Id /T /F | Out-Null }
    }
}
