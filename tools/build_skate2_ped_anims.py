"""Give pedestrians Skate 2's animation bank (the bench sitting clips).

Skate 3 ships no sit points and its data/anim/PedestrianSkeletonPres.abin
(miscload.big, 2,193,472 bytes) is smaller than Skate 2's (anim.big, 2,565,776
bytes). The sit motion graph, plug-in and clip remaps are the same in both
games (Stand2Sit / SitIdleCyc / Sit2Stand -> NPC_/FEM_/BUM_/GRAN_SIT_*), so
New San Van peds claim benches, run the sit plug-in for its 18-60 s and never
play a sit clip.

The game loads the bank once at boot from miscload.big by its own archive
reader, so the output is a copy of the native miscload.big with that single
entry replaced by Skate 2's bank (RefPack literal stream; the entry keeps its
path hash and slot). Every other byte of the index and data is unchanged. The
sources are only read. The output directory must not exist; the completion
marker is written last.
"""
import argparse
import hashlib
import mmap
import struct
from pathlib import Path

from skate2_teleports import refpack_literal
from world_archive import entries

ENTRY = 'data/anim/PedestrianSkeletonPres.abin'
MARKER = 'PED_ANIMS_COMPLETE_V1'


def align(value, step):
    return (value + step - 1) // step * step


def bank(archive):
    with archive.open('rb') as f, mmap.mmap(f.fileno(), 0, access=mmap.ACCESS_READ) as raw:
        hits = [e for e in entries(raw) if e.name == ENTRY]
        if len(hits) != 1 or hits[0].expanded is not None:
            raise ValueError(f'{archive}: expected one uncompressed {ENTRY}')
        return bytes(raw[hits[0].offset:hits[0].offset + hits[0].size])


def patched(native, replacement, entry=ENTRY):
    """native: a miscload.big path or its bytes; entry: the one entry replaced (RefPack literal)."""
    data = bytearray(native if isinstance(native, (bytes, bytearray)) else native.read_bytes())
    if data[:4] != b'EB\0\3' or struct.unpack_from('>I', data, 8)[0] != 0x00100600:
        raise ValueError('native miscload.big is not a retail EB3 0x00100600 archive')
    if struct.unpack_from('>I', data, 0x1C)[0] != len(data):
        raise ValueError('native miscload.big size field does not match the file')
    count = struct.unpack_from('>I', data, 4)[0]
    index = [e for e in entries(bytes(data))]
    slots = [i for i, e in enumerate(index) if e.name == entry]
    if len(slots) != 1 or index[slots[0]].expanded is None:
        raise ValueError(f'native miscload.big: expected one compressed {entry}')
    slot = slots[0]
    block, high, length, hashed = struct.unpack_from('>4I', data, 48 + 16 * slot)
    if (block << 6) != index[slot].offset or high != index[slot].size:
        raise ValueError('native entry fields disagree with the parsed index')
    stream = refpack_literal(replacement)
    at = align(len(data), 64)
    data += bytes(at - len(data)) + stream
    data += bytes(align(len(data), 64) - len(data))
    struct.pack_into('>4I', data, 48 + 16 * slot, at >> 6, len(stream), len(replacement), hashed)
    struct.pack_into('>I', data, 0x1C, len(data))
    check = entries(bytes(data))
    if len(check) != count or [e.name for e in check] != [e.name for e in index]:
        raise ValueError('patched index does not round-trip')
    for old, new in zip(index, check):
        if old.name != entry and (old.offset, old.size, old.expanded) != (new.offset, new.size, new.expanded):
            raise ValueError(f'patched index moved {old.name}')
    return bytes(data)


def main():
    parser = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    parser.add_argument('skate2_anim', type=Path, help="Skate 2 data/big/anim.big")
    parser.add_argument('native_miscload', type=Path, help="Skate 3 data/big/miscload.big")
    parser.add_argument('output', type=Path)
    args = parser.parse_args()
    if args.output.exists():
        raise SystemExit(f'{args.output} already exists')
    replacement = bank(args.skate2_anim)
    out = patched(args.native_miscload, replacement)
    args.output.mkdir(parents=True)
    (args.output / 'miscload.big').write_bytes(out)
    (args.output / MARKER).write_text(
        f'{MARKER}\nsize {len(out)}\nnative {args.native_miscload.stat().st_size}\n'
        f'bank {len(replacement)} {hashlib.sha256(replacement).hexdigest()}\n', encoding='ascii')
    print(f'{args.output / "miscload.big"}: {len(out)} bytes ({ENTRY} -> Skate 2, {len(replacement)} bytes)')


if __name__ == '__main__':
    main()
