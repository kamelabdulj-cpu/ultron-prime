"""Acceso desde el celular y órdenes de YouTube Music. Sin red ni navegador: el servidor real, en puertos libres de este PC."""
from pathlib import Path
import http.client, json, sys, threading, time, unittest
from pathlib import Path
from unittest import mock
sys.path.insert(0, str(Path(__file__).resolve().parent))
import test_tron as base_
from test_tron import base, cerebro, memoria
import tron
from ultron import auriculares, movil, musica


class Celular(base_.Comun):
    def setUp(self):
        super().setUp(); base.set_config(movil={"activo": True, "dispositivos": []}); movil.CODIGO.update(valor="", hasta=0, fallos=0)
        self.s = tron.Server(("127.0.0.1", 0), tron.Celular); self.p = self.s.server_address[1]; self.viejo, movil.PUERTO = movil.PUERTO, self.p
        threading.Thread(target=self.s.serve_forever, daemon=True).start()
        self.addCleanup(self.s.server_close); self.addCleanup(self.s.shutdown); self.addCleanup(setattr, movil, "PUERTO", self.viejo); self.addCleanup(base.set_config, movil={})

    def pide(self, ruta, d=None, h=None, host=None):
        c = http.client.HTTPConnection("127.0.0.1", self.p, timeout=20)
        c.request("POST" if d is not None else "GET", ruta, json.dumps(d) if d is not None else None, {"Content-Type": "application/json", "Host": host or f"192.168.1.5:{self.p}", **(h or {})})
        r = c.getresponse(); t = r.read().decode("utf-8", "replace"); c.close(); return r.status, t, r.getheader("Set-Cookie") or ""

    def entrar(self):
        movil.nuevo_codigo(); e, t, k = self.pide("/emparejar", {"codigo": movil.CODIGO["valor"], "nombre": "iPhone <b>"}); self.assertEqual(e, 200, t)
        self.assertIn("HttpOnly", k); self.assertIn("SameSite=Strict", k); llave = movil.llave_de(k.split(";")[0]); return {"Cookie": f"ultron={llave}", "X-Tron": movil.anti(llave)}

    def test_sin_emparejar_no_hay_nada(self):
        e, t, _ = self.pide("/"); self.assertEqual(e, 200); self.assertIn("Código de 8 cifras", t); self.assertNotIn(tron.TOKEN, t)
        for r in ("/api/state", "/app.js", "/index.html", "/salud", "/../tron.py", "/api/movil"): self.assertEqual(self.pide(r)[0], 403, r)
        for h in ({}, {"X-Tron": tron.TOKEN}, {"Cookie": "ultron=" + "a" * 43, "X-Tron": tron.TOKEN}): self.assertEqual(self.pide("/api/command", {"text": "hola"}, h)[0], 403)

    def test_emparejado_da_ordenes_pero_no_toca_permisos(self):
        h = self.entrar(); e, t, _ = self.pide("/", h=h); self.assertIn('class="movil"', t); self.assertIn(h["X-Tron"], t); self.assertNotIn(tron.TOKEN, t)
        self.assertEqual(json.loads(self.pide("/api/command", {"text": "hola"}, h)[1])["text"], "Hola. ¿Qué necesitas?"); self.assertEqual(self.pide("/api/state", h=h)[0], 200); self.assertEqual(self.pide("/app.js", h=h)[0], 200)
        for r in ("config", "proveedor", "dev", "mejora", "modulo", "movil", "ventana", "apagar", "agente", "noche", "probar", "voz_descargar", "automatizacion"):
            e, t, _ = self.pide("/api/" + r, {}, h); self.assertEqual(e, 400, r); self.assertIn("desde el PC", t)
        for r in ("movil", "exportar", "dev", "diagnostico"): self.assertIn("desde el PC", self.pide("/api/" + r, h=h)[1])
        self.assertIn("desde el PC", json.loads(self.pide("/api/command", {"text": "activa el modo turbo"}, h)[1])["text"]); self.assertFalse(base.config()["turbo"])
        cerebro.atender("activa el modo turbo"); self.assertTrue(base.config()["turbo"]); base.set_config(turbo=False)  # desde el PC sigue igual

    def test_cookie_sola_host_ajeno_apagado_y_quitado(self):
        h = self.entrar(); self.assertEqual(self.pide("/api/command", {"text": "hola"}, {"Cookie": h["Cookie"]})[0], 403)
        for x in ("malo.com", f"malo.com:{self.p}", f"8.8.8.8:{self.p}", f"26.9.2.7:{self.p}", f"192.168.1.5:{self.p + 1}", f"192.168.1.999:{self.p}"): self.assertEqual(self.pide("/api/state", h=h, host=x)[0], 403, x)
        with mock.patch.object(tron.aislado, "es_ajeno", return_value=True): self.assertEqual(self.pide("/api/state", h=h)[0], 403)
        movil.ajustar({"activo": False}); self.assertEqual(self.pide("/", h=h)[0], 403); movil.ajustar({"activo": True}); self.assertEqual(self.pide("/api/state", h=h)[0], 200)
        d = movil.vista()["dispositivos"]; self.assertEqual(d[0]["nombre"], "iPhone b"); self.assertNotIn("huella", d[0]); self.assertNotIn(movil.llave_de(h["Cookie"]), json.dumps(base.config()))
        movil.ajustar({"quitar": d[0]["id"]}); self.assertEqual(self.pide("/api/state", h=h)[0], 403)

    def test_el_codigo_sirve_una_vez_y_no_se_adivina(self):
        movil.nuevo_codigo(); bueno = movil.CODIGO["valor"]; malo = "0" * 8 if bueno != "0" * 8 else "1" * 8
        for _ in range(movil.INTENTOS): self.assertEqual(self.pide("/emparejar", {"codigo": malo})[0], 400)
        self.assertEqual(self.pide("/emparejar", {"codigo": bueno})[0], 400)
        self.entrar(); self.assertEqual(movil.CODIGO["valor"], ""); movil.nuevo_codigo(); movil.CODIGO["hasta"] = 0; self.assertIn("caducó", self.pide("/emparejar", {"codigo": movil.CODIGO["valor"]})[1])
        for raro in ([], "x", {"codigo": None}, {"codigo": "ñ"}): self.assertEqual(self.pide("/emparejar", raro)[0], 400)

    def test_vista_con_qr(self):
        movil.red({"ips": ["192.168.1.5"]}); v = movil.ajustar({"codigo": True}); self.assertEqual(v["url"], f"http://192.168.1.5:{self.p}/"); self.assertIn("<svg", v["qr"]); self.assertEqual(len(v["codigo"]), 8)
        movil.RED["ts"] = 0; self.assertEqual(movil.vista()["url"], "")  # sin la aplicación no se promete nada


class Musica(base_.Comun):
    def test_ordenes(self):
        for t, e in (("abre youtube music", {"accion": "abrir"}), ("pon bad bunny en youtube music", {"accion": "poner", "texto": "bad bunny"}), ("ponme la canción Despacito en yt music", {"accion": "poner", "texto": "Despacito"}),
                     ("cierra youtube music", {"accion": "cerrar"}), ("siguiente canción de youtube music", {"accion": "siguiente"}), ("canción anterior de youtube music", {"accion": "anterior"}), ("pausa youtube music", {"accion": "pausa"})):
            self.assertEqual(cerebro.orden_directa(t), ("youtube_music", e), t)
        self.assertEqual(cerebro.orden_directa("pon gatos en youtube")[0], "web_search"); self.assertEqual(cerebro.orden_directa("pon lofi en la tele")[0], "tv_poner")

    def test_dice_lo_que_paso_de_verdad(self):
        musica.ESTADO.update(ts=0); self.assertIn("aplicación", cerebro.atender("abre youtube music")["text"])
        def app(ok, texto):
            n = musica.ORDEN["n"]; musica.recibir({"abierta": True})
            def f():
                while musica.ORDEN["n"] == n: time.sleep(.01)
                musica.recibir({"abierta": True, "titulo": "X", "hecha": musica.ORDEN["n"], "ok": ok, "texto": texto})
            threading.Thread(target=f, daemon=True).start()
        app(True, "Suena X."); self.assertEqual(cerebro.atender("pon x en youtube music")["text"], "Suena X."); self.assertEqual(musica.vista()["titulo"], "X")
        app(False, "No encontré «x»."); r = cerebro.atender("pon x en youtube music"); self.assertIn("No encontré", r["text"]); self.assertFalse(r["acciones"][0]["ok"])
        musica.recibir({"abierta": True})
        with self.assertRaisesRegex(ValueError, "a tiempo"): musica.controlar("abrir", espera=.2)


class Auriculares(base_.Comun):
    """Lecturas simuladas: aquí no se toca ningún aparato."""
    def setUp(self):
        super().setUp(); base.save("auriculares.json", {}); base.set_config(auriculares={}); auriculares.ESTADO.update(lista=[], sigue=0)

    def ve(self, *pct, **mas):
        a = {"id": "bt-x", "nombre": "Prueba", "conexion": "Bluetooth", "carga": None, "leida": time.time(), "metodo": "m", "motivo": "", **mas}
        with mock.patch.object(auriculares, "WIN", True), mock.patch.object(auriculares, "_leer", side_effect=[[{**a, "bateria": p}] for p in pct]), mock.patch.object(auriculares.avisos, "avisar") as av:
            for _ in pct: auriculares.revisar(forzar=True)
        return [c.args[0] for c in av.call_args_list]

    def test_un_aviso_por_nivel_sin_repetir(self):
        self.assertEqual(self.ve(80, 21, 20, 20, 15, 10, 10, 9, 5, 4), ["Batería baja", "Batería crítica", "Batería extremadamente baja"])
        self.assertEqual(self.ve(4, 4, 6), [])            # ni al reiniciar
        self.assertEqual(self.ve(100, 20), ["Batería baja"])  # tras cargar, sí
        self.assertEqual(self.ve(22, 20, 23, 19), [])     # oscilar no repite
        base.save("auriculares.json", {}); self.assertEqual(self.ve(8), ["Batería crítica"])  # un salto da un solo aviso

    def test_no_avisa_sin_dato_ni_con_uno_viejo(self):
        self.assertEqual(self.ve(None), []); self.assertEqual(self.ve(5, leida=time.time() - 86400), [])

    def test_umbrales(self):
        base.set_config(auriculares=auriculares.validar({"umbrales": [15, 40]})); self.assertEqual(self.ve(45, 40, 20, 15), ["Batería baja", "Batería crítica"])
        base.save("auriculares.json", {}); base.set_config(auriculares=auriculares.validar({"avisos": False})); self.assertEqual(auriculares.ajustes()["umbrales"], [40, 15]); self.assertEqual(self.ve(10), [])
        for m in ([], [0], ["5"], [True], "20", [1, 2, 3, 4, 5, 6]):
            with self.assertRaises(ValueError): auriculares.validar({"umbrales": m})

    def test_receptor_por_nombre_y_bluetooth_solo_conectado(self):
        A = auriculares; ids = {"USB\\VID_4C4A&PID_4155": ["USB\\VID_4C4A&PID_4155\\1"], "BTHENUM": ["BTHENUM\\" + A.MANOS_LIBRES + "_X\\9&0&AABB_C0"]}
        def lee(usb, con, bat=60):
            d = {A.NOMBRE_USB: usb, A.CONECTADO: con, A.BATERIA: bat, A.NOMBRE: "TWS Hands-Free AG", A.LEIDA: time.time()}
            with mock.patch.object(A, "_ids", ids.get), mock.patch.object(A, "_dato", lambda i, k: d[k]): return [(a["nombre"], a["bateria"]) for a in A._leer()]
        self.assertEqual(lee("FD-HPGAT01 5.3", False), [("FIDDLER Z FD-HPGAT01", None)])  # la batería guardada de un aparato apagado no se muestra
        self.assertEqual(lee("G435 Wireless", True), [("TWS", 60)]); self.assertEqual(lee(None, True, None), [("TWS", None)])

    def test_conexion_y_respuesta(self):
        with mock.patch.object(auriculares, "WIN", True), mock.patch.object(auriculares.bus, "publicar") as p, mock.patch.object(auriculares, "_leer", side_effect=[[{"id": "a", "nombre": "A", "conexion": "c", "bateria": None, "leida": None}], [], OSError("x")]):
            for _ in range(2): auriculares.revisar(forzar=True)
            self.assertEqual([c.args[1] for c in p.call_args_list], ["auriculares_conectados", "auriculares_desconectados"])
            self.assertIn("No pude", auriculares.texto())
        with mock.patch.object(auriculares, "_leer", return_value=[]) as l, mock.patch.object(auriculares, "WIN", True):
            auriculares.revisar(forzar=True); auriculares.revisar(); self.assertEqual(l.call_count, 1)  # espaciado
            self.assertIn("No veo", cerebro.atender("batería de mis auriculares")["text"])


class EstiloCyberHUD(unittest.TestCase):
    def test_tema_ultron_una_vez_y_lo_elegido_manda(self):
        import json as j, os, subprocess, tempfile
        d = tempfile.mkdtemp(); f = os.path.join(d, "ext_state.json"); Path(f).write_text('{"theme": "matrix", "habits": [], "claude_reset": 7}')
        cod = ("import puente as p, json; p.estrenar(); p.B.ext_load(); a=p.B.STATE['theme'];"
               "d=json.loads(p.B.EXT_FILE.read_text()); d['theme']='synth'; p.B.EXT_FILE.write_text(json.dumps(d)); p.estrenar(); p.B.ext_load();"
               "h=p.vestir((p.AQUI/'dashboard.html').read_text('utf-8'));"
               "print(json.dumps([a, d['claude_reset'], p.B.STATE['theme'], p.LETRA.is_file(), '#0b6b75' in h, h.count('font-family:Saira;src'), len({frozenset(t['vars']) for t in p.B.THEMES.values()})]))")
        r = subprocess.run([sys.executable, "-X", "utf8", "-c", cod], cwd=Path(__file__).resolve().parent.parent / "modulos" / "cyberhud", env={**os.environ, "CYBERHUD_HOME": d, "PYTHONDONTWRITEBYTECODE": "1"}, capture_output=True, text=True, timeout=40)
        self.assertEqual(j.loads(r.stdout.strip().splitlines()[-1]), ["ultron", 7, "synth", True, False, 1, 1], r.stderr[-400:])


class Hablar(base_.Comun):
    def test_ordenes(self):
        base.set_config(voz={"modelo": "base", "palabra": True, "interrumpir": True})
        for t, m in (("cállate", True), ("Habla", False), ("silencio", True), ("respóndeme en voz alta", False), ("deja de hablar", True)):
            r = cerebro.atender(t); self.assertTrue(r["acciones"][0]["ok"], t); v = base.config()["voz"]; self.assertEqual((v["muda"], v["siempre"], v["modelo"]), (m, not m, "base"), t)
        for t in ("habla de Napoleón", "silencia", "para", "silencio de fondo"): self.assertFalse(cerebro.VOZ.fullmatch(cerebro.plain(t)), t)


if __name__ == "__main__":
    unittest.main(argv=[sys.argv[0], *(sys.argv[1:] or ["Celular", "Musica", "Auriculares", "Hablar", "EstiloCyberHUD"])])
