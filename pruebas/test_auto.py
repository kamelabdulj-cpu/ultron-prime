"""Autoconocimiento: lo que ULTRON dice de sí mismo debe salir de su estado real. Ejecutar: python pruebas/test_auto.py"""
import shutil
from test_tron import *
from ultron import autoconocimiento as auto

NOMBRES = [auto._limpio(m) for m in local.MODELOS.values()]
DIEZ = ("¿Cuántos modelos locales tengo instalados?", "¿Cuáles son sus nombres?", "¿Qué modelo está respondiendo ahora mismo?", "¿Qué proveedor estás utilizando?", "¿Estamos en IA sin restricciones?",
        "¿Qué diferencia hay entre mis dos modos de IA?", "¿Qué agentes tienes disponibles?", "¿Qué herramientas puedes utilizar?", "¿Está conectado League Bridge?", "¿Qué funciones tienes actualmente desconectadas?")


def di(t):
    r = cerebro.directo(t)
    return r and r["text"]


class Base(IALocal):
    """Carpeta de modelos y servidor de mentira; Ollama y LM Studio cerrados salvo que la prueba diga otra cosa."""
    def setUp(self):
        super().setUp()
        self.c = local.carpeta() / "modelo"
        for m in local.MODELOS.values():
            (self.c / m).write_bytes(b"GGUF" + b"x" * 996); (self.c / m.replace("00001-of", "00002-of")).write_bytes(b"GGUF" + b"x" * 496)
        auto.ULTIMA.clear(); auto.USADOS.clear(); auto.TEMA.update(tema="", ts=0); auto._red.update(ts=0, datos={})
        cerrado = "http://127.0.0.1:9/"
        p = mock.patch.object(auto, "LM", cerrado); p.start(); self.addCleanup(p.stop)
        pv.INFO["ollama"]["url"] = cerrado; pv._ollama.update(t=0, modelos=[]); self.addCleanup(lambda: pv._ollama.update(t=0, modelos=[]))
        p = mock.patch.object(auto, "_ollama_instalado", lambda: False); p.start(); self.addCleanup(p.stop)
        self.addCleanup(lambda: base.set_config(ia_local={}))


class Auto(Base):
    def test_las_diez_sin_ningun_modelo(self):
        shutil.rmtree(self.c); textos = [di(t) for t in DIEZ[:1] + DIEZ[2:]]
        self.assertTrue(all(textos), textos); self.assertEqual(VISTO, [])
        self.assertIn("No encuentro ningún modelo", textos[0]); self.assertIn("no hay ninguno disponible", textos[1]); self.assertIn("falta la clave", textos[1])
        self.assertIn("no hay ningún proveedor", textos[2]); self.assertIn("Desconectado".lower(), textos[5]); self.assertIn("apagado", textos[7])
        for t in textos: self.assertNotIn("No pude consultar", t)

    def test_las_diez_con_modelos(self):
        textos = [di(t) for t in DIEZ]; self.assertTrue(all(textos), textos)
        for t in textos: self.assertNotIn("No pude consultar", t)
        self.assertIn("Tienes 2 modelos de IA locales instalados", textos[0])
        for n in NOMBRES: self.assertIn(n, textos[1])
        self.assertIn(NOMBRES[0], textos[2]); self.assertIn("IA de este PC", textos[3]); self.assertTrue(textos[4].startswith("No, estamos en IA normal")); self.assertIn("confirmaciones", textos[5])
        for a in agentes.AGENTES.values(): self.assertIn(a["nombre"], textos[6])
        self.assertIn(f"Tengo {len(cerebro.catalogo())} herramientas", textos[7]); self.assertTrue(textos[8].startswith("No. League Bridge está apagado")); self.assertIn("Analizar imágenes", textos[9])
        self.assertFalse(local.viva())  # preguntar no enciende nada

    def test_otras_formas_de_preguntarlo(self):
        for t in ("Oye Tron, ¿qué modelo eres?", "¿Qué IA estás utilizando?", "¿Qué modelo está atendiendo esta conversación?", "¿con qué modelo estoy hablando?"): self.assertIn("atendería", di(t) or "", t)
        for t in ("¿Estás utilizando Ollama?", "¿Estás usando Gemini?", "¿usas Groq?", "¿estás usando LM Studio?"): self.assertTrue((di(t) or "").startswith("No"), t)
        self.assertTrue(di("¿Estás utilizando Qwen?").startswith("Sí")); self.assertIn("falta la clave", di("¿Usas Gemini?"))
        self.assertIn("Comprobado" if cerebro.memoria.actividad() else "sin validar", di("¿Qué puedes hacer?")); self.assertIn("ahora no puedo", di("¿puedes analizar imágenes?"))
        r = di("¿Cuántos modelos locales tengo instalados y cuáles son sus nombres?"); self.assertIn("Tienes 2", r); self.assertIn("Se llaman", r)
        self.assertIn("Sin modelo de IA puedo", di("ayuda"))

    def test_no_captura_frases_normales(self):
        for t in ("qué modelo de coche me recomiendas", "cuántos modelos de Tesla hay", "qué diferencia hay entre un virus y una bacteria", "qué herramientas necesito para cambiar una rueda", "qué agentes causan la gripe", "cuáles son sus nombres",
                  "cómo se llaman", "qué proveedor de internet es mejor en Lima", "háblame del modo oscuro", "cuáles son los mejores modelos de móvil", "qué IA es mejor para programar", "quién eres tú para decirme eso"):
            self.assertIsNone(auto.responder(t), t)
        di(DIEZ[0]); self.assertIn("Se llaman", di("¿y cuáles son sus nombres?")); auto.responder("cuéntame un chiste"); self.assertIsNone(auto.responder("cuáles son sus nombres"))
        self.assertEqual(cerebro.orden_directa("abre mis modelos 3D"), ("abrir_3d", {})); self.assertEqual(cerebro.orden_directa("usa la IA sin restricciones"), ("ia_modelo", {"modelo": "libre"}))

    def test_modelo_incompleto(self):
        falta = self.c / local.MODELOS["libre"].replace("00001-of", "00002-of"); falta.unlink()
        t = di(DIEZ[0]); self.assertIn("Tienes 1 modelo de IA local instalado", t); self.assertIn("faltan 1 de 2 partes", t)
        falta.write_bytes(b""); self.assertIn("dañado o vacío", di(DIEZ[0]))
        (self.c / "Otro-7B-Q4_K_M.gguf.part").write_bytes(b"x"); (self.c / "Extra-7B-Q4_K_M.gguf").write_bytes(b"GGUFx"); (self.c / "mmproj-BF16.gguf").write_bytes(b"GGUFx")
        d = {m["nombre"]: m for m in auto.modelos()["lista"]}
        self.assertIn("a medias", d["Otro-7B-Q4_K_M"]["incompleto"]); e = d["Extra-7B-Q4_K_M"]
        self.assertEqual((e["instalado"], e["configurado"], e["cargado"], e["usado"], e["contexto"], e["cuantizacion"]), (True, False, False, None, None, "Q4_K_M")); self.assertTrue(e["sin_contexto"])
        self.assertIn("Tienes 2", di(DIEZ[0])); self.assertIn("complemento de visión", di(DIEZ[0]))  # el proyector no cuenta como modelo
        self.assertEqual(d[NOMBRES[0]]["bytes"], 1500)

    def test_ollama_presente_y_ausente(self):
        self.assertIn("Ollama no está instalado", di(DIEZ[0])); self.assertIsNone(auto._red["datos"]["ollama"])
        pv.INFO["ollama"]["url"] = URL + "ollama"; auto.modelos(True)
        m = next(m for m in auto.modelos()["lista"] if m["origen"] == "Ollama"); self.assertEqual((m["nombre"], m["bytes"], m["cuantizacion"]), ("qwen3:4b", None, None)); self.assertIn("Tienes 3", di(DIEZ[0]))

    def test_modelo_real_de_cada_peticion_y_cambio_a_mitad(self):
        self.claves("groq", "gemini"); base.set_config(modo="gratuito")
        COLA["groq"], COLA["gemini"] = [oa("", [("list_notes", {})]), (429, {"error": {"message": "x"}}, [("retry-after", "60")])], [oa("listo")]
        COLA["gemini"][0][1]["model"] = "gemini-3.5-flash-002"
        self.assertEqual(cerebro.atender("explícame qué notas guardo y por qué")["via"], "gemini")
        s = [d["messages"][0]["content"] for _, d in VISTO]
        self.assertIn("gpt-oss-120b", s[0]); self.assertIn("proveedor Groq", s[0]); self.assertIn("proveedor Google Gemini", s[-1]); self.assertNotIn("proveedor Groq", s[-1])
        t = di("¿Qué modelo está respondiendo ahora mismo?"); self.assertIn("gemini-3.5-flash, de Google Gemini", t); self.assertIn("gemini-3.5-flash-002", t)
        self.assertEqual(set(auto.USADOS), {("groq", "openai/gpt-oss-120b"), ("gemini", "gemini-3.5-flash")})
        base.set_config(modelos={"gemini": "otro"}); self.assertEqual(auto.ULTIMA[""]["modelo"], "gemini-3.5-flash")  # cambiar el ajuste no cambia quién respondió

    def test_si_el_servidor_no_se_identifica_lo_dice(self):
        self.claves("groq"); COLA["groq"] = [oa("hola")]; cerebro.atender("explícame la fotosíntesis"); self.assertIn("no informó de qué modelo exacto", di("qué modelo eres"))

    def test_un_agente_no_cambia_quien_atiende_la_charla(self):
        self.claves("groq", "gemini"); COLA["groq"] = [oa("a"), oa("b")]
        cerebro.atender("explícame la fotosíntesis"); a = auto.ULTIMA[""]; cerebro.razonar("resume algo", autonoma=True); self.assertIs(auto.ULTIMA[""], a); self.assertIn("agentes", auto.ULTIMA)

    def test_falta_de_clave_no_tumba_los_locales(self):
        t = di("¿Qué proveedor estás utilizando?"); self.assertIn("falta su clave", t); self.assertIn("no afecta a los modelos locales", t); self.assertIn("Tienes 2", di(DIEZ[0]))

    def test_sin_restricciones_lo_sabe_y_no_quita_permisos(self):
        cerebro.atender("usa la IA sin restricciones"); t = di("¿Estamos en IA sin restricciones?"); self.assertTrue(t.startswith("Sí")); self.assertIn("confirmaciones", t)
        visto = []; real = local.pedir
        with mock.patch.object(local, "pedir", lambda c, cuerpo, *a, **k: visto.append(cuerpo) or real(c, cuerpo, *a, **k)):
            cerebro.atender("cuéntame, ¿qué modelo de lenguaje tienes detrás de todo esto?"); cerebro.atender("explícame la fotosíntesis")
        s = [v["messages"][0]["content"] for v in visto]; self.assertNotIn("tools", visto[0])
        for x in s: self.assertIn(NOMBRES[1], x); self.assertIn("Modo de conversación: IA sin restricciones", x)
        self.assertIn("Tienes 2 modelos", s[0]); self.assertNotIn("Tienes 2 modelos", s[1])  # el detalle solo cuando viene al caso
        m = next(m for m in auto.modelos()["lista"] if m["papel"] == "sin restricciones"); self.assertTrue(m["cargado"]); self.assertEqual(m["usado"]["veces"], 2)
        self.assertTrue(cerebro.CATALOGO["power"]["confirmar"](action="apagar"))

    def test_herramientas_de_lectura(self):
        self.assertTrue(set(auto.HERRAMIENTAS) <= set(cerebro.ofrecidas("¿me cuentas qué modelo de inteligencia artificial usas por dentro?")))
        self.assertFalse(set(auto.HERRAMIENTAS) & set(cerebro.ofrecidas("explícame la fotosíntesis")))
        self.claves("groq")
        for n in auto.HERRAMIENTAS:
            r = cerebro.ejecutar(n, {}, "prueba", autonoma=True); self.assertTrue(r["ok"], r); self.assertNotIn("clave-groq", r["texto"]); self.assertTrue(cerebro.CATALOGO[n]["lectura"])
        self.assertTrue(cerebro.ejecutar("mis_modelos", {"buscar": True}, "prueba")["ok"])

    def test_vista_y_capacidades(self):
        self.claves("groq"); v = auto.vista(); t = json.dumps(v, ensure_ascii=False); self.assertNotIn("clave-groq", t)
        c = {x["nombre"]: x for x in v["capacidades"]}; self.assertTrue(c["Analizar imágenes"]["implementada"]); self.assertFalse(c["Analizar imágenes"]["disponible"]); self.assertEqual(c["Manejar el TV Box"]["estado"], "sin configurar")
        self.assertEqual(c["Memoria, notas y recordatorios"]["estado"], "pendiente de validar"); cerebro.atender("anota comprar pan")
        self.assertEqual({x["nombre"]: x for x in auto.capacidades()}["Memoria, notas y recordatorios"]["estado"], "funcionando")
        base.set_config(parada=True); self.assertEqual({x["nombre"]: x for x in auto.capacidades()}["Memoria, notas y recordatorios"]["estado"], "sin permiso")

    def test_sin_modelo_da_los_datos_que_tiene(self):
        contexto.ESTADO["procesos"] = {"league of legends.exe"}
        t = cerebro.atender("hazme un repaso de cuántos modelos de IA locales hay en mi disco y cuál pesa más")["text"]; self.assertIn("partida de League", t); self.assertIn("Tienes 2 modelos", t)
        self.assertNotIn("Lo que sí puedo leer", cerebro.atender("explícame la fotosíntesis")["text"])

    def test_el_modelo_recibe_los_datos_sin_tener_que_pedirlos(self):
        self.assertIn("llama.cpp", auto.linea("qwen", "hola", True)); self.assertNotIn("llama.cpp", auto.linea("groq", "hola", True))
        t = auto.linea("groq", "¿hay algún módulo tuyo apagado, por ejemplo League Bridge?", True); self.assertIn("League Bridge (apagado)", t); self.assertNotIn("Tienes 2 modelos", t)
        self.assertIn("Tienes 2 modelos", auto.linea("groq", "cuántos modelos locales de IA hay en mi disco", True)); self.assertNotIn("Estado real", auto.linea("groq", "explícame la fotosíntesis", True))

    def test_no_se_le_devuelven_sus_respuestas_viejas_sobre_si_mismo(self):
        self.claves("groq"); COLA["groq"] = [oa("League Bridge está encendido, seguro"), oa("Es verde"), oa("Apagado"), oa("ok")]
        for t in ("¿hay algún módulo tuyo apagado, por ejemplo League Bridge?", "explícame de qué color es la hierba", "repásame otra vez qué módulos tuyos hay apagados"): cerebro.atender(t)
        t = json.dumps(VISTO[-1][1]["messages"], ensure_ascii=False); self.assertNotIn("encendido, seguro", t); self.assertIn("Es verde", t); self.assertIn("League Bridge (apagado)", t)
        cerebro.atender("explícame mejor lo primero"); self.assertIn("encendido, seguro", json.dumps(VISTO[-1][1]["messages"], ensure_ascii=False))  # en otra charla el historial va entero

    def test_un_fallo_se_dice_y_no_se_inventa(self):
        with mock.patch.object(auto, "_en_disco", side_effect=PermissionError("acceso denegado")): self.assertIn("acceso denegado", di(DIEZ[0]))


def load_tests(*_):  # sin repetir las de test_tron
    return unittest.TestSuite(Auto(n) for n in vars(Auto) if n.startswith("test"))


if __name__ == "__main__":
    unittest.main()
