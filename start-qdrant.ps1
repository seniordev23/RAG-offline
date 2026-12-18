$ErrorActionPreference = 'Stop'
Push-Location -LiteralPath $PSScriptRoot
try {
    $config = Get-Content -LiteralPath .\qdrant-config.yaml -Raw
    if ($config -notmatch '(?m)^\s*http_port:\s*(\d+)') { throw 'Missing http_port in qdrant-config.yaml' }
    $httpPort = [int]$Matches[1]
    if ($config -notmatch '(?m)^\s*grpc_port:\s*(\d+)') { throw 'Missing grpc_port in qdrant-config.yaml' }
    $grpcPort = [int]$Matches[1]
    $url = "http://127.0.0.1:$httpPort"
    $listeners = [System.Net.NetworkInformation.IPGlobalProperties]::GetIPGlobalProperties().GetActiveTcpListeners()

    if ($listeners.Port -contains $httpPort) {
        try {
            $server = Invoke-RestMethod -Uri "$url/" -TimeoutSec 5
            if ($server.title -ne 'qdrant - vector search engine') { throw 'Unexpected service response.' }
            Invoke-RestMethod -Uri "$url/readyz" -TimeoutSec 5 | Out-Null
        } catch {
            throw "Port $httpPort is busy and Qdrant readiness could not be verified. No new server started. $_"
        }
        Write-Output "Qdrant $($server.version) is already running. Dashboard: $url/dashboard"
        return
    }
    if ($listeners.Port -contains $grpcPort) {
        throw "gRPC port $grpcPort is already in use. No new server started."
    }

    & .\qdrant.exe --config-path .\qdrant-config.yaml
    if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
} finally {
    Pop-Location
}
