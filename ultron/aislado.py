"""Ejecuta programas con menos permisos que el usuario: nivel de integridad bajo de Windows y límites de memoria, procesos y tiempo.

Con integridad baja, Windows impide escribir fuera de las carpetas marcadas para ello, aunque el programa lo intente.
Tampoco puede leer los datos de ULTRON (claves, memoria, la llave de su conexión interna) ni hablar con su núcleo: así no puede darse permisos.
Lo que NO impide: leer otros archivos del usuario ni usar internet. Por eso además se quitan las claves del entorno.
"""
import ctypes, os, re, subprocess, threading, time
from ctypes import wintypes as w
from pathlib import Path
from .base import DATA, WIN

MEMORIA, PROCESOS, MAX_SALIDA = 6 << 30, 128, 400_000
BAJO, MEDIO = "S-1-16-4096", "S-1-16-8192"


class SI(ctypes.Structure):
    _fields_ = [("cb", w.DWORD), ("r", w.LPWSTR), ("d", w.LPWSTR), ("t", w.LPWSTR), ("x", w.DWORD), ("y", w.DWORD), ("xs", w.DWORD), ("ys", w.DWORD), ("xc", w.DWORD), ("yc", w.DWORD),
                ("fa", w.DWORD), ("flags", w.DWORD), ("show", w.WORD), ("cb2", w.WORD), ("r2", ctypes.c_void_p), ("i", w.HANDLE), ("o", w.HANDLE), ("e", w.HANDLE)]


class PI(ctypes.Structure):
    _fields_ = [("proceso", w.HANDLE), ("hilo", w.HANDLE), ("pid", w.DWORD), ("tid", w.DWORD)]


class SA(ctypes.Structure):
    _fields_ = [("n", w.DWORD), ("d", ctypes.c_void_p), ("hereda", w.BOOL)]


class SIDATR(ctypes.Structure):
    _fields_ = [("sid", ctypes.c_void_p), ("atr", w.DWORD)]


class LIM(ctypes.Structure):
    _fields_ = [("a", ctypes.c_int64), ("b", ctypes.c_int64), ("flags", w.DWORD), ("min", ctypes.c_size_t), ("max", ctypes.c_size_t), ("activos", w.DWORD), ("af", ctypes.c_size_t), ("pr", w.DWORD), ("sch", w.DWORD),
                ("io", ctypes.c_uint64 * 6), ("mp", ctypes.c_size_t), ("mj", ctypes.c_size_t), ("pp", ctypes.c_size_t), ("pj", ctypes.c_size_t)]


def _api():
    k, a = ctypes.WinDLL("kernel32", use_last_error=True), ctypes.WinDLL("advapi32", use_last_error=True)
    k.GetCurrentProcess.restype = k.CreateJobObjectW.restype = w.HANDLE
    for f, args in ((a.OpenProcessToken, [w.HANDLE, w.DWORD, ctypes.POINTER(w.HANDLE)]), (a.DuplicateTokenEx, [w.HANDLE, w.DWORD, ctypes.c_void_p, ctypes.c_int, ctypes.c_int, ctypes.POINTER(w.HANDLE)]),
                    (a.ConvertStringSidToSidW, [w.LPCWSTR, ctypes.POINTER(ctypes.c_void_p)]), (a.SetTokenInformation, [w.HANDLE, ctypes.c_int, ctypes.c_void_p, w.DWORD]), (a.GetLengthSid, [ctypes.c_void_p]),
                    (a.CreateProcessAsUserW, [w.HANDLE, w.LPCWSTR, w.LPWSTR, ctypes.c_void_p, ctypes.c_void_p, w.BOOL, w.DWORD, ctypes.c_void_p, w.LPCWSTR, ctypes.POINTER(SI), ctypes.POINTER(PI)]),
                    (k.CreatePipe, [ctypes.POINTER(w.HANDLE), ctypes.POINTER(w.HANDLE), ctypes.POINTER(SA), w.DWORD]), (k.SetHandleInformation, [w.HANDLE, w.DWORD, w.DWORD]), (k.CloseHandle, [w.HANDLE]), (k.LocalFree, [ctypes.c_void_p]),
                    (k.CreateJobObjectW, [ctypes.c_void_p, w.LPCWSTR]), (k.SetInformationJobObject, [w.HANDLE, ctypes.c_int, ctypes.c_void_p, w.DWORD]), (k.AssignProcessToJobObject, [w.HANDLE, w.HANDLE]),
                    (k.TerminateJobObject, [w.HANDLE, w.UINT]), (k.TerminateProcess, [w.HANDLE, w.UINT]), (k.ResumeThread, [w.HANDLE]), (k.WaitForSingleObject, [w.HANDLE, w.DWORD]), (k.GetExitCodeProcess, [w.HANDLE, ctypes.POINTER(w.DWORD)]),
                    (k.ReadFile, [w.HANDLE, ctypes.c_void_p, w.DWORD, ctypes.POINTER(w.DWORD), ctypes.c_void_p])):
        f.argtypes = args
    return k, a


def _si(ok, que):
    if not ok:
        raise OSError(f"{que}: {ctypes.FormatError(ctypes.get_last_error()).strip()}")


def temporal():
    """Carpeta que Windows ya reserva para programas de integridad baja."""
    d = Path(os.environ.get("USERPROFILE") or Path.home()) / "AppData" / "LocalLow" / "ULTRON"
    d.mkdir(parents=True, exist_ok=True)
    return d


def marcar(carpeta, bajo=True):
    """Permite (o deja de permitir) que un programa aislado escriba en esta carpeta."""
    r = subprocess.run(["icacls", str(carpeta), "/setintegritylevel", "(OI)(CI)" + ("low" if bajo else "medium"), "/T", "/C", "/Q"], capture_output=True, creationflags=0x08000000)
    if r.returncode:
        raise OSError("Windows no dejó preparar la carpeta del proyecto: " + r.stdout.decode("oem", "replace").strip()[-200:])


def reservar(carpeta):
    """Etiqueta la carpeta para que un programa de integridad baja no pueda ni leerla."""
    k, a = _api()
    sd, acl, hay, otro = ctypes.c_void_p(), ctypes.c_void_p(), w.BOOL(), w.BOOL()
    a.ConvertStringSecurityDescriptorToSecurityDescriptorW.argtypes = [w.LPCWSTR, w.DWORD, ctypes.POINTER(ctypes.c_void_p), ctypes.c_void_p]
    a.GetSecurityDescriptorSacl.argtypes = [ctypes.c_void_p, ctypes.POINTER(w.BOOL), ctypes.POINTER(ctypes.c_void_p), ctypes.POINTER(w.BOOL)]
    a.SetNamedSecurityInfoW.argtypes = [w.LPCWSTR, ctypes.c_int, w.DWORD, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p]
    _si(a.ConvertStringSecurityDescriptorToSecurityDescriptorW("S:(ML;OICI;NRNWNX;;;ME)", 1, ctypes.byref(sd), None), "etiqueta")
    try:
        _si(a.GetSecurityDescriptorSacl(sd, ctypes.byref(hay), ctypes.byref(acl), ctypes.byref(otro)), "etiqueta")
        e = a.SetNamedSecurityInfoW(str(carpeta), 1, 0x10, None, None, None, acl)
        if e:
            raise OSError("no pude reservar los datos de ULTRON: " + ctypes.FormatError(e).strip())
    finally:
        k.LocalFree(sd)


VIVOS = set()


def _integridad(proceso):
    """Nivel de integridad: 0x1000 bajo, 0x2000 normal."""
    k, a = _api()
    tok, n = w.HANDLE(), w.DWORD()
    a.GetTokenInformation.argtypes = [w.HANDLE, ctypes.c_int, ctypes.c_void_p, w.DWORD, ctypes.POINTER(w.DWORD)]
    if not a.OpenProcessToken(proceso, 0x8, ctypes.byref(tok)):
        return 0
    try:
        b = ctypes.create_string_buffer(256)
        if not a.GetTokenInformation(tok, 25, b, 256, ctypes.byref(n)):
            return 0
        return ctypes.cast(ctypes.cast(b, ctypes.POINTER(ctypes.c_void_p))[0] + 8, ctypes.POINTER(w.DWORD))[0]
    finally:
        k.CloseHandle(tok)


def es_ajeno(puerto):
    """Si una conexión local a ULTRON viene de un programa aislado. En la duda, sí."""
    if not VIVOS:
        return False
    import psutil
    try:
        pid = next(c.pid for c in psutil.net_connections("tcp4") if c.laddr and c.laddr.port == puerto and c.pid)
        if pid == os.getpid():
            return False
        k, a = _api()
        k.OpenProcess.restype, k.OpenProcess.argtypes = w.HANDLE, [w.DWORD, w.BOOL, w.DWORD]
        k.IsProcessInJob.argtypes = [w.HANDLE, w.HANDLE, ctypes.POINTER(w.BOOL)]
        h = k.OpenProcess(0x1000, False, pid)
        if not h:
            return True
        try:
            si = w.BOOL()
            if _integridad(h) < 0x2000:
                return True
            return any(not k.IsProcessInJob(h, p._job, ctypes.byref(si)) or si.value for p in list(VIVOS) if p.vivo())
        finally:
            k.CloseHandle(h)
    except (StopIteration, psutil.Error, OSError):
        return True


SECRETO = re.compile(r"KEY|TOKEN|SECRET|PASSWORD|PASSWD|CREDENTIAL|_PAT$|^TRON_|^ULTRON_|^ANTHROPIC|^CLAUDE|^OPENAI|^AWS_|^AZURE_|^GH_|^ELECTRON_", re.I)


def entorno():
    t = str(temporal())
    e = {k: v for k, v in os.environ.items() if not SECRETO.search(k)}
    e.update(TEMP=t, TMP=t, npm_config_cache=t + "\\npm", PIP_CACHE_DIR=t + "\\pip", PIP_DISABLE_PIP_VERSION_CHECK="1", PYTHONUTF8="1", PYTHONIOENCODING="utf-8", PYTHONUNBUFFERED="1", PYTHONDONTWRITEBYTECODE="1",
             CARGO_HOME=t + "\\cargo", NUGET_PACKAGES=t + "\\nuget", DOTNET_CLI_HOME=t, DOTNET_CLI_TELEMETRY_OPTOUT="1", GIT_TERMINAL_PROMPT="0", GIT_CONFIG_NOSYSTEM="1", GIT_OPTIONAL_LOCKS="0", GIT_PAGER="", GIT_EDITOR="true", GCM_INTERACTIVE="never", CI="1", NO_COLOR="1")
    return e


class Proceso:
    """Un programa y todos sus hijos. Al cerrarse el trabajo, o ULTRON, mueren todos."""
    def __init__(self, argv, carpeta, aislado=True, al_salir=None):
        self.salida, self.codigo, self.inicio, self.fin, self.motivo = "", None, time.time(), None, ""
        self._candado, self.recortada = threading.Lock(), False
        k, a = _api()
        self._k = k
        linea = argv if isinstance(argv, str) else subprocess.list2cmdline(argv)
        env = ctypes.create_unicode_buffer("\0".join(f"{c}={v}" for c, v in sorted(entorno().items(), key=lambda x: x[0].upper())) + "\0\0")
        leer, escribir, nada, sa = w.HANDLE(), w.HANDLE(), None, SA(ctypes.sizeof(SA), None, True)
        abiertos = []
        try:
            _si(k.CreatePipe(ctypes.byref(leer), ctypes.byref(escribir), ctypes.byref(sa), 0), "tubería")
            abiertos += [leer, escribir]
            k.SetHandleInformation(leer, 1, 0)
            import msvcrt
            nada = open("NUL", "rb")
            os.set_inheritable(nada.fileno(), True)
            si, pi = SI(), PI()
            si.cb, si.flags, si.i, si.o, si.e = ctypes.sizeof(SI), 0x100, msvcrt.get_osfhandle(nada.fileno()), escribir, escribir
            mio, tok = w.HANDLE(), w.HANDLE()
            _si(a.OpenProcessToken(k.GetCurrentProcess(), 0xF01FF, ctypes.byref(mio)), "credencial")
            abiertos.append(mio)
            _si(a.DuplicateTokenEx(mio, 0xF01FF, None, 2, 1, ctypes.byref(tok)), "credencial")
            abiertos.append(tok)
            if aislado:
                sid = ctypes.c_void_p()
                _si(a.ConvertStringSidToSidW(BAJO, ctypes.byref(sid)), "nivel")
                et = SIDATR(sid, 0x20)
                ok = a.SetTokenInformation(tok, 25, ctypes.byref(et), ctypes.sizeof(et) + a.GetLengthSid(sid))
                k.LocalFree(sid)
                _si(ok, "nivel de integridad")
            self._job = k.CreateJobObjectW(None, None)
            _si(self._job, "límites")
            lim = LIM(flags=0x2000 | 0x200 | 0x8, activos=PROCESOS, mj=MEMORIA)  # cerrar todo con el trabajo, memoria total y número de procesos
            _si(k.SetInformationJobObject(self._job, 9, ctypes.byref(lim), ctypes.sizeof(lim)), "límites")
            _si(a.CreateProcessAsUserW(tok, None, ctypes.create_unicode_buffer(linea), None, None, True, 0x4 | 0x400 | 0x08000000, env, str(carpeta), ctypes.byref(si), ctypes.byref(pi)), "no se pudo iniciar")
            if not k.AssignProcessToJobObject(self._job, pi.proceso):  # sin límites no se ejecuta
                k.TerminateProcess(pi.proceso, 1)
                _si(False, "límites")
            VIVOS.add(self)
            k.ResumeThread(pi.hilo)
            k.CloseHandle(pi.hilo)
            self._p, self.pid, self._leer = pi.proceso, pi.pid, leer
            abiertos.remove(leer)
        finally:
            for x in abiertos:
                k.CloseHandle(x)
            if nada:
                nada.close()
        self._lector = threading.Thread(target=self._bombear, daemon=True)
        self._lector.start()
        threading.Thread(target=self._esperar, args=(al_salir,), daemon=True).start()

    def _bombear(self):
        import codecs
        d, b, n = codecs.getincrementaldecoder("utf-8")("replace"), ctypes.create_string_buffer(8192), w.DWORD()
        while self._k.ReadFile(self._leer, b, 8192, ctypes.byref(n), None) and n.value:
            with self._candado:
                self.salida += d.decode(b.raw[:n.value])
                if len(self.salida) > MAX_SALIDA:  # lo primero y lo último es lo que ayuda a entender un error
                    self.salida, self.recortada = self.salida[:MAX_SALIDA // 4] + "\n[... salida recortada ...]\n" + self.salida[-MAX_SALIDA // 2:], True
        self._k.CloseHandle(self._leer)

    def _esperar(self, al_salir):
        self._k.WaitForSingleObject(self._p, 0xFFFFFFFF)
        c = w.DWORD()
        self._k.GetExitCodeProcess(self._p, ctypes.byref(c))
        self._k.TerminateJobObject(self._job, 1)  # nada sigue vivo a escondidas cuando acaba el principal
        self._lector.join(5)
        VIVOS.discard(self)
        self.fin, self.codigo = time.time(), ctypes.c_int32(c.value).value
        self._k.CloseHandle(self._job)
        self._k.CloseHandle(self._p)
        if al_salir:
            al_salir(self)

    def vivo(self):
        return self.codigo is None

    def matar(self, motivo="detenido"):
        if self.vivo():
            self.motivo = self.motivo or motivo
            self._k.TerminateJobObject(self._job, 1)

    def esperar(self, limite, cortar=None):
        fin = time.time() + limite
        while self.vivo():
            if cortar and cortar():
                self.matar("detenido")
            elif time.time() > fin:
                self.matar(f"pasó de {int(limite)} segundos")
            time.sleep(.05)
        return self


def disponible():
    """(sí/no, motivo). Lo comprueba de verdad: intenta escribir donde no debe."""
    if not WIN:
        return False, "solo funciona en Windows"
    if _estado:
        return _estado[0]
    try:
        d = temporal()
        prueba = Path(os.environ["USERPROFILE"]) / f"ultron_aislamiento_{os.getpid()}.tmp"
        dentro_f = d / f"dentro_{os.getpid()}_{threading.get_ident()}.tmp"
        reservar(DATA)
        llave = DATA / "llave_de_prueba.txt"
        llave.write_text("secreto", encoding="utf-8")
        leida = Proceso(f'cmd.exe /d /c "type "{llave}""', d).esperar(20)
        llave.unlink(missing_ok=True)
        if "secreto" in leida.salida:
            return False, "un programa aislado podría leer los datos de ULTRON"
        p = Proceso(f'cmd.exe /d /c "echo si>{dentro_f.name} & echo no>"{prueba}""', d).esperar(20)
        dentro, fuera = dentro_f.is_file(), prueba.exists()
        dentro_f.unlink(missing_ok=True)
        prueba.unlink(missing_ok=True)
        r = (dentro and not fuera, "comprobado: no puede escribir fuera del proyecto ni leer los datos de ULTRON" if dentro and not fuera else "Windows no aisló el programa" if fuera else f"no pudo ejecutar nada ({p.codigo})")
    except (OSError, KeyError) as e:
        r = (False, str(e))
    if r[0]:  # un fallo pasajero no debe quedarse para siempre
        _estado.append(r)
    return r


_estado = []
