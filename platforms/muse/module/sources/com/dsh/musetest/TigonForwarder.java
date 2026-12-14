package com.dsh.musetest;

import android.util.Log;
import de.robv.android.xposed.XposedBridge;
import de.robv.android.xposed.XposedHelpers;
import java.io.ByteArrayOutputStream;
import java.io.InputStream;
import java.lang.reflect.Constructor;
import java.lang.reflect.Field;
import java.lang.reflect.InvocationHandler;
import java.lang.reflect.Method;
import java.lang.reflect.Modifier;
import java.lang.reflect.Proxy;
import java.util.ArrayList;
import java.util.HashMap;
import java.util.List;
import java.util.Map;
import java.util.concurrent.CountDownLatch;
import java.util.concurrent.TimeUnit;
import java.util.concurrent.atomic.AtomicReference;

/* JADX INFO: loaded from: classes.dex */
final class TigonForwarder {
    private static final String BODY_CLASS = "com.facebook.aura.network.transport.HatchRequestBody$Json";
    private static final String CLIENT_CLASS = "com.facebook.aura.network.transport.HatchHttpClient";
    private static final String CLIENT_WRAPPER = "com.facebook.aura.network.transport.AuraNetworkLogRecordingHatchHttpClient";
    private static final String METHOD_CLASS = "com.facebook.aura.network.transport.HatchHttpMethod";
    private static final String PROVIDER_BASE = "com.facebook.aura.auth.deviceid.tigon.";
    private static final String REQUEST_CLASS = "com.facebook.aura.network.transport.HatchHttpRequest";
    private static final String TAG = "LSPTEST";
    private static volatile String appUserAgent;
    private static volatile Object capturedClient;
    private static volatile Object capturedContext;
    private static final String[] CONTINUATION_CANDIDATES = {"X.2M4", "kotlin.coroutines.Continuation"};
    private static final String[] PROVIDERS = {"com.facebook.aura.auth.deviceid.tigon.AuraAndroidIdProvider", "com.facebook.aura.auth.deviceid.tigon.AuraDeviceIdProvider", "com.facebook.aura.auth.deviceid.tigon.AuraFamilyDeviceIdProvider", "com.facebook.aura.auth.deviceid.tigon.AuraMachineIdProvider", "com.facebook.aura.auth.deviceid.tigon.AuraUsdidHeaderProvider", "com.facebook.aura.auth.deviceid.tigon.AuraUsdidMissingHeaderProvider"};

    private TigonForwarder() {
    }

    static void captureContext(Object obj) {
        if (obj == null || capturedContext != null) {
            return;
        }
        try {
            Object objCallMethod = XposedHelpers.callMethod(obj, "getContext", new Object[0]);
            if (objCallMethod != null) {
                capturedContext = objCallMethod;
                log("coroutine context captured: " + objCallMethod.getClass().getName());
            }
        } catch (Throwable th) {
            log("context capture failed: " + th);
        }
    }

    static void captureFrom(Object obj) {
        Object objectField;
        try {
            objectField = XposedHelpers.getObjectField(obj, "delegate");
        } catch (Throwable unused) {
            objectField = null;
        }
        if (objectField != null) {
            obj = objectField;
        }
        try {
            capturedClient = obj;
            log("tigon client captured: " + obj.getClass().getName());
        } catch (Throwable th) {
            log("capture client failed: " + th);
        }
    }

    static boolean hasClient() {
        return capturedClient != null;
    }

    static void captureUserAgent(String str) {
        if (str == null || str.isEmpty() || appUserAgent != null) {
            return;
        }
        appUserAgent = str;
        StringBuilder sb = new StringBuilder("app UA captured: ");
        if (str.length() > 80) {
            str = str.substring(0, 80) + "...";
        }
        sb.append(str);
        log(sb.toString());
    }

    static String userAgent() {
        return appUserAgent;
    }

    static void injectDeviceHeaders(Map<String, String> map, ClassLoader classLoader) {
        Object objNewInstance;
        if (capturedClient != null) {
            classLoader = capturedClient.getClass().getClassLoader();
        }
        for (String str : PROVIDERS) {
            try {
                Class clsFindClass = XposedHelpers.findClass(str, classLoader);
                try {
                    Field declaredField = clsFindClass.getDeclaredField("INSTANCE");
                    declaredField.setAccessible(true);
                    objNewInstance = declaredField.get(null);
                } catch (Throwable unused) {
                    objNewInstance = null;
                }
                if (objNewInstance == null) {
                    try {
                        Constructor declaredConstructor = clsFindClass.getDeclaredConstructor(null);
                        declaredConstructor.setAccessible(true);
                        objNewInstance = declaredConstructor.newInstance(null);
                    } catch (Throwable unused2) {
                    }
                }
                if (objNewInstance != null) {
                    try {
                        Object objCallMethod = XposedHelpers.callMethod(objNewInstance, "getHeaderName", new Object[0]);
                        Object objCallMethod2 = XposedHelpers.callMethod(objNewInstance, "getHeaderValue", new Object[0]);
                        if (objCallMethod != null && objCallMethod2 != null) {
                            String strValueOf = String.valueOf(objCallMethod);
                            String strValueOf2 = String.valueOf(objCallMethod2);
                            if (!strValueOf.isEmpty() && !"null".equals(strValueOf)) {
                                map.put(strValueOf, strValueOf2);
                                log("injected " + strValueOf + "=" + strValueOf2);
                            }
                        }
                    } catch (Throwable th) {
                        log("provider call failed: " + th);
                    }
                }
            } catch (Throwable th2) {
                log("inject failed for " + str + ": " + th2);
            }
        }
        if (appUserAgent == null || appUserAgent.isEmpty()) {
            return;
        }
        for (Object objUa : new ArrayList(map.keySet())) {
            String str2 = String.valueOf(objUa);
            if ("User-Agent".equalsIgnoreCase(str2)) {
                map.remove(str2);
            }
        }
        map.put("User-Agent", appUserAgent);
        log("ua replaced with app UA");
    }

    static Map<String, String> deviceHeaders() {
        ClassLoader classLoader;
        Object objNewInstance;
        HashMap map = new HashMap();
        if (capturedClient == null) {
            classLoader = TigonForwarder.class.getClassLoader();
        } else {
            classLoader = capturedClient.getClass().getClassLoader();
        }
        for (String str : PROVIDERS) {
            try {
                Class clsFindClass = XposedHelpers.findClass(str, classLoader);
                try {
                    Field declaredField = clsFindClass.getDeclaredField("INSTANCE");
                    declaredField.setAccessible(true);
                    objNewInstance = declaredField.get(null);
                } catch (Throwable unused) {
                    objNewInstance = null;
                }
                if (objNewInstance == null) {
                    Constructor declaredConstructor = clsFindClass.getDeclaredConstructor(null);
                    declaredConstructor.setAccessible(true);
                    objNewInstance = declaredConstructor.newInstance(null);
                }
                if (objNewInstance != null) {
                    Object objCallMethod = XposedHelpers.callMethod(objNewInstance, "getHeaderName", new Object[0]);
                    Object objCallMethod2 = XposedHelpers.callMethod(objNewInstance, "getHeaderValue", new Object[0]);
                    if (objCallMethod != null && objCallMethod2 != null) {
                        String strValueOf = String.valueOf(objCallMethod);
                        if (!strValueOf.isEmpty() && !"null".equals(strValueOf)) {
                            map.put(strValueOf, String.valueOf(objCallMethod2));
                        }
                    }
                }
            } catch (Throwable th) {
                log("deviceHeaders(" + str + ") failed: " + th);
            }
        }
        return map;
    }

    static String deviceId() {
        return providerValues("AuraDeviceIdProvider")[0];
    }

    private static String[] providerValues(String str) {
        Object objNewInstance;
        String[] strArr = {null, null};
        if (capturedClient == null) {
            return strArr;
        }
        try {
            Class clsFindClass = XposedHelpers.findClass(PROVIDER_BASE + str, capturedClient.getClass().getClassLoader());
            try {
                Field declaredField = clsFindClass.getDeclaredField("INSTANCE");
                declaredField.setAccessible(true);
                objNewInstance = declaredField.get(null);
            } catch (Throwable unused) {
                objNewInstance = null;
            }
            if (objNewInstance == null) {
                Constructor declaredConstructor = clsFindClass.getDeclaredConstructor(null);
                declaredConstructor.setAccessible(true);
                objNewInstance = declaredConstructor.newInstance(null);
            }
            strArr[0] = String.valueOf(XposedHelpers.callMethod(objNewInstance, "getHeaderValue", new Object[0]));
            strArr[1] = String.valueOf(XposedHelpers.callMethod(objNewInstance, "getHeaderName", new Object[0]));
        } catch (Throwable th) {
            log("providerValues(" + str + ") failed: " + th);
        }
        return strArr;
    }

    private static Object emptyBody(ClassLoader classLoader) {
        String[] strArr = {"com.facebook.aura.network.transport.HatchRequestBody$Empty", "com.facebook.aura.network.transport.HatchRequestBody"};
        for (int i = 0; i < 2; i++) {
            String str = strArr[i];
            try {
                Class clsFindClass = XposedHelpers.findClass(str, classLoader);
                Object objStaticConstant = staticConstant(clsFindClass, new String[]{"INSTANCE"});
                if (objStaticConstant != null) {
                    return objStaticConstant;
                }
                Constructor declaredConstructor = clsFindClass.getDeclaredConstructor(null);
                declaredConstructor.setAccessible(true);
                return declaredConstructor.newInstance(null);
            } catch (Throwable th) {
                log("emptyBody via " + str + " failed: " + th);
            }
        }
        return null;
    }

    static String forward(String str, String str2, Map<String, String> map, String str3, ClassLoader classLoader) {
        Object objExecuteSync;
        if (capturedClient == null) {
            return "ERROR|client_not_captured";
        }
        try {
            Object objBuildRequest = buildRequest(str, str2, map, str3, capturedClient.getClass().getClassLoader());
            if (objBuildRequest == null) {
                return "ERROR|request_build_failed";
            }
            Object objExecuteSync2 = executeSync(objBuildRequest, false);
            if (objExecuteSync2 == null) {
                return "ERROR|no_response";
            }
            return describeResponse(objExecuteSync2);
        } catch (Throwable th) {
            log("forward failed: " + th);
            String strValueOf = String.valueOf((th.getCause() != null ? th.getCause() : th).getMessage());
            if (strValueOf.contains("JobCancellation") || strValueOf.contains("has completed normally")) {
                log("retrying forward without coroutine context");
                try {
                    Object objBuildRequest2 = buildRequest(str, str2, map, str3, capturedClient.getClass().getClassLoader());
                    if (objBuildRequest2 != null && (objExecuteSync = executeSync(objBuildRequest2, true)) != null) {
                        return describeResponse(objExecuteSync);
                    }
                } catch (Throwable th2) {
                    log("retry without context failed: " + th2);
                    return "ERROR|" + th2.getClass().getSimpleName() + ": " + th2.getMessage();
                }
            }
            return "ERROR|" + th.getClass().getSimpleName() + ": " + th.getMessage();
        }
    }

    private static Object buildRequest(String str, String str2, Map<String, String> map, String str3, ClassLoader classLoader) throws Throwable {
        Object obj;
        Object objEmptyBody;
        Class clsFindClass;
        Class clsFindClass2 = XposedHelpers.findClass(REQUEST_CLASS, classLoader);
        Object[] enumConstants = XposedHelpers.findClass(METHOD_CLASS, classLoader).getEnumConstants();
        if (enumConstants != null) {
            int length = enumConstants.length;
            int i = 0;
            while (true) {
                if (i >= length) {
                    obj = null;
                    break;
                }
                obj = enumConstants[i];
                if (obj.toString().equalsIgnoreCase(str2)) {
                    break;
                }
                i++;
            }
            if (obj == null) {
                obj = enumConstants[0];
            }
        } else {
            obj = null;
        }
        if (map == null) {
            map = new HashMap<>();
        }
        if (str3 != null && !str3.isEmpty()) {
            try {
                clsFindClass = XposedHelpers.findClass(BODY_CLASS, classLoader);
            } catch (Throwable unused) {
                clsFindClass = XposedHelpers.findClass("com.facebook.aura.network.transport.HatchRequestBody", classLoader);
            }
            objEmptyBody = clsFindClass.getConstructor(String.class).newInstance(str3);
        } else {
            objEmptyBody = emptyBody(classLoader);
        }
        Constructor<?>[] declaredConstructors = clsFindClass2.getDeclaredConstructors();
        for (Constructor<?> constructor : declaredConstructors) {
            Class<?>[] parameterTypes = constructor.getParameterTypes();
            if (parameterTypes.length >= 10 && parameterTypes[0].getName().equals("java.lang.String") && parameterTypes[2].getName().equals("java.util.Map")) {
                Object[] objArr = new Object[parameterTypes.length];
                objArr[0] = str;
                objArr[1] = obj;
                objArr[2] = map;
                objArr[3] = objEmptyBody;
                for (int i2 = 4; i2 < parameterTypes.length; i2++) {
                    objArr[i2] = defaultValue(parameterTypes[i2], classLoader);
                }
                try {
                    return constructor.newInstance(objArr);
                } catch (Throwable th) {
                    th = th;
                    if (th.getCause() != null) {
                        th = th.getCause();
                    }
                    log("ctor attempt (len=" + parameterTypes.length + ") failed: " + th.getClass().getName() + ": " + th.getMessage());
                }
            }
        }
        log("no usable HatchHttpRequest constructor; declared=" + declaredConstructors.length);
        return null;
    }

    private static Object defaultValue(Class<?> cls, ClassLoader classLoader) {
        if (cls == Boolean.TYPE) {
            return Boolean.FALSE;
        }
        if (cls == Integer.TYPE) {
            return 0;
        }
        if (cls == Long.TYPE) {
            return 0L;
        }
        try {
            Object[] enumConstants = cls.getEnumConstants();
            if (enumConstants != null && enumConstants.length > 0) {
                String[] strArr = {"API", "FETCH", "DEFAULT"};
                for (int i = 0; i < 3; i++) {
                    String str = strArr[i];
                    for (Object obj : enumConstants) {
                        if (String.valueOf(obj).equals(str)) {
                            return obj;
                        }
                    }
                }
                return enumConstants[0];
            }
        } catch (Throwable unused) {
        }
        if (cls.getName().endsWith("HatchHttpCachePolicy")) {
            try {
                return cls.getConstructor(Long.TYPE, Long.TYPE, String.class, Long.TYPE, Boolean.TYPE).newInstance(0L, 0L, null, 0L, Boolean.FALSE);
            } catch (Throwable th) {
                log("cachePolicy default failed: " + th);
            }
        }
        Object objStaticConstant = staticConstant(cls, new String[]{"DEFAULT", "INSTANCE", "NONE"});
        if (objStaticConstant != null) {
            return objStaticConstant;
        }
        Object objCompanionConstant = companionConstant(cls, new String[]{"DEFAULT", "INSTANCE"});
        if (objCompanionConstant != null) {
            return objCompanionConstant;
        }
        log("no default for slot type " + cls.getName());
        return null;
    }

    private static Object staticConstant(Class<?> cls, String[] strArr) {
        Object obj;
        for (String str : strArr) {
            try {
                Field field = cls.getField(str);
                if (Modifier.isStatic(field.getModifiers()) && (obj = field.get(null)) != null) {
                    return obj;
                }
            } catch (Throwable unused) {
            }
        }
        return null;
    }

    private static Object companionConstant(Class<?> cls, String[] strArr) {
        try {
            Object obj = cls.getField("Companion").get(null);
            if (obj == null) {
                return null;
            }
            for (String str : strArr) {
                try {
                    Object obj2 = obj.getClass().getField(str).get(obj);
                    if (obj2 != null) {
                        return obj2;
                    }
                } catch (Throwable unused) {
                }
            }
        } catch (Throwable unused2) {
        }
        return null;
    }

    private static Object rebuildWithoutJob(Object obj) {
        ArrayList arrayList = new ArrayList();
        int i = 0;
        collectElements(obj, arrayList, 0);
        Object obj2 = null;
        for (Object objCallMethod : arrayList) {
            if (objCallMethod != null) {
                log("ctx element: " + objCallMethod.getClass().getName() + " :: " + String.valueOf(objCallMethod));
                if (looksLikeJob(objCallMethod)) {
                    i++;
                } else {
                    if (obj2 != null) {
                        try {
                            objCallMethod = XposedHelpers.callMethod(obj2, "plus", new Object[]{objCallMethod});
                        } catch (Throwable th) {
                            log("plus failed for " + objCallMethod.getClass().getName() + ": " + th);
                        }
                    }
                    obj2 = objCallMethod;
                }
            }
        }
        log("context elements=" + arrayList.size() + " skippedJobs=" + i);
        return obj2;
    }

    private static void collectElements(Object obj, List<Object> list, int i) {
        Object objectField;
        if (obj == null || i > 16) {
            return;
        }
        Object objectField2 = null;
        try {
            objectField = XposedHelpers.getObjectField(obj, "element");
        } catch (Throwable unused) {
            objectField = null;
        }
        try {
            objectField2 = XposedHelpers.getObjectField(obj, "left");
        } catch (Throwable unused2) {
        }
        if (objectField == null && objectField2 == null) {
            list.add(obj);
            return;
        }
        if (objectField2 != null) {
            collectElements(objectField2, list, i + 1);
        }
        if (objectField != null) {
            list.add(objectField);
        }
    }

    private static boolean looksLikeJob(Object obj) {
        try {
            XposedHelpers.callMethod(obj, "isCompleted", new Object[0]);
            log("job matched via isCompleted");
            return true;
        } catch (Throwable unused) {
            String strValueOf = String.valueOf(obj);
            if (!strValueOf.contains("Completed}") && !strValueOf.contains("{Active}") && !strValueOf.contains("{New}") && !strValueOf.startsWith("ESp{") && !strValueOf.contains("SupervisorJob")) {
                return false;
            }
            log("job matched via toString: " + strValueOf);
            return true;
        }
    }

    private static Object executeSync(Object obj, boolean z) throws Throwable {
        Class clsFindClass;
        final Object obj2;
        final AtomicReference atomicReference = new AtomicReference();
        final CountDownLatch countDownLatch = new CountDownLatch(1);
        final AtomicReference atomicReference2 = new AtomicReference();
        ClassLoader classLoader = capturedClient.getClass().getClassLoader();
        String[] strArr = CONTINUATION_CANDIDATES;
        int i = 0;
        while (true) {
            if (i >= strArr.length) {
                clsFindClass = null;
                break;
            }
            try {
                clsFindClass = XposedHelpers.findClass(strArr[i], classLoader);
                break;
            } catch (Throwable unused) {
                i++;
            }
        }
        if (clsFindClass == null) {
            throw new IllegalStateException("continuation_interface_not_found");
        }
        Class tmpRespClass;
        try {
            tmpRespClass = XposedHelpers.findClass("com.facebook.aura.network.transport.HatchHttpResponse", classLoader);
        } catch (Throwable unused2) {
            tmpRespClass = null;
        }
        final Class clsFindClass2 = tmpRespClass;
        Object obj3 = z ? null : capturedContext;
        if (obj3 != null) {
            Object objRebuildWithoutJob = rebuildWithoutJob(obj3);
            StringBuilder sb = new StringBuilder("context for forward: ");
            sb.append(objRebuildWithoutJob == null ? "null" : objRebuildWithoutJob.getClass().getName());
            log(sb.toString());
            obj2 = objRebuildWithoutJob;
        } else {
            obj2 = obj3;
        }
        Object objCallMethod = XposedHelpers.callMethod(capturedClient, "execute", new Object[]{obj, Proxy.newProxyInstance(classLoader, new Class[]{clsFindClass}, new InvocationHandler() { // from class: com.dsh.musetest.TigonForwarder.1
            @Override // java.lang.reflect.InvocationHandler
            public Object invoke(Object obj4, Method method, Object[] objArr) throws Throwable {
                if ("getContext".equals(method.getName())) {
                    return obj2;
                }
                if ("resumeWith".equals(method.getName()) && objArr != null && objArr.length == 1) {
                    Object obj5 = objArr[0];
                    Class cls = clsFindClass2;
                    if (cls != null && cls.isInstance(obj5)) {
                        atomicReference.set(obj5);
                    } else if (obj5 instanceof Throwable) {
                        atomicReference2.set((Throwable) obj5);
                    } else {
                        try {
                            atomicReference.set(XposedHelpers.callMethod(obj5, "getOrThrow", new Object[0]));
                        } catch (Throwable th) {
                            if (th.getCause() instanceof Throwable) {
                                atomicReference2.set(th.getCause());
                            } else {
                                atomicReference2.set(th);
                            }
                        }
                    }
                    countDownLatch.countDown();
                }
                return null;
            }
        })});
        String strValueOf = String.valueOf(objCallMethod);
        if (objCallMethod != null && !strValueOf.contains("COROUTINE_SUSPENDED")) {
            return objCallMethod;
        }
        if (!countDownLatch.await(45L, TimeUnit.SECONDS)) {
            throw new IllegalStateException("forward_timeout");
        }
        if (atomicReference2.get() != null) {
            throw ((Throwable) atomicReference2.get());
        }
        return atomicReference.get();
    }

    private static String describeResponse(Object obj) throws Throwable {
        String strValueOf;
        String str;
        Object objectField = XposedHelpers.getObjectField(obj, "statusCode");
        Object objectField2 = XposedHelpers.getObjectField(obj, "errorMessage");
        Object objectField3 = XposedHelpers.getObjectField(obj, "bodyStream");
        if (objectField3 instanceof InputStream) {
            ByteArrayOutputStream byteArrayOutputStream = new ByteArrayOutputStream();
            byte[] bArr = new byte[8192];
            do {
                int i = ((InputStream) objectField3).read(bArr);
                if (i <= 0) {
                    break;
                }
                byteArrayOutputStream.write(bArr, 0, i);
            } while (byteArrayOutputStream.size() <= 262144);
            strValueOf = new String(byteArrayOutputStream.toByteArray(), "UTF-8");
        } else {
            strValueOf = String.valueOf(XposedHelpers.callMethod(obj, "body", new Object[0]));
        }
        if (strValueOf.length() > 262144) {
            strValueOf = strValueOf.substring(0, 262144);
        }
        if (objectField2 != null && strValueOf.isEmpty()) {
            strValueOf = "errorMessage=" + objectField2;
        }
        if (strValueOf.equals("null") || strValueOf.isEmpty()) {
            if (objectField2 != null) {
                str = "errorMessage=" + objectField2;
            } else {
                str = "(no body)";
            }
            strValueOf = str;
        }
        return String.valueOf(objectField) + "|" + strValueOf;
    }

    private static void log(String str) {
        Log.i(TAG, str);
        try {
            XposedBridge.log("LSPTEST " + str);
        } catch (Throwable unused) {
        }
    }
}
