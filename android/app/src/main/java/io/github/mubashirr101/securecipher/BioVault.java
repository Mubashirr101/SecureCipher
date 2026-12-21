package io.github.mubashirr101.securecipher;

import android.hardware.biometrics.BiometricManager;
import android.hardware.biometrics.BiometricPrompt;
import android.os.Build;
import android.os.CancellationSignal;
import android.security.keystore.KeyGenParameterSpec;
import android.security.keystore.KeyPermanentlyInvalidatedException;
import android.security.keystore.KeyProperties;
import android.util.Base64;

import java.security.KeyStore;
import java.util.Arrays;
import java.util.concurrent.atomic.AtomicBoolean;

import javax.crypto.Cipher;
import javax.crypto.KeyGenerator;
import javax.crypto.SecretKey;
import javax.crypto.spec.GCMParameterSpec;

/**
 * Fingerprint / face unlock for the vault.
 *
 * A per-vault AES key is created in the Android Keystore (hardware-backed where the
 * phone has it). It can only be used right after a strong biometric check, and it is
 * destroyed by Android when a new fingerprint or face is enrolled. That key encrypts
 * the vault key; the result is stored by the page next to the vault. The master
 * password keeps working as before.
 */
class BioVault {
    private static final String STORE = "AndroidKeyStore";
    private static final String PREFIX = "sc-vault-";
    private final MainActivity activity;

    BioVault(MainActivity activity) {
        this.activity = activity;
    }

    static boolean validUser(String userId) {
        return userId != null && userId.matches("[A-Za-z0-9_-]{1,64}");
    }

    /** "ok", "none" (no fingerprint/face set up) or "unsupported". */
    String status() {
        if (Build.VERSION.SDK_INT < 29) return "unsupported";
        BiometricManager bm = activity.getSystemService(BiometricManager.class);
        if (bm == null) return "unsupported";
        int r;
        try {
            r = Build.VERSION.SDK_INT >= 30
                    ? bm.canAuthenticate(BiometricManager.Authenticators.BIOMETRIC_STRONG)
                    : bm.canAuthenticate();
        } catch (RuntimeException e) {
            return "unsupported";
        }
        if (r == BiometricManager.BIOMETRIC_SUCCESS) return "ok";
        if (r == BiometricManager.BIOMETRIC_ERROR_NONE_ENROLLED) return "none";
        return "unsupported";
    }

    void enroll(String id, String userId, byte[] vaultKey) {
        if (Build.VERSION.SDK_INT < 29 || !validUser(userId)) {
            activity.notifyJs(id, "error", null);
            return;
        }
        try {
            forget(userId);
            KeyGenParameterSpec.Builder spec = new KeyGenParameterSpec.Builder(PREFIX + userId,
                    KeyProperties.PURPOSE_ENCRYPT | KeyProperties.PURPOSE_DECRYPT)
                    .setBlockModes(KeyProperties.BLOCK_MODE_GCM)
                    .setEncryptionPaddings(KeyProperties.ENCRYPTION_PADDING_NONE)
                    .setKeySize(256)
                    .setUserAuthenticationRequired(true)
                    .setInvalidatedByBiometricEnrollment(true);
            if (Build.VERSION.SDK_INT >= 30) {
                spec.setUserAuthenticationParameters(0, KeyProperties.AUTH_BIOMETRIC_STRONG);
            }
            KeyGenerator kg = KeyGenerator.getInstance(KeyProperties.KEY_ALGORITHM_AES, STORE);
            kg.init(spec.build());
            SecretKey key = kg.generateKey();
            Cipher cipher = Cipher.getInstance("AES/GCM/NoPadding");
            cipher.init(Cipher.ENCRYPT_MODE, key);
            prompt(id, cipher, "Turn on fingerprint unlock", "Confirm with your fingerprint or face", c -> {
                byte[] ct = c.doFinal(vaultKey);
                Arrays.fill(vaultKey, (byte) 0);
                byte[] iv = c.getIV();
                byte[] out = new byte[iv.length + ct.length];
                System.arraycopy(iv, 0, out, 0, iv.length);
                System.arraycopy(ct, 0, out, iv.length, ct.length);
                return out;
            }, () -> {
                Arrays.fill(vaultKey, (byte) 0);
                forget(userId);
            });
        } catch (Exception e) {
            Arrays.fill(vaultKey, (byte) 0);
            forget(userId);
            activity.notifyJs(id, "error", null);
        }
    }

    void unlock(String id, String userId, byte[] blob) {
        if (Build.VERSION.SDK_INT < 29 || !validUser(userId) || blob.length < 12 + 16) {
            activity.notifyJs(id, "error", null);
            return;
        }
        Cipher cipher;
        try {
            KeyStore ks = KeyStore.getInstance(STORE);
            ks.load(null);
            SecretKey key = (SecretKey) ks.getKey(PREFIX + userId, null);
            if (key == null) {
                activity.notifyJs(id, "invalid", null);
                return;
            }
            cipher = Cipher.getInstance("AES/GCM/NoPadding");
            cipher.init(Cipher.DECRYPT_MODE, key, new GCMParameterSpec(128, blob, 0, 12));
        } catch (KeyPermanentlyInvalidatedException e) {
            // A fingerprint or face was added or removed: the key is gone for good.
            forget(userId);
            activity.notifyJs(id, "invalid", null);
            return;
        } catch (Exception e) {
            activity.notifyJs(id, "error", null);
            return;
        }
        prompt(id, cipher, "Unlock the vault", "Use your fingerprint or face", c -> c.doFinal(blob, 12, blob.length - 12), null);
    }

    void forget(String userId) {
        if (!validUser(userId)) return;
        try {
            KeyStore ks = KeyStore.getInstance(STORE);
            ks.load(null);
            ks.deleteEntry(PREFIX + userId);
        } catch (Exception ignored) {
        }
    }

    interface CipherStep {
        byte[] run(Cipher c) throws Exception;
    }

    private void prompt(String id, Cipher cipher, String title, String subtitle, CipherStep step, Runnable onCancel) {
        AtomicBoolean done = new AtomicBoolean(false);
        Runnable cancelled = () -> {
            if (done.getAndSet(true)) return;
            if (onCancel != null) onCancel.run();
            activity.notifyJs(id, "cancel", null);
        };
        BiometricPrompt.Builder b = new BiometricPrompt.Builder(activity).setTitle(title).setSubtitle(subtitle);
        if (Build.VERSION.SDK_INT >= 30) b.setAllowedAuthenticators(BiometricManager.Authenticators.BIOMETRIC_STRONG);
        b.setNegativeButton("Use master password", activity.getMainExecutor(), (d, w) -> cancelled.run());
        b.build().authenticate(new BiometricPrompt.CryptoObject(cipher), new CancellationSignal(), activity.getMainExecutor(),
                new BiometricPrompt.AuthenticationCallback() {
                    @Override
                    public void onAuthenticationSucceeded(BiometricPrompt.AuthenticationResult result) {
                        if (done.getAndSet(true)) return;
                        byte[] out = null;
                        try {
                            out = step.run(result.getCryptoObject().getCipher());
                            activity.notifyJs(id, "ok", Base64.encodeToString(out, Base64.NO_WRAP));
                        } catch (Exception e) {
                            if (onCancel != null) onCancel.run();
                            activity.notifyJs(id, "error", null);
                        } finally {
                            if (out != null) Arrays.fill(out, (byte) 0);
                        }
                    }

                    @Override
                    public void onAuthenticationError(int code, CharSequence msg) {
                        if (code == BiometricPrompt.BIOMETRIC_ERROR_LOCKOUT || code == BiometricPrompt.BIOMETRIC_ERROR_LOCKOUT_PERMANENT) {
                            if (done.getAndSet(true)) return;
                            if (onCancel != null) onCancel.run();
                            activity.notifyJs(id, "lockout", null);
                        } else {
                            cancelled.run();
                        }
                    }
                });
    }
}
