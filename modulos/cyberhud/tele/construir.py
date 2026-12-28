"""Construye CyberHUD.apk sin Gradle: JDK 17 y Android SDK (build-tools 34, plataforma 34)."""
import os, shutil, subprocess, sys, zipfile
from pathlib import Path
A = Path(__file__).resolve().parent
SDK = Path(os.environ.get("ANDROID_HOME") or Path(os.environ["LOCALAPPDATA"]) / "Android/Sdk")
BT, JAR = SDK / "build-tools/34.0.0", SDK / "platforms/android-34/android.jar"
JDK = Path(os.environ.get("JAVA_HOME") or "C:/Program Files/Java/jdk-17") / "bin"
T = Path(sys.argv[1] if len(sys.argv) > 1 else A / "build")
shutil.rmtree(T, ignore_errors=True)
(T / "clases").mkdir(parents=True)


def ir(*a):
    subprocess.run([str(x) for x in a], check=True, env={**os.environ, "JAVA_HOME": str(JDK.parent)})


ir(BT / "aapt2.exe", "compile", "--dir", A / "res", "-o", T / "res.zip")
ir(BT / "aapt2.exe", "link", "-o", T / "base.apk", "-I", JAR, "--manifest", A / "AndroidManifest.xml", T / "res.zip")
ir(JDK / "javac.exe", "-encoding", "UTF-8", "-source", "8", "-target", "8", "-Xlint:-options", "-bootclasspath", JAR, "-d", T / "clases", *A.glob("src/**/*.java"))
ir(JDK / "java.exe", "-cp", BT / "lib/d8.jar", "com.android.tools.r8.D8", "--lib", JAR, "--min-api", "28", "--output", T, *T.glob("clases/**/*.class"))
with zipfile.ZipFile(T / "base.apk", "a", zipfile.ZIP_DEFLATED) as z:
    z.write(T / "classes.dex", "classes.dex")
ir(BT / "zipalign.exe", "-f", "4", T / "base.apk", T / "alineada.apk")
firma = A / "firma.jks"  # propia y fuera de git; si se pierde, basta desinstalar la app de la tele antes de actualizar
if not firma.exists():
    ir(JDK / "keytool.exe", "-genkeypair", "-keystore", firma, "-alias", "hud", "-storepass", "cyberhud", "-keypass", "cyberhud", "-keyalg", "RSA",
       "-keysize", "2048", "-validity", "10000", "-dname", "CN=CyberHUD")
ir(JDK / "java.exe", "-jar", BT / "lib/apksigner.jar", "sign", "--ks", firma, "--ks-pass", "pass:cyberhud", "--out", A / "CyberHUD.apk", T / "alineada.apk")
(A / "CyberHUD.apk.idsig").unlink(missing_ok=True)
print("lista:", A / "CyberHUD.apk", (A / "CyberHUD.apk").stat().st_size, "bytes")
