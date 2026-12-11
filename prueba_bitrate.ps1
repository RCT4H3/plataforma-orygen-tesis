param(
    [string]$PathName = "orygen_cam_438f02f5",
    [int]$Repeticiones = 3,
    [int]$DuracionSegundos = 10
)

$MetricsUrl = "http://127.0.0.1:9998/metrics"

function Get-Metrics {
    try {
        return (Invoke-WebRequest -UseBasicParsing -Uri $MetricsUrl -TimeoutSec 5).Content
    }
    catch {
        Write-Host "ERROR: No se pudo acceder a las metricas de MediaMTX."
        Write-Host "Verifica que MediaMTX este ejecutandose y que el puerto 9998 este habilitado."
        exit 1
    }
}

function Get-OutboundBytes {

    $content = Get-Metrics

    $lines = $content -split "`n"

    $matchingLines = $lines | Where-Object {
        $_ -match "^webrtc_sessions_outbound_bytes" -and
        $_ -match "path=`"$PathName`""
    }

    if (-not $matchingLines) {
        return $null
    }

    $total = 0

    foreach ($line in $matchingLines) {

        $parts = $line.Trim() -split "\s+"

        if ($parts.Count -ge 2) {
            $total += [double]$parts[-1]
        }
    }

    return $total
}

function Get-WebRTCSessions {

    $content = Get-Metrics

    $lines = $content -split "`n"

    $matchingLines = $lines | Where-Object {
        $_ -match "^webrtc_sessions\{" -and
        $_ -match "path=`"$PathName`""
    }

    $total = 0

    foreach ($line in $matchingLines) {

        $parts = $line.Trim() -split "\s+"

        if ($parts.Count -ge 2) {
            $total += [int][double]$parts[-1]
        }
    }

    return $total
}


Write-Host ""
Write-Host "=============================================="
Write-Host " PRUEBA DE BITRATE WEBRTC - ORYGEN"
Write-Host "=============================================="
Write-Host "Path: $PathName"
Write-Host "Repeticiones: $Repeticiones"
Write-Host "Duracion: $DuracionSegundos segundos"
Write-Host ""

$sesiones = Get-WebRTCSessions

Write-Host "Sesiones WebRTC detectadas: $sesiones"
Write-Host ""

if ($sesiones -eq 0) {
    Write-Host "ERROR: No hay sesiones WebRTC activas."
    Write-Host "Abre el video en la plataforma y ejecuta nuevamente."
    exit 1
}

$resultados = @()

for ($i = 1; $i -le $Repeticiones; $i++) {

    Write-Host "----------------------------------------------"
    Write-Host "Ejecucion $i de $Repeticiones"

    $sesionesInicio = Get-WebRTCSessions
    $bytesInicio = Get-OutboundBytes

    if ($null -eq $bytesInicio) {
        Write-Host "ERROR: No se encontro la metrica de bytes WebRTC."
        exit 1
    }

    $inicio = Get-Date

    Start-Sleep -Seconds $DuracionSegundos

    $fin = Get-Date

    $bytesFin = Get-OutboundBytes
    $sesionesFin = Get-WebRTCSessions

    $duracionReal = ($fin - $inicio).TotalSeconds

    $bytesTransmitidos = $bytesFin - $bytesInicio

    $bitsTransmitidos = $bytesTransmitidos * 8

    $bitrateBps = $bitsTransmitidos / $duracionReal

    $bitrateMbps = $bitrateBps / 1000000

    Write-Host ("Sesiones iniciales : {0}" -f $sesionesInicio)
    Write-Host ("Sesiones finales   : {0}" -f $sesionesFin)
    Write-Host ("Duracion real      : {0:N2} s" -f $duracionReal)
    Write-Host ("Bytes transmitidos : {0:N0}" -f $bytesTransmitidos)
    Write-Host ("Bitrate observado  : {0:N3} Mbit/s" -f $bitrateMbps)
    Write-Host ""

    $resultado = [PSCustomObject]@{
        Ejecucion     = $i
        Sesiones      = $sesionesInicio
        Duracion_s    = [math]::Round($duracionReal, 2)
        Bytes         = [math]::Round($bytesTransmitidos, 0)
        Bitrate_Mbps  = [math]::Round($bitrateMbps, 3)
    }

    $resultados += $resultado

    if ($i -lt $Repeticiones) {
        Write-Host "Pausa de 5 segundos..."
        Write-Host ""
        Start-Sleep -Seconds 5
    }
}

$promedio = ($resultados | Measure-Object -Property Bitrate_Mbps -Average).Average

Write-Host ""
Write-Host "=============================================="
Write-Host " RESULTADOS FINALES"
Write-Host "=============================================="

$resultados | Format-Table -AutoSize

Write-Host ("Bitrate promedio: {0:N3} Mbit/s" -f $promedio)

Write-Host "=============================================="