"""Descarga e instalación de modelos contra un servidor local que corta, estropea y reanuda. No usa internet."""
import hashlib, http.server, io, json, os, re, shutil, subprocess, sys, tempfile, threading, time, unittest, zipfile
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
import test_tron as base_
from ultron import avisos, cerebro, estudio, local, modelos
from ultron.base import set_config
import tron

A, B, C = os.urandom(3_000_000), os.urandom(2_000_000), os.urandom(400_000)


def _zip(archivos):
    b = io.BytesIO()
    with zipfile.ZipFile(b, "w") as z:
        for n, d in archivos.items():
            z.writestr(n, d)
    return b.getvalue()


class Servidor(http.server.BaseHTTPRequestHandler):
    datos, cortes, pedidos, lento, sin_rango = {}, {}, [], 0, False

    def log_message(self, *a): pass

    def do_GET(self):
        n = self.path.strip("/"); r = self.headers.get("Range"); self.pedidos.append((n, r)); d = self.datos.get(n)
        if d is None: return self.send_error(404)
        ini = int(re.match(r"bytes=(\d+)-", r)[1]) if r and not self.sin_rango else 0
        self.send_response(206 if ini else 200); self.send_header("Content-Length", str(len(d) - ini)); self.end_headers(); d = d[ini:]
        if self.cortes.get(n):
            self.cortes[n] -= 1; d = d[:len(d) // 2]
        try:
            for i in range(0, len(d), 1 << 18):
                self.wfile.write(d[i:i + (1 << 18)])
                if self.lento: time.sleep(self.lento)
        except OSError: pass
        self.close_connection = True


class Modelos(base_.Comun):
    def setUp(self):
        super().setUp(); set_config(parada=False)
        self.d = Path(tempfile.mkdtemp()); self.addCleanup(shutil.rmtree, self.d, True); set_config(modelos_en=str(self.d), ia_local={}, estudio={}); self.addCleanup(set_config, modelos_en="")
        self.s = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Servidor); threading.Thread(target=self.s.serve_forever, daemon=True).start(); self.addCleanup(self.s.server_close); self.addCleanup(self.s.shutdown)
        u = f"http://127.0.0.1:{self.s.server_port}/"; sha = lambda b: hashlib.sha256(b).hexdigest(); motor, cuda = _zip({"llama-server.exe": b"x", "ggml-cuda.dll": b"y"}), _zip({"cublas64_12.dll": b"z"})
        Servidor.datos, Servidor.cortes, Servidor.pedidos, Servidor.lento, Servidor.sin_rango = {"a": A, "b": B, "ojos": C, "libre": C[::-1], "motor": motor, "cuda": cuda}, {}, [], 0, False
        P = {k: dict(v) for k, v in modelos.PIEZAS.items()}
        for k, n in (("qwen1", "a"), ("qwen2", "b"), ("ojos", "ojos"), ("libre1", "libre"), ("libre2", "b"), ("llama_nvidia", "motor"), ("llama_cuda", "cuda")): P[k].update(url=u + n, bytes=len(Servidor.datos[n]), sha=sha(Servidor.datos[n]))
        self.P, self.u, self.avisos = P, u, []
        self.r = {"ram_usada": 8 << 30, "ram_total": 24 << 30, "vram_usada": 1 << 30, "vram_total": 8 << 30, "gpu": 0, "gpu_temp": 40}
        for o, n, v in ((modelos, "PIEZAS", P), (modelos, "MARGEN", 0), (estudio, "recursos", lambda: self.r), (avisos, "avisar", lambda *a, **k: self.avisos.append(a))):
            p = mock.patch.object(o, n, v); p.start(); self.addCleanup(p.stop)
        e = mock.patch.dict(os.environ); e.start(); self.addCleanup(e.stop); os.environ.pop("ULTRON_IA_LOCAL", None); os.environ.pop("ULTRON_FOOOCUS", None)
        p = mock.patch.object(modelos._cortar, "wait", lambda t: None); p.start(); self.addCleanup(p.stop); modelos.T.update(modelos.NADA, cola=[], error="", fallo="")

    def pide(self, q): r = cerebro.ejecutar("instalar_modelos", {"paquete": q}, "orden directa"); self.assertTrue(r["ok"], r["texto"]); return r["texto"]

    def espera(self, s=20):
        fin = time.time() + s
        while modelos.T["fase"] and time.time() < fin: time.sleep(.02)
        self.assertEqual(modelos.T["fase"], ""); return modelos.T["error"]

    def test_instala_la_ia_y_queda_donde_la_busca(self):
        self.assertFalse(local.puede("normal")[0]); self.pide("ia"); self.assertEqual(self.espera(), "")
        self.assertEqual(local.archivo("normal").read_bytes(), A); self.assertTrue((local.carpeta() / "llama.cpp/llama-server.exe").is_file()); self.assertIsNotNone(local.proyector())
        self.assertNotIn("instalada", local.puede("normal")[1]); self.assertEqual(self.avisos[0][0], "Modelos instalados"); self.assertEqual(list(self.d.rglob("*.parte")), [])
        self.assertIn("Ya está todo", self.pide("ia"))

    def test_un_corte_sigue_donde_quedo(self):
        Servidor.cortes = {"a": 2}; self.pide("ia"); self.assertEqual(self.espera(), ""); r = [x for n, x in Servidor.pedidos if n == "a"]
        self.assertEqual(r[0], None); self.assertEqual(r[1], f"bytes={len(A) // 2}-"); self.assertEqual(len(r), 3); self.assertEqual(local.archivo("normal").read_bytes(), A)

    def test_servidor_que_no_reanuda_empieza_de_nuevo(self):
        Servidor.cortes, Servidor.sin_rango = {"a": 1}, True; self.pide("ia"); self.assertEqual(self.espera(), ""); self.assertEqual(local.archivo("normal").read_bytes(), A)

    def test_archivo_alterado_no_se_instala(self):
        Servidor.datos["a"] = A[:-1] + bytes([A[-1] ^ 1]); self.pide("ia"); self.assertIn("dañado", self.espera()); self.assertFalse(local.archivo("normal").exists()); self.assertEqual(modelos._bajado("qwen1"), 0); self.assertEqual(self.avisos[-1][2], "alta")
        Servidor.datos["a"] = A + b"1"; self.pide("ia"); self.assertIn("cambió", self.espera())
        del Servidor.datos["a"]; self.pide("ia"); self.assertIn("404", self.espera())

    def test_pausar_y_continuar(self):
        Servidor.lento = .1; self.pide("ia"); fin = time.time() + 10
        while not (modelos.T["pieza"].startswith("Qwen4") and modelos._bajado("qwen1")) and time.time() < fin: time.sleep(.01)
        cerebro.ejecutar("pausar_modelos", {}, "orden directa"); self.assertEqual(self.espera(), ""); hay = modelos._bajado("qwen1"); self.assertTrue(0 < hay < len(A)); self.assertEqual(self.avisos, [])
        v = next(p for p in modelos.vista()["paquetes"] if p["id"] == "ia"); self.assertTrue(v["empezado"]); self.assertEqual(v["pendiente"], len(A) - hay + len(B))
        Servidor.lento = 0; Servidor.pedidos.clear(); self.pide("ia"); self.assertEqual(self.espera(), ""); self.assertEqual(Servidor.pedidos[0], ("a", f"bytes={hay}-")); self.assertEqual(local.archivo("normal").read_bytes(), A)

    def test_parada_de_emergencia_corta_y_bloquea(self):
        Servidor.lento = .3; modelos._seguir.visto = 0; self.pide("ia"); set_config(parada=True); self.addCleanup(set_config, parada=False); self.espera(); self.assertFalse(local.archivo("normal").exists())
        self.assertFalse(cerebro.ejecutar("instalar_modelos", {"paquete": "ia"}, "orden directa")["ok"])

    def test_la_mitad_comun_no_se_baja_ni_ocupa_dos_veces(self):
        self.pide("ia"); self.espera(); Servidor.pedidos.clear(); self.pide("ia_libre"); self.assertEqual(self.espera(), ""); self.assertEqual([n for n, _ in Servidor.pedidos], ["libre"])
        a, b = modelos.PIEZAS["qwen2"]["destino"](), modelos.PIEZAS["libre2"]["destino"](); self.assertTrue(os.path.samefile(a, b)); self.assertIn("libre", local.estado()["instalados"])

    def test_cola_y_recomendado(self):
        Servidor.lento = .05; self.pide("ia"); self.assertIn("cola", self.pide("ia_libre")); self.assertIn("Ya lo estoy", self.pide("ia")); self.assertEqual(self.espera(), ""); self.assertTrue(modelos.listo("libre1")); self.assertIn("ya se pueden", self.avisos[0][1])
        self.r["vram_total"] = None; self.assertEqual(modelos.vista()["recomendado"]["ids"], ["voz", "ia"]); self.assertIn("llama_vulkan", modelos.piezas("ia")); self.r["ram_total"] = 8 << 30; self.assertEqual(modelos.vista()["recomendado"]["ids"], ["voz"])

    def test_sin_espacio_no_empieza(self):
        with mock.patch.object(modelos, "MARGEN", 1 << 60): r = cerebro.ejecutar("instalar_modelos", {"paquete": "ia"}, "orden directa")
        self.assertFalse(r["ok"]); self.assertIn("no cabe", r["texto"]); self.assertEqual(Servidor.pedidos, []); self.assertEqual(modelos.T["fase"], "")

    def test_zip_con_rutas_de_fuera(self):
        malo = _zip({"../fuera.txt": b"x"}); Servidor.datos["motor"] = malo; self.P["llama_nvidia"].update(bytes=len(malo), sha=hashlib.sha256(malo).hexdigest()); self.pide("ia"); self.assertIn("rutas", self.espera()); self.assertFalse((local.carpeta() / "fuera.txt").exists())

    @unittest.skipUnless(modelos.TAR.is_file(), "solo en Windows")
    def test_fooocus_se_abre_y_se_pone_al_dia(self):
        o = self.d / "origen"; r = o / "Fooocus_win64_2-5-0"
        for n, t in (("Fooocus/fooocus_version.py", "version = '2.5.0'"), ("Fooocus/modules/async_worker.py", ""), ("Fooocus/models/x.txt", "nuevo"), ("python_embeded/python.exe", "x")): (r / n).parent.mkdir(parents=True, exist_ok=True); (r / n).write_text(t)
        subprocess.run([str(modelos.TAR), "--format=7zip", "-cf", str(o / "f.7z"), "-C", str(o), "Fooocus_win64_2-5-0"], check=True); siete = (o / "f.7z").read_bytes()
        Servidor.datos.update(siete=siete, codigo=_zip({f"Fooocus-{modelos.FOOOCUS}/fooocus_version.py": "version = '2.5.5'"}), red=C)
        self.P["fooocus"].update(url=self.u + "siete", bytes=len(siete), abierto=0); self.P["fooocus_al_dia"]["url"] = self.u + "codigo"
        for k in ("juggernaut", "relleno", "relleno2", "puente", "sam"): self.P[k].update(url=self.u + "red", bytes=len(C), sha=hashlib.sha256(C).hexdigest())
        mio = estudio.fooocus() / "models/x.txt"; mio.parent.mkdir(parents=True); mio.write_text("mio")
        self.assertIn("Modelos", estudio.estado_fooocus()["texto"]); self.pide("imagenes"); self.assertEqual(self.espera(), "")
        self.assertEqual(estudio.version_fooocus(), "2.5.5"); self.assertTrue(estudio._python().is_file()); self.assertTrue(estudio._sam().is_file()); self.assertEqual(mio.read_text(), "mio"); self.assertFalse((self.d / "Fooocus.abriendo").exists())
        self.assertTrue(all(modelos.listo(k) for k in modelos.piezas("imagenes")))
        self.P["fooocus"]["prueba"] = "falta.exe"; Servidor.datos["siete"] = bytes(len(siete)); self.pide("imagenes"); self.assertIn("descomprimir", self.espera())

    def test_carpeta(self):
        for x in ("modelos", "C:\\", "\\\\otro\\pc"): self.assertFalse(cerebro.ejecutar("carpeta_modelos", {"ruta": x}, "orden directa")["ok"], x)
        n = self.d / "otra"; self.assertTrue(tron.orden_modelos({"accion": "carpeta", "ruta": str(n)})["ok"]); self.assertEqual(local.carpeta(), n / "IA"); self.assertEqual(estudio.fooocus(), n / "Fooocus" / "Fooocus")

    def test_solo_el_usuario(self):
        for h in ("instalar_modelos", "carpeta_modelos", "pausar_modelos"): self.assertTrue(cerebro.catalogo()[h]["solo_usuario"])
        self.assertFalse(cerebro.ejecutar("instalar_modelos", {"paquete": "voz"}, "agente", autonoma=True)["ok"])


class Catalogo(unittest.TestCase):
    def test_todo_oficial_y_con_huella(self):
        for k, p in modelos.PIEZAS.items():
            self.assertRegex(p["url"], r"^https://(huggingface\.co|github\.com|codeload\.github\.com)/", k)
            if k not in ("fooocus", "fooocus_al_dia"): self.assertRegex(p["sha"], r"^[0-9a-f]{64}$", k); self.assertGreater(p["bytes"], 0)
        L = json.loads((Path(__file__).resolve().parents[1] / "escritorio/piezas.json").read_text("utf-8")) if (Path(__file__).resolve().parents[1] / "escritorio/piezas.json").is_file() else []
        for p in L: self.assertEqual(len(p["huella"]), {"SHA1": 40, "SHA256": 64, "SHA512": 128}[p["algoritmo"]]); self.assertTrue(p["url"].startswith("https://"))

    def test_versiones_fijas(self):
        """Un enlace a la última versión deja de coincidir con su huella en cuanto el autor la cambia."""
        for k, p in modelos.PIEZAS.items():
            if "huggingface.co" in p["url"]:
                self.assertRegex(p["url"], r"/resolve/[0-9a-f]{40}/", k); self.assertTrue(p["sha"], k)


class Grafica(unittest.TestCase):
    def setUp(self):
        p = mock.patch.dict(estudio._VRAM, {"ts": 0.0, "v": None, "fallos": 0}); p.start(); self.addCleanup(p.stop)

    def mira(self, dice):
        estudio._VRAM["ts"] = 0.0
        with mock.patch.object(estudio.subprocess, "run", side_effect=dice if isinstance(dice, Exception) else None, return_value=mock.Mock(stdout=dice)):
            return estudio.recursos()["vram_total"]

    def test_un_fallo_suelto_no_borra_la_grafica(self):
        lento = subprocess.TimeoutExpired("nvidia-smi", 12); gb12 = 12288 << 20
        self.assertIsNone(self.mira(FileNotFoundError())); self.assertEqual(self.mira("2553, 12288, 2, 52\n"), gb12); self.assertEqual(self.mira("2553, 12288, [N/A], [N/A]\n"), gb12)
        self.assertEqual([self.mira(lento) for _ in range(3)], [gb12, gb12, None])

    def test_preguntas_a_la_vez(self):
        def tarda(*a, **k):
            time.sleep(.3); return mock.Mock(stdout="1, 12288, 2, 52\n")
        r = []
        with mock.patch.object(estudio.subprocess, "run", tarda):
            h = [threading.Thread(target=lambda: r.append(modelos.nvidia())) for _ in range(5)]; [x.start() for x in h]; [x.join() for x in h]
        self.assertEqual(r, [True] * 5)


if __name__ == "__main__":
    unittest.main()
