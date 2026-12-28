param([int]$PriorPid = 0, [switch]$Qwen35, [int]$Slots = 16, [int]$Context = 16384)
$ErrorActionPreference = 'Continue'
if ($PriorPid) { Wait-Process -Id $PriorPid -ErrorAction SilentlyContinue }
for ($i=0; $i -lt 180; $i++) {
    & docker exec gambit-backend-1 python /tmp/wait_llm.py http://llm-server:8000 2>$null | Out-Null
    if ($LASTEXITCODE -eq 0) { break }
    Start-Sleep 5
}
if ($LASTEXITCODE -ne 0) { throw 'Original server not ready' }
$out='D:\ML\Outputs\llm-lab'
$temp='gambit-matched-llama'
$model = if ($Qwen35) { '/models/Qwen3.5-9B-GGUF/Qwen3.5-9B-Q4_K_M.gguf' } else { '/models/Qwen3-8B-GGUF/Qwen3-8B-Q4_K_M.gguf' }
$label = if ($Qwen35) { 'llama-qwen35-compact' } else { 'llama-qwen3-8b' }
if ($Slots -ne 16) { $label = "$label-slots$Slots" }
if ($Context -ne 16384) { $label = "$label-ctx$Context" }
try {
    & docker stop --timeout 60 ml_env-llm-server-1 | Out-Null
    & docker run -d --init --name $temp --gpus all --network ml_env_default `
      --network-alias llm-server --mount 'type=bind,source=D:/ML/Models,target=/models,readonly' `
      ghcr.io/ggml-org/llama.cpp:server-cuda -m $model `
      --host 0.0.0.0 --port 8000 --alias local-model --ctx-size $Context --n-gpu-layers 99 `
      --parallel $Slots --flash-attn on --batch-size 4096 --ubatch-size 1024 --kv-unified | Out-Null
    if ($LASTEXITCODE -ne 0) { throw 'Launch failed' }
    $ready=$false
    for ($i=0; $i -lt 180; $i++) {
        $used = (& nvidia-smi --query-gpu=memory.used --format=csv,noheader,nounits).Trim()
        if ([int]$used -gt 9216) { throw "GPU limit exceeded: $used MiB" }
        & docker exec gambit-backend-1 python /tmp/wait_llm.py "http://${temp}:8000" 2>$null | Out-Null
        if ($LASTEXITCODE -eq 0) { $ready=$true; break }; Start-Sleep 5
    }
    if (-not $ready) { throw 'Matched server failed to start' }
    foreach ($test in @(@{Name=$label; Corpus='/tmp/gambit-corpus.jsonl'; Parallel=12},
                         @{Name="$label-coding"; Corpus='/tmp/coding-corpus.jsonl'; Parallel=8})) {
        $name=$test.Name
        Write-Output "$(Get-Date -Format o) Starting $name"
        & docker exec -d gambit-backend-1 sh -c "python /tmp/benchmark.py --corpus $($test.Corpus) --url http://${temp}:8000 --parallel $($test.Parallel) --output /tmp/$name.json > /tmp/$name.log 2>&1; echo `$? > /tmp/$name.done"
        do { Start-Sleep 10; & docker exec gambit-backend-1 test -f "/tmp/$name.done" 2>$null } while ($LASTEXITCODE -ne 0)
        & docker cp "gambit-backend-1:/tmp/$name.json" "$out\$name.json" | Out-Null
        Write-Output "$(Get-Date -Format o) Finished $name"
    }
} finally {
    & docker stop --timeout 60 $temp 2>$null | Out-Null
    & docker rm $temp 2>$null | Out-Null
    & docker start ml_env-llm-server-1 | Out-Null
    Write-Output 'Restored original server'
}
