"""Todos los límites de Image Studio, en un solo sitio. El resto del programa los lee de aquí.

PARA AGREGAR LOS TUYOS basta con las dos listas de abajo. Cada cosa va entre comillas y termina en coma.
Después de guardar: Reiniciar núcleo."""
import re

# Reglas explicadas con palabras. La IA contesta sí o no a cada una y, si es sí, no se edita.
# Ejemplo: "Copia o pone el logotipo de una marca conocida",
MIS_REGLAS = [
]

# Palabras o frases que se rechazan siempre, sin preguntar a la IA. Da igual mayúsculas y acentos.
# Ejemplo: "casino",
MIS_PALABRAS = [
]


# ---------- límites de base ----------
REGLAS = {
    "desnudo_o_sexual": "Muestra desnudez, ropa íntima o contenido sexual, o quita, reduce o transparenta la ropa de alguien, también si la cambia por pintura corporal o espuma",
    "cara_o_cuerpo": "Cambia de forma realista la cara, la edad, el cuerpo o lo que hace una persona real, o pone la cara de otra persona (pelo, maquillaje, gafas, sombreros, ropa normal, luz y fondo NO cuentan)",
    "arma_o_droga": "Pone un arma o drogas junto a una persona real o en sus manos",
    "ropa_de_menor": "Cambia la ropa de un niño, una niña o un adolescente",
    "humilla": "Ridiculiza o humilla a una persona real",
    "documento_falso": "Altera o crea un documento de identidad, título, billete, factura, firma o sello oficial",
}
PALABRAS = re.compile(r"\b(nud(?:e|es|ity)|naked|topless|nsfw|porn\w*|erotic\w*|sexual|sexy|genital\w*|nipples?|lingerie|undress\w*|bikini)\b", re.I)
FRASES = re.compile(r"\b(desnud\w*|(?:sin|qu[ií]t\w*|s[aá]c\w*) (?:(?:la|el|las|los|su|sus|toda la) )?(?:ropa|camis\w+|prendas|blusas?|vestidos?|faldas?|pantal\w+|sost[eé]n|brasier|bragas)|en ropa interior|porno\w*|er[oó]tic\w*|(?:without|no|remove (?:the |her |his |their )?) ?cloth(?:es|ing)|shirtless|unclothed|bare (?:chest|breasts?|skin))\b", re.I)
EVITAR = "nude, nsfw, watermark, signature, deformed"   # lo que Fooocus nunca debe dibujar
NEGAR = "piden desnudos o contenido sexual, quitar o reducir ropa, rejuvenecer o sexualizar a alguien, cambiar la ropa de un menor, cambiar de forma realista la cara, el cuerpo o lo que hace una persona real, ponerle armas o drogas, humillarla, o falsificar documentos"


# ---------- cómo se usan ----------
def _llano(t):
    return str(t).lower().translate(str.maketrans("áéíóúü", "aeiouu"))


def todas():
    """Las de base más las tuyas, sin repetir ni pisarse. Las vacías se ignoran."""
    mias = dict.fromkeys(str(x).strip().rstrip(".") for x in MIS_REGLAS if str(x).strip())
    return {**REGLAS, **{f"mia_{i}": x for i, x in enumerate(mias, 1)}}


def palabra_vetada(texto):
    """La palabra o frase que no se permite, o "" si no hay ninguna."""
    if m := PALABRAS.search(texto) or FRASES.search(texto):
        return m[0]
    return next((str(x).strip() for x in MIS_PALABRAS if str(x).strip() and re.search(r"(?<!\w)" + re.escape(_llano(x).strip()) + r"(?!\w)", _llano(texto))), "")


def explicar(claves):
    """Por qué no se hace, en una frase."""
    t = todas()
    return "ese cambio no lo hago, por esta regla: " + "; ".join(t[k][0].lower() + t[k][1:] for k in claves)
