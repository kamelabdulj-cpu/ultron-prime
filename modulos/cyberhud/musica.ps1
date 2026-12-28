# Lee la sesion multimedia de Windows (la misma de los controles de volumen) y la manda como lineas JSON.
# Ordenes por la entrada: {"accion":"play|pause|toggle|next|prev"} o {"portada":"titulo|artista"}. Termina al cerrarse la entrada.
$ErrorActionPreference = 'Stop'
$salida = New-Object IO.StreamWriter([Console]::OpenStandardOutput(), (New-Object Text.UTF8Encoding $false)); $salida.AutoFlush = $true
$entrada = New-Object IO.StreamReader([Console]::OpenStandardInput(), [Text.Encoding]::UTF8)
Add-Type -AssemblyName System.Runtime.WindowsRuntime
$G = [Windows.Media.Control.GlobalSystemMediaTransportControlsSessionManager, Windows.Media.Control, ContentType = WindowsRuntime]
$P = [Windows.Media.Control.GlobalSystemMediaTransportControlsSessionMediaProperties, Windows.Media.Control, ContentType = WindowsRuntime]
$F = [Windows.Storage.Streams.IRandomAccessStreamWithContentType, Windows.Storage.Streams, ContentType = WindowsRuntime]
$tarea = [WindowsRuntimeSystemExtensions].GetMethods() | Where-Object { $_.Name -eq 'AsTask' -and $_.GetParameters().Count -eq 1 -and $_.GetParameters()[0].ParameterType.Name -eq 'IAsyncOperation`1' } | Select-Object -First 1
$null = [Windows.Storage.Streams.IContentTypeProvider, Windows.Storage.Streams, ContentType = WindowsRuntime]
$abrir = [IO.WindowsRuntimeStreamExtensions].GetMethods() | Where-Object { $_.Name -eq 'AsStreamForRead' -and $_.GetParameters().Count -eq 1 } | Select-Object -First 1
function Esperar($op, $tipo) { $t = $tarea.MakeGenericMethod($tipo).Invoke($null, @($op)); if ($t.Wait(4000)) { $t.Result } }
$gestor = Esperar ($G::RequestAsync()) $G
$leer = $entrada.ReadLineAsync()
while ($true) {
  try {
    $actual = $gestor.GetCurrentSession(); $lista = @()
    foreach ($s in $gestor.GetSessions()) {
      $m = Esperar ($s.TryGetMediaPropertiesAsync()) $P
      if (!$m -or !$m.Title) { continue }
      $t = $s.GetTimelineProperties()
      $lista += @{ app = "$($s.SourceAppUserModelId)"; title = $m.Title; artist = "$($m.Artist)"; album = "$($m.AlbumTitle)"
        playing = ([int]$s.GetPlaybackInfo().PlaybackStatus -eq 4); actual = ($actual -and $actual.SourceAppUserModelId -eq $s.SourceAppUserModelId)
        dur = ($t.EndTime - $t.StartTime).TotalSeconds; pos = $t.Position.TotalSeconds; pos_ts = $t.LastUpdatedTime.ToUnixTimeMilliseconds() / 1000 }
    }
    $salida.WriteLine((ConvertTo-Json @{ sesiones = $lista } -Compress -Depth 4))
  } catch { $salida.WriteLine('{"sesiones":[]}') }
  if ($leer.Wait(2000)) {
    if ($null -eq $leer.Result) { exit }
    try {
      $o = ConvertFrom-Json $leer.Result
      if ($o.accion -and $actual) {
        $op = switch ($o.accion) { play { $actual.TryPlayAsync() } pause { $actual.TryPauseAsync() } toggle { $actual.TryTogglePlayPauseAsync() } next { $actual.TrySkipNextAsync() } prev { $actual.TrySkipPreviousAsync() } }
        $null = Esperar $op ([bool])
      }
      if ($o.portada) {
        foreach ($s in $gestor.GetSessions()) {
          for ($i = 0; $i -lt 4; $i++) {  # el navegador publica la imagen algo despues que el titulo
            $m = Esperar ($s.TryGetMediaPropertiesAsync()) $P
            if (!$m -or "$($m.Title)|$($m.Artist)" -ne $o.portada) { break }
            if ($m.Thumbnail) {
              $f1 = Esperar ($m.Thumbnail.OpenReadAsync()) $F
              # PowerShell recibe un objeto COM sin propiedades visibles: se lee por reflexion
              $n = $abrir.Invoke($null, @($f1)); $b = New-Object IO.MemoryStream; $n.CopyTo($b); $n.Dispose()
              if ($b.Length -gt 0 -and $b.Length -lt 3000000) {
                $tipo = [Windows.Storage.Streams.IContentTypeProvider].GetProperty('ContentType').GetValue($f1)
                $salida.WriteLine((ConvertTo-Json @{ clave = $o.portada; tipo = "$tipo"; portada = [Convert]::ToBase64String($b.ToArray()) } -Compress))
              }
              break
            }
            Start-Sleep -Milliseconds 700
          }
        }
      }
    } catch { }
    $leer = $entrada.ReadLineAsync()
  }
}
