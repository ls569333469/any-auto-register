# -*- coding: utf-8 -*-
"""修正反编译源码里无法直接编译的几处（不可达语句 / 原始类型泛型）。"""


def fix_attest_http_server(text: str) -> str:
    """AttestHttpServer 的 JSON 字符串解析循环被反编译成不可达语句，重写为标准写法。"""
    lines = text.split("\n")
    # 定位 loop1 起点与 return 行
    start = next(i for i, l in enumerate(lines) if "loop1: while (true)" in l)
    end = next(i for i in range(start, len(lines)) if "return sb.toString();" in lines[i])
    new_block = [
        "        while (true) {",
        "            iIndexOf++;",
        "            if (iIndexOf >= str.length()) {",
        "                break;",
        "            }",
        "            char ch = str.charAt(iIndexOf);",
        "            if (ch == '\\\\') {",
        "                int esc = iIndexOf + 1;",
        "                if (esc >= str.length()) {",
        "                    break;",
        "                }",
        "                char e = str.charAt(esc);",
        "                if (e == '\"') {",
        "                    sb.append('\"');",
        "                } else if (e == '\\\\') {",
        "                    sb.append('\\\\');",
        "                } else if (e == 'n') {",
        "                    sb.append('\\n');",
        "                } else if (e == 'r') {",
        "                    sb.append('\\r');",
        "                } else if (e == 't') {",
        "                    sb.append('\\t');",
        "                } else if (e == 'u') {",
        "                    if (iIndexOf + 5 < str.length()) {",
        "                        try {",
        "                            sb.append((char) Integer.parseInt(str.substring(iIndexOf + 2, iIndexOf + 6), 16));",
        "                        } catch (NumberFormatException ignore) {",
        "                        }",
        "                        iIndexOf += 4;",
        "                    }",
        "                } else {",
        "                    sb.append(e);",
        "                }",
        "                iIndexOf += 1;",
        "                continue;",
        "            }",
        "            if (ch == '\"') {",
        "                break;",
        "            }",
        "            sb.append(ch);",
        "        }",
    ]
    lines[start:end] = new_block
    return "\n".join(lines)


def fix_raw_collections(text: str) -> str:
    """修原始类型集合的增强 for（反编译产物在 javac 下是错误而非警告）。"""
    reps = [
        # TigonForwarder: new ArrayList(map.keySet()) 迭代 yields Object
        ("for (String str2 : new ArrayList(map.keySet())) {",
         "for (Object objUa : new ArrayList(map.keySet())) {\n            String str2 = String.valueOf(objUa);"),
        # TestModule: for (Map.Entry entry : ((Map) x).entrySet())
        ("for (Map.Entry entry : ((Map) objectField3).entrySet()) {",
         "for (Object objHdr : ((Map) objectField3).entrySet()) {\n                    Map.Entry entry = (Map.Entry) objHdr;"),
        # TigonForwarder: final 局部变量在 try/catch 两条路径赋值 + 被匿名内部类引用。
        # 去掉声明，改成「先算临时变量，再赋给 final」。
        ("        final Class clsFindClass2;\n", ""),
        # bytesToText 对二进制写死了 4096 字节上限，采集 multipart 时不够用
        ("while (i < bArr.length && i < 4096) {", "while (i < bArr.length) {"),
        ("""        try {
            clsFindClass2 = XposedHelpers.findClass("com.facebook.aura.network.transport.HatchHttpResponse", classLoader);
        } catch (Throwable unused2) {
            clsFindClass2 = null;
        }""",
         """        Class tmpRespClass;
        try {
            tmpRespClass = XposedHelpers.findClass("com.facebook.aura.network.transport.HatchHttpResponse", classLoader);
        } catch (Throwable unused2) {
            tmpRespClass = null;
        }
        final Class clsFindClass2 = tmpRespClass;"""),
    ]
    for old, new in reps:
        text = text.replace(old, new)
    return text
