"""Stage the three runner packages as GitHub release assets the in-game updater recognises.

  python tools/stage_release.py --tag v0.8a --artifacts <folder> [--output out/release/v0.8.1]

<folder> holds the downloaded runner artifacts: Skate3Recomp-Plus-<platform>.zip
(+ .zip.sha256) and <platform>-build.json for win-amd64, linux-amd64 and
macos-arm64. Each package is verified against its runner checksum and build
record, then copied byte-for-byte as
  Skate3Recomp-Plus-<tag>-Windows-x64.zip / -Linux-x64.zip / -macOS-arm64.zip
with .sha256 files and SHA256SUMS.txt (<version> below). Upload those three ZIPs
to a GitHub release whose tag is <tag> (not a pre-release): players running an
older version are then offered the update at startup.

The tag's letter is the patch number of the build's numeric version
(v0.2 = 0.2.0, v0.2a = 0.2.1, v0.8a = 0.8.1); v0.8.1-style tags are read from
v0.8.0 on. The updaters up to v0.2e read only v<major>.<minor>[letter], so
v0.8.0 was tagged v0.8 and v0.8.1 is tagged v0.8a (titled v0.8.1) to bring
v0.2e players onto it; from v0.8.2 on tags are v0.8.2 (user, round 453). From
0.3 on the ZIPs and the output folder carry the numeric version (v0.8.1), the
name players see in the v0.8.0+ updater. The runner builds must carry that
version and a release (non -dev) display name, so set SKATE3_FULL_VERSION in
CMakeLists.txt first. Nothing is uploaded or published by this script.
"""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import re
import shutil
import zipfile

ROOT = Path(__file__).resolve().parents[1]
PLATFORMS = {'win-amd64': 'Windows-x64', 'linux-amd64': 'Linux-x64', 'macos-arm64': 'macOS-arm64'}


def tag_version(tag: str) -> str:
    m = re.fullmatch(r'v(\d+)\.(\d+)(?:([a-z])|\.(\d+))?', tag)
    if not m:
        raise SystemExit(f'Tag must look like v0.8, v0.8a or v0.8.1, not {tag!r}')
    if m[4] is not None:
        # Updaters before v0.8.0 read only v<major>.<minor>[letter]: players still on v0.2e or older
        # are not offered a release tagged this way.
        print(f'note: {tag} is invisible to the v0.2e and older updaters (they read v0.8 / v0.8a only)')
        return f'{int(m[1])}.{int(m[2])}.{int(m[4])}'
    patch = ord(m[3]) - ord('a') + 1 if m[3] else 0
    return f'{int(m[1])}.{int(m[2])}.{patch}'


def version_name(tag: str, numeric: str) -> str:
    """The release's player-facing name: v<numeric> from 0.3 on (update_version::Display), else the tag."""
    major, minor, _ = (int(x) for x in numeric.split('.'))
    return f'v{numeric}' if (major, minor) >= (0, 3) else tag


def sha256(path: Path) -> str:
    with path.open('rb') as f:
        return hashlib.file_digest(f, 'sha256').hexdigest()


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--tag', required=True)
    ap.add_argument('--artifacts', type=Path, required=True)
    ap.add_argument('--output', type=Path)
    a = ap.parse_args()
    numeric = tag_version(a.tag)
    release_name = version_name(a.tag, numeric)
    output = a.output or ROOT / 'out/release' / release_name
    if output.exists():
        raise SystemExit(f'{output} exists; existing releases are preserved')
    staged = []
    for platform, label in PLATFORMS.items():
        package = a.artifacts / f'Skate3Recomp-Plus-{platform}.zip'
        record = a.artifacts / f'{platform}-build.json'
        checksum = package.with_suffix('.zip.sha256')
        for p in (package, record, checksum):
            if not p.is_file():
                raise SystemExit(f'Missing {p}')
        digest = sha256(package)
        if checksum.read_text().split()[0] != digest:
            raise SystemExit(f'{package.name} does not match its runner checksum')
        stamp = json.loads(record.read_text(encoding='utf8'))['build_stamp']
        built_numeric = re.search(r'SKATE3_VERSION_NUMERIC "([^"]+)"', stamp)[1]
        built_display = re.search(r'SKATE3_VERSION_STRING "([^"]+)"', stamp)[1]
        if built_numeric != numeric:
            raise SystemExit(f'{platform} was built as {built_numeric}; {a.tag} needs {numeric}')
        if built_display.endswith('-dev'):
            raise SystemExit(f'{platform} is a development build ({built_display}); set the release '
                             'SKATE3_FULL_VERSION and rebuild')
        with zipfile.ZipFile(package) as z:
            tops = {n.split('/')[0] for n in z.namelist()}
            if tops != {f'Skate3Recomp-Plus-{platform}'} or z.testzip() is not None:
                raise SystemExit(f'{package.name} has an unexpected layout')
        staged.append((package, f'Skate3Recomp-Plus-{release_name}-{label}.zip', digest, record))
    output.mkdir(parents=True)
    sums = []
    for package, name, digest, record in staged:
        shutil.copyfile(package, output / name)
        if sha256(output / name) != digest:
            raise SystemExit(f'Copy of {name} changed')
        (output / (name + '.sha256')).write_text(f'{digest}  {name}\n')
        shutil.copyfile(record, output / record.name)
        sums.append(f'{digest}  {name}')
    (output / 'SHA256SUMS.txt').write_text('\n'.join(sums) + '\n')
    print(f'Staged {release_name} ({numeric}) in {output}:')
    for line in sums:
        print('  ' + line)
    print(f'Release: tag {a.tag}, title {release_name}' + (
        f' (the v0.2e and older updaters show it as {a.tag})'
        if release_name != a.tag and re.search('[a-z]$', a.tag) else ''))


if __name__ == '__main__':
    main()
