$ErrorActionPreference='Continue'
$out='D:\ML\Outputs\llm-lab'
foreach ($test in @(@{Name='deployed-50'; Args='--parallel 12'},
                     @{Name='deployed-single'; Args='--parallel 1 --sample-per-task 1 --stream'})) {
    $name=$test.Name
    & docker exec -d gambit-backend-1 sh -c "rm -f /tmp/$name.done; python /tmp/benchmark.py --url http://llm-gateway:8000 $($test.Args) --output /tmp/$name.json > /tmp/$name.log 2>&1; echo `$? > /tmp/$name.done"
    if ($LASTEXITCODE -ne 0) { throw 'Could not start verification' }
    $csv=Join-Path $out "$name-gpu.csv"
    'timestamp_ist,memory_mib,utilization_pct' | Set-Content $csv
    do {
        $stamp=[DateTimeOffset]::UtcNow.ToOffset([TimeSpan]::FromMinutes(330)).ToString('o')
        $gpu=& nvidia-smi --query-gpu=memory.used,utilization.gpu --format=csv,noheader,nounits
        "$stamp,$gpu" | Add-Content $csv
        Start-Sleep 10
        & docker exec gambit-backend-1 test -f "/tmp/$name.done" 2>$null
    } while ($LASTEXITCODE -ne 0)
    $code=(& docker exec gambit-backend-1 cat "/tmp/$name.done").Trim()
    if ($code -ne '0') { throw "Verification failed: $name" }
    & docker cp "gambit-backend-1:/tmp/$name.json" "$out\$name.json" | Out-Null
    Write-Output "Finished $name"
}
