package io.github.mubashirr101.securecipher;

import android.content.ClipData;
import android.content.ClipDescription;
import android.content.ClipboardManager;
import android.content.Context;
import android.database.Cursor;
import android.net.Uri;
import android.os.Build;
import android.os.PersistableBundle;
import android.provider.OpenableColumns;
import android.util.Base64;
import android.webkit.JavascriptInterface;

import org.json.JSONObject;

import java.io.File;
import java.io.FileOutputStream;
import java.io.IOException;
import java.io.InputStream;
import java.io.OutputStream;
import java.io.RandomAccessFile;
import java.util.Map;
import java.util.concurrent.ConcurrentHashMap;
import java.util.concurrent.atomic.AtomicInteger;

/**
 * Small set of native helpers the page can call as window.SCAndroid.
 * Files are streamed in base64 chunks into the app's private cache, then saved
 * with the system "Save to" dialog or handed to the share sheet. Files and text
 * shared to the app go the other way: copied into the cache, then read by the page.
 */
public class NativeBridge {
    static final long MAX_INCOMING = 512L * 1024 * 1024;

    private final MainActivity activity;
    private final File outDir;
    private final File inDir;
    private final BioVault bio;
    private final AtomicInteger seq = new AtomicInteger();
    private final Map<String, File> files = new ConcurrentHashMap<>();
    private final Map<String, String> mimes = new ConcurrentHashMap<>();

    // what was shared to the app, waiting for the page to take it
    private volatile JSONObject incoming;
    private volatile File incomingFile;

    NativeBridge(MainActivity activity) {
        this.activity = activity;
        this.outDir = new File(activity.getCacheDir(), "out");
        this.inDir = new File(activity.getCacheDir(), "in");
        this.bio = new BioVault(activity);
    }

    // ------------------------------------------------------------ files out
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

    // ------------------------------------------------------------ clipboard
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

    // ------------------------------------------------------------ fingerprint unlock
    @JavascriptInterface
    public String bioStatus() {
        return bio.status();
    }

    @JavascriptInterface
    public void bioEnroll(String id, String userId, String vaultKeyB64) {
        byte[] key = decode(vaultKeyB64);
        activity.runOnUiThread(() -> {
            if (key == null) activity.notifyJs(id, "error", null);
            else bio.enroll(id, userId, key);
        });
    }

    @JavascriptInterface
    public void bioUnlock(String id, String userId, String blobB64) {
        byte[] blob = decode(blobB64);
        activity.runOnUiThread(() -> {
            if (blob == null) activity.notifyJs(id, "error", null);
            else bio.unlock(id, userId, blob);
        });
    }

    @JavascriptInterface
    public void bioForget(String userId) {
        bio.forget(userId);
    }

    // ------------------------------------------------------------ shared to the app
    /** Called by the activity (on a worker thread) for text shared to the app. */
    void receiveText(String text) {
        try {
            JSONObject o = new JSONObject();
            o.put("kind", "text");
            o.put("text", text.length() > 1_000_000 ? text.substring(0, 1_000_000) : text);
            setIncoming(o, null);
        } catch (Exception ignored) {
        }
    }

    /** Called by the activity (on a worker thread) for a file shared to or opened with the app. */
    void receiveFile(Uri uri, String mime) {
        String name = "shared-file";
        long declared = -1;
        try (Cursor c = activity.getContentResolver().query(uri, null, null, null, null)) {
            if (c != null && c.moveToFirst()) {
                int n = c.getColumnIndex(OpenableColumns.DISPLAY_NAME);
                int s = c.getColumnIndex(OpenableColumns.SIZE);
                if (n >= 0 && !c.isNull(n)) name = c.getString(n);
                if (s >= 0 && !c.isNull(s)) declared = c.getLong(s);
            }
        } catch (Exception ignored) {
        }
        try {
            JSONObject o = new JSONObject();
            o.put("kind", "file");
            o.put("name", safeName(name));
            o.put("mime", mime == null ? "" : mime);
            if (declared > MAX_INCOMING) {
                o.put("error", "too-large");
                setIncoming(o, null);
                return;
            }
            deleteTree(inDir);
            File dir = new File(inDir, "f" + seq.incrementAndGet());
            if (!dir.mkdirs()) throw new IOException("no cache dir");
            File f = new File(dir, safeName(name));
            long total = 0;
            try (InputStream in = activity.getContentResolver().openInputStream(uri); OutputStream out = new FileOutputStream(f)) {
                if (in == null) throw new IOException("can't read");
                byte[] buf = new byte[1 << 16];
                int r;
                while ((r = in.read(buf)) > 0) {
                    total += r;
                    if (total > MAX_INCOMING) throw new IOException("too-large");
                    out.write(buf, 0, r);
                }
            }
            o.put("size", total);
            setIncoming(o, f);
        } catch (Exception e) {
            deleteTree(inDir);
            try {
                JSONObject o = new JSONObject();
                o.put("kind", "file");
                o.put("name", safeName(name));
                o.put("error", "too-large".equals(e.getMessage()) ? "too-large" : "unreadable");
                setIncoming(o, null);
            } catch (Exception ignored) {
            }
        }
    }

    private void setIncoming(JSONObject info, File file) {
        incomingFile = file;
        incoming = info;
        activity.incomingReady();
    }

    /** The waiting share as JSON, or "" if none. Taking it twice returns "" the second time. */
    @JavascriptInterface
    public String incomingTake() {
        JSONObject o = incoming;
        incoming = null;
        return o == null ? "" : o.toString();
    }

    @JavascriptInterface
    public String incomingRead(double offset, int length) {
        File f = incomingFile;
        if (f == null || length <= 0 || length > 4 * 1024 * 1024) return "";
        try (RandomAccessFile raf = new RandomAccessFile(f, "r")) {
            long off = (long) offset;
            if (off >= raf.length()) return "";
            byte[] buf = new byte[(int) Math.min(length, raf.length() - off)];
            raf.seek(off);
            raf.readFully(buf);
            return Base64.encodeToString(buf, Base64.NO_WRAP);
        } catch (IOException e) {
            return "";
        }
    }

    @JavascriptInterface
    public void incomingDone() {
        incomingFile = null;
        deleteTree(inDir);
    }

    // ------------------------------------------------------------ housekeeping
    /** Remove output files older than maxAgeMs (0 = all, including anything shared in). */
    void clearOutput(long maxAgeMs) {
        if (maxAgeMs == 0 && incomingFile == null) deleteTree(inDir);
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

    private static byte[] decode(String b64) {
        try {
            return b64 == null ? null : Base64.decode(b64, Base64.DEFAULT);
        } catch (IllegalArgumentException e) {
            return null;
        }
    }

    private static String safeName(String name) {
        String n = name == null ? "" : name.replaceAll("[\\\\/:*?\"<>|\\x00-\\x1f]", "_").trim();
        if (n.isEmpty() || n.equals(".") || n.equals("..")) n = "file";
        return n.length() > 120 ? n.substring(n.length() - 120) : n;
    }
}
