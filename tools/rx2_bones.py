#!/usr/bin/env python3
"""Bone tables of Skate 3 skinned model files (.rx2: RenderWare 4 arenas, '\\x89RW4xb2', big-endian).

A model file names its own bones; the game matches those names (case-insensitively) to the bones of the
skeleton it is drawn with. Bones whose names the skeleton lacks are left without a pose, so their vertices
stretch towards the origin (round 382: livingworld peds drawn with the marquee skater rig).

Arena layout used here:
  0x20 u32 section count, 0x30 u32 section dictionary offset; dictionary entries 0x18 bytes:
  u32 offset, u32 ?, u32 size, u32 ?, u32 alignment, u32 type.
  type 0x00EB0001 (the skinned model):
    +0x20 u32 inverse bind matrices offset (count x 4x4 floats, row vectors, translation in the last row)
    +0x24 u32 offset of a two-word block (7, 0)
    +0x28 u32 bone name offsets (count x u32, each from the section start)
    +0x2C u32 bone name strings (NUL-terminated, packed)
    +0x30 u16 palette size, u16 1, u16 bone count, u16 1
  type 0x00EB0023 (a mesh): +0x48 u32 palette size, +0x4C u32 palette offset: u16 model bone index per
    palette slot (the vertex blend indices name palette slots).
"""
from __future__ import annotations

import struct

MODEL = 0x00EB0001
MESH = 0x00EB0023
INDEX_BUFFER = 0x000200EB
BLOB = 0x00010031
MATRIX = 64


class NoRoom(ValueError):
    """The renamed bone names are longer than the string table and its padding."""


def sections(data: bytes):
    count, table = struct.unpack_from('>I', data, 0x20)[0], struct.unpack_from('>I', data, 0x30)[0]
    return [struct.unpack_from('>6I', data, table + 0x18 * i) for i in range(count)]


def _model(data: bytes):
    hits = [s for s in sections(data) if s[5] == MODEL]
    if len(hits) != 1:
        raise ValueError(f'{len(hits)} skinned model sections')
    base, size = hits[0][0], hits[0][2]
    matrices, _, name_offsets, strings = struct.unpack_from('>4I', data, base + 0x20)
    used, _, count, _ = struct.unpack_from('>4H', data, base + 0x30)
    if matrices + MATRIX * count > name_offsets or name_offsets + 4 * count > strings or strings > size:
        raise ValueError('skinned model tables overlap')
    names = []
    for i in range(count):
        at = base + struct.unpack_from('>I', data, base + name_offsets + 4 * i)[0]
        names.append(data[at:data.index(0, at)].decode('latin1'))
    return base, size, matrices, name_offsets, strings, count, names


def bones(data: bytes):
    """[(name, 64-byte inverse bind matrix)] of a model file, in model order."""
    base, _, matrices, _, _, _, names = _model(data)
    return [(n, data[base + matrices + MATRIX * i:base + matrices + MATRIX * (i + 1)]) for i, n in enumerate(names)]


def palettes(data: bytes):
    out = []
    for s in sections(data):
        if s[5] == MESH:
            n, at = struct.unpack_from('>2I', data, s[0] + 0x48)
            out.append(list(struct.unpack_from(f'>{n}H', data, s[0] + at)))
    return out


def vertex_positions(data: bytes):
    """Bind-pose vertex positions (N, 3) in metres of the model's first vertex buffer, or None when the decode
    does not reproduce the model's bounding box (+0x00 min, +0x10 max of the 00EB0001 section). Positions are
    SHORT4N at vertex offset 0: metres = value * 2, y + 0.8 (every ped and marquee Feet file checks out)."""
    import numpy as np
    secs = sections(data)
    model = [s for s in secs if s[5] == MODEL]
    decl = [s for s in secs if s[5] == 0x000200E9]
    blobs = [s for s in secs if s[5] == 0x00010031]
    if len(model) != 1 or not decl or not blobs:
        return None
    n = struct.unpack_from('>H', data, decl[0][0] + 8)[0]
    elements = [struct.unpack_from('>IIHH', data, decl[0][0] + 0x10 + 16 * i) for i in range(n)]
    if elements[0][:3] != (0, 0x001A215A, 0):
        return None
    stride = elements[-1][0] + 4
    res = struct.unpack_from('>I', data, 0x44)[0]
    vb = blobs[0]
    count = vb[2] // stride
    raw = np.frombuffer(data, dtype='>i2', count=count * stride // 2, offset=res + vb[0]).reshape(count, stride // 2)
    p = raw[:, :3].astype(float) / 32767 * 2
    p[:, 1] += 0.8
    lo = np.array(struct.unpack_from('>3f', data, model[0][0]))
    hi = np.array(struct.unpack_from('>3f', data, model[0][0] + 16))
    if not (np.allclose(p.min(0), lo, atol=0.002) and np.allclose(p.max(0), hi, atol=0.002)):
        return None
    return p


def sole_level(data: bytes):
    """Bind-pose height (m) of the shoe soles: the median, over 2 cm slices heel to toe of each foot (|x| > 3 cm,
    y < 3 cm), of the slice's lowest vertex. None without feet or a trusted decode."""
    import numpy as np
    p = vertex_positions(data)
    if p is None:
        return None
    levels = []
    for side in (1, -1):
        foot = p[(p[:, 0] * side > 0.03) & (p[:, 1] < 0.03)]
        for z in np.arange(-0.12, 0.24, 0.02):
            s = foot[(foot[:, 2] >= z) & (foot[:, 2] < z + 0.02)]
            if len(s):
                levels.append(s[:, 1].min())
    return float(np.median(levels)) if len(levels) >= 6 else None


def lower_bones(data: bytes, names, dy: float) -> bytes:
    """The model with the vertices of the named bones (lower-case) moved down dy metres in bind space: each
    inverse bind matrix M (row vectors) becomes T(0, -dy, 0) M, i.e. its translation row M[3] - dy * M[1]."""
    base, _, matrices, _, _, _, names_in = _model(data)
    out = bytearray(data)
    hit = 0
    for i, n in enumerate(names_in):
        if n.lower() in names:
            at = base + matrices + MATRIX * i
            m = list(struct.unpack_from('>16f', data, at))
            for c in range(4):
                m[12 + c] -= dy * m[4 + c]
            struct.pack_into('>16f', out, at, *m)
            hit += 1
    if hit != len(names):
        raise ValueError(f'{hit} of {len(names)} bones found')
    return bytes(out)


def remap(data: bytes, targets: dict, rig: dict) -> bytes:
    """The model with each bone whose lower-case name is a key of targets renamed to targets[key].

    A renamed bone that meets a bone of the same name merges into it (palette slots move to the kept bone, which
    keeps its own matrix); otherwise it takes rig[target.lower()] as its inverse bind matrix. The tables keep their
    offsets: the bone count shrinks, and the freed matrix, name offset and string bytes are zeroed."""
    base, size, matrices, name_offsets, strings, count, names = _model(data)
    own = {n.lower(): data[base + matrices + MATRIX * i:base + matrices + MATRIX * (i + 1)]
           for i, n in enumerate(names)}
    final, where, moved = [], {}, []
    for i, name in enumerate(names):
        renamed = name.lower() in targets
        target = targets[name.lower()] if renamed else name
        key = target.lower()
        if key not in where:
            if not renamed:
                matrix = own[key]
            elif key in own and key not in targets:
                matrix = own[key]
            elif key in rig:
                matrix = rig[key]
            else:
                raise ValueError(f'no inverse bind matrix for {target}')
            where[key] = len(final)
            final.append((target, matrix))
        moved.append(where[key])
    if [n for n, _ in final] == names:
        return data
    text = b''.join(n.encode('latin1') + b'\0' for n, _ in final)
    old_text = sum(len(n) + 1 for n in names)
    # The strings may grow into the zero padding before the next table (+0x38 / +0x3C offsets, or the section end).
    limit = min([o for o in struct.unpack_from('>2I', data, base + 0x38) if o > strings] + [size])
    if any(data[base + strings + old_text:base + limit]):
        raise ValueError('bytes after the bone names are not padding')
    if len(text) > limit - strings:
        raise NoRoom(f'renamed bone names need {len(text)} bytes, the string table has {limit - strings}')
    old_text = max(old_text, len(text))
    out = bytearray(data)
    m0 = base + matrices
    out[m0:m0 + MATRIX * count] = b''.join(m for _, m in final) + bytes(MATRIX * (count - len(final)))
    at, offsets = strings, []
    for n, _ in final:
        offsets.append(at)
        at += len(n) + 1
    o0 = base + name_offsets
    out[o0:o0 + 4 * count] = struct.pack(f'>{len(final)}I', *offsets) + bytes(4 * (count - len(final)))
    s0 = base + strings
    out[s0:s0 + old_text] = text + bytes(old_text - len(text))
    struct.pack_into('>H', out, base + 0x34, len(final))
    for s in sections(data):
        if s[5] == MESH:
            n, at = struct.unpack_from('>2I', data, s[0] + 0x48)
            slots = struct.unpack_from(f'>{n}H', data, s[0] + at)
            if any(p >= count for p in slots):
                raise ValueError('palette names a bone past the model')
            struct.pack_into(f'>{n}H', out, s[0] + at, *(moved[p] for p in slots))
    return bytes(out)


def index_blobs(data: bytes):
    """[(file offset, byte size)] of the model's index data. An index buffer object (type 0x000200EB) holds at
    +0x18 the dictionary index of its blob (type 0x00010031, whose offset counts from the resource block: header
    0x44 = main block size), +0x1C the byte size (the indices padded to 16 bytes), +0x20 the index count (16- or
    32-bit indices)."""
    secs = sections(data)
    res = struct.unpack_from('>I', data, 0x44)[0]
    out = []
    for s in secs:
        if s[5] != INDEX_BUFFER:
            continue
        blob, size, count = struct.unpack_from('>3I', data, s[0] + 0x18)
        if blob >= len(secs) or secs[blob][5] != BLOB or secs[blob][2] != size or \
                not any(0 <= size - width * count < 16 for width in (2, 4)):
            raise ValueError(f'index buffer at 0x{s[0]:x} does not name a matching blob')
        at = res + secs[blob][0]
        if at + size > len(data):
            raise ValueError(f'index buffer at 0x{s[0]:x} runs past the file')
        out.append((at, size))
    return out


def zero_indices(data: bytes) -> bytes:
    """The model with every index zeroed: each triangle is degenerate (all three corners vertex 0), so the model
    draws nothing while its bone table, inverse binds and palettes stay as they were."""
    blobs = index_blobs(data)
    if not blobs:
        raise ValueError('no index buffer')
    out = bytearray(data)
    for at, size in blobs:
        out[at:at + size] = bytes(size)
    return bytes(out)
