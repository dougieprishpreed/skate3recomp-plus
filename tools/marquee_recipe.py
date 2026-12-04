#!/usr/bin/env python3
"""Skate 3 marquee character recipes (data/content/recipe/marquee/<name>.recipe, decoded chunkref payload).

Layout (all 83 retail marquee recipes parse to their last byte; see tools/test_extra_skaters.py):
  u32 7, string name (u32 length + bytes), u32 0, u32 15, u32 0, u32 comp count, comps,
  then zero padding of 4 - (end % 4) bytes and a u32 holding the padded length.
  comp: string name ("Arm", "Equipment", ...), u32 model count, models:
    u64 model id, u32 lod count, lods: u8 index, u64 lod id, u64 arena id (the model file
    data/content/marquee/model/<recipe>/<comp>/0x<arena id>.rx2), u32 instance count, instances:
    u32 variant count, variants: u64 material id, u32 texture count, (string channel, u64 texture id)...
Strings are big-endian length-prefixed, unterminated and unpadded.
"""
from __future__ import annotations

import struct
from dataclasses import dataclass


@dataclass
class Comp:
    name: str
    raw: bytes            # the comp's bytes as stored
    arenas: list          # model file ids (u64) its lods name
    textures: list = None  # texture ids (u64) its materials name, in order (duplicates kept)


@dataclass
class Recipe:
    version: int
    name: str
    fields: tuple         # the three u32 after the name
    comps: list


class _Reader:
    def __init__(self, data):
        self.data, self.at = data, 0

    def take(self, fmt):
        value = struct.unpack_from(fmt, self.data, self.at)
        self.at += struct.calcsize(fmt)
        return value[0]

    def string(self):
        n = self.take('>I')
        if self.at + n > len(self.data):
            raise ValueError('recipe string past the end')
        value = self.data[self.at:self.at + n].decode('latin1')
        self.at += n
        return value


def parse(data: bytes, strict: bool = True) -> Recipe:
    """strict=False accepts a stale padding/trailer (tools/build_skate2_livingworld.py renames recipes in place,
    'nsv_s2_' + name, without updating them; the game does not read them): zero bytes, then a u32."""
    r = _Reader(data)
    version, name = r.take('>I'), r.string()
    fields = (r.take('>I'), r.take('>I'), r.take('>I'))
    comps = []
    for _ in range(r.take('>I')):
        start = r.at
        comp, arenas, textures = r.string(), [], []
        for _ in range(r.take('>I')):
            r.take('>Q')
            for _ in range(r.take('>I')):
                r.take('>B')
                r.take('>Q')
                arenas.append(r.take('>Q'))
                for _ in range(r.take('>I')):
                    for _ in range(r.take('>I')):
                        r.take('>Q')
                        for _ in range(r.take('>I')):
                            r.string()
                            textures.append(r.take('>Q'))
        comps.append(Comp(comp, data[start:r.at], arenas, textures))
    pad = 4 - r.at % 4
    if not strict:
        if len(data) < r.at + 4 or any(data[r.at:len(data) - 4]):
            raise ValueError('recipe trailer does not match')
        return Recipe(version, name, fields, comps)
    if data[r.at:r.at + pad] != bytes(pad) or len(data) != r.at + pad + 4 or \
            struct.unpack_from('>I', data, r.at + pad)[0] != r.at + pad:
        raise ValueError('recipe trailer does not match')
    return Recipe(version, name, fields, comps)


def build(recipe: Recipe) -> bytes:
    name = recipe.name.encode('latin1')
    out = bytearray(struct.pack('>II', recipe.version, len(name)) + name + struct.pack('>3I', *recipe.fields))
    out += struct.pack('>I', len(recipe.comps))
    for comp in recipe.comps:
        out += comp.raw
    out += bytes(4 - len(out) % 4)
    out += struct.pack('>I', len(out))
    return bytes(out)


def reid_comp(comp: Comp, model_id, lod_ids: dict, arena_ids: dict) -> Comp:
    """The comp with its model ids replaced by model_id(old), each LOD id by lod_ids[old] and each arena id by
    arena_ids[old] (retail *_prop copies: same comp with fresh ids, same materials and textures)."""
    out = bytearray(comp.raw)
    r = _Reader(comp.raw)
    r.string()
    arenas = []
    for _ in range(r.take('>I')):
        struct.pack_into('>Q', out, r.at, model_id(r.take('>Q')))
        for _ in range(r.take('>I')):
            r.take('>B')
            struct.pack_into('>Q', out, r.at, lod_ids[r.take('>Q')])
            new = arena_ids[r.take('>Q')]
            struct.pack_into('>Q', out, r.at - 8, new)
            arenas.append(new)
            for _ in range(r.take('>I')):
                for _ in range(r.take('>I')):
                    r.take('>Q')
                    for _ in range(r.take('>I')):
                        r.string()
                        r.take('>Q')
    return Comp(comp.name, bytes(out), arenas, comp.textures)


def retexture_comp(comp: Comp, texture_ids: dict) -> Comp:
    """The comp with each texture id in texture_ids replaced (every material variant)."""
    out = bytearray(comp.raw)
    r = _Reader(comp.raw)
    r.string()
    textures = []
    for _ in range(r.take('>I')):
        r.take('>Q')
        for _ in range(r.take('>I')):
            r.take('>B')
            r.take('>Q')
            r.take('>Q')
            for _ in range(r.take('>I')):
                for _ in range(r.take('>I')):
                    r.take('>Q')
                    for _ in range(r.take('>I')):
                        r.string()
                        old = r.take('>Q')
                        new = texture_ids.get(old, old)
                        struct.pack_into('>Q', out, r.at - 8, new)
                        textures.append(new)
    return Comp(comp.name, bytes(out), comp.arenas, textures)


def channels(comp: Comp):
    """[(channel name, texture id)] of every material variant of a comp, in order."""
    r = _Reader(comp.raw)
    r.string()
    out = []
    for _ in range(r.take('>I')):
        r.take('>Q')
        for _ in range(r.take('>I')):
            r.take('>B')
            r.take('>Q')
            r.take('>Q')
            for _ in range(r.take('>I')):
                for _ in range(r.take('>I')):
                    r.take('>Q')
                    for _ in range(r.take('>I')):
                        out.append((r.string(), r.take('>Q')))
    return out


def lod_ids(comp: Comp):
    """[(lod id, arena id)] of a comp."""
    r = _Reader(comp.raw)
    r.string()
    out = []
    for _ in range(r.take('>I')):
        r.take('>Q')
        for _ in range(r.take('>I')):
            r.take('>B')
            out.append((r.take('>Q'), r.take('>Q')))
            for _ in range(r.take('>I')):
                for _ in range(r.take('>I')):
                    r.take('>Q')
                    for _ in range(r.take('>I')):
                        r.string()
                        r.take('>Q')
    return out


def derive(data: bytes, name: str, drop, strict: bool = True) -> Recipe:
    """A copy of a recipe under another name without the comps named in drop."""
    recipe = parse(data, strict)
    missing = set(drop) - {c.name for c in recipe.comps}
    if missing:
        raise ValueError(f'{recipe.name} has no comp {sorted(missing)}')
    return Recipe(recipe.version, name, recipe.fields, [c for c in recipe.comps if c.name not in drop])
