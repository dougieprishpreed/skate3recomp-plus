#!/usr/bin/env python3
"""Object ids of Skate 3 model files (.rx2, RenderWare 4 arenas) and fresh ids for copies.

Retail gives every copy of a model under another character fresh ids (eric_koston_prop's board, sammy_prop's
arms: same bytes otherwise): the arena id (u32 at 0x1C, repeated in the arena header before the first
section), every id the file exports (section 0x00EB000B: u32 count at +0, entries from +0x14, 0x18 bytes each: u32 ?,
u32 -2, u64 id, u32 type, u32 flags, u32 0; types 00EB0066, 00EB0005, 00EB0069 = the LOD, whose id is the
recipe's LOD id, 00EB000D), and the id after the LOD id in the 00EB000D section, which also names it and the
file's own arena id in hex in its name string. Two loaded files exporting the same ids share the game's
records: round 383c, the character select crashed previewing Teen 1 straight after Skater Girl 3 when both
carried the same donor board (tools/build_nsv_dlc.py PED_BOARDS).
"""
from __future__ import annotations

import struct

from rx2_bones import sections

EXPORTS = 0x00EB000B
NAMED = 0x00EB000D
LOD = 0x00EB0069


def exports(data: bytes):
    """[(id, type)] of the file's export table."""
    hits = [s for s in sections(data) if s[5] == EXPORTS]
    if len(hits) != 1:
        raise ValueError(f'{len(hits)} export tables')
    base = hits[0][0]
    count = struct.unpack_from('>I', data, base)[0]
    return [struct.unpack_from('>QI', data, base + 0x14 + 0x18 * i + 8) for i in range(count)]


def reid_texture(data: bytes, new_id: int, fresh) -> bytes:
    """A texture file under a new texture id: its one export (the texture id) and its arena id (fresh(old, 32))."""
    ex = exports(data)
    if len(ex) != 1:
        raise ValueError(f'{len(ex)} texture exports')
    out = bytearray(data)
    first = min(s[0] for s in sections(data) if s[0] > 0)
    a32 = data[0x1C:0x20]
    if not _replace_aligned(out, a32, struct.pack('>I', fresh(struct.unpack('>I', a32)[0], 32)), 0, first):
        raise ValueError('no arena id in the header')
    if not _replace_aligned(out, struct.pack('>Q', ex[0][0]), struct.pack('>Q', new_id)):
        raise ValueError('texture id not found')
    return bytes(out)


def _replace_aligned(out: bytearray, old: bytes, new: bytes, start=0, end=None) -> int:
    end = len(out) if end is None else end
    hits = 0
    for at in range(start - start % 4, end - len(old) + 1, 4):
        if out[at:at + len(old)] == old:
            out[at:at + len(old)] = new
            hits += 1
    return hits


def reid(data: bytes, old_arena: int, new_arena: int, fresh) -> tuple[bytes, dict]:
    """The file with fresh ids; fresh(old id, bits) gives each new id. Returns (bytes, {old 64-bit id: new})."""
    out = bytearray(data)
    secs = sections(data)
    first = min(s[0] for s in secs if s[0] > 0)
    a32 = data[0x1C:0x20]
    if not _replace_aligned(out, a32, struct.pack('>I', fresh(struct.unpack('>I', a32)[0], 32)), 0, first):
        raise ValueError('no arena id in the header')
    ids = {}
    for old, kind in exports(data):
        ids[old] = fresh(old, 64)
    lod = [i for i, t in exports(data) if t == LOD]
    named = [s for s in secs if s[5] == NAMED]
    if len(lod) != 1 or len(named) != 1:
        raise ValueError('expected one LOD export and one named model section')
    at = data.find(struct.pack('>Q', lod[0]), named[0][0], named[0][0] + named[0][2])
    if at < 0:
        raise ValueError('the named model section does not hold the LOD id')
    name_id = struct.unpack_from('>Q', data, at + 8)[0]
    ids[name_id] = fresh(name_id, 64)
    for old, new in ids.items():
        if not _replace_aligned(out, struct.pack('>Q', old), struct.pack('>Q', new)):
            raise ValueError(f'id {old:016x} not found')
    lo, hi = named[0][0], named[0][0] + named[0][2]
    for old, new in ((old_arena, new_arena), (name_id, ids[name_id])):
        a, b = f'0x{old:016x}'.encode(), f'0x{new:016x}'.encode()
        out[lo:hi] = bytes(out[lo:hi]).replace(a, b)
    return bytes(out), ids
