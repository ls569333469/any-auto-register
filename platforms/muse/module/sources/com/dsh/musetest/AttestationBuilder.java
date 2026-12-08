package com.dsh.musetest;

import android.security.keystore.KeyGenParameterSpec;
import android.util.Base64;
import android.util.Log;
import de.robv.android.xposed.XposedBridge;
import java.io.ByteArrayOutputStream;
import java.security.KeyPair;
import java.security.KeyPairGenerator;
import java.security.KeyStore;
import java.security.Signature;
import java.security.cert.Certificate;

/* JADX INFO: loaded from: classes.dex */
final class AttestationBuilder {
    private static final String TAG = "LSPTEST";

    static final class Result {
        String error;
        String evidence;
        String proof;
        String requestId;

        Result() {
        }
    }

    private AttestationBuilder() {
    }

    static Result build(String str, String str2, String str3) {
        Result result = new Result();
        result.requestId = extractRequestId(str);
        if (str == null || str.trim().isEmpty()) {
            result.error = "challenge_empty";
            return result;
        }
        if (str3 == null || str3.isEmpty()) {
            result.error = "message_empty";
            return result;
        }
        if (str2 == null || str2.trim().isEmpty()) {
            str2 = "muse-attest-" + result.requestId;
        }
        try {
            KeyStore keyStore = KeyStore.getInstance("AndroidKeyStore");
            keyStore.load(null);
            if (keyStore.containsAlias(str2)) {
                keyStore.deleteEntry(str2);
            }
            KeyPairGenerator keyPairGenerator = KeyPairGenerator.getInstance("EC", "AndroidKeyStore");
            keyPairGenerator.initialize(new KeyGenParameterSpec.Builder(str2, 12).setDigests("SHA-256").setAttestationChallenge(str.getBytes("UTF-8")).build());
            KeyPair keyPairGenerateKeyPair = keyPairGenerator.generateKeyPair();
            Certificate[] certificateChain = keyStore.getCertificateChain(str2);
            if (certificateChain != null && certificateChain.length != 0) {
                ByteArrayOutputStream byteArrayOutputStream = new ByteArrayOutputStream();
                for (Certificate certificate : certificateChain) {
                    byteArrayOutputStream.write(pem(certificate.getEncoded()).getBytes("UTF-8"));
                }
                result.evidence = new String(byteArrayOutputStream.toByteArray(), "UTF-8");
                Signature signature = Signature.getInstance("SHA256withECDSA");
                signature.initSign(keyPairGenerateKeyPair.getPrivate());
                signature.update(str3.getBytes("UTF-8"));
                result.proof = Base64.encodeToString(signature.sign(), 11);
                log("attest ok request_id=" + result.requestId + " chain=" + certificateChain.length + " evidence_len=" + result.evidence.length() + " proof_len=" + result.proof.length());
                return result;
            }
            result.error = "chain_empty";
            return result;
        } catch (Throwable th) {
            log("attest failed: " + th);
            result.error = th.getClass().getSimpleName() + ": " + th.getMessage();
            return result;
        }
    }

    private static String extractRequestId(String str) {
        if (str == null) {
            return null;
        }
        String[] strArrSplit = str.split("\\.");
        if (strArrSplit.length < 2 || strArrSplit[1].length() != 36) {
            return null;
        }
        return strArrSplit[1];
    }

    private static String pem(byte[] bArr) {
        String strEncodeToString = Base64.encodeToString(bArr, 2);
        StringBuilder sb = new StringBuilder("-----BEGIN CERTIFICATE-----\n");
        int i = 0;
        while (i < strEncodeToString.length()) {
            int i2 = i + 64;
            sb.append(strEncodeToString.substring(i, Math.min(i2, strEncodeToString.length())));
            sb.append('\n');
            i = i2;
        }
        sb.append("-----END CERTIFICATE-----\n");
        return sb.toString();
    }

    private static void log(String str) {
        Log.i(TAG, str);
        try {
            XposedBridge.log("LSPTEST " + str);
        } catch (Throwable unused) {
        }
    }
}
