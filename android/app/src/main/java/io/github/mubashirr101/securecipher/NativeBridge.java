package io.github.mubashirr101.securecipher;

import android.content.ClipData;
import android.content.ClipDescription;
import android.content.ClipboardManager;
import android.content.Context;
import android.os.Build;
import android.os.PersistableBundle;
import android.util.Base64;
import android.webkit.JavascriptInterface;

import java.io.File;
import java.io.FileOutputStream;
import java.io.IOException;
import java.util.Map;
import java.util.concurrent.ConcurrentHashMap;
import java.util.concurrent.atomic.AtomicInteger;

/**
 * Small set of native helpers the page can call as window.SCAndroid.
 * Files are streamed in base64 chunks into the app's private cache, then saved
 * with the system "Save to" dialog or handed to the share sheet.
 */
public class NativeBridge {
    private final MainActivity activity;
    private final File outDir;
    private final AtomicInteger seq = new AtomicInteger();
    private final Map<String, File> files = new ConcurrentHashMap<>();
    private final Map<String, String> mimes = new ConcurrentHashMap<>();

    NativeBridge(MainActivity activity) {
        this.activity = activity;
        this.outDir = new File(activity.getCacheDir(), "out");
    }

    @JavascriptInterface
    public String begin(String name, String mime) {
        String id = "f" + seq.incrementAndGet();
        File dir = new File(outDir, id);
        deleteTree(dir);
        if (!dir.mkdirs()) return "";
        files.put(id, new File(dir, safeName(name)));
        mimes.put(id, mime == null || !mime.matches("[\\w.+-]+/[\\w.+-]+") ? "application/octet-stream" : mime);
        return id;
    }

    @JavascriptInterface
    public boolean append(String id, String base64) {
        File f = files.get(id);
        if (f == null) return false;
        try (FileOutputStream out = new FileOutputStream(f, true)) {
            out.write(Base64.decode(base64, Base64.DEFAULT));
            return true;
        } catch (IOException | IllegalArgumentException e) {
            return false;
        }
    }

    @JavascriptInterface
    public void finish(String id, String mode) {
        File f = files.remove(id);
        String mime = mimes.remove(id);
        activity.runOnUiThread(() -> activity.deliver(id, f, mime, mode));
    }

    @JavascriptInterface
    public void shareText(String text) {
        activity.runOnUiThread(() -> activity.shareText(text));
    }

    @JavascriptInterface
    public void copy(String text) {
        activity.runOnUiThread(() -> {
            ClipboardManager cm = (ClipboardManager) activity.getSystemService(Context.CLIPBOARD_SERVICE);
            if (cm == null) return;
            if (text == null || text.isEmpty()) {
                if (Build.VERSION.SDK_INT >= 28) cm.clearPrimaryClip();
                else cm.setPrimaryClip(ClipData.newPlainText("", ""));
                return;
            }
            ClipData clip = ClipData.newPlainText("SecureCipher", text);
            // Android 13+: don't show the copied secret in the clipboard preview.
            PersistableBundle extras = new PersistableBundle();
            extras.putBoolean(Build.VERSION.SDK_INT >= 33 ? ClipDescription.EXTRA_IS_SENSITIVE : "android.content.extra.IS_SENSITIVE", true);
            clip.getDescription().setExtras(extras);
            cm.setPrimaryClip(clip);
        });
    }

    @JavascriptInterface
    public String paste() {
        ClipboardManager cm = (ClipboardManager) activity.getSystemService(Context.CLIPBOARD_SERVICE);
        if (cm == null || !cm.hasPrimaryClip() || cm.getPrimaryClip() == null || cm.getPrimaryClip().getItemCount() == 0) return "";
        CharSequence t = cm.getPrimaryClip().getItemAt(0).coerceToText(activity);
        return t == null ? "" : t.toString();
    }

    /** Remove output files older than maxAgeMs (0 = all). */
    void clearOutput(long maxAgeMs) {
        File[] dirs = outDir.listFiles();
        if (dirs == null) return;
        long now = System.currentTimeMillis();
        for (File d : dirs) {
            if (maxAgeMs == 0 || now - d.lastModified() > maxAgeMs) deleteTree(d);
        }
    }

    static void deleteTree(File f) {
        if (f == null || !f.exists()) return;
        File[] kids = f.listFiles();
        if (kids != null) for (File k : kids) deleteTree(k);
        //noinspection ResultOfMethodCallIgnored
        f.delete();
    }

    private static String safeName(String name) {
        String n = name == null ? "" : name.replaceAll("[\\\\/:*?\"<>|\\x00-\\x1f]", "_").trim();
        if (n.isEmpty() || n.equals(".") || n.equals("..")) n = "file";
        return n.length() > 120 ? n.substring(n.length() - 120) : n;
    }
}
