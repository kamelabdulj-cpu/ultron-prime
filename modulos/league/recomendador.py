"""Recomienda varias opciones de pick y ban a partir de TUS datos.

No usa estadisticas globales: se basa en tu pool, tu maestria, tus notas de
counters y los resultados de tus propias partidas.
"""

ROLES = ("top", "jungle", "middle", "bottom", "utility")


def _tasa(v, n, previo=8):
    """Winrate suavizado: con pocas partidas se queda cerca de 50 %."""
    return (v + previo / 2) / (n + previo)


def resumir(historial):
    propio, contra = {}, {}
    for p in historial:
        g = propio.setdefault(p["yo"], [0, 0])
        g[0] += p["gano"]
        g[1] += 1
        for e in p["rivales"]:
            for clave in (e, (p["yo"], e)):
                c = contra.setdefault(clave, [0, 0])
                c[0] += p["gano"]
                c[1] += 1
    return propio, contra


def picks(rol, ajustes, historial, maestria, campeones, aliados, rivales, disponibles, n=4):
    propio, contra = resumir(historial)
    pool = ajustes["pool"].get(rol, []) if rol else []
    if not pool:
        pool = sorted({c for r in ROLES for c in ajustes["pool"].get(r, [])})
    de_pool = bool(pool)
    if not pool:
        pool = sorted(maestria, key=maestria.get, reverse=True)[:15]
    danos = [campeones.get(a, {}).get("dano") for a in aliados]
    clases = {r for a in aliados for r in campeones.get(a, {}).get("clases", [])}
    tope = max(maestria.values(), default=0) or 1
    salida = []
    for i, c in enumerate(pool):
        if c not in disponibles or c not in campeones:
            continue
        info, puntos, razones = campeones[c], 50.0, []
        if de_pool and ajustes["pool"].get(rol):
            puntos += max(0, 8 - 2 * i)
            if i == 0:
                razones.append("Tu favorito en este rol")
        v, j = propio.get(c, (0, 0))
        puntos += (_tasa(v, j) - 0.5) * 80
        if j:
            razones.append(f"{v} de {j} ganadas con él")
        puntos += 6 * maestria.get(c, 0) / tope
        for e in rivales:
            nom = campeones.get(e, {}).get("nombre", "?")
            if e in ajustes["counters"].get(str(c), []):
                puntos -= 15
                razones.append(f"Lo anotaste como malo contra {nom}")
            v2, j2 = contra.get((c, e), (0, 0))
            if j2 >= 2:
                puntos += (_tasa(v2, j2, 4) - 0.5) * 30
                razones.append(f"Contra {nom}: {v2} de {j2}")
        if len(aliados) >= 2:
            if info["dano"] == "magico" and "magico" not in danos:
                puntos += 6
                razones.append("Falta daño mágico")
            if info["dano"] == "fisico" and "fisico" not in danos:
                puntos += 6
                razones.append("Falta daño físico")
            if "tank" in info["clases"] and "tank" not in clases:
                puntos += 5
                razones.append("Falta un tanque")
        salida.append({"id": c, "puntos": round(puntos), "razones": razones[:3] or ["Está en tu lista"]})
    return sorted(salida, key=lambda x: -x["puntos"])[:n]


def bans(rol, ajustes, historial, campeones, intenciones, disponibles, n=4):
    _, contra = resumir(historial)
    lista = ajustes["bans"].get(rol, []) if rol else []
    if not lista:
        lista = list(dict.fromkeys(c for r in ROLES for c in ajustes["bans"].get(r, [])))
    pool = set(ajustes["pool"].get(rol, []))
    notas = {}
    for i, c in enumerate(lista):
        notas[c] = [60 - 4 * i, ["En tu lista de bans"]]
    for c, (v, j) in ((k, x) for k, x in contra.items() if isinstance(k, int)):
        if j >= 3 and v / j < 0.5:
            e = notas.setdefault(c, [30, []])
            e[0] += (0.5 - _tasa(v, j)) * 120
            e[1].append(f"Perdiste {j - v} de {j} contra él")
    for mio in pool:
        for c in ajustes["counters"].get(str(mio), []):
            e = notas.setdefault(c, [30, []])
            e[0] += 10
            e[1].append(f"Complica a tu {campeones.get(mio, {}).get('nombre', '?')}")
    salida = [
        {"id": c, "puntos": round(p), "razones": r[:3]}
        for c, (p, r) in notas.items()
        if c in disponibles and c in campeones and c not in intenciones and c not in pool
    ]
    return sorted(salida, key=lambda x: -x["puntos"])[:n]
