# Instala ULTRON PRIME para este usuario, sin administrador, Python ni Node. Cada pieza viene de su página oficial y se comprueba con su huella.
param([string]$Destino = "$env:LOCALAPPDATA\Programs\ULTRON PRIME", [string]$Descargas = "$env:LOCALAPPDATA\ULTRON\instalador", [string]$Piezas = "$PSScriptRoot\piezas.json", [switch]$SinAccesos, [switch]$SinAbrir, [switch]$Desinstalar)
$ErrorActionPreference = 'Stop'; [Console]::OutputEncoding = [Text.Encoding]::UTF8
$curl = "$env:SystemRoot\System32\curl.exe"; $tar = "$env:SystemRoot\System32\tar.exe"; $raiz = Split-Path $PSScriptRoot
$exe = Join-Path $Destino 'ULTRON PRIME.exe'; $marca = Join-Path $Destino 'instalado-desde-github.txt'
$accesos = @([Environment]::GetFolderPath('Desktop'), [Environment]::GetFolderPath('Programs')) | ForEach-Object { Join-Path $_ 'ULTRON PRIME.lnk' }

function Get-Abiertos { @(Get-Process | Where-Object { $_.Path -and $_.Path.StartsWith($Destino + '\', 'OrdinalIgnoreCase') }) }
function Wait-Cierre {
  if (-not (Get-Abiertos).Count) { return }
  Write-Host 'ULTRON está abierto. Pulsa «Apagar ULTRON» junto al reloj; sigo en cuanto se cierre.' -ForegroundColor Yellow
  while ((Get-Abiertos).Count) { Start-Sleep 1 }
}
function Get-Pieza($p) {
  $f = Join-Path $Descargas ($p.url.Split('/')[-1])
  $bien = { (Test-Path -LiteralPath $f) -and (Get-FileHash -LiteralPath $f -Algorithm $p.algoritmo).Hash -eq $p.huella }
  if (& $bien) { return $f }
  foreach ($i in 1..2) {
    & $curl -fL --retry 5 --retry-delay 2 --connect-timeout 20 -C - --progress-bar -o $f $p.url
    if (& $bien) { return $f }
    if (Test-Path -LiteralPath $f) { Remove-Item -LiteralPath $f }   # dañado: se baja entero otra vez
  }
  throw "No pude descargar $($p.nombre). Revisa tu conexión y vuelve a abrir INSTALAR.bat: lo que ya bajó se aprovecha."
}

try {
  if ($Desinstalar) {
    if (-not (Test-Path -LiteralPath $marca)) { throw "No hay una instalación hecha con este instalador en $Destino." }
    if ((Read-Host "Voy a borrar el programa de $Destino. Tus datos y tus modelos no se tocan. Escribe SI para seguir") -ne 'SI') { Write-Host 'No borré nada.'; exit 0 }
    Wait-Cierre
    Remove-Item -LiteralPath $Destino -Recurse -Force
    $accesos | Where-Object { Test-Path -LiteralPath $_ } | ForEach-Object { Remove-Item -LiteralPath $_ }
    Write-Host "Listo. Tus datos siguen en $env:LOCALAPPDATA\ULTRON y los modelos en la carpeta que elegiste (normalmente $HOME\ULTRON). Bórralos tú si ya no los quieres."
    exit 0
  }
  Write-Host "`nULTRON PRIME`n" -ForegroundColor Red
  if (-not [Environment]::Is64BitOperatingSystem -or -not (Test-Path $curl) -or -not (Test-Path $tar)) { throw 'Hace falta Windows 10 u 11 de 64 bits y actualizado.' }
  $lista = Get-Content -LiteralPath $Piezas -Raw -Encoding UTF8 | ConvertFrom-Json
  New-Item -ItemType Directory -Force $Descargas | Out-Null
  Write-Host "Descargo unos $([math]::Round(($lista | Measure-Object bytes -Sum).Sum / 1MB)) MB. Los modelos se instalan después, desde el propio programa.`n"
  $n = 0; $bajadas = foreach ($p in $lista) { $n++; Write-Host "[$n/$($lista.Count)] $($p.nombre)"; Get-Pieza $p }

  # Se monta aparte y se coloca al final: si algo falla, lo que ya tenías sigue igual.
  $nuevo = "$Destino.nuevo"
  if (Test-Path -LiteralPath $nuevo) { Remove-Item -LiteralPath $nuevo -Recurse -Force }
  New-Item -ItemType Directory -Force "$nuevo\resources\nucleo", "$nuevo\resources\app" | Out-Null
  Write-Host "`nPreparando el programa"
  foreach ($x in 'tron.py', 'ultron', 'interfaz', 'modulos', 'pruebas') { Copy-Item -LiteralPath (Join-Path $raiz $x) -Destination "$nuevo\resources\nucleo" -Recurse }
  foreach ($x in 'package.json', 'principal.js', 'ventana.js', 'puente.js', 'musica.js', 'musica_previa.js', 'red.js', 'espera.html', 'espera.js', 'icono.ico', 'icono.png') { Copy-Item -LiteralPath (Join-Path $PSScriptRoot $x) -Destination "$nuevo\resources\app" }
  $n = 0
  foreach ($p in $lista) {
    $d = (Join-Path $nuevo $p.destino).TrimEnd('\'); New-Item -ItemType Directory -Force $d | Out-Null
    $a = @('-xf', @($bajadas)[$n++], '-C', $d); if ($p.quitar) { $a += "--strip-components=$($p.quitar)" }; if ($p.solo) { $a += $p.solo }
    & $tar $a
    if ($LASTEXITCODE) { throw "No pude abrir $($p.nombre)." }
  }
  Rename-Item -LiteralPath "$nuevo\electron.exe" 'ULTRON PRIME.exe'
  Copy-Item -LiteralPath "$nuevo\resources\python\Lib\site-packages\certifi\cacert.pem" -Destination "$nuevo\resources\python"
  foreach ($x in 'resources\default_app.asar', 'resources\python\include', 'resources\python\libs') { if (Test-Path -LiteralPath "$nuevo\$x") { Remove-Item -LiteralPath "$nuevo\$x" -Recurse -Force } }
  & "$nuevo\resources\python\python.exe" -B -c 'import sqlite3, ssl, ctypes, aiohttp, psutil, qrcode'
  if ($LASTEXITCODE) { throw 'Python no arranca. Instala Microsoft Visual C++ (https://aka.ms/vs/17/release/vc_redist.x64.exe) y vuelve a abrir INSTALAR.bat.' }
  Set-Content -LiteralPath "$nuevo\instalado-desde-github.txt" -Value (Get-Date -Format s) -Encoding UTF8

  Wait-Cierre
  if (Test-Path -LiteralPath $Destino) {
    $antes = "$Destino.anterior-$(Get-Date -Format yyyyMMdd-HHmmss)"
    Move-Item -LiteralPath $Destino -Destination $antes
    Write-Host "Guardé la versión que tenías en $antes. Bórrala cuando compruebes que todo va bien."
  }
  Move-Item -LiteralPath $nuevo -Destination $Destino
  if (-not $SinAccesos) {
    $w = New-Object -ComObject WScript.Shell
    foreach ($l in $accesos) { $s = $w.CreateShortcut($l); $s.TargetPath = $exe; $s.WorkingDirectory = $Destino; $s.IconLocation = "$Destino\resources\app\icono.ico"; $s.Save() }
  }
  if (-not (Test-Path "$env:SystemRoot\System32\msvcp140.dll")) { Write-Host 'Falta Microsoft Visual C++, que usan la voz y la IA: instálalo desde https://aka.ms/vs/17/release/vc_redist.x64.exe' -ForegroundColor Yellow }
  Write-Host "`nListo. Abre ULTRON PRIME y entra en Modelos para instalar la voz, Image Studio y la IA." -ForegroundColor Green
  if (-not $SinAbrir) { Start-Process -FilePath $exe }
} catch {
  Write-Host "`n$($_.Exception.Message)" -ForegroundColor Red
  exit 1
}
