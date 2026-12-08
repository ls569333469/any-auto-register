"""P72-11 M01/M02 hardening of a hash-verified local candidate, never in place.

Does not establish legacy APK provenance or approve the candidate for installation.
Does not add device signals, proof generation, proxy switching, or request retries.
"""
import argparse
import hashlib
import json
from pathlib import Path

FORWARD = '''static String forwardInner(String url, String method, Map<String, String> headers,
                          String bodyJson, ClassLoader cl) {
        if (capturedClient == null) return "ERROR|client_not_captured";
        final Object request;
        try {
            request = buildRequest(url, method, headers, bodyJson,
                                   capturedClient.getClass().getClassLoader());
        } catch (Throwable ignored) {
            return "ERROR|request_build_failed";
        }
        if (request == null) return "ERROR|request_build_failed";
        return ForwardAttempt.run(new ForwardAttempt.Operation() {
            public String execute() throws Throwable {
                Object response = executeSync(request, false);
                return response == null ? "ERROR|forward_result_unknown" : describeResponse(response);
            }
        });
    }

'''

HAR = '''    private static void recordHar(String method, String url, Map<String, String> headers,
                                  String bodyJson, String result, long elapsedMs) {
        // Public diagnostic metadata only. Never retain headers, URLs, bodies or exceptions.
        String status = "0";
        if (result != null && result.matches("[1-5][0-9][0-9]\\\\|[\\\\s\\\\S]*"))
            status = result.substring(0, 3);
        String verb = "POST".equals(method) ? "POST" : ("GET".equals(method) ? "GET" : "OTHER");
        String entry = "{\\"time\\":" + Math.max(0, elapsedMs)
            + ",\\"request\\":{\\"method\\":\\"" + verb + "\\",\\"url\\":\\"[redacted]\\",\\"headers\\":[],\\"bodySize\\":-1}"
            + ",\\"response\\":{\\"status\\":" + status + ",\\"content\\":{\\"size\\":-1}}"
            + ",\\"_source\\":\\"module_prepared_input\\",\\"_sensitive_content_omitted\\":true}";
        synchronized (HAR_LOCK) {
            HAR_ENTRIES.addLast(entry);
            while (HAR_ENTRIES.size() > HAR_LIMIT) HAR_ENTRIES.removeFirst();
        }
    }

'''

ONCE = '''package com.dsh.musetest;

/** One local invocation, never an automatic replay after an uncertain result. */
final class ForwardAttempt {
    interface Operation { String execute() throws Throwable; }
    static String run(Operation operation) {
        try {
            String result = operation.execute();
            return result == null ? "ERROR|forward_result_unknown" : result;
        } catch (Throwable ignored) {
            return "ERROR|forward_result_unknown";
        }
    }
}
'''

LOG = '''package com.dsh.musetest;

/** Public logs contain fixed event classes only, never caller-supplied values. */
final class ModuleLog {
    static void i(String ignoredTag, String ignoredMessage) {
        android.util.Log.i("MuseModule", "module_info");
    }
    static void w(String ignoredTag, String ignoredMessage) {
        android.util.Log.w("MuseModule", "module_warning");
    }
    static void bridge(String ignoredMessage) {
        de.robv.android.xposed.XposedBridge.log("MuseModule module_event");
    }
}
'''


def replace_section(text, start, end, replacement):
    if text.count(start) != 1 or text.count(end) != 1:
        raise ValueError('candidate function layout differs; refusing a guessed patch')
    begin = text.index(start)
    finish = text.index(end, begin)
    return text[:begin] + replacement + text[finish:]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--source', required=True, type=Path)
    parser.add_argument('--baseline-manifest', required=True, type=Path)
    parser.add_argument('--output', required=True, type=Path)
    args = parser.parse_args()
    source, output = args.source.resolve(), args.output.resolve()
    if output.exists() or source in output.parents or output in source.parents:
        parser.error('output must be a new independent directory')
    baseline = json.loads(args.baseline_manifest.read_text(encoding='utf-8'))['source_sha256']
    actual = {p.relative_to(source).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
              for p in source.rglob('*.java')}
    if baseline != actual:
        parser.error('candidate source hashes differ from the reviewed build baseline')
    prepared = {}
    for name in sorted(baseline):
        relative = Path(name)
        if relative.is_absolute() or '..' in relative.parts:
            parser.error('invalid source manifest path')
        text = (source / relative).read_text(encoding='utf-8')
        if name.startswith('com/dsh/musetest/'):
            text = text.replace('Log.i(', 'ModuleLog.i(').replace('Log.w(', 'ModuleLog.w(')
            text = text.replace('XposedBridge.log(', 'ModuleLog.bridge(')
        if name.endswith('/TigonForwarder.java'):
            text = replace_section(text, 'static String forwardInner(',
                                   '    private static Object buildRequest(', FORWARD)
            text = replace_section(text, '    private static void recordHar(',
                                   '    private static String isoNow()', HAR)
        if name.endswith('/TestModule.java'):
            if text.count('SHAPES.add(line);') != 1:
                parser.error('unexpected shape cache layout')
            text = text.replace('SHAPES.add(line);', 'SHAPES.add("shape_observed_sensitive_content_omitted");')
        prepared[name] = text
    prepared['com/dsh/musetest/ForwardAttempt.java'] = ONCE
    prepared['com/dsh/musetest/ModuleLog.java'] = LOG
    for name, text in prepared.items():
        path = output / name; path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding='utf-8', newline='\n')
    report = {'status': 'prepared_candidate_only', 'baseline_sha256': baseline,
        'output_sha256': {n: hashlib.sha256((output / n).read_bytes()).hexdigest() for n in sorted(prepared)},
        'legacy_provenance_confirmed': False, 'approved_for_installation': False,
        'official_attestation_implemented': False, 'remote_operations_executed': False}
    (output.parent / (output.name + '-manifest.json')).write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding='utf-8')
    print(json.dumps({'status': report['status'], 'sources': len(prepared), 'approved_for_installation': False}))


if __name__ == '__main__':
    main()
