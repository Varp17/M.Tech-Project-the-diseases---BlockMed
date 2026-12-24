@echo off
title Stop BlockMed Research Services
cd /d "%~dp0"

echo ================================================================================
echo Stopping Managed BlockMed Research Processes (ports 8000 / 8545)
echo ================================================================================
echo Note: User databases and local blockchain state are preserved.

powershell -NoProfile -Command "$ports = 8000,8545; foreach ($p in $ports) { $conns = Get-NetTCPConnection -LocalPort $p -State Listen -ErrorAction SilentlyContinue; foreach ($c in $conns) { $proc = Get-Process -Id $c.OwningProcess -ErrorAction SilentlyContinue; if ($proc -and ($proc.ProcessName -match 'python|node')) { Write-Host ('Stopping ' + $proc.ProcessName + ' (PID ' + $proc.Id + ') on port ' + $p); Stop-Process -Id $proc.Id -Force -ErrorAction SilentlyContinue } else { Write-Host ('Skipping non-BlockMed process on port ' + $p) } } }"

echo Done.
pause
