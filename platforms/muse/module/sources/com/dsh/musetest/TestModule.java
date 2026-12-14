package com.dsh.musetest;

import android.util.Log;
import de.robv.android.xposed.IXposedHookLoadPackage;
import de.robv.android.xposed.XC_MethodHook;
import de.robv.android.xposed.XposedBridge;
import de.robv.android.xposed.XposedHelpers;
import de.robv.android.xposed.callbacks.XC_LoadPackage;
import java.nio.charset.StandardCharsets;
import java.security.Signature;
import java.util.ArrayList;
import java.util.Collections;
import java.util.List;
import java.util.Map;

/* JADX INFO: loaded from: classes.dex */
public class TestModule implements IXposedHookLoadPackage {
    private static final String AUTH_NATIVE_FLOW = "com.facebook.aura.auth.login.nativeflow.";
    private static final String BASE = "com.facebook.aura.auth.deviceid.tigon.";
    private static final String CLIENT = "com.facebook.aura.network.transport.AuraNetworkLogRecordingHatchHttpClient";
    private static final String CTRL = "\u0001CLR\u0001";
    private static final String TAG = "LSPTEST";
    private static final String TARGET_PKG = "com.facebook.aura";
    private static final String[] AUTH_REQUEST_CLASSES = {"AuthStartRequestJson", "AuthSendOtpRequestJson", "AuthConfirmOtpRequestJson", "AuthRegisterCompletionRequestJson"};
    private static final String[] PROVIDERS = {"com.facebook.aura.auth.deviceid.tigon.AuraAndroidIdProvider", "com.facebook.aura.auth.deviceid.tigon.AuraDeviceIdProvider", "com.facebook.aura.auth.deviceid.tigon.AuraFamilyDeviceIdProvider", "com.facebook.aura.auth.deviceid.tigon.AuraMachineIdProvider", "com.facebook.aura.auth.deviceid.tigon.AuraUsdidHeaderProvider", "com.facebook.aura.auth.deviceid.tigon.AuraUsdidMissingHeaderProvider"};
    private static final String[] TRANSPORT_METHODS = {"execute", "executeWithBearer", "executeStreaming", "openResponseStream"};
    private static final List<String> SHAPES = Collections.synchronizedList(new ArrayList());

    public void handleLoadPackage(XC_LoadPackage.LoadPackageParam loadPackageParam) throws Throwable {
        if (TARGET_PKG.equals(loadPackageParam.packageName)) {
            Log.i(TAG, "injected into " + loadPackageParam.packageName);
            for (String str : PROVIDERS) {
                hookProvider(loadPackageParam.classLoader, str);
            }
            hookTransport(loadPackageParam.classLoader);
            hookAuthRequestShapes(loadPackageParam.classLoader);
            startAttestServer();
        }
    }

    static void recordShape(String str) {
        try {
            SHAPES.add(str);
            while (true) {
                List<String> list = SHAPES;
                if (list.size() <= 200) {
                    return;
                } else {
                    list.remove(0);
                }
            }
        } catch (Throwable unused) {
        }
    }

    static List<String> shapes() {
        ArrayList arrayList;
        List<String> list = SHAPES;
        synchronized (list) {
            arrayList = new ArrayList(list);
        }
        return arrayList;
    }

    static void clearShapes() {
        SHAPES.clear();
    }

    private void hookAuthRequestShapes(ClassLoader classLoader) {
        for (final String str : AUTH_REQUEST_CLASSES) {
            try {
                XposedBridge.hookAllConstructors(XposedHelpers.findClass(AUTH_NATIVE_FLOW + str, classLoader), new XC_MethodHook() { // from class: com.dsh.musetest.TestModule.1
                    protected void afterHookedMethod(XC_MethodHook.MethodHookParam methodHookParam) throws Throwable {
                        StringBuilder sb = new StringBuilder("SHAPE ");
                        sb.append(str);
                        sb.append(" (");
                        sb.append(methodHookParam.args == null ? 0 : methodHookParam.args.length);
                        sb.append(" args)");
                        Log.i(TestModule.TAG, sb.toString());
                        if (methodHookParam.args != null) {
                            for (int i = 0; i < methodHookParam.args.length; i++) {
                                Object obj = methodHookParam.args[i];
                                if (obj == null) {
                                    Log.i(TestModule.TAG, "  A" + i + " null");
                                    sb.append(" | A");
                                    sb.append(i);
                                    sb.append("=null");
                                } else {
                                    String strValueOf = String.valueOf(obj);
                                    if (strValueOf.length() > 600) {
                                        strValueOf = strValueOf.substring(0, 600) + "...";
                                    }
                                    Log.i(TestModule.TAG, "  A" + i + " " + obj.getClass().getName() + " = " + strValueOf);
                                    sb.append(" | A");
                                    sb.append(i);
                                    sb.append("=");
                                    sb.append(strValueOf);
                                }
                            }
                        }
                        TestModule.recordShape(sb.toString());
                    }
                });
                Log.i(TAG, "shape hook installed: " + str);
            } catch (Throwable th) {
                Log.w(TAG, "resolve " + str + " failed: " + th);
            }
        }
    }

    private void startAttestServer() {
        try {
            new AttestHttpServer().start();
            Log.i(TAG, "attest http server started on 18081");
        } catch (Throwable th) {
            Log.w(TAG, "attest http server failed: " + th);
        }
    }

    private void hookProvider(ClassLoader classLoader, String str) {
        String strSubstring = str.substring(str.lastIndexOf(46) + 1);
        try {
            Class<?> clsFindClass = XposedHelpers.findClass(str, classLoader);
            hookPair(clsFindClass, strSubstring, "getHeaderName");
            hookPair(clsFindClass, strSubstring, "getHeaderValue");
        } catch (Throwable th) {
            Log.w(TAG, "resolve " + strSubstring + " failed: " + th);
        }
    }

    private void hookPair(Class<?> cls, final String str, final String str2) {
        try {
            XposedBridge.hookAllMethods(cls, str2, new XC_MethodHook() { // from class: com.dsh.musetest.TestModule.2
                protected void afterHookedMethod(XC_MethodHook.MethodHookParam methodHookParam) throws Throwable {
                    String str3 = str + "." + str2 + " => " + String.valueOf(methodHookParam.result);
                    Log.i(TestModule.TAG, str3);
                    XposedBridge.log("LSPTEST " + str3);
                }
            });
        } catch (Throwable unused) {
        }
    }

    private void hookTransport(ClassLoader classLoader) {
        try {
            Class clsFindClass = XposedHelpers.findClass(CLIENT, classLoader);
            Log.i(TAG, "resolved transport client");
            for (final String str : TRANSPORT_METHODS) {
                try {
                    XposedBridge.hookAllMethods(clsFindClass, str, new XC_MethodHook() { // from class: com.dsh.musetest.TestModule.3
                        protected void beforeHookedMethod(XC_MethodHook.MethodHookParam methodHookParam) throws Throwable {
                            if (methodHookParam.thisObject != null) {
                                TigonForwarder.captureFrom(methodHookParam.thisObject);
                            }
                            if (methodHookParam.args == null || methodHookParam.args.length <= 0) {
                                return;
                            }
                            TestModule.this.dumpRequest(methodHookParam.args[0], str);
                            TigonForwarder.captureContext(methodHookParam.args[methodHookParam.args.length - 1]);
                        }

                        protected void afterHookedMethod(XC_MethodHook.MethodHookParam methodHookParam) throws Throwable {
                            if (methodHookParam.result != null) {
                                String strValueOf = String.valueOf(methodHookParam.result);
                                Log.i(TestModule.TAG, "RESP[" + str + "] " + strValueOf.substring(0, Math.min(300, strValueOf.length())));
                                try {
                                    emit("RESP_BODY[" + str + "] " + reflectFields(methodHookParam.result, 0));
                                } catch (Throwable ignoreResp) {
                                }
                            }
                        }
                    });
                    Log.i(TAG, "hook " + str + " ok");
                } catch (Throwable th) {
                    Log.w(TAG, "hook " + str + " failed: " + th);
                }
            }
            hookAttestation(classLoader);
        } catch (Throwable th2) {
            Log.w(TAG, "resolve transport client failed: " + th2);
        }
    }

    private void hookAttestation(ClassLoader classLoader) {
        try {
            XposedBridge.hookAllConstructors(XposedHelpers.findClass("com.facebook.aura.auth.login.nativeflow.AuthRegistrationAttestationJson", classLoader), new XC_MethodHook() { // from class: com.dsh.musetest.TestModule.4
                protected void afterHookedMethod(XC_MethodHook.MethodHookParam methodHookParam) throws Throwable {
                    Object obj = methodHookParam.thisObject;
                    if (obj == null) {
                        return;
                    }
                    try {
                        Object objectField = XposedHelpers.getObjectField(obj, "evidence");
                        Object objectField2 = XposedHelpers.getObjectField(obj, "proof");
                        Object objectField3 = XposedHelpers.getObjectField(obj, "request_id");
                        Object objectField4 = XposedHelpers.getObjectField(obj, "errors");
                        StringBuilder sb = new StringBuilder("ATTEST request_id=");
                        sb.append(String.valueOf(objectField3));
                        sb.append("\nATTEST proof=");
                        sb.append(String.valueOf(objectField2));
                        sb.append("\nATTEST evidence_len=");
                        sb.append(objectField instanceof String ? ((String) objectField).length() : -1);
                        sb.append("\nATTEST errors=");
                        sb.append(String.valueOf(objectField4));
                        TestModule.emit(sb.toString());
                    } catch (Throwable th) {
                        Log.w(TestModule.TAG, "dump attestation failed: " + th);
                    }
                    try {
                        StringBuilder sb2 = new StringBuilder("ATTEST_STACK");
                        int i = 0;
                        for (StackTraceElement stackTraceElement : Thread.currentThread().getStackTrace()) {
                            String className = stackTraceElement.getClassName();
                            if (className != null && !className.startsWith("java.") && !className.startsWith("de.robv.") && !className.startsWith("com.dsh.musetest")) {
                                sb2.append("\n  @ ");
                                sb2.append(className);
                                sb2.append('.');
                                sb2.append(stackTraceElement.getMethodName());
                                i++;
                                if (i >= 14) {
                                    break;
                                }
                            }
                        }
                        TestModule.emit(sb2.toString());
                    } catch (Throwable unused) {
                    }
                }
            });
            Log.i(TAG, "hook attestation ctor ok");
        } catch (Throwable th) {
            Log.w(TAG, "hook attestation ctor failed: " + th);
        }
        hookAttestationRequest(classLoader);
        hookSignature();
    }

    private void hookAttestationRequest(ClassLoader classLoader) {
        try {
            XposedBridge.hookAllConstructors(XposedHelpers.findClass("com.facebook.aura.auth.login.nativeflow.HatchAttestationRequest", classLoader), new XC_MethodHook() { // from class: com.dsh.musetest.TestModule.5
                protected void afterHookedMethod(XC_MethodHook.MethodHookParam methodHookParam) throws Throwable {
                    Object obj = methodHookParam.thisObject;
                    if (obj == null) {
                        return;
                    }
                    try {
                        TestModule.emit("ATTREQ challenge=" + String.valueOf(XposedHelpers.getObjectField(obj, "challenge")) + "\nATTREQ keyAlias=" + String.valueOf(XposedHelpers.getObjectField(obj, "keyAlias")) + "\nATTREQ requestId=" + String.valueOf(XposedHelpers.getObjectField(obj, "requestId")));
                    } catch (Throwable th) {
                        Log.w(TestModule.TAG, "dump attestation request failed: " + th);
                    }
                }
            });
            Log.i(TAG, "hook HatchAttestationRequest ctor ok");
        } catch (Throwable th) {
            Log.w(TAG, "hook HatchAttestationRequest ctor failed: " + th);
        }
    }

    private void hookSignature() {
        try {
            XposedBridge.hookAllMethods(Signature.class, "sign", new XC_MethodHook() { // from class: com.dsh.musetest.TestModule.6
                protected void beforeHookedMethod(XC_MethodHook.MethodHookParam methodHookParam) throws Throwable {
                }

                protected void afterHookedMethod(XC_MethodHook.MethodHookParam methodHookParam) throws Throwable {
                    String strValueOf;
                    Object obj = methodHookParam.thisObject;
                    Object obj2 = methodHookParam.result;
                    try {
                        Object objCallMethod = XposedHelpers.callMethod(obj, "getAlgorithm", new Object[0]);
                        if (obj2 instanceof byte[]) {
                            StringBuilder sb = new StringBuilder();
                            for (byte b : (byte[]) obj2) {
                                sb.append(String.format("%02x", Integer.valueOf(b & 255)));
                            }
                            strValueOf = sb.toString();
                        } else {
                            strValueOf = String.valueOf(obj2);
                        }
                        TestModule.emit("SIGN algo=" + objCallMethod + " out=" + strValueOf);
                    } catch (Throwable th) {
                        Log.w(TestModule.TAG, "sign dump failed: " + th);
                    }
                }
            });
            Log.i(TAG, "hook Signature.sign ok");
        } catch (Throwable th) {
            Log.w(TAG, "hook Signature.sign failed: " + th);
        }
        try {
            XposedBridge.hookAllMethods(Signature.class, "update", new XC_MethodHook() { // from class: com.dsh.musetest.TestModule.7
                protected void beforeHookedMethod(XC_MethodHook.MethodHookParam methodHookParam) throws Throwable {
                    String strValueOf;
                    Object obj = (methodHookParam.args == null || methodHookParam.args.length <= 0) ? null : methodHookParam.args[0];
                    boolean z = obj instanceof byte[];
                    if (z) {
                        strValueOf = new String((byte[]) obj, StandardCharsets.UTF_8);
                        if (strValueOf.length() > 600) {
                            strValueOf = strValueOf.substring(0, 600);
                        }
                    } else {
                        strValueOf = String.valueOf(obj);
                    }
                    StringBuilder sb = new StringBuilder("SIGN_UPDATE len=");
                    sb.append(z ? ((byte[]) obj).length : -1);
                    sb.append(" data=");
                    sb.append(strValueOf);
                    TestModule.emit(sb.toString());
                }
            });
            Log.i(TAG, "hook Signature.update ok");
        } catch (Throwable th2) {
            Log.w(TAG, "hook Signature.update failed: " + th2);
        }
    }

    private void dumpBody(Object obj) {
        String name = obj.getClass().getName();
        try {
            if (name.endsWith("HatchRequestBody$Bytes")) {
                Object objectField = XposedHelpers.getObjectField(obj, "bytes");
                Object objectField2 = XposedHelpers.getObjectField(obj, "contentType");
                String strBytesToText = objectField instanceof byte[] ? bytesToText((byte[]) objectField) : String.valueOf(objectField);
                StringBuilder sb = new StringBuilder("  BODY type=Bytes contentType=");
                sb.append(String.valueOf(objectField2));
                sb.append(" len=");
                sb.append(objectField instanceof byte[] ? ((byte[]) objectField).length : -1);
                sb.append("\n");
                sb.append(strBytesToText);
                emit(sb.toString());
                return;
            }
            if (name.endsWith("HatchRequestBody$Json")) {
                emit("  BODY type=Json\n" + String.valueOf(XposedHelpers.getObjectField(obj, "value")));
                return;
            }
            if (name.endsWith("HatchRequestBody$Empty")) {
                emit("  BODY type=Empty");
                return;
            }
            emit("  BODY type=" + name + "\n" + reflectFields(obj, 0));
        } catch (Throwable th) {
            Log.w(TAG, "dumpBody failed: " + th);
        }
    }

    private static String bytesToText(byte[] bArr) {
        StringBuilder sb = new StringBuilder(bArr.length * 3);
        int i = 0;
        for (byte b : bArr) {
            int i2 = b & 255;
            if ((i2 < 32 && i2 != 10 && i2 != 13 && i2 != 9) || (i2 > 126 && i2 < 192)) {
                while (i < bArr.length) {
                    sb.append(String.format("%02x", Integer.valueOf(bArr[i] & 255)));
                    i++;
                    if (i % 32 == 0) {
                        sb.append('\n');
                    }
                }
                return sb.toString();
            }
        }
        return new String(bArr, StandardCharsets.UTF_8);
    }

    /* JADX INFO: Access modifiers changed from: private */

    /* ===== 采集增强：通用反射 dump（2026-12-08 加） =====
       用于 Multipart 请求体与 HatchHttpResponse 响应体，这两类原先只打对象引用。 */
    private static String reflectFields(Object obj, int depth) {
        if (obj == null) {
            return "null";
        }
        try {
            if (obj instanceof byte[]) {
                byte[] b = (byte[]) obj;
                int cap = Math.min(b.length, 32768);
                byte[] part = new byte[cap];
                System.arraycopy(b, 0, part, 0, cap);
                return "bytes[" + b.length + "] " + bytesToText(part) + (b.length > cap ? " ...(truncated)" : "");
            }
            if (obj instanceof CharSequence || obj instanceof Number
                    || obj instanceof Boolean || obj instanceof Character) {
                return String.valueOf(obj);
            }
            if (obj instanceof Map) {
                StringBuilder m = new StringBuilder("{");
                for (Object e : ((Map) obj).entrySet()) {
                    Map.Entry en = (Map.Entry) e;
                    m.append("\n  [").append(String.valueOf(en.getKey())).append("] = ")
                     .append(reflectFields(en.getValue(), depth + 1));
                }
                return m.append("}").toString();
            }
            if (obj instanceof Iterable) {
                StringBuilder it = new StringBuilder("[");
                int n = 0;
                for (Object v : (Iterable) obj) {
                    if (n++ > 32) {
                        it.append(" ...");
                        break;
                    }
                    it.append("\n  #").append(n).append(" = ").append(reflectFields(v, depth + 1));
                }
                return it.append("]").toString();
            }
            Class<?> c = obj.getClass();
            if (depth > 3) {
                return String.valueOf(obj);
            }
            StringBuilder sb = new StringBuilder(c.getSimpleName());
            for (Class<?> k = c; k != null && k != Object.class; k = k.getSuperclass()) {
                for (java.lang.reflect.Field f : k.getDeclaredFields()) {
                    if (java.lang.reflect.Modifier.isStatic(f.getModifiers())) {
                        continue;
                    }
                    try {
                        f.setAccessible(true);
                        sb.append("\n    .").append(f.getName()).append(" = ")
                          .append(reflectFields(f.get(obj), depth + 1));
                    } catch (Throwable ignore) {
                    }
                }
            }
            return sb.toString();
        } catch (Throwable th) {
            return "reflectFail:" + th;
        }
    }

    public static void emit(String str) {
        for (String str2 : str.split("\n")) {
            if (!str2.isEmpty()) {
                int i = 0;
                while (i < str2.length()) {
                    int i2 = i + 1024;
                    String strSubstring = str2.substring(i, Math.min(i2, str2.length()));
                    Log.i(TAG, strSubstring);
                    XposedBridge.log("LSPTEST " + strSubstring);
                    i = i2;
                }
            }
        }
    }

    /* JADX INFO: Access modifiers changed from: private */
    public void dumpRequest(Object obj, String str) {
        if (obj == null) {
            return;
        }
        String name = obj.getClass().getName();
        int i = 0;
        if (!name.endsWith("HatchHttpRequest")) {
            Log.i(TAG, "REQ[" + str + "] arg0 is " + name + " -> " + String.valueOf(obj).substring(0, Math.min(120, String.valueOf(obj).length())));
            return;
        }
        try {
            Object objectField = XposedHelpers.getObjectField(obj, "url");
            Object objectField2 = XposedHelpers.getObjectField(obj, "method");
            Object objectField3 = XposedHelpers.getObjectField(obj, "headers");
            Object objectField4 = XposedHelpers.getObjectField(obj, "body");
            String str2 = "REQ[" + str + "] " + String.valueOf(objectField2) + " " + String.valueOf(objectField);
            Log.i(TAG, str2);
            XposedBridge.log("LSPTEST " + str2);
            if (objectField3 instanceof Map) {
                for (Object objHdr : ((Map) objectField3).entrySet()) {
                    Map.Entry entry = (Map.Entry) objHdr;
                    String strValueOf = String.valueOf(entry.getKey());
                    String strValueOf2 = String.valueOf(entry.getValue());
                    if ("User-Agent".equalsIgnoreCase(strValueOf) && !strValueOf2.isEmpty()) {
                        TigonForwarder.captureUserAgent(strValueOf2);
                    }
                    String str3 = "  H" + i + " " + strValueOf + ": " + strValueOf2;
                    Log.i(TAG, str3);
                    XposedBridge.log(TAG + str3);
                    i++;
                }
            } else if (objectField3 != null) {
                Log.i(TAG, "  headers type=" + objectField3.getClass().getName() + " value=" + String.valueOf(objectField3));
            }
            if (objectField4 != null) {
                dumpBody(objectField4);
            }
        } catch (Throwable th) {
            Log.w(TAG, "dumpRequest failed: " + th);
        }
    }
}
