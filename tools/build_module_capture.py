# -*- coding: utf-8 -*-
"""重建 Muse 注入模块：给 Multipart 请求体和响应体加通用反射 dump。

产出：outputs/module-build/musetest-capture.apk
  - classes.dex 替换为新的（会打印 sha256，供 MANIFEST 更新）
  - 其余条目（AndroidManifest/xposed_init/META-INF）沿用原 APK
"""
from __future__ import annotations

import hashlib
import os
import shutil
import subprocess
import sys
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import fix_decompiled

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "platforms/muse/module/sources"
# 基础 APK 必须取当前唯一权威模块（原写死的 musetest-fb3fc980.apk 已不存在）
BASE_APK = ROOT / "platforms/muse/module/musetest-0f81b1ec.apk"
BUILD = ROOT / "outputs/module-build"
JDK = Path(r"D:\systemCache\muse-appium-runtime\jdk\bin")
D8 = Path(r"D:\systemCache\muse-appium-runtime\sdk\build-tools\35.0.0\d8.bat")
# android.jar 不在 BUILD 下留存（构建中间产物已清理），改为按顺序找 SDK 平台包
_ANDROID_JAR_CANDIDATES = (
    BUILD / "android.jar",
    Path(r"D:\systemCache\muse-modules\platform35\android-35\android.jar"),
    Path(r"D:\systemCache\android-sdk-dl\x\android-35\android.jar"),
)
ANDROID_JAR = next(
    (p for p in _ANDROID_JAR_CANDIDATES if p.exists()),
    _ANDROID_JAR_CANDIDATES[1],
)

REFLECT = '''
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
                    m.append("\\n  [").append(String.valueOf(en.getKey())).append("] = ")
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
                    it.append("\\n  #").append(n).append(" = ").append(reflectFields(v, depth + 1));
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
                        sb.append("\\n    .").append(f.getName()).append(" = ")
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

'''


def run(cmd, **kw):
    p = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8",
                       errors="replace", **kw)
    return p.returncode, (p.stdout or "") + (p.stderr or "")


def main() -> int:
    # 1) 准备源码
    src_dir = BUILD / "src"
    if src_dir.exists():
        shutil.rmtree(src_dir)
    src_dir.mkdir(parents=True)
    for f in SRC.rglob("*.java"):
        rel = f.relative_to(SRC)
        dst = src_dir / rel
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(f, dst)
    print(f"  源码已复制: {len(list(src_dir.rglob('*.java')))} 个 java")

    # 1.5) 修正反编译源码本身的编译障碍
    for name in ("com/dsh/musetest/AttestHttpServer.java",
                 "com/dsh/musetest/TigonForwarder.java",
                 "com/dsh/musetest/TestModule.java"):
        fp = src_dir / name
        body = fp.read_text(encoding="utf-8")
        if name.endswith("AttestHttpServer.java"):
            body = fix_decompiled.fix_attest_http_server(body)
        body = fix_decompiled.fix_raw_collections(body)
        fp.write_text(body, encoding="utf-8")
    print("  已修正反编译源码的编译障碍")

    tm = src_dir / "com/dsh/musetest/TestModule.java"
    t = tm.read_text(encoding="utf-8")

    # 2) Multipart 兜底 → 反射 dump
    old_fallback = 'emit("  BODY type=" + name + "\\n" + String.valueOf(obj));'
    assert old_fallback in t, "dumpBody 兜底行未找到"
    t = t.replace(old_fallback, 'emit("  BODY type=" + name + "\\n" + reflectFields(obj, 0));', 1)

    # 3) 响应体 dump
    old_resp = ('String strValueOf = String.valueOf(methodHookParam.result);\n'
                '                                Log.i(TestModule.TAG, "RESP[" + str + "] " + strValueOf.substring(0, Math.min(300, strValueOf.length())));')
    assert old_resp in t, "afterHookedMethod 未找到"
    new_resp = ('String strValueOf = String.valueOf(methodHookParam.result);\n'
                '                                Log.i(TestModule.TAG, "RESP[" + str + "] " + strValueOf.substring(0, Math.min(300, strValueOf.length())));\n'
                '                                try {\n'
                '                                    emit("RESP_BODY[" + str + "] " + reflectFields(methodHookParam.result, 0));\n'
                '                                } catch (Throwable ignoreResp) {\n'
                '                                }')
    t = t.replace(old_resp, new_resp, 1)

    # 4) 插入 reflectFields（放在 emit 之前）
    anchor = "    public static void emit(String str) {"
    assert anchor in t, "emit 未找到"
    t = t.replace(anchor, REFLECT + anchor, 1)

    tm.write_text(t, encoding="utf-8")
    print("  TestModule.java 已打补丁（Multipart 反射 + 响应体）")

    # 5) 编译
    #    桩类只能作为 classpath 依赖，绝不能进 dex ——
    #    LSPosed 检测到模块内含 de.robv.android.xposed.* 会直接拒绝加载。
    stub_classes = BUILD / "stub-classes"
    if stub_classes.exists():
        shutil.rmtree(stub_classes)
    stub_classes.mkdir()
    code, out = run([str(JDK / "javac.exe"), "-encoding", "UTF-8", "-source", "8",
                     "-target", "8", "-nowarn", "-classpath", str(ANDROID_JAR),
                     "-d", str(stub_classes),
                     *[str(p) for p in (BUILD / "stubs").rglob("*.java")]])
    if code != 0:
        print("  桩编译失败")
        print(out[-3000:])
        return 1
    stub_jar = BUILD / "xposed-stub.jar"
    code, out = run([str(JDK / "jar.exe"), "cf", str(stub_jar),
                     "-C", str(stub_classes), "."])
    print(f"  桩 jar: {'✅' if code == 0 else '❌'} {stub_jar.stat().st_size if stub_jar.exists() else 0} 字节")

    out_dir = BUILD / "classes"
    if out_dir.exists():
        shutil.rmtree(out_dir)
    out_dir.mkdir()
    sources = [str(p) for p in src_dir.rglob("*.java")]
    classpath = str(ANDROID_JAR) + os.pathsep + str(stub_jar)
    code, out = run([str(JDK / "javac.exe"), "-encoding", "UTF-8", "-source", "8",
                     "-target", "8", "-nowarn", "-classpath", classpath,
                     "-d", str(out_dir), *sources])
    print(f"  javac: {'✅' if code == 0 else '❌'}")
    if code != 0:
        print(out[-4000:])
        return 1

    # 5.5) 确认 dex 里不会含 Xposed API 类
    leftover = list(out_dir.rglob("de/robv/android/xposed/*.class"))
    if leftover:
        print(f"  ❌ 仍有 {len(leftover)} 个 Xposed 类在输出目录，必须清除")
        return 1
    print("  ✅ 输出目录不含 Xposed API 类")

    # 6) d8 → classes.dex
    classes = [str(p) for p in out_dir.rglob("*.class")]
    dex_dir = BUILD / "dex"
    if dex_dir.exists():
        shutil.rmtree(dex_dir)
    dex_dir.mkdir()
    # d8 需要 Java 11+；用 appium 运行时自带的 JDK 17，不用 PATH 里的 Java 8
    code, out = run([str(D8), "--release", "--min-api", "26", "--lib", str(ANDROID_JAR),
                     "--output", str(dex_dir), *classes],
                    env=dict(os.environ, JAVA_HOME=str(JDK.parent)))
    print(f"  d8: {'✅' if code == 0 else '❌'}")
    if code != 0:
        print(out[-4000:])
        return 1
    new_dex = dex_dir / "classes.dex"
    if not new_dex.exists():
        print("  ❌ d8 未产出 classes.dex")
        return 1
    sha = hashlib.sha256(new_dex.read_bytes()).hexdigest()
    print(f"  新 classes.dex: {new_dex.stat().st_size} 字节  sha256={sha}")

    # 7) 重打包（沿用原 APK 的其它条目）
    out_apk = BUILD / "musetest-capture.apk"
    with zipfile.ZipFile(BASE_APK) as zin, zipfile.ZipFile(out_apk, "w", zipfile.ZIP_DEFLATED) as zout:
        for item in zin.infolist():
            if item.filename == "classes.dex":
                zout.writestr(item, new_dex.read_bytes())
            else:
                zout.writestr(item, zin.read(item.filename))
    print(f"  ✅ 已产出 {out_apk} ({out_apk.stat().st_size} 字节)")
    print(f"  原始 dex sha256: fb3fc980caef067274d312dce1931ee228307c3a1de2a893c4d06f9f065a38aa")
    print(f"  新   dex sha256: {sha}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
