"""Pruebas + diagnóstico real de este PC. No cambia ajustes ni abre programas. Escribe resultado_pruebas.txt."""
import io, json, os, subprocess, sys, unittest, urllib.request
from pathlib import Path

R = Path(__file__).resolve().parent.parent
LOCAL = """import json
from ultron import memoria, diagnostico as d
memoria.iniciar()
print(json.dumps(d.informe()))"""


def datos_app(env=os.environ):
    """Datos de la app instalada; None si todavía no se ha abierto nunca."""
    p = Path(env.get("TRON_DATOS") or Path(env.get("LOCALAPPDATA", "")) / "ULTRON" / "datos")
    return p if (p / "config.json").is_file() or (p / "memoria.db").is_file() else None


def en_marcha(datos):
    """Informe del propio ULTRON abierto: es el único que conoce el estado real de los módulos. None si está cerrado."""
    abrir = urllib.request.build_opener(urllib.request.ProxyHandler({})).open
    try:
        c = json.loads((datos / "nucleo.json").read_text(encoding="utf-8"))
        url = f"http://127.0.0.1:{int(c['puerto'])}"
        with abrir(url + "/salud", timeout=3) as r:
            if json.load(r).get("programa") != "ultron":
                return None
        with abrir(urllib.request.Request(url + "/api/diagnostico", headers={"X-Tron": c["token"]}), timeout=30) as r:
            return json.load(r)
    except (OSError, ValueError, KeyError, TypeError):
        return None


def cerrado(datos):
    """Con ULTRON cerrado: mismos datos y mismo motor de voz que la app, sin comprobar los módulos."""
    env = {**os.environ, "TRON_DATOS": str(datos), "PYTHONIOENCODING": "utf-8", "PYTHONDONTWRITEBYTECODE": "1"}
    voz = Path(sys.executable).parent.parent / "whisper" / "whisper-cli.exe"
    if voz.is_file():
        env.setdefault("ULTRON_WHISPER", str(voz))
    r = subprocess.run([sys.executable, "-X", "utf8", "-c", LOCAL], cwd=R, env=env, capture_output=True, text=True, encoding="utf-8", timeout=90)
    if r.returncode:
        raise RuntimeError(r.stderr[-800:])
    return json.loads(r.stdout)


def diagnostico(datos):
    if not datos:
        return "ULTRON todavía no se ha abierto en este PC: no hay datos que revisar.\n"
    filas = en_marcha(datos)
    nota = "ULTRON está abierto; esto es lo que informa él mismo." if filas is not None else "ULTRON está cerrado; los módulos no se comprueban."
    try:
        filas = cerrado(datos) if filas is None else filas
    except (RuntimeError, ValueError, OSError, subprocess.SubprocessError) as e:
        return f"No se pudo hacer el diagnóstico: {e}\n"
    return f"{nota}\nDatos: {datos}\n" + "".join(
        f"{'OK  ' if x['ok'] else 'OJO '} {x['nombre']}: {x['detalle']}" + (f" -> {x['solucion']}" if x.get("solucion") else "") + "\n" for x in filas)


def equipo():
    q = ("[Console]::OutputEncoding=[Text.Encoding]::UTF8;Get-CimInstance Win32_VideoController|%{$_.Name};Get-CimInstance Win32_Processor|%{$_.Name};"
         "'RAM GB: '+[math]::Round((Get-CimInstance Win32_ComputerSystem).TotalPhysicalMemory/1GB)")
    return subprocess.run(["powershell", "-NoProfile", "-Command", q], capture_output=True).stdout.decode("utf-8", "replace")


def main():
    sys.path[:0] = [str(R), str(R / "pruebas")]
    datos, sal = datos_app(), io.StringIO()  # antes de las pruebas, que cambian TRON_DATOS
    import test_tron
    res = unittest.TextTestRunner(sal, verbosity=2).run(unittest.defaultTestLoader.loadTestsFromModule(test_tron))
    sal.write("\nDIAGNÓSTICO\n" + diagnostico(datos))
    if os.name == "nt":
        sal.write("\nEQUIPO\n" + equipo())
    (R / "resultado_pruebas.txt").write_text(sal.getvalue(), encoding="utf-8")
    print(sal.getvalue())
    print("TODO CORRECTO" if res.wasSuccessful() else "HAY FALLOS", "- guardado en resultado_pruebas.txt")


if __name__ == "__main__":
    main()
