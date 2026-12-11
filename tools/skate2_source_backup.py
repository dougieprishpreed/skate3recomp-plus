"""The player's saved copy of the original Skate 2 files New San Van is prepared from.

From v0.8.0 the New San Van data update keeps, in the installation, the original Skate 2 files the
builders read, so later updates rebuild from it and never ask for the Skate 2 disc or DLC again:

- mods/skate2/skate2-source-v1: whole retail files from the Skate 2 data folder (DATA_FILES, checked
  against their sha256 when used), plus worldbam.big as a recipe: 729 of its 920 entries are the
  installed city's own files byte for byte (mods/skate2/world-support-gvr-v1); only the entries the
  city build changes (about 97 MB) and the archive's index and padding are stored. Restoring
  reassembles worldbam.big and checks it against the retail file's sha256.
- mods/skate2/skate2-dlc-source-v1: the extracted Skate 2 DLC packages as the update read them.

The copy is (re)made whenever an update reads the original files (the first v0.8.0 update) or
rebuilds the city (its changed entries are measured against the new city). A file the copy lacks, or
one that fails its check, makes the update fail; the game then asks for the Skate 2 files again.
"""
from __future__ import annotations

import hashlib
import json
import mmap
import os
from pathlib import Path
import shutil

from world_archive import entries

FOLDER = 'skate2-source-v1'
MARKER = 'SKATE2_SOURCE_COMPLETE_V1'
DLC_FOLDER = 'skate2-dlc-source-v1'
DLC_MARKER = 'SKATE2_DLC_SOURCE_COMPLETE_V1'
WORLD = 'content/worldbam.big'
CITY = 'world-support-gvr-v1'

# Every Skate 2 data file a New San Van builder reads (tools/record_source_reads.py lists a builder's
# reads), except worldbam.big (above). Measured 4 Dec 2026; add a file here when a builder starts
# reading it, or the next update without the disc fails.
DATA_FILES = (
    # goals (build_skate2_goals.py), with intros, cutscene and effect lines, AI routes
    'audio/english/nis.big', 'audio/post.big', 'big/aipaths.big', 'big/globallocators.big',
    'big/miscboot.big', 'big/miscload.big', 'big/scene.big', 'content/missions.big', 'db/db.big',
    # living world (actors, speech, traffic audio), ped animations
    'audio/english/livingworldspeech.big', 'audio/vehicle.big', 'big/anim.big', 'content/livingworld.big',
    # ambient audio
    'audio/ambience.big', 'audio/ambienceresident.big', 'audio/crowds.ems', 'audio/music.ems',
    'audio/reverb.ems', 'audio/sfx.ems',
    # skyline, Training Facility and the goals' movable-object models (worldmisc.big), area looks, jumbotron clip
    'content/worldproxy.big', 'content/worldmisc.big', 'big/colourcubes.big',
    'movies/Attract_english_ntsc.vp6',
)


def sha256_file(path: Path) -> str:
    with path.open('rb') as f:
        return hashlib.file_digest(f, 'sha256').hexdigest()


def _copy(src: Path, dest: Path):
    dest.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(src, dest)


def _link_or_copy(src: Path, dest: Path):
    dest.parent.mkdir(parents=True, exist_ok=True)
    try:
        os.link(src, dest)
    except OSError:
        shutil.copyfile(src, dest)


def _write_json(path: Path, value):
    path.write_text(json.dumps(value, indent=1), encoding='utf-8')


def create(source: Path, city: Path, out: Path) -> dict:
    """Save DATA_FILES and the worldbam.big recipe from the Skate 2 data folder `source` into the new
    folder `out`; `city` is the prepared city that will be installed with it."""
    source, out = Path(source), Path(out)
    if out.exists():
        raise ValueError(f'{out} already exists')
    out.mkdir(parents=True)
    data, missing = {}, []
    for rel in DATA_FILES:
        src = source / rel
        if not src.is_file():
            missing.append(rel)
            continue
        _copy(src, out / 'data' / rel)
        data[rel] = dict(bytes=src.stat().st_size, sha256=sha256_file(out / 'data' / rel))
    world = source / WORLD
    if not world.is_file():
        raise ValueError(f'{world} is required for the saved copy')
    spec = dict(bytes=world.stat().st_size, entries=[], gaps=[])
    whole = hashlib.sha256()
    with world.open('rb') as f, mmap.mmap(f.fileno(), 0, access=mmap.ACCESS_READ) as raw, \
            (out / 'worldbam.pack').open('wb') as pack, (out / 'worldbam.gaps').open('wb') as gaps:
        for start in range(0, len(raw), 1 << 24):
            whole.update(raw[start:start + (1 << 24)])
        index = sorted(entries(raw), key=lambda e: e.offset)
        at = 0
        for e in index:
            if e.offset < at:
                raise ValueError('worldbam.big entries overlap')
            if e.offset > at:
                spec['gaps'].append([at, e.offset - at])
                gaps.write(raw[at:e.offset])
            payload = raw[e.offset:e.offset + e.size]
            row = dict(name=e.name, offset=e.offset, size=e.size, sha256=hashlib.sha256(payload).hexdigest())
            installed = Path(city) / Path(e.name).name
            if not (installed.is_file() and installed.stat().st_size == e.size and
                    installed.read_bytes() == payload):
                row['pack'] = pack.tell()
                pack.write(payload)
            spec['entries'].append(row)
            at = e.offset + e.size
        if at < len(raw):
            spec['gaps'].append([at, len(raw) - at])
            gaps.write(raw[at:])
    spec['sha256'] = whole.hexdigest()
    stored = {n: dict(bytes=(out / n).stat().st_size, sha256=sha256_file(out / n))
              for n in ('worldbam.pack', 'worldbam.gaps')}
    manifest = dict(format=1, data=data, missing=missing, stored=stored, world=spec)
    _write_json(out / 'manifest.json', manifest)
    (out / MARKER).write_text(MARKER + '\n', encoding='ascii')
    kept = sum(1 for r in spec['entries'] if 'pack' in r)
    print(f'Saved the Skate 2 files for later updates: {len(data)} files, worldbam.big as '
          f'{len(spec["entries"]) - kept} city files + {kept} stored entries '
          f'({stored["worldbam.pack"]["bytes"] / 1048576:.0f} MB)', flush=True)
    if missing:
        print('note: not in the Skate 2 data, not saved: ' + ', '.join(missing), flush=True)
    return manifest


def restore(backup: Path, city: Path, out: Path) -> Path:
    """A Skate 2 data folder at `out` (new) from the saved copy: the saved files (checked) and worldbam.big
    reassembled from the installed `city` and the stored entries, checked against the retail sha256."""
    backup, out = Path(backup), Path(out)
    if not (backup / MARKER).is_file():
        raise ValueError('the saved Skate 2 files are incomplete')
    manifest = json.loads((backup / 'manifest.json').read_text(encoding='utf-8'))
    if manifest.get('format') != 1:
        raise ValueError('the saved Skate 2 files have an unknown format')
    if out.exists():
        raise ValueError(f'{out} already exists')
    for rel, info in manifest['data'].items():
        src = backup / 'data' / rel
        if not src.is_file() or src.stat().st_size != info['bytes'] or sha256_file(src) != info['sha256']:
            raise ValueError(f'the saved Skate 2 file {rel} is missing or damaged')
        _link_or_copy(src, out / rel)
    for name, info in manifest['stored'].items():
        if sha256_file(backup / name) != info['sha256']:
            raise ValueError(f'the saved {name} is damaged')
    spec = manifest['world']
    target = out / WORLD
    target.parent.mkdir(parents=True, exist_ok=True)
    with (backup / 'worldbam.pack').open('rb') as pack, (backup / 'worldbam.gaps').open('rb') as gaps, \
            target.open('wb') as f:
        f.truncate(spec['bytes'])
        for offset, length in spec['gaps']:
            f.seek(offset)
            f.write(gaps.read(length))
        for row in spec['entries']:
            if 'pack' in row:
                pack.seek(row['pack'])
                payload = pack.read(row['size'])
            else:
                path = Path(city) / Path(row['name']).name
                payload = path.read_bytes() if path.is_file() else b''
            if hashlib.sha256(payload).hexdigest() != row['sha256']:
                raise ValueError(f'worldbam.big entry {row["name"]} could not be restored '
                                 '(the installed city changed)')
            f.seek(row['offset'])
            f.write(payload)
    if sha256_file(target) != spec['sha256']:
        raise ValueError('the restored worldbam.big does not match the original')
    print(f'Restored the saved Skate 2 files ({len(manifest["data"])} files and worldbam.big)', flush=True)
    return out


def create_dlc(dlc_source: Path, out: Path) -> dict:
    """Save the extracted Skate 2 DLC packages (the folder an update passes as --dlc-source)."""
    dlc_source, out = Path(dlc_source), Path(out)
    if out.exists():
        raise ValueError(f'{out} already exists')
    sources = [p for p in sorted(dlc_source.rglob('*')) if p.is_file()] if dlc_source.is_dir() else []
    if not sources:
        print('note: no Skate 2 DLC given, none saved', flush=True)
        return {}
    files = {}
    for p in sources:
        rel = p.relative_to(dlc_source).as_posix()
        _copy(p, out / 'dlc' / rel)
        files[rel] = dict(bytes=p.stat().st_size, sha256=sha256_file(out / 'dlc' / rel))
    _write_json(out / 'manifest.json', dict(format=1, files=files))
    (out / DLC_MARKER).write_text(DLC_MARKER + '\n', encoding='ascii')
    print(f'Saved the Skate 2 DLC for later updates: {len(files)} files', flush=True)
    return files


def verify_dlc(backup: Path) -> Path:
    """The saved DLC folder (for --dlc-source), every file checked."""
    backup = Path(backup)
    if not (backup / DLC_MARKER).is_file():
        raise ValueError('the saved Skate 2 DLC is incomplete')
    manifest = json.loads((backup / 'manifest.json').read_text(encoding='utf-8'))
    for rel, info in manifest['files'].items():
        p = backup / 'dlc' / rel
        if not p.is_file() or p.stat().st_size != info['bytes'] or sha256_file(p) != info['sha256']:
            raise ValueError(f'the saved Skate 2 DLC file {rel} is missing or damaged')
    return backup / 'dlc'
