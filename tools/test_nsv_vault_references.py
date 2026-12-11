#!/usr/bin/env python3
"""Check the New San Van vault records against the vault they run in (needs local game data; skipped
without it).

The records tools/build_skate2_audio.py and tools/build_skate2_livingworld.py write
(mods/skate2/audio-v1 and livingworld-v1, vault_records.json) run inside Skate 3's vault. Two things in
them can make the game read data that is not there:

  1. A reference (Attrib::RefSpec: class, collection) to a record Skate 3 does not have, or a null one.
     The game then reads its default data at 0x820D0850, whose first word 0x56000000 is taken as the
     value or as a string address (logs 444-446: the Mega Park crash, a random emitter's bank name).
  2. An attribute a record inherits from a Skate 3 parent that differs from what Skate 2's parent of
     the same name gives it (Skate 3's 'default' aud_wp_emitters lists one null emitter; Skate 2's
     lists none).

Both builders pin and retarget these; this test fails when a rebuild brings either back.
Usage (repository root): python tools/test_nsv_vault_references.py
"""
from __future__ import annotations

import json
import struct
import sys
import os
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import build_skate2_audio as audio  # noqa: E402
from vlt64 import h64  # noqa: E402

REPO = Path(__file__).resolve().parent.parent
ROOT = Path(os.environ.get('SKATE3_DEV_ROOT') or REPO / 'out' / 'build' / 'relwithdebinfo')
SKATE2 = REPO.parent / 'Skate 2' / 'data'
PACKS = ('audio-v1', 'livingworld-v1')
REFSPEC = h64('Attrib::RefSpec')


def main():
    s3_big = ROOT / 'game' / 'data' / 'big' / 'db.big'
    s2_big = SKATE2 / 'db' / 'db.big'
    packs = [ROOT / 'mods' / 'skate2' / p / 'vault_records.json' for p in PACKS]
    missing = [str(p) for p in [s3_big, s2_big, *packs] if not p.is_file()]
    if missing:
        print(f'skipped: no local game data ({missing[0]})')
        return 0
    s3 = audio.vault(s3_big, 'skatercollections')
    s2 = audio.vault(s2_big, 'skater')
    have = {(r.cls, r.collection) for r in s3.records()}
    injected = {}
    for pack, path in zip(PACKS, packs):
        for r in json.loads(path.read_text(encoding='ascii'))['records']:
            injected[(h64(r['class']), h64(r['collection']))] = (pack, r)
    have |= set(injected)
    errors = []

    # 1. References.
    references = 0
    for (cls, key), (pack, r) in injected.items():
        types = [int(t, 16) for t in r['types']]
        for e in r['entries']:
            if types[e['type']] != REFSPEC or 'data' not in e:
                continue
            raw = bytes.fromhex(e['data'])
            n, _, width, _ = struct.unpack_from('>HHHH', raw, 0) if len(raw) >= 8 else (0, 0, 0, 0)
            items = ([raw[8 + width * i:8 + width * i + 16] for i in range(n)]
                     if width == 24 and len(raw) == 8 + 24 * n else [raw[:16]])
            for item in items:
                ref_cls, ref_key = struct.unpack('>QQ', item)
                references += 1
                if ref_key == 0 or (ref_cls, ref_key) not in have:
                    errors.append(f'{pack} {r["class"]}/{r["collection"]} attribute {e["key"]}: '
                                  f'{"null reference" if ref_key == 0 else "no record"} '
                                  f'{ref_cls:016X}/{ref_key:016X}')

    # 2. Inheritance from Skate 3 parents.
    inherited = 0
    for (cls, key), (pack, r) in injected.items():
        own = {int(e['key'], 16) for e in r['entries']}
        parent, seen = int(r['parent'], 16), set()
        while parent and (cls, parent) in injected and parent not in seen:
            seen.add(parent)
            pr = injected[(cls, parent)][1]
            own |= {int(e['key'], 16) for e in pr['entries']}
            parent = int(pr['parent'], 16)
        if not parent:
            continue
        a3 = audio.chain_attributes(s3, cls, parent)
        a2 = audio.chain_attributes(s2, cls, parent)
        for attribute in set(a3) | set(a2):
            if attribute in own:
                continue
            inherited += 1
            if a3.get(attribute, (None, None, None))[2] != a2.get(attribute, (None, None, None))[2]:
                errors.append(f'{pack} {r["class"]}/{r["collection"]} inherits {attribute:016X} from Skate 3 '
                              f'parent {parent:016X}, which differs from Skate 2\'s')
    if errors:
        print('\n'.join(errors))
        print(f'FAILED: {len(errors)} problems')
        return 1
    print(f'OK: {len(injected)} records, {references} references, {inherited} inherited attributes checked')
    return 0


if __name__ == '__main__':
    sys.exit(main())
