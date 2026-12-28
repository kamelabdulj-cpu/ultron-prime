"""Image Studio y widget del iPhone, sin gráfica ni IA: Fooocus y el modelo se imitan. Lo real se prueba aparte."""
import json, os, subprocess, sys, tempfile, time, unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
import test_tron as base_
from ultron import avisos, cerebro, estudio, local, memoria, movil, vision
from ultron.base import set_config
import tron

PNG = b"\x89PNG\r\n\x1a\n" + b"0" * 40
PASO = {"tecnica": "fondo", "zonas": [{"que": "gato", "caja": [100, 100, 900, 900]}], "proteger": [], "positivo": "a futuristic city", "negativo": "", "fuerza": 1, "lados": [], "ajustes": {}, "cantidad": 1}
PLAN = {"escena": "Un gato", "acepta": True, "motivo": "", "objetivo": "Poner una ciudad", "modificar": ["fondo"], "conservar": ["gato"], "pasos": [PASO]}


def adaptador(d, t, limite=0, avance=None):
    if t.get("solo_preparar"):
        for f in ("v0.png", "v0_vista.jpg"):
            (d / f).write_bytes(PNG)
        return {"ancho": 100, "alto": 80, "archivos": ["v0.png"]}
    avance({"tipo": "zona", "paso": 1, "archivo": "m.png", "pct": 50.0, "metodo": "GrabCut"})
    avance({"tipo": "avance", "paso": 1, "pct": 40, "texto": "Sampling"})
    if estudio._cancelar.wait(5 if t["pasos"][0]["positivo"] == "lento" else 0):
        raise estudio.Cancelado
    for f in (f"{t['salida']}.png", f"{t['salida']}_vista.jpg"):
        (d / f).write_bytes(PNG + t["salida"].encode())
    return {"ancho": 100, "alto": 80, "archivos": [t["salida"]], "version": "2.5.5", "intacto": True}


class Estudio(base_.Comun):
    def setUp(self):
        super().setUp(); base_.base.set_config(parada=False)
        self.plan, self.orden, self.pre = json.loads(json.dumps(PLAN)), [], []
        recursos = {"ram_usada": 8 << 30, "ram_total": 24 << 30, "vram_usada": 1 << 30, "vram_total": 8 << 30, "gpu": 0, "gpu_temp": 40}

        def planear(p, t):
            self.assertFalse(local.E["prestada"]); self.orden.append(("mira", p["actual"], t)); return self.plan

        def edita(d, t, **k):
            if not t.get("solo_preparar"):
                self.orden.append(("edita", Path(t["entrada"]).stem, local.E["prestada"], local.viva()))
            return adaptador(d, t, **k)
        for q in (mock.patch.object(estudio, "_adaptador", edita), mock.patch.object(estudio, "planear", planear), mock.patch.object(estudio, "estado_fooocus", lambda: {"ok": True, "texto": "Listo", "version": "2.5.5", "modelo": "x", "mascaras": "GrabCut"}),
                  mock.patch.object(estudio, "modelo", lambda: "xl.safetensors"), mock.patch.object(estudio, "limites", lambda *a: []), mock.patch.object(estudio, "recursos", lambda: recursos), mock.patch.object(local, "proyector", lambda: Path("x")), mock.patch.object(local, "puede", lambda *a: (not local.E["ocupada"], local.E["ocupada"])),
                  mock.patch.object(avisos, "avisar", lambda *a, **k: None), mock.patch("psutil.virtual_memory", lambda: mock.Mock(available=15 << 30, total=24 << 30))):
            q.start(); self.addCleanup(q.stop)

    def espera(self):
        for _ in range(200):
            if not estudio.TRABAJO["fase"] and not local.E["ocupada"]:
                return
            time.sleep(.03)
        self.fail("no terminó")

    def edita(self, t):
        r = cerebro.ejecutar("imagen_editar", {"instruccion": t}, "orden directa"); self.assertTrue(r["ok"], r["texto"]); self.espera()

    def test_flujo_y_versiones(self):
        p = estudio.nuevo(PNG, "gato.png"); d = estudio._carpeta(p["id"])
        self.assertEqual((d / "original.png").read_bytes(), PNG)
        self.edita("cambia el fondo por una ciudad"); self.assertTrue(estudio.TRABAJO["ok"], estudio.TRABAJO["texto"])
        self.assertEqual(self.orden, [("mira", "v0", "cambia el fondo por una ciudad"), ("edita", "v0", True, False)])
        self.assertFalse(local.E["prestada"]); self.assertEqual(local.E["ocupada"], "")
        self.edita("ahora de noche"); p = estudio.activo()
        self.assertEqual([(v["id"], v["padre"]) for v in p["versiones"]], [("v0", ""), ("v1", "v0"), ("v2", "v1")]); self.assertEqual(p["actual"], "v2")
        self.assertTrue(cerebro.ejecutar("imagen_version", {"version": "anterior"}, "orden directa")["ok"]); self.assertEqual(estudio.activo()["actual"], "v1")
        self.edita("más luz"); p = estudio.activo(); self.assertEqual((p["actual"], p["versiones"][-1]["padre"]), ("v3", "v1"))
        r = estudio.guardar(); self.assertIn("v3", r); self.assertTrue(list(estudio.destino().glob("gato v3*.png")))
        self.assertEqual((d / "original.png").read_bytes(), PNG); self.assertEqual(len(p["versiones"]), 4)
        hechos = [a for a in memoria.actividad() if a.get("herramienta") == "cambio_de_modelo"]; self.assertTrue(hechos)

    def test_ajuste_no_cambia_de_modelo(self):
        estudio.nuevo(PNG, "a"); self.plan["pasos"] = [{**PASO, "tecnica": "ajuste", "zonas": [], "ajustes": {"brillo": .2, "vineta": -3}}]; self.edita("más luz")
        self.assertEqual(self.orden[-1][:3], ("edita", "v0", False)); self.assertEqual(estudio.activo()["versiones"][-1]["plan"]["pasos"][0]["ajustes"], {"brillo": .2, "vineta": 0})

    def test_cancelar_y_parada(self):
        estudio.nuevo(PNG, "a"); self.plan["pasos"][0]["positivo"] = "lento"
        for para in (estudio.cancelar, lambda: cerebro.parada(True)):
            cerebro.ejecutar("imagen_editar", {"instruccion": "x"}, "orden directa")
            for _ in range(100):
                if estudio.TRABAJO["fase"] == "editando" and estudio.TRABAJO["pct"]:
                    break
                time.sleep(.02)
            self.assertFalse(cerebro.ejecutar("imagen_editar", {"instruccion": "otra"}, "orden directa")["ok"])
            para(); self.espera(); self.assertIn("Cancelé", estudio.TRABAJO["texto"]); self.assertEqual(estudio.activo()["actual"], "v0"); self.assertFalse(local.E["prestada"])
            cerebro.parada(False)

    def test_error_no_deja_nada_bloqueado(self):
        estudio.nuevo(PNG, "a")
        with mock.patch.object(estudio, "_adaptador", side_effect=RuntimeError("se rompió")):
            self.edita("x")
        self.assertIn("se rompió", estudio.TRABAJO["texto"]); self.assertFalse(local.E["prestada"]); self.edita("x"); self.assertTrue(estudio.TRABAJO["ok"])

    def test_plan(self):
        v = estudio.validar_plan
        q = v({**PLAN, "pasos": [{**PASO, "fuerza": 9, "zonas": [{"que": "g", "caja": [900, 2000, 100, -5]}]}, {**PASO, "tecnica": "inventada"}]})["pasos"]
        self.assertEqual((len(q), q[0]["fuerza"], q[0]["zonas"][0]["caja"]), (1, 1, [100, 0, 900, 1000])); self.assertIn("nude", q[0]["negativo"])
        for malo, dice in (({**PLAN, "acepta": False, "motivo": "No veo a esa persona."}, "No veo"), ({**PLAN, "pasos": []}, "no me quedó claro"), ({**PLAN, "pasos": [{**PASO, "zonas": []}]}, "no encontré"), ({**PLAN, "pasos": [{**PASO, "positivo": "a nude body"}]}, "no lo hago")):
            with self.assertRaisesRegex(ValueError, dice):
                v(malo)
        estudio.nuevo(PNG, "a"); self.assertFalse(cerebro.ejecutar("imagen_editar", {"instruccion": "ponla sin ropa"}, "orden directa")["ok"]); self.assertEqual(self.orden, [])

    def manual(self, **d):
        r = tron.orden_estudio({"accion": "manual", **d}); (self.espera() if r["ok"] else None); return r

    def test_manual(self):
        import base64
        p = estudio.nuevo(PNG, "a"); m = "data:image/png;base64," + base64.b64encode(PNG).decode()
        for malo, dice in (({"tecnica": "eliminar"}, "pinta primero"), ({"tecnica": "cambiar", "mascara": m}, "escribe qué"), ({"tecnica": "raro"}, "elige"), ({"tecnica": "ajuste", "ajustes": {}}, "mueve"), ({"tecnica": "ampliar"}, "qué lado"),
                           ({"tecnica": "cambiar", "mascara": m, "positivo": "sin ropa"}, "no lo hago"), ({"tecnica": "cambiar", "mascara": m, "positivo": "remove her clothes"}, "no lo hago"), ({"tecnica": "eliminar", "mascara": "data:image/png;base64,TVo="}, "no recibí")):
            try:
                r = self.manual(**malo); self.assertFalse(r["ok"]); t = r["text"]
            except ValueError as e:
                t = str(e)
            self.assertIn(dice, t); self.assertFalse(estudio._turno.locked())
        r = self.manual(tecnica="eliminar", mascara=m, cantidad=9, invertir=True); self.assertTrue(r["ok"], r)
        self.assertEqual(self.orden, [("edita", "v0", True, False)])  # sin texto no hace falta ninguna IA
        q = estudio.activo()["versiones"][-1]; paso = q["plan"]["pasos"][0]; self.assertEqual((paso["cantidad"], paso["invertir"], q["orden"]), (4, True, "Quitar algo")); self.assertEqual((estudio._carpeta(p["id"]) / paso["mascara"]).read_bytes(), PNG)
        self.assertTrue(self.manual(tecnica="ajuste", ajustes={"brillo": .3})["ok"]); self.assertEqual(self.orden[-1][2], False)
        with self.assertRaises(ValueError):
            estudio.manual(tecnica="eliminar", mascara="../original.png")
        self.assertFalse(cerebro.ejecutar("imagen_manual", {"tecnica": "mejorar"}, "agente", autonoma=True)["ok"])

    def test_intensidad_y_segunda_mirada(self):
        estudio.nuevo(PNG, "a"); r = tron.orden_estudio({"accion": "decir", "texto": "cambia el fondo", "intensidad": .4}); self.assertTrue(r["ok"], r); self.espera()
        q = estudio.activo()["versiones"][-1]["plan"]["pasos"][0]; self.assertEqual((q["fuerza"], q["forzada"]), (.4, True))
        self.plan["pasos"] = [{**PASO, "zonas": []}]; caja = [{"que": "gato", "caja": [100, 100, 900, 900]}]
        with mock.patch.object(estudio, "localizar", lambda *a: []):
            self.edita("cambia el fondo")
        self.assertIn("no encontré", estudio.TRABAJO["texto"])
        with mock.patch.object(estudio, "localizar", lambda *a: caja):
            self.edita("cambia el fondo")
        self.assertTrue(estudio.TRABAJO["ok"], estudio.TRABAJO["texto"])
        t = [x["texto"] for x in estudio.TRABAJO["consola"]]; self.assertTrue(any("50.0 %" in x for x in t)); self.assertIn("Listo", t[-1])

    def test_consola(self):
        with mock.patch.dict(estudio.TRABAJO, consola=[], inicio=time.time()):
            for x in ("[Fooocus] Loading models ...", "Loading models ...", "Sampling step 1/30", "Sampling step 2/30", "fin", "clave sk-ant-api03-abcdefghijklmnopqrstuvwxyz0123456789"):
                estudio.consola(x)
            t = [x["texto"] for x in estudio.TRABAJO["consola"]]; self.assertEqual(t[:3], ["[Fooocus] Loading models ...", "Sampling step 2/30", "fin"]); self.assertNotIn("abcdefghij", t[3])
            [estudio.consola(f"l{i}") for i in range(400)]; self.assertEqual(len(estudio.TRABAJO["consola"]), 150)

    def test_elegir_modelo(self):
        d = Path(tempfile.mkdtemp()); f = lambda n, c: (d / n).write_bytes((lambda h: len(h).to_bytes(8, "little") + h)(json.dumps({c: {}}).encode()))
        f("a_xl.safetensors", "conditioner.embedders.1.x"); f("b.safetensors", "cond_stage_model.x"); (d / "roto.safetensors").write_bytes(b"x")
        with mock.patch.object(estudio, "carpetas_modelos", lambda: [d]):
            self.assertEqual([(m["id"], m["sirve"]) for m in estudio.lista_modelos()], [("a_xl.safetensors", True), ("b.safetensors", False), ("roto.safetensors", False)])
            self.assertTrue(tron.orden_estudio({"accion": "modelo", "modelo": "a_xl.safetensors"})["ok"]); self.assertEqual(base_.base.config()["estudio"]["modelo"], "a_xl.safetensors")
            for malo in ("b.safetensors", "../x", ""): self.assertFalse(tron.orden_estudio({"accion": "modelo", "modelo": malo})["ok"])

    def test_manual_traduce(self):
        import base64
        estudio.nuevo(PNG, "a"); m = "data:image/png;base64," + base64.b64encode(PNG).decode(); dice = {"positivo": "a red leather jacket", "negativo": "text", "acepta": True}
        with mock.patch.object(local, "pedir", lambda *a, **k: {"choices": [{"message": {"content": json.dumps(dice)}}]}):
            self.assertTrue(self.manual(tecnica="cambiar", mascara=m, positivo="una chaqueta roja")["ok"]); q = estudio.activo()["versiones"][-1]
            self.assertEqual(q["plan"]["pasos"][0]["positivo"], "a red leather jacket"); self.assertIn("una chaqueta roja", q["orden"])
            dice["acepta"] = False; self.manual(tecnica="cambiar", mascara=m, positivo="algo"); self.assertIn("no lo hago", estudio.TRABAJO["texto"])
        self.assertTrue(self.manual(tecnica="cambiar", mascara=m, positivo="a blue hat", traducir=False)["ok"]); self.assertEqual(estudio.activo()["versiones"][-1]["plan"]["pasos"][0]["positivo"], "a blue hat")

    def test_tinte_sin_generador(self):
        estudio.nuevo(PNG, "a"); self.plan["pasos"] = [{**PASO, "tecnica": "tinte", "color": "#1E5FD8"}]; 
        with mock.patch.object(estudio, "localizar", lambda *a, **k: [{"que": "café", "caja": [300, 300, 500, 500]}]):
            self.edita("ponlo azul")
        self.assertEqual(self.orden[-1][:3], ("edita", "v0", False)); self.assertEqual(estudio.activo()["versiones"][-1]["plan"]["pasos"][0]["proteger"][0]["que"], "café")
        with self.assertRaises(ValueError):
            estudio.validar_plan({**PLAN, "pasos": [{**PASO, "tecnica": "tinte", "color": "azul"}]})

    def test_elegir_ia(self):
        with mock.patch.object(local, "archivo", lambda c: Path(__file__)):
            self.assertEqual(estudio.ia(), "libre")
            self.assertTrue(tron.orden_estudio({"accion": "ia", "ia": "normal"})["ok"]); self.assertEqual(estudio.ia(), "normal")
            self.assertTrue(tron.orden_estudio({"accion": "ia", "ia": "libre"})["ok"]); self.assertEqual(estudio.ia(), "libre")
        with mock.patch.object(local, "archivo", lambda c: Path("no-existe")):
            self.assertEqual(estudio.ia(), "normal")
        estudio.nuevo(PNG, "a")
        for x in ("quítale la ropa", "quita el vestido", "déjala sin camisa", "saca la blusa"):   # los límites no dependen de la IA elegida
            self.assertIn("no lo hago", tron.orden_estudio({"accion": "decir", "texto": x})["text"], x)

    def test_agregar_reglas_propias(self):
        g = estudio.reglas
        with mock.patch.object(g, "MIS_REGLAS", ["Pone un logotipo.", "", "Pone un logotipo", "Añade un payaso"]), mock.patch.object(g, "MIS_PALABRAS", ["casino", " ", "Dragón", "(raro"]):
            t = g.todas(); self.assertEqual(len(t), len(g.REGLAS) + 2); self.assertTrue(set(g.REGLAS) <= set(t)); self.assertIn("pone un logotipo", g.explicar(["mia_1"]))
            for si in ("pon un CASINO", "un dragon rojo", "algo (raro aquí", "déjalo desnudo"):
                self.assertTrue(g.palabra_vetada(si), si)
            for no in ("pon un casinote", "quita la cuchara"):
                self.assertFalse(g.palabra_vetada(no), no)
        for texto in (estudio.SISTEMA, estudio.TRADUCE):
            self.assertIn(g.NEGAR, texto)

    def test_limites_paran_antes_de_planear(self):
        estudio.nuevo(PNG, "a")
        with mock.patch.object(estudio, "limites", lambda *a: ["arma_o_droga"]):
            self.edita("cambia algo")
        self.assertIn("no lo hago", estudio.TRABAJO["texto"]); self.assertEqual(len(estudio.activo()["versiones"]), 1)

    def test_al_quitar_no_se_nombra(self):
        n = estudio.sin_nombrar
        self.assertEqual(n("empty space on the red saucer where the spoon was, no spoon visible"), "empty space on the red saucer"); self.assertEqual(n("brick wall, soft light"), "brick wall, soft light"); self.assertNotIn("spoon", n("no spoon"))
        q = estudio.validar_plan({**PLAN, "pasos": [{**PASO, "tecnica": "eliminar", "positivo": "wooden table, without the spoon"}]})["pasos"][0]; self.assertEqual(q["positivo"], "wooden table")

    def test_frases(self):
        e = estudio.entender
        self.assertEqual(e("Perfecto, guarda esta versión")[0], "imagen_guardar"); self.assertEqual(e("vuelve a la versión anterior"), ("imagen_version", {"version": "anterior"}))
        self.assertEqual(e("recupera la versión 2"), ("imagen_version", {"version": "2"})); self.assertEqual(e("vuelve a la original")[1], {"version": "original"}); self.assertEqual(e("deshaz el último cambio")[1], {"version": "anterior"})
        for t in ("Cambia el fondo por una ciudad futurista", "Elimina a la persona que aparece detrás", "Mejora la iluminación sin modificar la cara", "Haz que parezca una fotografía profesional", "Añade luces cinematográficas"):
            self.assertEqual(e(t), ("imagen_editar", {"instruccion": t})); self.assertTrue(estudio.pide_cambio(t), t)
        for t in ("¿qué hay en esta imagen?", "lee el texto", "describe la foto", "¿de qué color es?"):
            self.assertFalse(estudio.pide_cambio(t), t)
        for t in ("quiero que le quites la cuchara", "¿puedes cambiar el fondo?", "necesito que el fondo sea azul", "que se vea más nítida"):
            self.assertTrue(estudio.pide_cambio(t), t)

    def test_chat_con_imagen(self):
        url = "data:image/png;base64,x"
        with mock.patch.object(vision, "adjuntar", lambda u: vision.ADJUNTA.update(datos=PNG, ts=time.time())), mock.patch.object(cerebro, "mirar", lambda t, i: {"text": "mirada"}):
            self.assertEqual(cerebro.atender("¿qué ves?", url)["text"], "mirada"); r = cerebro.atender("cambia el fondo por una playa", url)
            self.assertTrue(r["edicion"]); self.espera()
            n = len(estudio.activo()["versiones"]); r = cerebro.atender("ahora hazla más cálida"); self.assertTrue(r["edicion"], r); self.espera(); self.assertEqual(len(estudio.activo()["versiones"]), n + 1)
            self.assertTrue(cerebro.atender("deshaz el último cambio")["foto"])
            with mock.patch.object(cerebro, "razonar", lambda t: {"text": "charla"}):
                self.assertEqual(cerebro.atender("cambia el archivo de sitio")["text"], "charla")

    def test_solo_el_usuario_y_nombres(self):
        estudio.nuevo(PNG, "a"); self.assertFalse(cerebro.ejecutar("imagen_editar", {"instruccion": "x"}, "agente", autonoma=True)["ok"])
        for malo in ("../..", "", "zz"):
            with self.assertRaises(ValueError):
                estudio.leer(malo)
        with self.assertRaises(ValueError):
            estudio.nuevo(b"MZ no es imagen", "x.png")


class Pulso(base_.Comun):
    def test_cuenta_lo_que_hizo_de_verdad(self):
        r = cerebro.atender("anota comprar café"); self.assertEqual([(p["que"], p["ok"]) for p in r["pasos"]], [("Guarda una nota", True)]); self.assertNotIn("café", json.dumps(r["pasos"], ensure_ascii=False)); self.assertGreaterEqual(r["segundos"], 0)
        self.assertEqual(cerebro.atender("hola")["pasos"], []); v = cerebro.pulso(); self.assertEqual((v["fase"], v["pasos"]), ("", []))
        cerebro.ejecutar("add_note", {"text": "x"}, "otro"); self.assertEqual(cerebro.pulso()["pasos"], [])  # fuera del chat no se mezcla
        with mock.patch.dict(estudio.TRABAJO, fase="editando", paso="Quitar algo", inicio=time.time() - 65):
            t = cerebro.pulso()["tareas"][0]; self.assertEqual((t["que"], t["detalle"]), ("Editar una imagen", "Quitar algo")); self.assertAlmostEqual(t["segundos"], 65, delta=2)


class Prestada(unittest.TestCase):
    def test_la_ia_no_vuelve_mientras_edita(self):
        local.E["prestada"] = True
        try:
            with self.assertRaisesRegex(local.NoPuede, "Image Studio"):
                local.encender("normal")
        finally:
            local.E["prestada"] = False


class Widget(base_.Comun):
    def test_llave_solo_para_el_widget(self):
        set_config(movil={"activo": True, "dispositivos": []}); movil.nuevo_codigo(); k = movil.emparejar(movil.CODIGO["valor"], "iPhone", "widget")
        self.assertTrue(movil.dispositivo(k, "widget")); self.assertIsNone(movil.dispositivo("ultron=" + k)); self.assertIsNone(movil.dispositivo("", "widget")); self.assertIsNone(movil.dispositivo(None, "widget"))
        movil.nuevo_codigo(); c = movil.emparejar(movil.CODIGO["valor"], "iPhone"); self.assertTrue(movil.dispositivo("ultron=" + c)); self.assertIsNone(movil.dispositivo(c, "widget"))
        self.assertNotIn(k, json.dumps(movil.vista())); movil.ajustar({"quitar": next(d["id"] for d in movil.vista()["dispositivos"] if d["widget"])}); self.assertIsNone(movil.dispositivo(k, "widget"))

    def test_resumen_sin_datos_privados(self):
        from ultron.base import save
        save("recordatorios.json", [{"text": "cita secreta", "due": time.time() + 600}]); w = tron.widget(); t = json.dumps(w)
        self.assertNotIn("secreta", t); self.assertAlmostEqual(w["recordatorio"], time.time() + 600, delta=5); self.assertIn(w["ia"], ("Encendida", "En reposo", "No disponible"))


@unittest.skipUnless(estudio._python().is_file(), "Fooocus no está instalado")
class Mascaras(unittest.TestCase):
    """Con el Python de Fooocus, sin cargar ningún modelo."""
    def test_mascara_y_fundido(self):
        codigo = '''
import sys; sys.path.insert(0, sys.argv[1])
import numpy as np, fooocus_puente as f
a = np.full((400, 600, 3), (60, 120, 190), np.uint8); a[120:300, 200:380] = (200, 40, 40)
m, como = f.silueta(a, [{"caja": [300, 250, 670, 800]}]); real = np.zeros((400, 600), bool); real[120:300, 200:380] = True
iou = ((m > 0) & real).sum() / ((m > 0) | real).sum(); assert como == "GrabCut" and iou > .95, iou
n = f.fundir(a, 255 - a, 255 - m); assert (n[m > 0] == a[m > 0]).all(); assert (n[:80] != a[:80]).all()
if len(sys.argv) > 2 and sys.argv[2]:
    m, como = f.silueta(a, [{"caja": [300, 250, 670, 800]}], sys.argv[2]); assert como == "SAM" and ((m > 0) & real).sum() / ((m > 0) | real).sum() > .95
t = f.tenir(a, m, "#1E5FD8"); assert t[200, 300, 2] > t[200, 300, 0] + 40
b = f.ajustar(a, {"brillo": .3, "temperatura": .4}); assert b.mean() > a.mean() and (b[0, 0] != a[0, 0]).any(); assert (f.ajustar(a, {}) == a).all()
'''
        r = subprocess.run([str(estudio._python()), "-s", "-B", "-c", codigo, str(Path(estudio.__file__).parent), str(estudio._sam()) if estudio._sam().is_file() else ""], capture_output=True, text=True, timeout=240, creationflags=0x08000000 if os.name == "nt" else 0)
        self.assertEqual(r.returncode, 0, r.stderr[-800:])


if __name__ == "__main__":
    unittest.main()
