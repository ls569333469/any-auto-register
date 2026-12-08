"""Offline P72-11 candidate build. Never signs, installs or connects to Android.

Reproducibility of a supplied candidate does not establish legacy APK provenance.
Only app classes enter the program JAR; Xposed stubs remain compile-time inputs.
"""
import argparse
import hashlib
import json
from pathlib import Path
import subprocess
import struct
import zipfile


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def run(command, directory, label):
    result = subprocess.run([str(x) for x in command], cwd=directory, capture_output=True,
                            text=True, encoding='utf-8', errors='replace', timeout=120)
    (directory / (label + '.txt')).write_text(result.stdout + result.stderr, encoding='utf-8')
    if result.returncode:
        raise RuntimeError(f'{label} failed ({result.returncode}); inspect {label}.txt')
    return (result.stdout + result.stderr).strip()


def deterministic_jar(path, root, entries):
    with zipfile.ZipFile(path, 'w', compression=zipfile.ZIP_DEFLATED, compresslevel=9) as jar:
        for entry in sorted(entries):
            info = zipfile.ZipInfo(entry.relative_to(root).as_posix(), (1980, 1, 1, 0, 0, 0))
            info.compress_type = zipfile.ZIP_DEFLATED
            info.external_attr = 0o644 << 16
            jar.writestr(info, entry.read_bytes())


def dex_class_definitions(path):
    """Inspect class_defs, not type references, to verify stubs were not packaged."""
    raw = path.read_bytes()
    strings = struct.unpack_from('<I', raw, 0x3c)[0]
    types = struct.unpack_from('<I', raw, 0x44)[0]
    count, classes = struct.unpack_from('<II', raw, 0x60)
    result = []
    for i in range(count):
        type_index = struct.unpack_from('<I', raw, classes + 32 * i)[0]
        string_index = struct.unpack_from('<I', raw, types + 4 * type_index)[0]
        offset = struct.unpack_from('<I', raw, strings + 4 * string_index)[0]
        # Skip the ULEB128 UTF-16 length; package/class descriptors here are ASCII.
        while raw[offset] & 0x80:
            offset += 1
        offset += 1
        result.append(raw[offset:raw.index(b'\0', offset)].decode('ascii'))
    return sorted(result)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ('source', 'jdk', 'android-jar', 'd8-jar', 'output'):
        parser.add_argument('--' + name, type=Path, required=True)
    parser.add_argument('--target-dex', type=Path)
    args = parser.parse_args()
    source, jdk, android, d8, output = (getattr(args, k).resolve()
        for k in ('source', 'jdk', 'android_jar', 'd8_jar', 'output'))
    if output.exists():
        parser.error('output must be a new directory; existing build evidence is never overwritten')
    if output == source or source in output.parents or output in source.parents:
        parser.error('source and output must be separate directories')
    javac, java = jdk / 'bin/javac.exe', jdk / 'bin/java.exe'
    for path in (javac, java, android, d8):
        if not path.is_file():
            parser.error(f'missing tool input: {path}')
    sources = sorted(source.rglob('*.java'))
    if not sources:
        parser.error('no Java sources')
    before = {p.relative_to(source).as_posix(): digest(p) for p in sources}
    output.mkdir(parents=True)
    versions = {'javac': run([javac, '-version'], output, 'javac-version'),
                'java': run([java, '-version'], output, 'java-version'),
                'd8': run([java, '-cp', d8, 'com.android.tools.r8.D8', '--version'], output, 'd8-version')}
    classes, dex = output / 'classes', output / 'dex'
    classes.mkdir(); dex.mkdir()
    run([javac, '--release', '8', '-g:none', '-encoding', 'UTF-8', '-classpath', android,
         '-d', classes, *sources], output, 'javac')
    program = sorted((classes / 'com/dsh/musetest').rglob('*.class'))
    stubs = sorted((classes / 'de/robv/android/xposed').rglob('*.class'))
    unknown = set(classes.rglob('*.class')) - set(program) - set(stubs)
    if not program or not stubs or unknown:
        raise RuntimeError('unexpected compiled class layout; refusing an ambiguous program JAR')
    deterministic_jar(output / 'program.jar', classes, program)
    deterministic_jar(output / 'compile-stubs.jar', classes, stubs)
    run([java, '-cp', d8, 'com.android.tools.r8.D8', '--release', '--min-api', '26',
         '--lib', android, '--classpath', output / 'compile-stubs.jar',
         '--output', dex, output / 'program.jar'], output, 'd8')
    dex_files = sorted(dex.glob('classes*.dex'))
    if len(dex_files) != 1 or dex_files[0].read_bytes()[:4] != b'dex\n':
        raise RuntimeError('expected one valid DEX output')
    definitions = dex_class_definitions(dex_files[0])
    if not definitions or any(not name.startswith('Lcom/dsh/musetest/') for name in definitions):
        raise RuntimeError('unexpected program DEX definitions; refusing to package compile-time stubs')
    assert before == {p.relative_to(source).as_posix(): digest(p) for p in sources}, 'source changed during build'
    target = args.target_dex.resolve() if args.target_dex else None
    manifest = {'purpose': 'offline candidate audit only; not approved for installation',
        'versions': versions, 'source_sha256': before,
        'tools': {str(p): digest(p) for p in (javac, java, android, d8)},
        'configuration': {'release': '8', 'debug_info': False, 'd8_release': True, 'min_api': 26},
        'program_classes': [p.relative_to(classes).as_posix() for p in program],
        'dex_class_definitions': definitions,
        'stub_classes_excluded': [p.relative_to(classes).as_posix() for p in stubs],
        'program_jar_sha256': digest(output / 'program.jar'), 'dex_sha256': digest(dex_files[0]),
        'target_dex_sha256': digest(target) if target else None,
        'matches_target_dex': digest(target) == digest(dex_files[0]) if target else None,
        'signed': False, 'installed': False, 'source_unchanged': True}
    (output / 'build-manifest.json').write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding='utf-8')
    print(json.dumps({'status': 'built_candidate', 'dex_sha256': manifest['dex_sha256'],
                      'matches_target_dex': manifest['matches_target_dex'], 'signed': False, 'installed': False}))


if __name__ == '__main__':
    main()
