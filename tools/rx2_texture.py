#!/usr/bin/env python3
"""Skate 3 texture files (.rx2): format, and the skin normal-map re-encode.

The texture's fetch constant sits in section 0x000200E8 (+28: dword 0 tiled bit 31, pitch; dword 1 format in
bits 0-5: 18 DXT1, 20 DXT4/5; dword 2 width-1 / height-1); its texels are the resource block after the arena
(start = u32 at file 0x44), stored as Xenos tiled blocks with every 16-bit word byte-swapped.

character.default_skin's pixel shader reads its normal map as DXT5 'xGxR' (defaultcharacter ucode: tfetch2D
r0.yw from tf4, N.x = alpha * 2 - 1, N.y = green * 2 - 1, N.z rebuilt): the shared arm map armbiceptNormal
(1E6503E38818) is grey with X in alpha. A few marquee characters' arm maps are plain RGB tangent maps with alpha
~255 (jake_brown 06B903E38818, marc_johnson 073303E38818: DXT5; sammy, big_black, mike_prop, ray_barbee,
ai_skater_07: DXT1), so every normal leans fully along X: the shiny, patchy arms (user, rounds 376/379/384; the
emulated renderer shows them too). dxt5_rgb_to_skin_normal re-encodes a DXT5 RGB map in place, block by block
(tiling and mip layout unchanged): alpha = R (X), colour = grey G (Y).
"""
from __future__ import annotations

import struct

import numpy as np

from rx2_bones import sections

RASTER = 0x000200E8
DXT1, DXT5 = 18, 20


def texture_format(data: bytes):
    """(format, width, height) of a texture file."""
    s = [x for x in sections(data) if x[5] == RASTER]
    if len(s) != 1:
        raise ValueError(f'{len(s)} raster sections')
    w = struct.unpack_from('>6I', data, s[0][0] + 28)
    return w[1] & 0x3F, (w[2] & 0x1FFF) + 1, ((w[2] >> 13) & 0x1FFF) + 1


def _swap16(blocks):
    return blocks.reshape(len(blocks), -1, 2)[:, :, ::-1].reshape(len(blocks), -1)


def _colors(blocks):
    """(N, 8) little-endian DXT colour blocks (4-colour mode) -> (N, 16, 3) floats 0..1."""
    c0 = blocks[:, 0].astype(np.uint32) | (blocks[:, 1].astype(np.uint32) << 8)
    c1 = blocks[:, 2].astype(np.uint32) | (blocks[:, 3].astype(np.uint32) << 8)

    def rgb(c):
        r, g, b = (c >> 11) & 31, (c >> 5) & 63, c & 31
        return np.stack([(r * 255 // 31) / 255.0, (g * 255 // 63) / 255.0, (b * 255 // 31) / 255.0], -1)

    p0, p1 = rgb(c0), rgb(c1)
    pal = np.stack([p0, p1, (2 * p0 + p1) / 3, (p0 + 2 * p1) / 3], 1)
    bits = blocks[:, 4:8].astype(np.uint32)
    bits = bits[:, 0] | (bits[:, 1] << 8) | (bits[:, 2] << 16) | (bits[:, 3] << 24)
    idx = np.stack([(bits >> (2 * i)) & 3 for i in range(16)], 1).astype(np.int64)
    return np.take_along_axis(pal, idx[:, :, None].repeat(3, 2), 1)


def _alpha_block(values):
    """(N, 16) floats 0..1 -> (N, 8) DXT5 alpha blocks (8-level mode, a0 >= a1)."""
    v = np.clip(np.rint(values * 255), 0, 255).astype(np.int64)
    a0, a1 = v.max(1), v.min(1)
    pal = np.stack([a0, a1] + [((7 - k) * a0 + k * a1 + 3) // 7 for k in range(1, 7)], 1)
    idx = np.abs(v[:, :, None] - pal[:, None, :]).argmin(2)
    idx = np.where((a0 == a1)[:, None], 0, idx).astype(np.uint64)
    bits = np.zeros(len(v), dtype=np.uint64)
    for i in range(16):
        bits |= idx[:, i] << np.uint64(3 * i)
    out = np.zeros((len(v), 8), dtype=np.uint8)
    out[:, 0], out[:, 1] = a0, a1
    for k in range(6):
        out[:, 2 + k] = ((bits >> np.uint64(8 * k)) & np.uint64(0xFF)).astype(np.uint8)
    return out


def _grey_block(values):
    """(N, 16) floats 0..1 -> (N, 8) DXT colour blocks of greys (only green carries precision: 6 bits)."""
    g = np.clip(np.rint(values * 63), 0, 63).astype(np.int64)
    hi, lo = g.max(1), g.min(1)

    def pack(x):
        r5 = (x * 31 + 31) // 63
        return (r5 << 11) | (x << 5) | r5

    c0, c1 = pack(hi), pack(lo)
    e0, e1 = hi * 255 // 63, lo * 255 // 63
    pal = np.stack([e0, e1, (2 * e0 + e1) / 3, (e0 + 2 * e1) / 3], 1)
    target = values * 255
    idx = np.abs(target[:, :, None] - pal[:, None, :]).argmin(2)
    idx = np.where((hi == lo)[:, None], 0, idx).astype(np.uint32)
    bits = np.zeros(len(g), dtype=np.uint32)
    for i in range(16):
        bits |= idx[:, i] << np.uint32(2 * i)
    out = np.zeros((len(g), 8), dtype=np.uint8)
    out[:, 0], out[:, 1] = c0 & 0xFF, c0 >> 8
    out[:, 2], out[:, 3] = c1 & 0xFF, c1 >> 8
    for k in range(4):
        out[:, 4 + k] = (bits >> np.uint32(8 * k)) & 0xFF
    return out


SWIZZLE_RGBA = 0x688   # dword 3 bits 1-12: x, y, z, w sources, 3 bits each (xenos.h XE_GPU_MAKE_TEXTURE_SWIZZLE)
SWIZZLE_RGBR = 0x088   # w reads red


def swizzle(data: bytes) -> int:
    s = [x for x in sections(data) if x[5] == RASTER][0]
    return (struct.unpack_from('>I', data, s[0] + 28 + 12)[0] >> 1) & 0xFFF


def dxt1_rgb_to_skin_normal(data: bytes) -> bytes:
    """A DXT1 RGB tangent normal map read as the skin shader expects (round 384b: Sammy, Big Black, Mike): DXT1
    has no alpha to carry X, so the fetch constant's swizzle routes alpha to red (RGBA -> RGBR); texels and mips
    stay as they are. Both renderers apply the fetch swizzle (native: ComposeSrvSwizzle)."""
    fmt, _, _ = texture_format(data)
    if fmt != DXT1:
        raise ValueError(f'format {fmt}: the swizzle fix is for DXT1 maps')
    if swizzle(data) != SWIZZLE_RGBA:
        raise ValueError(f'unexpected fetch swizzle {swizzle(data):03X}')
    at = [x for x in sections(data) if x[5] == RASTER][0][0] + 28 + 12
    out = bytearray(data)
    word = struct.unpack_from('>I', data, at)[0]
    struct.pack_into('>I', out, at, (word & ~(0xFFF << 1)) | (SWIZZLE_RGBR << 1))
    return bytes(out)


def rgb_skin_normal(data: bytes) -> bool:
    """True for a normal map stored as plain RGB (DXT1, or DXT5 with alpha ~1: no X in alpha)."""
    fmt, _, _ = texture_format(data)
    if fmt == DXT1:
        return swizzle(data) == SWIZZLE_RGBA
    if fmt != DXT5:
        return False
    res = struct.unpack_from('>I', data, 0x44)[0]
    size = [s for s in sections(data) if s[5] == 0x00010031][0][2]
    blocks = _swap16(np.frombuffer(data, dtype=np.uint8)[res:res + size].reshape(-1, 16).copy())
    used = blocks[np.any(blocks != 0, axis=1)]
    return len(used) > 0 and float((used[:, 0].astype(float) + used[:, 1]).mean() / 510) > 0.9


def dxt5_rgb_to_skin_normal(data: bytes) -> bytes:
    """A DXT5 RGB tangent normal map re-encoded as the skin shader reads it (alpha = R, grey = G)."""
    fmt, _, _ = texture_format(data)
    if fmt != DXT5:
        raise ValueError(f'format {fmt}: only DXT5 maps re-encode in place')
    res = struct.unpack_from('>I', data, 0x44)[0]
    pixels = [s for s in sections(data) if s[5] == 0x00010031]
    if len(pixels) != 1 or pixels[0][0] != 0 or pixels[0][2] % 16 or res + pixels[0][2] > len(data):
        raise ValueError('unexpected texel resource')
    raw = np.frombuffer(data, dtype=np.uint8)[res:res + pixels[0][2]].reshape(-1, 16)
    le = _swap16(raw.copy())
    rgb = _colors(le[:, 8:])
    new = np.concatenate([_alpha_block(rgb[:, :, 0]), _grey_block(rgb[:, :, 1])], 1)
    out = bytearray(data)
    out[res:res + pixels[0][2]] = _swap16(new).tobytes()
    return bytes(out)
