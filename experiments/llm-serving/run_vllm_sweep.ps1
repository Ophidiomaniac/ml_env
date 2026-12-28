# Run after the llama sweep. Requires the locally downloaded vLLM image and models.
param([string]$Output = 'D:\ML\Outputs\llm-lab')
$ErrorActionPreference = 'Continue'
$original = 'ml_env-llm-server-1'
$temporary = ''
$image = 'vllm/vllm-openai:v0.33.0'
$configs = @(
    @{ Name='vllm-qwen3-8b-eager-32'; Model='Qwen3-8B-AWQ'; Seqs=32; Batch=8192; Parallel=32; Corpus='/tmp/gambit-corpus.jsonl' },
    @{ Name='vllm-qwen3-8b-coding'; Model='Qwen3-8B-AWQ'; Seqs=16; Batch=4096; Parallel=8; Corpus='/tmp/coding-corpus.jsonl' }
)
try {
    & docker stop --time 60 $original | Out-Null
    if ($LASTEXITCODE -ne 0) { throw 'Could not stop original server' }
    foreach ($config in $configs) {
        $name = $config.Name
        $temporary = "gambit-$name"
        Write-Output "$(Get-Date -Format o) Starting $name"
        & docker run -d --init --name $temporary --gpus all --memory 8g --memory-swap 8g --ipc host --network ml_env_default `
            --network-alias llm-server --mount 'type=bind,source=D:/ML/Models,target=/models,readonly' `
            -e HF_HUB_OFFLINE=1 -e TRANSFORMERS_OFFLINE=1 $image `
            "/models/$($config.Model)" --served-model-name local-model `
            --host 0.0.0.0 --port 8000 --max-model-len 8192 --gpu-memory-utilization 0.65 --enforce-eager `
            --max-num-seqs $($config.Seqs) --max-num-batched-tokens $($config.Batch) `
            --enable-prefix-caching --reasoning-parser qwen3 --language-model-only | Out-Null
        if ($LASTEXITCODE -ne 0) { throw "Could not launch $name" }
        $ready = $false
        for ($i=0; $i -lt 180; $i++) {
            $used = (& nvidia-smi --query-gpu=memory.used --format=csv,noheader,nounits).Trim()
            if ($used -as [int] -gt 9216) { Write-Output "GPU exceeded 9 GiB: $used MiB"; break }
            & docker exec gambit-backend-1 python /tmp/wait_llm.py "http://${temporary}:8000" 2>$null | Out-Null
            if ($LASTEXITCODE -eq 0) { $ready=$true; break }
            $state = (& docker inspect $temporary --format '{{.State.Running}}').Trim()
            if ($state -ne 'true') { break }
            Start-Sleep 5
        }
        & docker logs $temporary *> (Join-Path $Output "$name-server.log")
        if (-not $ready) {
            Write-Output "$(Get-Date -Format o) $name failed to start; see server log"
            & docker stop --time 60 $temporary 2>$null | Out-Null
            & docker rm $temporary 2>$null | Out-Null
            $temporary = ''
            continue
        }
        & docker exec -d gambit-backend-1 sh -c `
            "rm -f /tmp/$name.done; python /tmp/benchmark.py --engine vllm --corpus $($config.Corpus) --url http://${temporary}:8000 --parallel $($config.Parallel) --output /tmp/$name.json > /tmp/$name.log 2>&1; echo `$? > /tmp/$name.done"
        if ($LASTEXITCODE -ne 0) { throw "Could not start benchmark $name" }
        $samples = Join-Path $Output "$name-gpu.csv"
        'timestamp_ist,memory_mib,utilization_pct' | Set-Content $samples
        do {
            $stamp = [DateTimeOffset]::UtcNow.ToOffset([TimeSpan]::FromMinutes(330)).ToString('o')
            $gpu = & nvidia-smi --query-gpu=memory.used,utilization.gpu --format=csv,noheader,nounits
            "$stamp,$gpu" | Add-Content $samples
            Start-Sleep 10
            & docker exec gambit-backend-1 test -f "/tmp/$name.done" 2>$null
        } while ($LASTEXITCODE -ne 0)
        $code = (& docker exec gambit-backend-1 cat "/tmp/$name.done").Trim()
        if ($code -ne '0') { throw "Benchmark failed for $name ($code)" }
        & docker cp "gambit-backend-1:/tmp/$name.json" (Join-Path $Output "$name.json") | Out-Null
        & docker logs $temporary *> (Join-Path $Output "$name-server.log")
        Write-Output "$(Get-Date -Format o) Finished $name"
        & docker stop --time 60 $temporary | Out-Null
        & docker rm $temporary | Out-Null
        $temporary = ''
    }
} finally {
    if ($temporary) {
        & docker stop --time 60 $temporary 2>$null | Out-Null
        & docker rm $temporary 2>$null | Out-Null
    }
    & docker start $original | Out-Null
    Write-Output "$(Get-Date -Format o) Restored original server"
}
