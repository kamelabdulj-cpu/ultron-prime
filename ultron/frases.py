"""Entender frases corrientes sin modelo ni internet: fechas de recordatorios, números y cuentas."""
import ast, datetime as dt, operator, re
from .base import plain

N = {"cero": 0, "un": 1, "una": 1, "uno": 1, "dos": 2, "tres": 3, "cuatro": 4, "cinco": 5, "seis": 6, "siete": 7, "ocho": 8, "nueve": 9,
     "diez": 10, "once": 11, "doce": 12, "quince": 15, "veinte": 20, "veinticinco": 25, "treinta": 30, "cuarenta": 40, "cuarenta y cinco": 45,
     "cincuenta": 50, "sesenta": 60, "setenta": 70, "ochenta": 80, "noventa": 90, "cien": 100}
NUM = r"(?:\d+|" + "|".join(sorted(N, key=len, reverse=True)) + r")\b"
SEMANA = ["lunes", "martes", "miercoles", "jueves", "viernes", "sabado", "domingo"]

PLAZO = rf"(?:en|dentro de) (?:(?P<n>{NUM}) (?P<u>minutos?|horas?|d[ií]as?)\b(?P<m> y media\b)?|(?P<mh>media hora\b))"
HORA = (rf"a las? (?P<h>{NUM})(?:[:.](?P<mi>\d\d)\b| y (?P<y>media\b|cuarto\b|{NUM})|(?P<mc> menos cuarto\b))?(?: en punto\b)?"
        r"(?:,? (?:de|por|en) la (?P<f>mañana|manana|tarde|noche|madrugada)\b| ?(?P<ap>[ap])\.? ?m\b\.?)?")
DIA = (r"(?:(?P<d>hoy|pasado mañana|mañana|(?:el |este |el pr[oó]ximo )?(?:lunes|martes|mi[eé]rcoles|jueves|viernes|s[aá]bado|domingo))\b"
       r"(?: (?:por|en) la (?P<df>mañana|tarde|noche)\b)?|esta (?P<e>tarde|noche)\b)")
COLGADAS = {"de", "del", "la", "el", "para", "por", "a", "con", "en", "y", "las", "los"}  # «la reunión de | mañana»: no era la fecha del aviso


def numero(x):
    return int(x) if x.isdigit() else N[x.lower()]


def plazo(m):
    """Minutos de un «en 2 horas», «dentro de media hora»."""
    if m["mh"]:
        return 30
    k = {"m": 1, "h": 60, "d": 1440}[m["u"][0].lower()]
    return numero(m["n"]) * k + (k / 2 if m["m"] else 0)


def momento(hora, dia, ahora):
    """Fecha exacta, o None si la frase no la determina o ya pasó."""
    franja = plain((dia and (dia["df"] or dia["e"])) or "")
    nombre = plain(dia["d"] or "hoy").split() if dia else []
    hoy = ahora.replace(hour=0, minute=0, second=0, microsecond=0)
    if not nombre or nombre == ["hoy"]:
        salto = 0
    elif nombre[-1] == "manana":
        salto = 2 if nombre[0] == "pasado" else 1
    else:
        salto = (SEMANA.index(nombre[-1]) - ahora.weekday()) % 7 or 7
    if not hora:
        if not dia or (not salto and not franja):
            return None
        t = hoy + dt.timedelta(days=salto, hours={"tarde": 16, "noche": 20}.get(franja, 9))
        return t if t > ahora else None
    h = numero(hora["h"])
    mi = int(hora["mi"] or 0) if not hora["y"] else {"media": 30, "cuarto": 15}.get(hora["y"].lower()) or numero(hora["y"])
    if h > 23 or mi > 59:
        return None
    franja = plain(hora["f"] or "") or {"a": "manana", "p": "tarde"}.get((hora["ap"] or "").lower(), franja)
    if h > 12 or h == 0:
        opciones = [h]
    elif franja in ("tarde", "noche"):
        opciones = [24 if h == 12 and franja == "noche" else 12 if h == 12 else h + 12]
    elif franja:
        opciones = [h % 12]
    elif salto:
        opciones = [h if h >= 7 else h + 12]  # «mañana a las 3» es por la tarde; la respuesta siempre dice la hora elegida
    elif h <= 4 and 4 <= ahora.hour < 22:
        opciones = [h + 12]  # de día, «a la una» no es la una de la madrugada
    else:
        opciones = [h, h + 12]
    resta = dt.timedelta(minutes=15 if hora["mc"] else 0)
    fechas = [hoy + dt.timedelta(days=salto, hours=o, minutes=mi) - resta for o in opciones]
    if not dia:
        fechas += [f + dt.timedelta(days=1) for f in fechas]
    return next((f for f in fechas if f > ahora), None)


def recordatorio(texto, ahora=None):
    """«a las 7 comprar pan», «llamar a mamá mañana» -> (texto, minutos). None si no queda claro cuándo o qué."""
    ahora, resto = ahora or dt.datetime.now(), texto.strip(" ,.")
    for p in (rf"{PLAZO},?(?: (?:que|de))? (?P<t>.+)", rf"(?:que |de )?(?P<t>.+?),? {PLAZO}"):
        if m := re.fullmatch(p, resto, re.I | re.S):
            return _valido(m["t"], plazo(m))
    vistos, seguir = {}, True
    while seguir and len(vistos) < 2:
        seguir = False
        for clase, p in (("hora", HORA), ("dia", DIA)):
            if clase in vistos:
                continue
            m = re.match(rf"{p}(?P<q>,? (?:que|de)\b)?[ ,]+(?P<t>.+)", resto, re.I | re.S)
            m = m or re.fullmatch(rf"(?P<t>.+?),? {p}(?P<q>)", resto, re.I | re.S)
            if m:
                vistos[clase], resto, seguir = m, m["t"].strip(" ,"), not m["q"]
                break
    t = momento(vistos.get("hora"), vistos.get("dia"), ahora) if vistos else None
    return _valido(re.sub(r"^(?:que|de) ", "", resto, flags=re.I), (t - ahora).total_seconds() / 60) if t else None


def _valido(texto, minutos):
    texto = texto.strip(" ,.")
    return (texto, minutos) if texto and minutos > 0 and texto.lower().split()[-1] not in COLGADAS else None


def cuando(minutos, ahora=None):
    """Cómo decir en voz alta un plazo."""
    ahora = ahora or dt.datetime.now()
    if minutos <= 90:
        return f"en {round(minutos, 1):g} minuto{'s' if round(minutos, 1) != 1 else ''}"
    t = ahora + dt.timedelta(minutes=minutos)
    dias = (t.date() - ahora.date()).days
    return {0: "hoy", 1: "mañana"}.get(dias, f"el {t:%d/%m}") + f" a las {t:%H:%M}"


OPS = {ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul, ast.Div: operator.truediv, ast.USub: operator.neg}


def calcular(texto):
    """«cuánto es 25 por 4», «cuánto es el 15% de 80». None si no es una cuenta."""
    m = re.fullmatch(r"¿?\s*(?:cu[aá]nto (?:es|son|da)|calcula)\s+(.+?)[\s?.=]*", texto.strip(), re.I)
    if not m or len(m[1]) > 100:
        return None
    e = re.sub(r"(\d),(\d)", r"\1.\2", m[1].lower())
    e = re.sub(r"(?:el )?(\d+(?:\.\d+)?) ?(?:%|por ciento) de", r"\1/100*", e)
    for p, s in ((r"\b(?:dividido )?(?:entre|por)\b", lambda k: "/" if k[0] != "por" else "*"), (r"\bdividido\b|÷", "/"), (r"(?<=[\d )])x(?=[\d (])|×", "*"),
                 (r"\bm[aá]s\b", "+"), (r"\bmenos\b", "-")):
        e = re.sub(p, s, e)
    if not re.fullmatch(r"[\d.\s+\-*/()]+", e) or "**" in e or "//" in e or not re.search(r"\d\s*[)]*\s*[+\-*/]", e):
        return None

    def ver(n):
        if isinstance(n, ast.Constant) and isinstance(n.value, (int, float)):
            return n.value
        if isinstance(n, ast.BinOp) and type(n.op) in OPS:
            return OPS[type(n.op)](ver(n.left), ver(n.right))
        if isinstance(n, ast.UnaryOp) and type(n.op) in OPS:
            return OPS[type(n.op)](ver(n.operand))
        raise ValueError
    try:
        r = round(ver(ast.parse(e.strip(), mode="eval").body), 6)
    except ZeroDivisionError:
        return "No se puede dividir entre cero."
    except (ValueError, SyntaxError, OverflowError):
        return None
    return "Son " + (str(int(r)) if r == int(r) else str(r).replace(".", ",")) + "."


def sin_cortesia(t):
    """«Oye, abre Steam por favor» -> «abre Steam»."""
    t = re.sub(r"^\W*(?:(?:oye|por favor|porfa(?:vor)?|(?:me )?(?:puedes|podr[ií]as)|(?:ul)?tron)\b[\s,]*)+(?=\w)", "", t.strip(), flags=re.I)
    return re.sub(r"[\s,]+(?:por favor|porfa(?:vor)?|gracias)\W*$", "", t, flags=re.I) or t
