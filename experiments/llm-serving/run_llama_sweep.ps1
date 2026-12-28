# Run from Windows PowerShell with Docker access. Results and GPU samples stay on D:.
param([string]$Output = 'D:\ML\Outputs\llm-lab')
$ErrorActionPreference = 'Stop'
New-Item -ItemType Directory -Force $Output | Out-Null
$original = 'ml_env-llm-server-1'
$temporary = 'gambit-llama-bench'
$image = 'ghcr.io/ggml-org/llama.cpp:server-cuda'
$configs = @(
    @{ Name='slots16-ctx65536'; Slots=16; Context=65536 },
    @{ Name='slots24-ctx65536'; Slots=24; Context=65536 },
    @{ Name='slots16-ctx32768'; Slots=16; Context=32768 }
)
function Invoke-DockerChecked([string[]]$Arguments) {
    & docker @Arguments
    if ($LASTEXITCODE -ne 0) { throw "Docker failed: $($Arguments[0])" }
}
try {
    Invoke-DockerChecked @('stop', $original)
    foreach ($config in $configs) {
        $name = $config.Name
        Write-Output "$(Get-Date -Format o) Starting $name"
        $temporary = "gambit-llama-bench-$name"
        Invoke-DockerChecked @('run','-d','--init','--name',$temporary,'--gpus','all',
            '--network','ml_env_default','--network-alias','llm-server',
            '--mount','type=bind,source=D:/ML/Models,target=/models,readonly',
            $image,'-m','/models/Qwen3.5-9B-GGUF/Qwen3.5-9B-Q4_K_M.gguf','--host','0.0.0.0','--port','8000',
            '--alias','local-model','--ctx-size',"$($config.Context)",'--n-gpu-layers','99',
            '--parallel',"$($config.Slots)",'--flash-attn','on','--batch-size','4096',
            '--ubatch-size','1024','--kv-unified') | Out-Null
        $ready = $false
        for ($i=0; $i -lt 180; $i++) {
            & docker exec gambit-backend-1 python /tmp/wait_llm.py "http://${temporary}:8000" 2>$null | Out-Null
            if ($LASTEXITCODE -eq 0) { $ready=$true; break }
            Start-Sleep 2
        }
        if (-not $ready) { throw "Server did not start for $name" }
        # Start detached using Docker's option before the container name.
        Invoke-DockerChecked @('exec','-d','gambit-backend-1','sh','-c',
            "rm -f /tmp/$name.done; python /tmp/benchmark.py --url http://${temporary}:8000 --parallel 12 --output /tmp/$name.json > /tmp/$name.log 2>&1; echo `$? > /tmp/$name.done")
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
        Invoke-DockerChecked @('cp',"gambit-backend-1:/tmp/$name.json",(Join-Path $Output "$name.json")) | Out-Null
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
