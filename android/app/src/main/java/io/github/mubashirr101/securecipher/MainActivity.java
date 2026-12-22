package io.github.mubashirr101.securecipher;

import android.Manifest;
import android.content.ActivityNotFoundException;
import android.content.ClipData;
import android.content.Intent;
import android.content.pm.PackageManager;
import android.content.pm.ApplicationInfo;
import android.graphics.Color;
import android.net.Uri;
import android.os.Bundle;
import android.view.WindowManager;
import android.webkit.PermissionRequest;
import android.webkit.ValueCallback;
import android.webkit.WebChromeClient;
import android.webkit.WebResourceRequest;
import android.webkit.WebResourceResponse;
import android.webkit.WebSettings;
import android.webkit.WebView;
import android.webkit.WebViewClient;
import android.widget.FrameLayout;

import androidx.activity.ComponentActivity;
import androidx.activity.OnBackPressedCallback;
import androidx.activity.result.ActivityResultLauncher;
import androidx.activity.result.contract.ActivityResultContracts;
import androidx.core.content.FileProvider;
import androidx.core.graphics.Insets;
import androidx.core.view.ViewCompat;
import androidx.core.view.WindowCompat;
import androidx.core.view.WindowInsetsCompat;
import androidx.webkit.WebViewAssetLoader;

import java.io.File;
import java.io.FileInputStream;
import java.io.InputStream;
import java.io.OutputStream;
import java.util.ArrayList;
import java.util.List;

/**
 * Hosts the SecureCipher web app (web/build.py output, bundled in the APK's assets).
 * The app has no INTERNET permission: everything runs on the device.
 */
public class MainActivity extends ComponentActivity {
    static final String HOST = "appassets.androidplatform.net";
    static final String START_URL = "https://" + HOST + "/index.html";

    private WebView web;
    private NativeBridge bridge;
    private ValueCallback<Uri[]> fileCallback;
    private ActivityResultLauncher<Intent> pickLauncher;
    private ActivityResultLauncher<Intent> createLauncher;
    private String pendingSaveId;
    private File pendingSaveFile;
    private ActivityResultLauncher<String> cameraPermission;
    private PermissionRequest pendingCamera;

    @Override
    protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);
        // Keep passwords and decrypted text out of screenshots and the recent-apps preview.
        getWindow().setFlags(WindowManager.LayoutParams.FLAG_SECURE, WindowManager.LayoutParams.FLAG_SECURE);

        bridge = new NativeBridge(this);
        bridge.clearOutput(0);

        pickLauncher = registerForActivityResult(new ActivityResultContracts.StartActivityForResult(), r -> {
            if (fileCallback == null) return;
            fileCallback.onReceiveValue(picked(r.getResultCode(), r.getData()));
            fileCallback = null;
        });
        createLauncher = registerForActivityResult(new ActivityResultContracts.StartActivityForResult(), r -> {
            String id = pendingSaveId;
            File src = pendingSaveFile;
            pendingSaveId = null;
            pendingSaveFile = null;
            if (id == null) return;
            String status = "cancel";
            Uri dest = r.getData() == null ? null : r.getData().getData();
            if (r.getResultCode() == RESULT_OK && dest != null) {
                try (InputStream in = new FileInputStream(src); OutputStream out = getContentResolver().openOutputStream(dest, "wt")) {
                    if (out == null) throw new java.io.IOException("no output stream");
                    byte[] buf = new byte[1 << 16];
                    int n;
                    while ((n = in.read(buf)) > 0) out.write(buf, 0, n);
                    status = "ok";
                } catch (Exception e) {
                    status = "error";
                }
            }
            NativeBridge.deleteTree(src.getParentFile());
            notifyJs(id, status);
        });

        cameraPermission = registerForActivityResult(new ActivityResultContracts.RequestPermission(), granted -> {
            PermissionRequest req = pendingCamera;
            pendingCamera = null;
            if (req == null) return;
            if (granted) req.grant(new String[]{PermissionRequest.RESOURCE_VIDEO_CAPTURE});
            else req.deny();
        });

        web = new WebView(this);
        FrameLayout root = new FrameLayout(this);
        root.setBackgroundColor(Color.rgb(3, 32, 45));
        root.addView(web, new FrameLayout.LayoutParams(FrameLayout.LayoutParams.MATCH_PARENT, FrameLayout.LayoutParams.MATCH_PARENT));
        setContentView(root);

        // Draw edge to edge, but keep the page clear of the status bar, navigation bar and keyboard.
        WindowCompat.setDecorFitsSystemWindows(getWindow(), false);
        ViewCompat.setOnApplyWindowInsetsListener(root, (v, insets) -> {
            Insets b = insets.getInsets(WindowInsetsCompat.Type.systemBars() | WindowInsetsCompat.Type.ime()
                    | WindowInsetsCompat.Type.displayCutout());
            v.setPadding(b.left, b.top, b.right, b.bottom);
            return WindowInsetsCompat.CONSUMED;
        });

        WebSettings s = web.getSettings();
        s.setJavaScriptEnabled(true);
        s.setDomStorageEnabled(true);
        s.setAllowFileAccess(false);
        s.setGeolocationEnabled(false);
        s.setSupportMultipleWindows(false);
        s.setSupportZoom(false);
        WebView.setWebContentsDebuggingEnabled((getApplicationInfo().flags & ApplicationInfo.FLAG_DEBUGGABLE) != 0);

        final WebViewAssetLoader loader = new WebViewAssetLoader.Builder()
                .setDomain(HOST)
                .addPathHandler("/", new WebViewAssetLoader.AssetsPathHandler(this))
                .build();

        web.setWebViewClient(new WebViewClient() {
            @Override
            public WebResourceResponse shouldInterceptRequest(WebView view, WebResourceRequest request) {
                return loader.shouldInterceptRequest(request.getUrl());
            }

            @Override
            public boolean shouldOverrideUrlLoading(WebView view, WebResourceRequest request) {
                Uri u = request.getUrl();
                if (HOST.equals(u.getHost())) return false;
                // Links to other sites (e.g. the project page) open in the browser.
                try {
                    startActivity(new Intent(Intent.ACTION_VIEW, u));
                } catch (ActivityNotFoundException ignored) {
                }
                return true;
            }
        });

        web.setWebChromeClient(new WebChromeClient() {
            @Override
            public void onPermissionRequest(PermissionRequest request) {
                // Only the camera, only for the QR scanner, and only for our own page.
                boolean ours = request.getOrigin() != null && HOST.equals(request.getOrigin().getHost());
                boolean cameraOnly = request.getResources().length == 1
                        && PermissionRequest.RESOURCE_VIDEO_CAPTURE.equals(request.getResources()[0]);
                if (!ours || !cameraOnly) {
                    request.deny();
                    return;
                }
                if (checkSelfPermission(Manifest.permission.CAMERA) == PackageManager.PERMISSION_GRANTED) {
                    request.grant(request.getResources());
                } else {
                    if (pendingCamera != null) pendingCamera.deny();
                    pendingCamera = request;
                    cameraPermission.launch(Manifest.permission.CAMERA);
                }
            }

            @Override
            public boolean onShowFileChooser(WebView view, ValueCallback<Uri[]> callback, FileChooserParams params) {
                if (fileCallback != null) fileCallback.onReceiveValue(null);
                fileCallback = callback;
                Intent i = new Intent(Intent.ACTION_GET_CONTENT);
                i.addCategory(Intent.CATEGORY_OPENABLE);
                i.setType(onlyImages(params.getAcceptTypes()) ? "image/*" : "*/*");
                i.putExtra(Intent.EXTRA_ALLOW_MULTIPLE, params.getMode() == FileChooserParams.MODE_OPEN_MULTIPLE);
                try {
                    pickLauncher.launch(i);
                    return true;
                } catch (ActivityNotFoundException e) {
                    fileCallback = null;
                    return false;
                }
            }
        });

        web.addJavascriptInterface(bridge, "SCAndroid");

        getOnBackPressedDispatcher().addCallback(this, new OnBackPressedCallback(true) {
            @Override
            public void handleOnBackPressed() {
                web.evaluateJavascript("window.SCApp ? SCApp.back() : false", handled -> {
                    if (!"true".equals(handled)) {
                        setEnabled(false);
                        getOnBackPressedDispatcher().onBackPressed();
                        setEnabled(true);
                    }
                });
            }
        });

        web.loadUrl(START_URL);
        if (savedInstanceState == null) handleIntent(getIntent());
    }

    @Override
    protected void onNewIntent(Intent intent) {
        super.onNewIntent(intent);
        handleIntent(intent);
    }

    /** Text or a file shared to the app ("Share → SecureCipher") or opened with it. */
    @SuppressWarnings("deprecation")
    /** The chosen files: several come back as clip data, a single one as the intent's data. */
    private static Uri[] picked(int resultCode, Intent data) {
        if (resultCode != RESULT_OK || data == null) return null;
        ClipData clip = data.getClipData();
        if (clip == null || clip.getItemCount() == 0) return data.getData() == null ? null : new Uri[] {data.getData()};
        List<Uri> uris = new ArrayList<>();
        for (int i = 0; i < clip.getItemCount(); i++) if (clip.getItemAt(i).getUri() != null) uris.add(clip.getItemAt(i).getUri());
        return uris.isEmpty() ? null : uris.toArray(new Uri[0]);
    }

    private void handleIntent(Intent intent) {
        if (intent == null || intent.getAction() == null) return;
        String action = intent.getAction();
        List<Uri> files = new ArrayList<>();
        CharSequence text = null;
        if (Intent.ACTION_SEND.equals(action)) {
            Uri u = intent.getParcelableExtra(Intent.EXTRA_STREAM);
            if (u != null) files.add(u);
            text = intent.getCharSequenceExtra(Intent.EXTRA_TEXT);
        } else if (Intent.ACTION_SEND_MULTIPLE.equals(action)) {
            List<Uri> many = intent.getParcelableArrayListExtra(Intent.EXTRA_STREAM);
            if (many != null) for (Uri u : many) if (u != null) files.add(u);
        } else if (Intent.ACTION_VIEW.equals(action)) {
            if (intent.getData() != null) files.add(intent.getData());
        } else {
            return;
        }
        final String type = intent.getType();
        final String shared = text == null ? null : text.toString();
        if (files.isEmpty() && shared == null) return;
        // Copy off the UI thread: a shared video can be large.
        new Thread(() -> {
            if (!files.isEmpty()) bridge.receiveFiles(files, type);
            else bridge.receiveText(shared);
        }).start();
    }

    /** The bridge has something shared waiting; tell the page if it's already running. */
    void incomingReady() {
        runOnUiThread(() -> {
            if (web != null) web.evaluateJavascript("window.SCApp && SCApp.incoming && SCApp.incoming()", null);
        });
    }

    private static boolean onlyImages(String[] types) {
        if (types == null || types.length == 0) return false;
        for (String t : types) {
            if (t == null || !t.trim().startsWith("image/")) return false;
        }
        return true;
    }

    /** Called by the bridge once a file from the page is complete. */
    void deliver(String id, File file, String mime, String mode) {
        if (file == null) {
            notifyJs(id, "error");
            return;
        }
        if ("share".equals(mode)) {
            try {
                Uri uri = FileProvider.getUriForFile(this, getPackageName() + ".files", file);
                Intent send = new Intent(Intent.ACTION_SEND);
                send.setType(mime);
                send.putExtra(Intent.EXTRA_STREAM, uri);
                send.addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION);
                startActivity(Intent.createChooser(send, null));
                notifyJs(id, "ok");
            } catch (Exception e) {
                notifyJs(id, "error");
            }
            return;
        }
        if (pendingSaveId != null) notifyJs(pendingSaveId, "cancel");
        pendingSaveId = id;
        pendingSaveFile = file;
        Intent create = new Intent(Intent.ACTION_CREATE_DOCUMENT);
        create.addCategory(Intent.CATEGORY_OPENABLE);
        create.setType(mime);
        create.putExtra(Intent.EXTRA_TITLE, file.getName());
        try {
            createLauncher.launch(create);
        } catch (ActivityNotFoundException e) {
            pendingSaveId = null;
            pendingSaveFile = null;
            NativeBridge.deleteTree(file.getParentFile());
            notifyJs(id, "error");
        }
    }

    void shareText(String text) {
        Intent send = new Intent(Intent.ACTION_SEND);
        send.setType("text/plain");
        send.putExtra(Intent.EXTRA_TEXT, text);
        try {
            startActivity(Intent.createChooser(send, null));
        } catch (ActivityNotFoundException ignored) {
        }
    }

    private void notifyJs(String id, String status) {
        notifyJs(id, status, null);
    }

    /** Report the result of an asynchronous request back to the page. */
    void notifyJs(String id, String status, String data) {
        if (web == null || id == null || !id.matches("[fb]\\d+") || !status.matches("[a-z]+")) return;
        String d = data == null ? "" : data;
        if (!d.matches("[A-Za-z0-9+/=]*")) return;
        runOnUiThread(() -> {
            if (web != null) web.evaluateJavascript("window.__scNative && __scNative('" + id + "','" + status + "','" + d + "')", null);
        });
    }

    @Override
    protected void onResume() {
        super.onResume();
        if (web != null) web.onResume();
        // Files handed to other apps are only needed briefly; don't leave them lying around.
        if (bridge != null) bridge.clearOutput(10 * 60 * 1000L);
    }

    @Override
    protected void onPause() {
        if (web != null) web.onPause();
        super.onPause();
    }

    @Override
    protected void onDestroy() {
        if (web != null) {
            web.destroy();
            web = null;
        }
        super.onDestroy();
    }
}
