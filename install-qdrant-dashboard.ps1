$ErrorActionPreference = 'Stop'
$destination = Join-Path $PSScriptRoot 'static'
if (Test-Path -LiteralPath (Join-Path $destination 'index.html')) {
    Write-Output 'Qdrant dashboard is already installed.'
    return
}
if (Test-Path -LiteralPath $destination) {
    throw "Existing folder $destination has no index.html. Check its contents before installing."
}

$stage = Join-Path $PSScriptRoot ('.dashboard-' + [guid]::NewGuid())
New-Item -ItemType Directory -Path $stage | Out-Null
$archive = Join-Path $stage 'dist-qdrant.zip'
$dist = Join-Path $stage 'dist'
$url = 'https://github.com/qdrant/qdrant-web-ui/releases/download/v0.2.21/dist-qdrant.zip'
Invoke-WebRequest -UseBasicParsing -Uri $url -OutFile $archive
if ((Get-FileHash -LiteralPath $archive -Algorithm SHA256).Hash -ne '04394a5ea0c3f508a689ea0e03a92b5b48a560daa779800f0ce9fe6ff1388a63') {
    throw 'Dashboard checksum mismatch. Installation stopped.'
}
Expand-Archive -LiteralPath $archive -DestinationPath $stage
if (!(Test-Path -LiteralPath (Join-Path $dist 'index.html'))) {
    throw 'Dashboard archive is missing dist/index.html.'
}
Invoke-WebRequest -UseBasicParsing -Uri 'https://raw.githubusercontent.com/qdrant/qdrant/v1.18.2/docs/redoc/master/openapi.json' -OutFile (Join-Path $dist 'openapi.json')
Move-Item -LiteralPath $dist -Destination $destination
Remove-Item -LiteralPath $archive
[System.IO.Directory]::Delete($stage)
Write-Output 'Dashboard installed. Start Qdrant from the project root.'
