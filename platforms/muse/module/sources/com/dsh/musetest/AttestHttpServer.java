package com.dsh.musetest;

import android.util.Log;
import de.robv.android.xposed.XposedBridge;
import java.io.IOException;
import java.io.InputStream;
import java.io.OutputStream;
import java.net.ServerSocket;
import java.net.Socket;
import java.util.ArrayList;
import java.util.HashMap;
import java.util.List;
import java.util.Locale;
import java.util.Map;

/* JADX INFO: loaded from: classes.dex */
final class AttestHttpServer implements Runnable {
    private static final int PORT = 18081;
    private static final String TAG = "LSPTEST";
    private volatile boolean running;
    private ServerSocket serverSocket;

    AttestHttpServer() {
    }

    void start() {
        if (this.running) {
            return;
        }
        this.running = true;
        Thread thread = new Thread(this, "muse-attest-server");
        thread.setDaemon(true);
        thread.start();
    }

    void stop() {
        this.running = false;
        try {
            ServerSocket serverSocket = this.serverSocket;
            if (serverSocket != null) {
                serverSocket.close();
            }
        } catch (Throwable unused) {
        }
    }

    @Override // java.lang.Runnable
    public void run() {
        try {
            this.serverSocket = new ServerSocket(PORT);
            log("attest server listening on 18081");
            while (this.running) {
                try {
                    final Socket socketAccept = this.serverSocket.accept();
                    Thread thread = new Thread(new Runnable() { // from class: com.dsh.musetest.AttestHttpServer.1
                        @Override // java.lang.Runnable
                        public void run() {
                            try {
                                AttestHttpServer.this.handle(socketAccept);
                            } catch (Throwable th) {
                                try {
                                    AttestHttpServer.log("handler failed: " + th);
                                } finally {
                                    try {
                                        socketAccept.close();
                                    } catch (Throwable unused) {
                                    }
                                }
                            }
                        }
                    }, "muse-attest-conn");
                    thread.setDaemon(true);
                    try {
                        thread.start();
                    } catch (Throwable th) {
                        log("worker start failed: " + th);
                        socketAccept.close();
                    }
                } catch (Throwable th2) {
                    if (this.running) {
                        log("accept failed: " + th2);
                    }
                }
            }
        } catch (Throwable th3) {
            log("attest server bind failed: " + th3);
            this.running = false;
        }
    }

    /* JADX INFO: Access modifiers changed from: private */
    public void handle(Socket socket) {
        String strErrorJson;
        try {
            socket.setSoTimeout(20000);
            InputStream inputStream = socket.getInputStream();
            byte[] bArr = new byte[8192];
            int i = -1;
            int i2 = -1;
            int i3 = -1;
            int i4 = 0;
            while (i4 < 8192) {
                int i5 = inputStream.read();
                if (i5 < 0) {
                    return;
                }
                int i6 = i4 + 1;
                bArr[i4] = (byte) i5;
                if (i == 13 && i2 == 10 && i3 == 13 && i5 == 10) {
                    i4 = i6;
                    break;
                }
                i = i2;
                i2 = i3;
                i3 = i5;
                i4 = i6;
            }
            String[] strArrSplit = new String(bArr, 0, i4, "UTF-8").split("\r\n");
            String str = "";
            String[] strArrSplit2 = (strArrSplit.length > 0 ? strArrSplit[0] : "").split(" ");
            String str2 = strArrSplit2.length > 0 ? strArrSplit2[0] : "";
            String str3 = strArrSplit2.length > 1 ? strArrSplit2[1] : "";
            int i7 = 0;
            for (int i8 = 1; i8 < strArrSplit.length; i8++) {
                if (strArrSplit[i8].toLowerCase(Locale.US).startsWith("content-length:")) {
                    try {
                        i7 = Integer.parseInt(strArrSplit[i8].substring(15).trim());
                    } catch (NumberFormatException unused) {
                    }
                }
            }
            if (i7 > 0 && i7 <= 65536) {
                byte[] bArr2 = new byte[i7];
                int i9 = 0;
                while (i9 < i7) {
                    int i10 = inputStream.read(bArr2, i9, i7 - i9);
                    if (i10 <= 0) {
                        break;
                    } else {
                        i9 += i10;
                    }
                }
                str = new String(bArr2, 0, i9, "UTF-8");
            }
            if ("/health".equals(str3)) {
                strErrorJson = "{\"ok\":true}";
            } else if ("/attest".equals(str3) && "POST".equals(str2)) {
                strErrorJson = handleAttest(str);
            } else if ("/forward".equals(str3) && "POST".equals(str2)) {
                strErrorJson = handleForward(str);
            } else if ("/client".equals(str3)) {
                StringBuilder sb = new StringBuilder();
                sb.append("{\"captured\":");
                sb.append(TigonForwarder.hasClient() ? "true" : "false");
                sb.append("}");
                strErrorJson = sb.toString();
            } else if ("/device".equals(str3)) {
                strErrorJson = handleDevice();
            } else if ("/shapes".equals(str3)) {
                strErrorJson = handleShapes(false);
            } else if ("/shapes/clear".equals(str3)) {
                strErrorJson = handleShapes(true);
            } else {
                strErrorJson = errorJson("not_found");
            }
            writeJson(socket.getOutputStream(), strErrorJson);
        } catch (Throwable th) {
            log("handle failed: " + th);
        }
    }

    private String handleAttest(String str) {
        if (str != null) {
            try {
                if (!str.isEmpty()) {
                    String strExtractJsonString = extractJsonString(str, "challenge");
                    String strExtractJsonString2 = extractJsonString(str, "key_alias");
                    String strExtractJsonString3 = extractJsonString(str, "message");
                    if (strExtractJsonString3 != null && !strExtractJsonString3.isEmpty()) {
                        AttestationBuilder.Result resultBuild = AttestationBuilder.build(strExtractJsonString, strExtractJsonString2, strExtractJsonString3);
                        return "{\"evidence\":" + jsonString(resultBuild.evidence) + ",\"proof\":" + jsonString(resultBuild.proof) + ",\"request_id\":" + jsonString(resultBuild.requestId) + ",\"error\":" + jsonString(resultBuild.error) + '}';
                    }
                    return errorJson("message_missing");
                }
            } catch (Throwable th) {
                return errorJson(th.getClass().getSimpleName() + ": " + th.getMessage());
            }
        }
        return errorJson("body_empty");
    }

    private String handleShapes(boolean z) {
        if (z) {
            TestModule.clearShapes();
            return "{\"cleared\":true}";
        }
        List<String> listShapes = TestModule.shapes();
        StringBuilder sb = new StringBuilder("{\"count\":");
        sb.append(listShapes.size());
        sb.append(",\"shapes\":[");
        boolean z2 = true;
        for (String str : listShapes) {
            if (!z2) {
                sb.append(',');
            }
            sb.append(jsonString(str));
            z2 = false;
        }
        sb.append("]}");
        return sb.toString();
    }

    private String handleDevice() {
        String strDeviceId = TigonForwarder.deviceId();
        String strUserAgent = TigonForwarder.userAgent();
        Map<String, String> mapDeviceHeaders = TigonForwarder.deviceHeaders();
        StringBuilder sb = new StringBuilder("{\"device_id\":");
        sb.append(jsonString(strDeviceId));
        sb.append(",\"user_agent\":");
        sb.append(jsonString(strUserAgent));
        sb.append(",\"headers\":{");
        boolean z = true;
        for (Map.Entry<String, String> entry : mapDeviceHeaders.entrySet()) {
            if (!z) {
                sb.append(',');
            }
            sb.append(jsonString(entry.getKey()));
            sb.append(':');
            sb.append(jsonString(entry.getValue()));
            z = false;
        }
        sb.append("}}");
        return sb.toString();
    }

    private String handleForward(String str) {
        try {
            String strExtractJsonString = extractJsonString(str, "url");
            String strExtractJsonString2 = extractJsonString(str, "method");
            String strExtractJsonString3 = extractJsonString(str, "body");
            if (strExtractJsonString != null && !strExtractJsonString.isEmpty()) {
                Map<String, String> mapExtractJsonStringMap = extractJsonStringMap(str, "headers");
                TigonForwarder.injectDeviceHeaders(mapExtractJsonStringMap, getClass().getClassLoader());
                if (strExtractJsonString2 == null || strExtractJsonString2.isEmpty()) {
                    strExtractJsonString2 = "POST";
                }
                return "{\"result\":" + jsonString(TigonForwarder.forward(strExtractJsonString, strExtractJsonString2, mapExtractJsonStringMap, strExtractJsonString3, getClass().getClassLoader())) + '}';
            }
            return errorJson("url_missing");
        } catch (Throwable th) {
            return errorJson(th.getClass().getSimpleName() + ": " + th.getMessage());
        }
    }

    private static Map<String, String> extractJsonStringMap(String str, String str2) {
        int iIndexOf;
        int iIndexOf2;
        HashMap map = new HashMap();
        int iIndexOf3 = str.indexOf("\"" + str2 + "\"");
        if (iIndexOf3 < 0 || (iIndexOf = str.indexOf(123, iIndexOf3)) < 0 || (iIndexOf2 = str.indexOf(125, iIndexOf)) < 0) {
            return map;
        }
        String strSubstring = str.substring(iIndexOf + 1, iIndexOf2);
        ArrayList<String> arrayList = new ArrayList();
        StringBuilder sb = new StringBuilder();
        boolean z = false;
        for (int i = 0; i < strSubstring.length(); i++) {
            char cCharAt = strSubstring.charAt(i);
            if (cCharAt == '\"') {
                z = !z;
                sb.append(cCharAt);
            } else if (cCharAt == ',' && !z) {
                arrayList.add(sb.toString());
                sb.setLength(0);
            } else {
                sb.append(cCharAt);
            }
        }
        if (sb.length() > 0) {
            arrayList.add(sb.toString());
        }
        for (String str3 : arrayList) {
            int iIndexOf4 = str3.indexOf(58);
            if (iIndexOf4 >= 0) {
                String strTrim = str3.substring(0, iIndexOf4).trim();
                String strTrim2 = str3.substring(iIndexOf4 + 1).trim();
                if (strTrim.startsWith("\"") && strTrim.endsWith("\"") && strTrim.length() >= 2) {
                    strTrim = strTrim.substring(1, strTrim.length() - 1);
                }
                if (strTrim2.startsWith("\"") && strTrim2.endsWith("\"") && strTrim2.length() >= 2) {
                    strTrim2 = strTrim2.substring(1, strTrim2.length() - 1);
                }
                if (!strTrim.isEmpty()) {
                    map.put(strTrim, strTrim2);
                }
            }
        }
        return map;
    }

    private static String extractJsonString(String str, String str2) {
        int iIndexOf;
        char cCharAt;
        String str3 = "\"" + str2 + "\"";
        int iIndexOf2 = str.indexOf(str3);
        if (iIndexOf2 < 0 || (iIndexOf = str.indexOf(58, iIndexOf2 + str3.length())) < 0) {
            return "";
        }
        do {
            iIndexOf++;
            if (iIndexOf >= str.length()) {
                break;
            }
        } while (Character.isWhitespace(str.charAt(iIndexOf)));
        if (iIndexOf >= str.length() || str.charAt(iIndexOf) != '\"') {
            return "";
        }
        StringBuilder sb = new StringBuilder();
        loop1: while (true) {
            iIndexOf++;
            while (true) {
                if (iIndexOf >= str.length()) {
                    break loop1;
                }
                cCharAt = str.charAt(iIndexOf);
                if (cCharAt == '\\') {
                    int i = iIndexOf + 1;
                    if (i >= str.length()) {
                        break loop1;
                    }
                    char cCharAt2 = str.charAt(i);
                    if (cCharAt2 == '\"') {
                        sb.append('\"');
                    } else if (cCharAt2 == '\\') {
                        sb.append('\\');
                    } else if (cCharAt2 == 'n') {
                        sb.append('\n');
                    } else if (cCharAt2 == 'r') {
                        sb.append('\r');
                    } else if (cCharAt2 == 't') {
                        sb.append('\t');
                    } else if (cCharAt2 == 'u') {
                        if (iIndexOf + 5 < str.length()) {
                            sb.append((char) Integer.parseInt(str.substring(iIndexOf + 2, iIndexOf + 6), 16));
                            iIndexOf += 4;
                        }
                    } else {
                        sb.append(cCharAt2);
                    }
                    iIndexOf += 2;
                }
            }
            if (cCharAt == '\"') {
                break;
            }
            sb.append(cCharAt);
        }
        return sb.toString();
    }

    private static String jsonString(String str) {
        if (str == null) {
            return "null";
        }
        StringBuilder sb = new StringBuilder("\"");
        for (int i = 0; i < str.length(); i++) {
            char cCharAt = str.charAt(i);
            if (cCharAt == '\t') {
                sb.append("\\t");
            } else if (cCharAt == '\n') {
                sb.append("\\n");
            } else if (cCharAt == '\r') {
                sb.append("\\r");
            } else if (cCharAt == '\"') {
                sb.append("\\\"");
            } else if (cCharAt == '\\') {
                sb.append("\\\\");
            } else if (cCharAt < ' ') {
                sb.append(String.format("\\u%04x", Integer.valueOf(cCharAt)));
            } else {
                sb.append(cCharAt);
            }
        }
        sb.append('\"');
        return sb.toString();
    }

    private static String errorJson(String str) {
        return "{\"evidence\":null,\"proof\":null,\"request_id\":null,\"error\":" + jsonString(str) + "}";
    }

    private void writeJson(OutputStream outputStream, String str) throws IOException {
        byte[] bytes = str.getBytes("UTF-8");
        outputStream.write(("HTTP/1.1 200 OK\r\nContent-Type: application/json; charset=utf-8\r\nContent-Length: " + bytes.length + "\r\nConnection: close\r\n\r\n").getBytes("UTF-8"));
        outputStream.write(bytes);
        outputStream.flush();
    }

    /* JADX INFO: Access modifiers changed from: private */
    public static void log(String str) {
        Log.i(TAG, str);
        try {
            XposedBridge.log("LSPTEST " + str);
        } catch (Throwable unused) {
        }
    }
}
