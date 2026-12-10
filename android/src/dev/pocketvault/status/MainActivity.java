package dev.pocketvault.status;

import android.app.Activity;
import android.graphics.Color;
import android.os.Bundle;
import android.webkit.WebResourceError;
import android.webkit.WebResourceRequest;
import android.webkit.WebSettings;
import android.webkit.WebView;
import android.webkit.WebViewClient;

/** Thin WebView shell around the on-device backup-dash service (Termux, :8099). */
public class MainActivity extends Activity {
    static final String URL = "http://127.0.0.1:8099/";
    WebView web;

    @Override
    protected void onCreate(Bundle b) {
        super.onCreate(b);
        getWindow().setStatusBarColor(Color.rgb(15, 17, 21));
        getWindow().setNavigationBarColor(Color.rgb(15, 17, 21));
        web = new WebView(this);
        web.setBackgroundColor(Color.rgb(15, 17, 21));
        WebSettings s = web.getSettings();
        s.setJavaScriptEnabled(true);
        s.setDomStorageEnabled(true);
        s.setCacheMode(WebSettings.LOAD_NO_CACHE);
        web.setWebViewClient(new WebViewClient() {
            @Override
            public void onReceivedError(WebView v, WebResourceRequest req, WebResourceError err) {
                if (req.isForMainFrame()) {
                    v.loadDataWithBaseURL(URL, offline(String.valueOf(err.getDescription())), "text/html", "utf-8", null);
                }
            }
        });
        setContentView(web);
        if (b != null) web.restoreState(b); else web.loadUrl(URL);
    }

    static String offline(String why) {
        return "<html><body style='background:#0f1115;color:#e6e8eb;font-family:sans-serif;padding:32px'>"
            + "<h2>Backup dashboard not reachable</h2>"
            + "<p style='color:#8b93a1'>The <code>backup-dash</code> service in Termux is not answering on 127.0.0.1:8099 (" + why.replace("<", "&lt;") + ").</p>"
            + "<p style='color:#8b93a1'>Open Termux and run <code>sv up backup-dash</code>, or check <code>sv status $PREFIX/var/service/backup-dash</code>.</p>"
            + "<p><a href='" + URL + "' style='display:inline-block;padding:10px 18px;background:#21262d;color:#e6e8eb;border-radius:8px;text-decoration:none'>Retry</a></p>"
            + "</body></html>";
    }

    @Override
    protected void onResume() {
        super.onResume();
        if (web != null) web.evaluateJavascript("typeof load==='function'&&load()", null);
    }

    @Override
    protected void onSaveInstanceState(Bundle out) {
        super.onSaveInstanceState(out);
        web.saveState(out);
    }

    @Override
    public void onBackPressed() {
        if (web.canGoBack()) web.goBack(); else super.onBackPressed();
    }
}
