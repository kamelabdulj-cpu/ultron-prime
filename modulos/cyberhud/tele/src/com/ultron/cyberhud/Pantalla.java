package com.ultron.cyberhud;

import android.app.Activity;
import android.graphics.Color;
import android.os.Bundle;
import android.os.Handler;
import android.os.Looper;
import android.view.Gravity;
import android.view.KeyEvent;
import android.view.View;
import android.view.WindowManager;
import android.webkit.WebResourceError;
import android.webkit.WebResourceRequest;
import android.webkit.WebSettings;
import android.webkit.WebView;
import android.webkit.WebViewClient;
import android.widget.FrameLayout;
import android.widget.TextView;

/** Muestra el CyberHUD que sirve ULTRON en el PC, a través del túnel de ADB. */
public class Pantalla extends Activity {
    private static final String HUD = "http://127.0.0.1:8791/";
    private final Handler reloj = new Handler(Looper.getMainLooper());
    private WebView web;
    private TextView aviso;
    private boolean fallo;
    private final Runnable reintento = new Runnable() {
        @Override
        public void run() {
            cargar();
        }
    };

    @Override
    protected void onCreate(Bundle b) {
        super.onCreate(b);
        getWindow().addFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON);
        web = new WebView(this);
        web.setBackgroundColor(Color.BLACK);
        WebSettings s = web.getSettings();
        s.setJavaScriptEnabled(true);
        s.setDomStorageEnabled(true);
        s.setMediaPlaybackRequiresUserGesture(false);
        s.setAllowFileAccess(false);
        s.setAllowContentAccess(false);
        web.setWebViewClient(new WebViewClient() {
            @Override
            public boolean shouldOverrideUrlLoading(WebView v, WebResourceRequest r) {
                return r.isForMainFrame() && !r.getUrl().toString().startsWith(HUD);
            }

            @Override
            public void onReceivedError(WebView v, WebResourceRequest r, WebResourceError e) {
                if (r.isForMainFrame()) {
                    fallo = true;
                    aviso.setVisibility(View.VISIBLE);
                    web.setVisibility(View.INVISIBLE);
                    reloj.postDelayed(reintento, 3000);
                }
            }

            @Override
            public void onPageFinished(WebView v, String url) {
                if (!fallo) {
                    aviso.setVisibility(View.GONE);
                    web.setVisibility(View.VISIBLE);
                }
            }
        });
        aviso = new TextView(this);
        aviso.setText("CyberHUD\n\nEsperando al PC. Abre ULTRON y se conectará solo.");
        aviso.setTextColor(Color.rgb(0, 240, 255));
        aviso.setTextSize(24);
        aviso.setGravity(Gravity.CENTER);
        FrameLayout f = new FrameLayout(this);
        f.setBackgroundColor(Color.BLACK);
        f.addView(web);
        f.addView(aviso);
        setContentView(f);
        cargar();
    }

    private void cargar() {
        fallo = false;
        web.loadUrl(HUD);
    }

    /** El mando se atiende aquí: si el video de YouTube toma el foco, la página dejaría de recibir las teclas. */
    @Override
    public boolean dispatchKeyEvent(KeyEvent e) {
        String t;
        switch (e.getKeyCode()) {
            case KeyEvent.KEYCODE_DPAD_LEFT: t = "izquierda"; break;
            case KeyEvent.KEYCODE_DPAD_RIGHT: t = "derecha"; break;
            case KeyEvent.KEYCODE_DPAD_UP: t = "arriba"; break;
            case KeyEvent.KEYCODE_DPAD_DOWN: t = "abajo"; break;
            case KeyEvent.KEYCODE_DPAD_CENTER:
            case KeyEvent.KEYCODE_ENTER: t = "ok"; break;
            case KeyEvent.KEYCODE_BACK:
                if (e.getAction() == KeyEvent.ACTION_UP) finish();
                return true;
            default: return super.dispatchKeyEvent(e);
        }
        if (e.getAction() == KeyEvent.ACTION_DOWN && e.getRepeatCount() == 0) {
            web.evaluateJavascript("window.ultronTecla&&ultronTecla('" + t + "')", null);
        }
        return true;
    }

    /** Al salir se cierra del todo: el TV Box tiene poca memoria. */
    @Override
    protected void onStop() {
        super.onStop();
        finish();
    }

    @Override
    protected void onDestroy() {
        reloj.removeCallbacksAndMessages(null);
        web.destroy();
        super.onDestroy();
    }
}
