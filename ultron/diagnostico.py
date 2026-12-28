"""Autodiagnóstico: problema, gravedad, evidencia y solución. Solo repara lo seguro y reversible."""
import json, platform, shutil, sys, time
from . import VERSION, memoria, modulos, proveedores, seguridad, tv, voz
from .base import DATA, WIN, carpeta_trabajo, config
from .herramientas import app_index, memory_percent


def informe():
    out = []

    def p(nombre, f, gravedad="media", solucion=""):
        try:
            out.append({"nombre": nombre, "ok": True, "detalle": str(f())})
        except Exception as e:
            out.append({"nombre": nombre, "ok": False, "detalle": str(e) or type(e).__name__, "gravedad": gravedad, "solucion": solucion})

    def exigir(v, texto):
        if not v:
            raise RuntimeError(texto)
        return v

    def base():
        with memoria.db() as c:
            exigir(c.execute("PRAGMA integrity_check").fetchone()[0] == "ok", "la base de datos está dañada")
        return f"íntegra, {len(memoria.listar())} recuerdos"

    def cifrado():
        exigir(seguridad.descifrar(seguridad.cifrar("prueba")) == "prueba", "no recupera el valor")
        exigir(WIN, "sin cifrado fuera de Windows")
        for k in config()["claves"]:
            exigir(seguridad.clave(k), f"la clave de {k} no se puede leer en esta cuenta")
        return "claves cifradas con tu cuenta de Windows"

    def mod(m):
        e = m.estado()
        exigir(e not in ("sin respuesta",) and not (m.activo() and e == "apagado"), m.error or e)
        return e + (f", {m.consumo()} MB" if m.consumo() else "")

    def codigo():
        from . import mejora
        g = [x for x in mejora.analizar() if x["gravedad"] == "alta"]
        exigir(not g, "; ".join(f"{x['archivo']}:{x['linea']} {x['texto']}" for x in g[:3]))
        return "sin errores graves en el análisis"

    p("Núcleo", lambda: f"ULTRON {VERSION}, Python {sys.version.split()[0]}, {platform.platform()}")
    p("Memoria permanente", base, "alta", "Restaura la última copia de la carpeta copias.")
    p("Copia de seguridad", lambda: memoria.copia().name, "alta", "Libera espacio en disco.")
    p("Cifrado de claves", cifrado, "alta", "Vuelve a pegar la clave en Ajustes.")
    p("Programas instalados", lambda: f"{len(exigir(app_index(), 'no encuentro programas en el menú Inicio'))} localizados")
    p("Voz local", lambda: exigir(voz.estado()["listo"], "falta el modelo de voz" if voz.programa() else "falta el motor de voz") and "lista", "baja", "Descarga el modelo en Voz.")
    for m in modulos.MODULOS.values():
        p(m.m["nombre"], lambda m=m: mod(m), "media", "Pulsa Reiniciar en Módulos.")
    if config()["tv"].get("serie"):
        p("TV Box", tv.estado, "baja", "Enciéndelo y comprueba que esté en la misma Wi-Fi.")
    hay = False
    for x in proveedores.estado():
        if x["en_uso"]:
            hay = hay or x["ok"]
            p("Modelo " + x["nombre"], lambda x=x: exigir(x["ok"], x["motivo"]) and f"configurado, {x['modelo']}", "media", "Añade o revisa la clave en Ajustes.")
    p("Código de ULTRON", codigo, "alta", "Mira el detalle en Mejoras.")
    p("Recursos", lambda: exigir(shutil.disk_usage(DATA).free > 2e9, "queda menos de 2 GB libre") and
      f"memoria al {memory_percent()} %, {shutil.disk_usage(DATA).free // 10**9} GB libres", "alta", "Libera espacio en disco.")
    p("Errores recientes", lambda: exigir(sum(a["estado"] == "falló" and a["ts"] > time.time() - 3600 for a in memoria.actividad(200)) < 10,
      "hubo 10 o más fallos en la última hora") and "pocos o ninguno", "media", "Revisa Actividad.")
    return out


def guardar():
    """Informe legible en la carpeta de trabajo. No incluye claves, recuerdos ni conversaciones."""
    f = carpeta_trabajo() / "informe_diagnostico.txt"
    f.write_text("\n".join(("OK   " if x["ok"] else f"{x['gravedad'].upper():5}") + f"{x['nombre']}: {x['detalle']}" for x in informe())
                 + "\n\nMódulos\n" + json.dumps([{k: m.vista()[k] for k in ("id", "estado", "error", "errores", "consumo")} for m in modulos.MODULOS.values()],
                                                ensure_ascii=False, indent=1), encoding="utf-8")
    return f"Guardado en Documentos/ULTRON/{f.name}."
