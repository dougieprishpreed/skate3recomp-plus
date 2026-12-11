#!/usr/bin/env python3
"""Install Skate 2's Training Facility interior as a New San Van world stream.

Skate 2 keeps the Training Facility's interior out of the city map: its teleports
(m_08_01_teleport_trainingfacility, Old Town) load the world 'trainingfacility', a
separate world stream in data/content/worldmisc.big. That archive holds 15 decorated
versions (DIST_TrainingFacility_<sponsor>, one per board sponsor of Skate 2's career, plus
Online); the stream installed here is DIST_TrainingFacility_Online, the one without a
sponsor (a Skate 3 career has no Skate 2 board sponsor). Its files are copied unchanged:

  <root>/mods/skate2/training-facility-v1/DIST_TrainingFacility_Online/...
  <root>/mods/skate2/training-facility-v1/lighting_texture_ids.txt
  <root>/mods/skate2/training-facility-v1/manifest.json
  <root>/mods/skate2/training-facility-v1/TRAINING_FACILITY_COMPLETE_V1

The runtime (src/skate3_world_loading.cpp) mounts the stream at
data/content/world/stream/<Stream> like the DLC maps and loads it in BAM's place for the
Locations entry 'Training Facility' (tools/nsv_spawns.json) and the goals package's
Training Facility teleports (tools/build_skate2_goals.py S2_TELEPORTS).

Usage (repository root):
  python tools/build_skate2_training_facility.py --source "<Skate 2 data>"
      [--root out/build/relwithdebinfo] [--uninstall]
"""
from __future__ import annotations

import argparse
import hashlib
import json
import mmap
import shutil
import struct
import sys
import os
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import world_archive  # noqa: E402
from build_bam_lighting_ids import inventory  # noqa: E402

REPO = HERE.parent
FOLDER = 'training-facility-v1'
MARKER = 'TRAINING_FACILITY_COMPLETE_V1'
STREAM = 'DIST_TrainingFacility_Online'
ARCHIVE = 'content/worldmisc.big'
STREAM_PREFIX = 'data/content/world/stream/'
SECTION_MAGIC = {'.xsm': b'CMAP', '.xst': b'ATOC', '.xsf': b'SFIL'}


def sha256(path):
    digest = hashlib.sha256()
    with path.open('rb') as stream:
        for block in iter(lambda: stream.read(1 << 20), b''):
            digest.update(block)
    return digest.hexdigest()


def check_stream(folder, stream):
    """The three catalogs (version 3) and every cell they list. Like Skate 2's own BAM, this
    stream has no Sim global cell (its collision lives in the four spatial Sim cells)."""
    for group in ('Pres', 'Sim', 'Tex'):
        for suffix in ('.xsm', '.xst'):
            path = folder / f'{stream}_{group}{suffix}'
            if not path.is_file() or path.read_bytes()[:8] != SECTION_MAGIC[suffix] + b'\0\0\0\3':
                raise SystemExit(f'{stream}: {path.name} missing or not a version 3 {SECTION_MAGIC[suffix]!r}')
        cmap = (folder / f'{stream}_{group}.xsm').read_bytes()
        count = struct.unpack_from('>I', cmap, 16)[0]
        if len(cmap) != 32 + 104 * count or count == 0:
            raise SystemExit(f'{stream}: {group} catalog size {len(cmap)} for {count} cells')
        for i in range(count):
            row = cmap[32 + 104 * i:32 + 104 * (i + 1)]
            cell = row[28:92].split(b'\0', 1)[0].decode('ascii')
            path = folder / (cell + '.xsf')
            if not path.is_file() or path.read_bytes()[:8] != b'SFIL\0\0\0\3':
                raise SystemExit(f'{stream}: {group} cell {cell} missing or not a version 3 SFIL')
    if not (folder / 'cPres_Global.xsf').is_file():
        raise SystemExit(f'{stream}: missing cPres_Global.xsf')


def main():
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    ap.add_argument('--source', type=Path, help='the original Skate 2 data folder (holds content/worldmisc.big)')
    ap.add_argument('--root', type=Path, default=Path(os.environ.get('SKATE3_DEV_ROOT') or REPO / 'out' / 'build' / 'relwithdebinfo'))
    ap.add_argument('--uninstall', action='store_true')
    args = ap.parse_args()
    dest = args.root / 'mods' / 'skate2' / FOLDER
    if args.uninstall:
        shutil.rmtree(dest, ignore_errors=True)
        print(f'removed {dest}')
        return
    if args.source is None or not (args.source / ARCHIVE).is_file():
        raise SystemExit(f'--source must name the original Skate 2 data folder (with {ARCHIVE})')
    archive = args.source / ARCHIVE
    # Stage next to the destination and swap in only once complete (as build_skate2_dlc_maps).
    staging = dest.with_name(FOLDER + '.staging')
    if staging.exists():
        raise SystemExit(f'Unpublished stage already exists: {staging}; inspect it before retrying')
    staging.mkdir(parents=True)
    prefix = STREAM_PREFIX + STREAM + '/'
    with archive.open('rb') as stream, mmap.mmap(stream.fileno(), 0, access=mmap.ACCESS_READ) as data:
        entries = world_archive.big_entries(data, skip_wildcards=True)
        streams = sorted({e.name[len(STREAM_PREFIX):].split('/', 1)[0]
                          for e in entries if e.name.startswith(STREAM_PREFIX)})
        if STREAM not in streams:
            raise SystemExit(f'{archive}: no {STREAM} (streams: {streams})')
        copied = 0
        for e in entries:
            if not e.name.startswith(prefix):
                continue
            leaf = e.name[len(prefix):]
            if not leaf or '/' in leaf or leaf in ('.', '..'):
                raise SystemExit(f'{archive}: unexpected path {e.name}')
            (staging / STREAM).mkdir(exist_ok=True)
            (staging / STREAM / leaf).write_bytes(data[e.offset:e.offset + e.size])
            copied += 1
    folder = staging / STREAM
    check_stream(folder, STREAM)
    ids, names = inventory(folder)
    files = sorted(p for p in folder.iterdir() if p.is_file())
    manifest = dict(version=1, source=dict(archive=ARCHIVE, bytes=archive.stat().st_size, sha256=sha256(archive)),
                    streams={STREAM: dict(files=len(files), bytes=sum(p.stat().st_size for p in files),
                                          textures=len(names), lighting_ids=len(ids),
                                          variants_in_source=streams)})
    lighting = sorted(ids)
    (staging / 'lighting_texture_ids.txt').write_text(
        'BAM_LIGHTING_TEXTURE_IDS_V1\n' + str(len(lighting)) + '\n' + ''.join(f'{x:016X}\n' for x in lighting))
    (staging / 'manifest.json').write_text(json.dumps(manifest, indent=2) + '\n')
    (staging / MARKER).write_text('complete\n')
    backup = None
    if dest.exists():
        from datetime import datetime
        backup = args.root / 'install-backups' / ('training-facility-' + datetime.now().strftime('%Y%m%d-%H%M%S'))
        backup.mkdir(parents=True, exist_ok=False)
        dest.rename(backup / FOLDER)
    try:
        staging.rename(dest)
    except BaseException:
        if backup is not None and not dest.exists():
            (backup / FOLDER).rename(dest)
        raise
    print(f'{STREAM}: {copied} files, {len(names)} textures, {len(lighting)} lighting pages -> {dest}')


if __name__ == '__main__':
    main()
