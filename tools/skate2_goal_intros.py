#!/usr/bin/env python3
"""Skate 2 Own the Spot intro cutscenes (NIS) for the New San Van goals package.

Skate 2 and Skate 3 share the cutscene system (ICE). Evidence (HANDOFF round 266):

* data/scene/scene_NNN.bin is the scene table: 'scen', version 1, scene count,
  asset count, then 0x68-byte scene records (u32 id, u8 type, floats, u16 asset
  count, u16 first asset, 64-byte name) and 0xB4-byte asset records.
* data/scene/ice_NNN.bin is the ICE database (little endian): a root
  (0x80000000, size) holding one block per scene type (0x80000000 | type,
  size), each a run of self-contained scene objects (1, size, id, ...). Block
  0x80000002 is shared data; it is byte-identical in both games.
* Skate 3 loads only the highest-numbered scene_* and ice_* file (sub_82823898
  scans data\\scene\\scene_* and keeps the largest number). Every retail DLC
  therefore ships a complete superset (Maloof 002, Danny Way 003, Creator 005,
  Play 006).
* A Skate 3 Own the Spot names its intro in its local data:
  IntroPresentationEvents = [{5, '<scene name>', ''}]. Skate 2 goals carry the
  same event with the Skate 2 scene name (ownspot_f_1a_..._intro).
* Cutscene audio references are (0x80, big-endian line id) pairs. Speech adds
  the speaker (Reda = 40), post-produced effects use speaker 99. DLC audio is
  registered with an aud_bigfiles record (folder, resident archive of .snr
  headers, slot); the .sns streams lie loose in that folder (Maloof slot 5,
  Danny Way 4 and 6).
* Subtitles: sub_82481FE8 builds SPEECH_SCRIPTED_ + upper-case file name
  without extension and looks that label up.

This module merges selected Skate 2 scenes into a copy of Skate 3's newest
scene table and ICE database, without changing any existing record or object
(the result is the original bytes plus appended data), and writes resident
archives in the retail layout. Nothing here reads or writes game folders.
"""
from __future__ import annotations

import re
import struct
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import build_nsv_dlc as dlc                      # noqa: E402  path_hash, align conventions
from inspect_sfil import unpack                  # noqa: E402  RefPack

SCENE_MAGIC = b'scen'
SCENE_RECORD = 0x68
SCENE_ASSET = 0xB4
SCENE_NAME_AT, SCENE_NAME_SIZE = 0x28, 0x40
SPOT_INTRO, SPOT_OUTRO = 12, 13                  # scene types (string table at 0x821987B8)
ROOT = 0x80000000
SHARED_BLOCK = 0x80000002
SPOT_BLOCK = 0x8000000C
SNR_SIZE = 8


def align(n, a):
    return (n + a - 1) & ~(a - 1)


# ---- scene table --------------------------------------------------------------------------
def read_scene_table(data: bytes):
    """([scene record bytes], [asset record bytes]) of a scene_NNN.bin, validated."""
    magic, version, scenes, assets = struct.unpack_from('>4sIII', data, 0)
    if magic != SCENE_MAGIC or version != 1:
        raise ValueError('not a scene table')
    end = 0x10 + scenes * SCENE_RECORD
    if end + assets * SCENE_ASSET != len(data):
        raise ValueError(f'scene table size {len(data)} != {end}+{assets}*{SCENE_ASSET}')
    records = [data[0x10 + i * SCENE_RECORD:0x10 + (i + 1) * SCENE_RECORD] for i in range(scenes)]
    asset_records = [data[end + i * SCENE_ASSET:end + (i + 1) * SCENE_ASSET] for i in range(assets)]
    for r in records:
        count, first = struct.unpack_from('>HH', r, 0x24)
        if count and first + count > assets:
            raise ValueError(f'{scene_name(r)}: asset range outside the table')
    return records, asset_records


def write_scene_table(records, asset_records) -> bytes:
    return (struct.pack('>4sIII', SCENE_MAGIC, 1, len(records), len(asset_records)) +
            b''.join(records) + b''.join(asset_records))


def scene_name(record: bytes) -> str:
    return record[SCENE_NAME_AT:SCENE_NAME_AT + SCENE_NAME_SIZE].split(b'\0', 1)[0].decode('ascii')


def scene_id(record: bytes) -> int:
    return struct.unpack_from('>I', record, 0)[0]


def scene_type(record: bytes) -> int:
    return record[4]


def asset_strings(asset: bytes):
    return [m.decode('ascii') for m in re.findall(rb'[\x20-\x7e]{3,}', asset)]


# ---- ICE database ----------------------------------------------------------------------------
def read_ice(data: bytes):
    """[[block type, [object bytes incl. its 8-byte header]]], validated."""
    kind, size = struct.unpack_from('<II', data, 0)
    if kind != ROOT or size + 8 != len(data):
        raise ValueError('not an ICE database')
    blocks, at = [], 8
    while at < len(data):
        kind, size = struct.unpack_from('<II', data, at)
        if not kind & ROOT or at + 8 + size > len(data):
            raise ValueError(f'bad ICE block at {at:#x}')
        payload, objects, o = data[at + 8:at + 8 + size], [], 0
        while o < len(payload):
            one, osize = struct.unpack_from('<II', payload, o)
            if one != 1 or o + 8 + osize > len(payload) or osize < 4:
                raise ValueError(f'bad ICE object in block {kind:#x} at {o:#x}')
            objects.append(payload[o:o + 8 + osize])
            o += 8 + osize
        blocks.append([kind, objects])
        at += 8 + size
    return blocks


def write_ice(blocks) -> bytes:
    body = b''.join(struct.pack('<II', kind, sum(map(len, objects))) + b''.join(objects)
                    for kind, objects in blocks)
    return struct.pack('<II', ROOT, len(body)) + body


def object_id(obj: bytes) -> int:
    return struct.unpack_from('<I', obj, 8)[0]


def file_stamp(blocks) -> int:
    """The export stamp every object of one ICE file carries at +20 (base and Skate 2: 0x12FBEC,
    Play DLC 006: 0x18FBB4). A DLC rebuild re-stamps every object, nothing else changes."""
    stamps = {struct.unpack_from('<I', o, 20)[0] for _, objs in blocks for o in objs}
    if len(stamps) != 1:
        raise ValueError(f'ICE objects carry {len(stamps)} export stamps')
    return stamps.pop()


def restamp(obj: bytes, old: int, new: int) -> bytes:
    """Object with its header stamps (+16 when equal to the stamp, +20) moved to another file's stamp."""
    out = bytearray(obj)
    if struct.unpack_from('<I', out, 16)[0] == old:
        struct.pack_into('<I', out, 16, new)
    struct.pack_into('<I', out, 20, new)
    return bytes(out)


def audio_lines(obj: bytes):
    """[(line, speaker byte or None)] the object references, each distinct pair once.

    A line channel is a key mask word (bits in its top byte only, one per key that sets it), one
    big-endian line id per set bit, then for speech one speaker byte per set bit, padded to whole
    words (Reda: 28 00 00 00). Post-produced effects (speaker 99 files) carry no speaker bytes.
    Most scenes set their lines at key 0 (mask 0x80000000); a few at two later keys (0x60000000:
    besttrick_m_7a_02_monster_park_1, 60000000 0000138A 0000138A 23230000, the announcer's
    35_5002_7a_02_rd1 - user, log 414: Monster Open's intro had no voice; photo_in_m_2a_02)."""
    out = []
    for at in range(0, len(obj) - 4, 4):
        mask = struct.unpack_from('>I', obj, at)[0]
        if mask == 0 or mask & 0x00FFFFFF:
            continue
        n = bin(mask >> 24).count('1')
        if at + 4 + 4 * n > len(obj):
            continue
        lines = struct.unpack_from(f'>{n}I', obj, at + 4)
        if not all(1000 <= line <= 0xFFFF for line in lines):
            continue
        raw = obj[at + 4 + 4 * n:at + 4 + 4 * n + 4 * ((n + 3) // 4)]
        speech = len(raw) == 4 * ((n + 3) // 4) and all(0 < b < 0x80 for b in raw[:n]) and not any(raw[n:])
        for k, line in enumerate(lines):
            pair = (line, raw[k] if speech else None)
            if pair not in out:
                out.append(pair)
    return out


# ---- retail compression variant --------------------------------------------------------------
def decode_payload(raw: bytes) -> bytes:
    """Raw, RefPack or either 'chunkref' layout (world_archive reads only the chunk-table one)."""
    if raw[:8] != b'chunkref':
        return unpack(raw) if raw[:2] == b'\x10\xfb' else raw
    count = struct.unpack_from('>I', raw, 20)[0]
    table = [struct.unpack_from('>4I', raw, 32 + 16 * i) for i in range(count)]
    data_at = 32 + 16 * count
    if count > 1 and all(c == 2 for *_, c in table) and \
            data_at + sum(s for _, _, s, _ in table) == len(raw) and raw[data_at:data_at + 2] == b'\x10\xfb':
        from world_archive import decode_archive_payload
        return decode_archive_payload(raw)
    return decode_chunkref(raw)


def decode_chunkref(raw: bytes) -> bytes:
    """Skate 3 scene.big 'chunkref' v2 with per-chunk headers.

    Layout: 'chunkref', version 2, expanded size, block size, chunk count,
    alignment 16, 0; then per chunk (stored size, codec) directly before its data,
    which starts on a 16-byte boundary after the previous chunk. Codec 2 is a
    RefPack stream, codec 4 a stored (uncompressed) block.
    """
    if raw[:8] != b'chunkref':
        return unpack(raw) if raw[:2] == b'\x10\xfb' else raw
    version, expanded, block, count, alignment, zero = struct.unpack_from('>6I', raw, 8)
    if version != 2 or alignment != 16 or zero:
        raise ValueError('unsupported chunkref header')
    out, cursor = bytearray(), 32
    for i in range(count):
        data_at = align(cursor + 8, alignment)
        stored, codec = struct.unpack_from('>II', raw, data_at - 8)
        if data_at + stored > len(raw):
            raise ValueError(f'chunk {i}: outside the payload')
        if codec == 2 and raw[data_at:data_at + 2] == b'\x10\xfb':
            out += unpack(raw[data_at:data_at + stored])
        elif codec == 4 and stored <= block:
            out += raw[data_at:data_at + stored]
        else:
            raise ValueError(f'chunk {i}: unsupported codec {codec}')
        cursor = data_at + stored
    if cursor != len(raw) or len(out) != expanded:
        raise ValueError(f'chunkref expanded {len(out)} != {expanded}')
    return bytes(out)


# ---- merge ---------------------------------------------------------------------------------------
ASSET_KIND_AT, ASSET_KIND_SIZE = 0x20, 0x10     # asset record: character 0x00, kind 0x20 ('marquee',
ASSET_PATH_AT, ASSET_PATH_SIZE = 0x30, 0x40     # 'livingworld', 'vehicle', 'dynamic'), file path 0x30,
                                                # clip name 0x70 (nul padded)
RENAMED_PREFIX = 'nsv_'
# A female skater's cutscene loader rewrites the player's animation file name (XEX strings at
# 0x82198A98..0x82198AD8, next to 'current_player'): '_Player', '_player', '_Male', '_male' ->
# '_Female' (log 367: the film intro asked for 14b_ProChall_Female1.abin). Skate 3 ships a
# _Female1 next to every _Male1; Skate 2 had no female skater, so its player animation is shipped
# under the female name too.
PLAYER_ACTOR = 'current_player'
FEMALE_FROM = ('_Player', '_player', '_Male', '_male')
FEMALE_TO = '_Female'


SCENE_LENGTH_AT = 0x20          # scene record: length in seconds (big-endian float; +0x1C holds -1.0)
ICE_LENGTH_AT = 0x1C            # ICE object header: the same length (little-endian float)


def snr_seconds(header: bytes) -> float:
    """A cutscene line's length from its 8-byte .snr header (sample rate low 16 bits of word 0, sample
    count low 30 bits of word 1): 99_5088_OTS_ROCKGAP_GH1 = 7.01 s, the 7.0 s Rock the Gap scene."""
    w0, w1 = struct.unpack_from('>II', header, 0)
    return (w1 & 0x3FFFFFFF) / max(1, w0 & 0xFFFF)


def scene_length(scene: bytes, sid: int) -> float:
    records, _ = read_scene_table(scene)
    r = next(r for r in records if scene_id(r) == sid)
    return struct.unpack_from('>f', r, SCENE_LENGTH_AT)[0]


def set_scene_lengths(scene: bytes, ice: bytes, lengths: dict):
    """(scene, ice) with each scene id's length (seconds) set in its record and its ICE object."""
    records, assets = read_scene_table(scene)
    out = []
    for r in records:
        if scene_id(r) in lengths:
            r = bytearray(r)
            struct.pack_into('>f', r, SCENE_LENGTH_AT, lengths[scene_id(r)])
            r = bytes(r)
        out.append(r)
    blocks = []
    for kind, objs in read_ice(ice):
        new = []
        for o in objs:
            if object_id(o) in lengths:
                o = bytearray(o)
                struct.pack_into('<f', o, ICE_LENGTH_AT, lengths[object_id(o)])
                o = bytes(o)
            new.append(o)
        blocks.append((kind, new))
    return write_scene_table(out, assets), write_ice(blocks)


def scene_name_id(name: str) -> int:
    """A scene's id is a hash of its name: 33 * h + byte from 0xFFFFFFFF, case-sensitive (all 560
    Skate 3 scenes of Play 006 and every Skate 2 scene). The cutscene player turns a goal's intro name
    into this id and looks the id up (sub_82823A80 keys the table by id); an unknown id plays
    TestFlythrough1 (log 367: the renamed photo intro under a CRC-32 id)."""
    value = 0xFFFFFFFF
    for byte in name.encode('ascii'):
        value = (value * 33 + byte) & 0xFFFFFFFF
    return value


def female_path(path: str):
    """The animation path a female skater's loader asks for instead of path, or None."""
    for token in FEMALE_FROM:
        if token in path:
            return path.replace(token, FEMALE_TO, 1)
    return None


def asset_field(asset: bytes, at: int, size: int) -> str:
    return asset[at:at + size].split(b'\0', 1)[0].decode('ascii')


def set_asset_field(asset: bytes, at: int, size: int, value: str) -> bytes:
    if len(value) >= size:
        raise ValueError(f'{value}: longer than the asset record field at {at:#x}')
    out = bytearray(asset)
    out[at:at + size] = value.encode('ascii').ljust(size, b'\0')
    return bytes(out)


def rename_asset_path(asset: bytes):
    """(asset with its animation file renamed to RENAMED_PREFIX + file name, old path, new path)."""
    old = asset_field(asset, ASSET_PATH_AT, ASSET_PATH_SIZE)
    if not (old.startswith('scene/anim/') and old.endswith('.abin')):
        return asset, None, None
    folder, file = old.rsplit('/', 1)
    new = f'{folder}/{RENAMED_PREFIX}{file}'
    return set_asset_field(asset, ASSET_PATH_AT, ASSET_PATH_SIZE, new), old, new


ACTOR_KINDS = ('vehicle', 'livingworld', 'marquee', 'dynamic')   # data/content/recipe/<kind>/<name>.recipe


def port_asset(asset: bytes, recipes=None):
    """A Skate 2 scene asset in Skate 3's terms: (asset, {new anim path: Skate 2 path}, notes).

    * Animation files move to nsv_<file>: Skate 3's scene.big is searched first and holds
      same-named files (its own 04_ProChall_Female1, 64-byte stubs of Skate 2 scenes); a female
      skater's file name is shipped as well.
    * recipes ({'<kind>/<name>'} of Skate 3, lower case): an actor whose recipe Skate 3 keeps under
      another kind is retyped to it. Skate 2 typed its cutscene cars 'livingworld' (minivan_01,
      hatchback_01) where Skate 3 has vehicle/<name> (log 367: the livingworld recipe did not exist),
      and one photo intro casts male_securityguard_1 as 'marquee' (Skate 3: livingworld only)."""
    sources, notes = {}, []
    asset, old, new = rename_asset_path(asset)
    path = asset_field(asset, ASSET_PATH_AT, ASSET_PATH_SIZE)
    if not old and path.endswith('.abin'):
        # An animation outside scene/anim/ (11a_ProChallenge_Navarette's Reda: a file Skate 2 never
        # shipped at any path): kept as Skate 2 ships it; build_intros refuses one Skate 2 does have.
        notes.append(f'{asset_field(asset, 0, ASSET_KIND_AT)}: animation {path} outside scene/anim/, kept')
    if old:
        sources[new] = old
        if asset_field(asset, 0, ASSET_KIND_AT) == PLAYER_ACTOR:
            female = female_path(new)
            if female and female != new:
                sources[female] = old
    character = asset_field(asset, 0, ASSET_KIND_AT)
    kind = asset_field(asset, ASSET_KIND_AT, ASSET_KIND_SIZE)
    if recipes is not None and character != PLAYER_ACTOR and f'{kind}/{character}'.lower() not in recipes:
        other = next((k for k in ACTOR_KINDS if f'{k}/{character}'.lower() in recipes), None)
        if other:
            asset = set_asset_field(asset, ASSET_KIND_AT, ASSET_KIND_SIZE, other)
            notes.append(f'{character}: {kind} -> {other}')
        else:
            notes.append(f'{character} ({kind}): no Skate 3 recipe')
    return asset, sources, notes


# Scene classes Skate 3 ships no scene of, merged as a class it plays: {Skate 2 ICE block: (block, scene
# type)}. GoTo (type 26, block 0x80000016; Slappy's follow-the-leader fly-by goto_m_1b_01_goto_school):
# Skate 3 still registers the block at load (handlers 0x829029CC-0x82903410, 0x88 apart, as Skate 2's
# 0x8284BD2C-0x8284C774), but played there (log 404) the camera tracks read keys through a data pointer
# that is not set (different every run: 953DC827, 9E624FC3) and the camera jumped hundreds of metres a
# frame. Every scene class shares one object layout (length at +28, channel-group counts from +36); the
# GoTo objects use the same four groups as the ProChallengeIntro objects (block 0x8000000E, type 15) that
# Skate 3 plays with Skate 2's pro challenge intros.
RETYPE_BLOCKS = {0x80000016: (0x8000000E, 15)}


# ICE camera channels. Every scene class shares one object layout: the evaluator's object pointer is the
# file object + 16 (sub_828EECC8 r4); +20 holds 37 slots of two little-endian halfwords (h0 = key count,
# h1 = value count), then from +168 the slots' key times (sum of max(h0 - 2, 0), then of max(h0 - 1, 0)
# halfwords), then, 4-byte aligned, one bit-packed block per channel in the game's channel-table order
# ((width * count + 31) >> 3 & ~3 bytes; count = h1 for mode-0 channels, h0 for mode-1 ones, 0 when the
# slot has no keys). sub_828EECC8 hands each channel its block by walking that table, so an object only
# reads right against the table it was exported with.
# Skate 3's table (148 channels: index order, slot, mode, bit width), built by sub_82903840 through
# sub_828F5B78(index, descriptor) (descriptor +16 slot, +20 mode, +28 width). Skate 2's exporter wrote the
# same table without LENS_USE_DYNAMIC (102) and RAWFOCUS_RELATIVE (106), the two channels sub_82903840
# registers last (both default 0); every Skate 2 scene object in ice_000.bin fits that table exactly (the
# pro challenge intros' slot 25/26/29 data included). Read against Skate 3's table, every channel after 102
# of a Skate 2 scene with slot 1 keys was shifted by one block: channel 102 read the next channel's bits
# (logs 410-411: a distance lens), the audio cues 134-142 read neighbours' values (log 410: effect line
# 32340), and round 2 of c_2a_01's intro (log 423) held on the skater.
ICE_CHANNELS = (
    ('EYE_X', 0, 0, 32), ('EYE_Y', 0, 0, 32), ('EYE_Z', 0, 0, 32), ('LOOK_X', 0, 0, 32), ('LOOK_Y', 0, 0, 32),
    ('LOOK_Z', 0, 0, 32), ('DUTCH', 0, 0, 10), ('TANGENT_EYE', 0, 0, 6), ('TANGENT_LOOK', 0, 0, 6),
    ('LENS_LENGTH', 0, 0, 9), ('LENS_LENGTH_AUX', 1, 0, 9), ('NEAR_CLIP', 1, 0, 12), ('TANGENT_LENS', 1, 0, 6),
    ('CLIPPING_FAR', 1, 0, 12), ('CLIPPING_NEAR', 1, 0, 12), ('FOCAL_DISTANCE', 2, 0, 16),
    ('APERTURE', 2, 0, 6), ('TANGENT_FOCUS', 2, 0, 6), ('NEAR_FOCUS', 3, 0, 16), ('FAR_FOCUS', 3, 0, 16),
    ('BLUR_FALLOFF', 3, 0, 7), ('BLUR_INTENSITY', 3, 0, 7), ('TANGENT_RAWFOCUS', 3, 0, 6),
    ('SHAKE_AMPLITUDE', 4, 0, 7), ('SHAKE_FREQUENCY', 4, 0, 7), ('TIME_SCALE', 5, 0, 7),
    ('LETTERBOX', 8, 0, 7), ('FADE', 9, 0, 7), ('LIGHT_RIG_DIR_U', 10, 0, 8), ('LIGHT_RIG_DIR_V', 10, 0, 8),
    ('LIGHT_RIG_KEY_INTENSITY', 10, 0, 8), ('LIGHT_RIG_SEC_INTENSITY', 10, 0, 8),
    ('LIGHT_RIG_FILL_INTENSITY', 10, 0, 8), ('LIGHT_RIG_RIM_INTENSITY', 10, 0, 8),
    ('TONEMAP_VALUE', 11, 0, 16), ('MOTION_BLUR_VALUE', 12, 0, 8), ('BLOOM_INTENSITY', 13, 0, 8),
    ('BLOOM_THRESHOLD', 13, 0, 8), ('TANGENT_BLOOM_INTENSITY', 13, 0, 6),
    ('TANGENT_BLOOM_THRESHOLD', 13, 0, 6), ('NOISE_INTENSITY', 14, 0, 8), ('NOISE_SCALEX', 14, 0, 8),
    ('NOISE_SCALEY', 14, 0, 8), ('NOISE_SCROLLRATE', 14, 0, 8), ('NOISE_SCROLLX', 14, 0, 8),
    ('NOISE_SCROLLY', 14, 0, 8), ('FISHEYE_HORIZONTAL', 15, 0, 8), ('FISHEYE_MULTIPLIER', 15, 0, 8),
    ('FISHEYE_VERTICAL', 15, 0, 8), ('INTERPOLATION_FAR', 16, 0, 32), ('INTERPOLATION_NEAR', 16, 0, 32),
    ('BRIGHTNESS_FAR', 17, 0, 8), ('BRIGHTNESS_NEAR', 17, 0, 8), ('CONTRAST_FAR', 18, 0, 16),
    ('CONTRAST_FAR_MIDPOINT', 18, 0, 8), ('CONTRAST_NEAR', 18, 0, 16), ('CONTRAST_NEAR_MIDPOINT', 18, 0, 8),
    ('SATURATE_FAR', 19, 0, 8), ('SATURATE_NEAR', 19, 0, 8), ('TINT_NEAR_COLOR_X', 20, 0, 8),
    ('TINT_NEAR_COLOR_Y', 20, 0, 8), ('TINT_NEAR_COLOR_Z', 20, 0, 8), ('TINT_FAR_COLOR_X', 20, 0, 8),
    ('TINT_FAR_COLOR_Y', 20, 0, 8), ('TINT_FAR_COLOR_Z', 20, 0, 8), ('CHARACTER_EFFECT_MASK_VALUE', 21, 0, 8),
    ('FXMODE_VALUE', 22, 0, 8), ('SCREEN_WIPE_VALUE', 23, 0, 8), ('SHADOW_SCALE', 24, 0, 16),
    ('SHADOW_Y_OFFSET', 24, 0, 16), ('SHADOW_Z_OFFSET', 24, 0, 16), ('SHADOW_X_OFFSET', 24, 0, 16),
    ('SHADOW_BIAS', 25, 0, 32), ('SHADOW_PRECISION', 26, 0, 32), ('SCANLINE_Y_OFFSET', 27, 0, 16),
    ('TANGENT_SCANLINE', 27, 0, 6), ('RADIALBLUR', 28, 0, 8), ('TANGENT_RADIALBLUR', 28, 0, 6),
    ('SUN_DIRECTION_X', 29, 0, 16), ('SUN_DIRECTION_Y', 29, 0, 16), ('SUN_DIRECTION_Z', 29, 0, 16),
    ('SHAKE_QUAT_X', 36, 0, 16), ('SHAKE_QUAT_Y', 36, 0, 16), ('SHAKE_QUAT_Z', 36, 0, 16),
    ('SHAKE_POS_X', 36, 0, 16), ('SHAKE_POS_Y', 36, 0, 16), ('SHAKE_POS_Z', 36, 0, 16), ('CUBIC_EYE', 0, 1, 1),
    ('CUBIC_LOOK', 0, 1, 1), ('SPACE_EYE', 0, 1, 3), ('SPACE_LOOK', 0, 1, 3), ('AVATAR_EYE', 0, 1, 5),
    ('AVATAR_LOOK', 0, 1, 5), ('AVATAR_ORBIT', 0, 1, 5), ('AVOID_DYNAMIC_OBJECTS', 0, 1, 1),
    ('AVOID_STATIC_OBJECTS', 0, 1, 1), ('PLAYER_SPACE_LOCK_TO_RENDER_OBJECT', 0, 1, 1),
    ('PLAYER_SPACE_NOROLL', 0, 1, 1), ('PLAYER_SPACE_LAG', 0, 1, 1), ('PLAYER_SPACE_BUNGEE', 0, 1, 1),
    ('CUBIC_LENS', 1, 1, 1), ('LENS_OVERRIDE', 1, 1, 1), ('LENS_USE_DYNAMIC', 1, 1, 1),
    ('CUBIC_FOCUS', 2, 1, 1), ('CUBIC_RAWFOCUS', 3, 1, 1), ('RAWFOCUS_OVERRIDE', 3, 1, 1),
    ('RAWFOCUS_RELATIVE', 3, 1, 1), ('SHAKE_TYPE', 4, 1, 5), ('EVENT_TAG', 6, 1, 32), ('OVERLAY', 7, 1, 16),
    ('FADE_TO_COLOR', 9, 1, 3), ('TONEMAP_OVERRIDE', 11, 1, 1), ('MOTION_BLUR_OVERRIDE', 12, 1, 1),
    ('MOTION_BLUR_OBJECTAPPLY', 12, 1, 1), ('BLOOM_OVERRIDE', 13, 1, 1), ('CUBIC_BLOOM_INTENSITY', 13, 1, 1),
    ('CUBIC_BLOOM_THRESHOLD', 13, 1, 1), ('FISHEYE_OVERRIDE', 15, 1, 1), ('NEAR_FAR_OVERRIDE', 16, 1, 1),
    ('BRIGHTNESS_OVERRIDE', 17, 1, 1), ('CONTRAST_OVERRIDE', 18, 1, 1), ('SATURATE_OVERRIDE', 19, 1, 1),
    ('TINT_NEAR_NEGATIVE', 20, 1, 1), ('TINT_FAR_NEGATIVE', 20, 1, 1), ('TINT_OVERRIDE', 20, 1, 1),
    ('CHARACTER_EFFECT_MASK_OVERRIDE', 21, 1, 1), ('FXMODE', 22, 1, 4), ('SHADOW_OVERRIDE', 24, 1, 1),
    ('SHADOW_PRECISION_OVERRIDE', 26, 1, 1), ('SCANLINE_OVERRIDE', 27, 1, 1), ('CUBIC_SCANLINE', 27, 1, 1),
    ('RADIALBLUR_OVERRIDE', 28, 1, 1), ('CUBIC_RADIALBLUR', 28, 1, 1), ('SUN_DIRECTION_OVERRIDE', 29, 1, 1),
    ('AUDIO_EFFECT_CMD', 30, 1, 2), ('AUDIO_EFFECT_ID', 30, 1, 32), ('AUDIO_MUSIC_CMD', 31, 1, 2),
    ('AUDIO_MUSIC_ID', 31, 1, 32), ('AUDIO_SPEECH_CMD', 32, 1, 2), ('AUDIO_SPEECH_ID', 32, 1, 32),
    ('AUDIO_SPEECH_CHARACTER', 32, 1, 8), ('AUDIO_POST_CMD', 33, 1, 2), ('AUDIO_POST_ID', 33, 1, 32),
    ('FREEZE_CMD', 34, 1, 4), ('FREEZE_TIME', 34, 1, 16), ('TAKE_START', 35, 1, 16), ('TAKE_NUMBER', 35, 1, 6),
    ('CONTAINS_SUBTAKE', 35, 1, 1),
)
SKATE3_ONLY_CHANNELS = frozenset({'LENS_USE_DYNAMIC', 'RAWFOCUS_RELATIVE'})
ICE_SLOTS = 37
ICE_OBJECT_AT = 16


def ice_channel_blocks(obj: bytes, skip=frozenset()):
    """(start of the channel data, [(channel name, size)]) for an ICE object read against Skate 3's table
    without the channels in skip (SKATE3_ONLY_CHANNELS: the table Skate 2 exported with)."""
    slots = [struct.unpack_from('<HH', obj, ICE_OBJECT_AT + 20 + 4 * i) for i in range(ICE_SLOTS)]
    at = ICE_OBJECT_AT + 168 + 2 * sum(max(h0 - 2, 0) for h0, _ in slots)
    at = (at + 1) & ~1
    at = (at + 2 * sum(max(h0 - 1, 0) for h0, _ in slots) + 3) & ~3
    blocks = []
    for name, slot, mode, width in ICE_CHANNELS:
        if name in skip:
            continue
        h0, h1 = slots[slot]
        blocks.append((name, ((width * (h1 if mode == 0 else h0) + 31) >> 3) & ~3))
    return at, blocks


def ice_object_size(obj: bytes, skip=frozenset()) -> int:
    at, blocks = ice_channel_blocks(obj, skip)
    return at + sum(size for _, size in blocks)


def skate3_channel_layout(obj: bytes):
    """(object in Skate 3's channel layout, bytes inserted): a Skate 2 object gets zeroed blocks (the
    channels' default 0) for Skate 3's two added channels; an object that already fits is returned as is."""
    if len(obj) < ICE_OBJECT_AT + 168 or ice_object_size(obj) == len(obj):
        return obj, 0
    if ice_object_size(obj, SKATE3_ONLY_CHANNELS) != len(obj):
        raise ValueError(f'ICE object {object_id(obj):#010x}: {len(obj)} bytes fit neither channel table')
    at, old = ice_channel_blocks(obj, SKATE3_ONLY_CHANNELS)
    sizes = dict(old)
    out, read = bytearray(obj[:at]), at
    for name, slot, mode, width in ICE_CHANNELS:
        if name in SKATE3_ONLY_CHANNELS:
            h0, h1 = struct.unpack_from('<HH', obj, ICE_OBJECT_AT + 20 + 4 * slot)
            out += bytes(((width * (h1 if mode == 0 else h0) + 31) >> 3) & ~3)
        else:
            out += obj[read:read + sizes[name]]
            read += sizes[name]
    assert read == len(obj) and ice_object_size(out) == len(out)
    struct.pack_into('<I', out, 4, len(out) - 8)
    return bytes(out), len(out) - len(obj)


def scene_eye(obj: bytes):
    """The first key of an ICE object's EYE_X / EYE_Y / EYE_Z channels in game axes, or None when it keys no eye.
    Scene axes are Z-up: game (x, y, z) = scene (Y, Z, X) (Skate 2's photo_out_m_1a_05_photo_rail eye
    (-518.4, 1674.2, 102.3) against its HighlightDefinition position (1670.4, 103.1, -521.5))."""
    obj, _ = skate3_channel_layout(obj)
    at, blocks = ice_channel_blocks(obj)
    eye = {}
    for name, size in blocks:
        if name in ('EYE_X', 'EYE_Y', 'EYE_Z') and size:
            eye[name] = struct.unpack_from('<f', obj, at)[0]
        at += size
    if len(eye) != 3:
        return None
    return eye['EYE_Y'], eye['EYE_Z'], eye['EYE_X']


# FREEZE_CMD key values of a photo reel scene's flashes (Skate 2's ice_000.bin; Skate 3's photo_generic_* key the
# same): 4 a single shot, 5 one exposure of a sequence shot (the skater frozen several times in one picture).
FREEZE_SINGLE_SHOT, FREEZE_SEQUENCE_SHOT = 4, 5


def freeze_commands(obj: bytes):
    """The FREEZE_CMD key values of an ICE object in Skate 3's channel layout (4 bits a key, high nibble first:
    Skate 2's photo_out_m_2e_05_tm_burnett 05 55 .. reads 0 then eight 4s, photo_out_m_1a_05_photo_rail eight 5s)."""
    at, blocks = ice_channel_blocks(obj)
    keys = struct.unpack_from('<HH', obj, ICE_OBJECT_AT + 20 + 4 * 34)[0]
    for name, size in blocks:
        if name == 'FREEZE_CMD':
            return [(obj[at + i // 2] >> (0 if i & 1 else 4)) & 0xF for i in range(keys)] if size else []
        at += size
    return []


def single_shots(obj: bytes):
    """(object, keys changed): an ICE object (Skate 3's channel layout) whose sequence-shot flashes
    (FREEZE_SEQUENCE_SHOT) become single shots, every other byte unchanged. Round 436 (user, log 531: No Mugshots
    Please's sequence photo still showed disconnected body parts glitching across the exposures, and no cover):
    the native renderer cannot hold a sequence shot's frozen copies of the skater apart (rounds 432-435), so the
    user chose Skate 2's same camera and timing with eight single shots, the photo ending every other photo has
    (No Mugshots Please showed its magazine cover with a single shot, round 431)."""
    at, blocks = ice_channel_blocks(obj)
    keys = struct.unpack_from('<HH', obj, ICE_OBJECT_AT + 20 + 4 * 34)[0]
    for name, size in blocks:
        if name == 'FREEZE_CMD':
            break
        at += size
    else:
        return obj, 0
    out, changed = bytearray(obj), 0
    for i in range(keys if size else 0):
        shift = 0 if i & 1 else 4
        if (out[at + i // 2] >> shift) & 0xF == FREEZE_SEQUENCE_SHOT:
            out[at + i // 2] = (out[at + i // 2] & ~(0xF << shift) & 0xFF) | (FREEZE_SINGLE_SHOT << shift)
            changed += 1
    return bytes(out), changed


def odd_anims(scene_assets):
    """Animation paths of a merged scene's assets that port_asset left in place (outside scene/anim/)."""
    paths = [asset_field(a, ASSET_PATH_AT, ASSET_PATH_SIZE) for a in scene_assets]
    return sorted(p for p in paths if p.endswith('.abin') and not p.startswith('scene/anim/'))


def merge(native_scene: bytes, native_ice: bytes, s2_scene: bytes, s2_ice: bytes, names, renamed=None,
          recipes=None, single=()):
    """Native scene table and ICE plus the named Skate 2 scenes, appended.

    renamed {name: new name}: scenes Skate 3 still ships under the Skate 2 name and id, but with
    their animations stripped to 64-byte stubs (tutorial_m_1a_05_photo_rail: log 366, the photo
    intro crashed in the animation database, sub_82D19DE8, on the stub). Skate 3's own copy of the
    record and ICE object (Skate 3's format) is appended under the new name and its name's id
    (scene_name_id).

    single: names of appended scenes whose sequence-shot flashes play as single shots (single_shots); a
    renamed one's copy (Skate 3's object) too.

    Every appended scene's assets go through port_asset (animation files renamed RENAMED_PREFIX,
    female skater copies, actors retyped to the recipe kind Skate 3 ships); the caller ships Skate 2's
    animations at the new paths (report 'anim_sources': {new path: Skate 2 path}).

    Returns (scene bytes, ice bytes, {name or new name: dict(id, type, assets, lines, ...)}).
    Every native record, asset and object keeps its bytes and order.
    """
    renamed = dict(renamed or {})

    def port(scene_assets):
        sources, notes, out = {}, [], []
        for a in scene_assets:
            a2, s, n = port_asset(a, recipes)
            out.append(a2)
            # Who plays each animation (skate2_scene_anims.port: current_player's own file 'player',
            # its female copy 'female'), so the build can give it that character's Skate 3 skeleton.
            character = asset_field(a2, 0, ASSET_KIND_AT)
            primary = asset_field(a2, ASSET_PATH_AT, ASSET_PATH_SIZE)
            for path in s:
                role = ('player' if path == primary else 'female') if character == PLAYER_ACTOR else None
                actors[path] = [character, role]
            sources.update(s)
            notes += n
        return out, sources, notes
    actors = {}
    records, assets = read_scene_table(native_scene)
    blocks = read_ice(native_ice)
    s2_records, s2_assets = read_scene_table(s2_scene)
    s2_blocks = read_ice(s2_ice)
    stamp, s2_stamp = file_stamp(blocks), file_stamp(s2_blocks)
    shared = [b for b in blocks if b[0] == SHARED_BLOCK]
    s2_shared = [b for b in s2_blocks if b[0] == SHARED_BLOCK]
    if len(shared) != 1 or len(s2_shared) != 1 or \
            [restamp(o, s2_stamp, stamp) for o in s2_shared[0][1]] != [
                restamp(o, stamp, stamp) for o in shared[0][1]]:
        raise ValueError('shared ICE block differs between the games')
    native_names = {scene_name(r) for r in records}
    native_ids = {scene_id(r) for r in records} | {object_id(o) for _, objs in blocks for o in objs}
    s2_by_name = {scene_name(r): r for r in s2_records}
    s2_objects = {}
    for kind, objs in s2_blocks:
        for o in objs:
            s2_objects[object_id(o)] = (kind, o)
    added, report = [], {}
    native_by_name = {scene_name(r): r for r in records}
    native_objects = {object_id(o): (kind, o) for kind, objs in blocks for o in objs}
    used_ids = native_ids | set(s2_objects)
    for name in names:
        new_name = renamed.get(name)
        if new_name is not None:
            if new_name in report:
                continue
            rec = native_by_name.get(name)
            if rec is None or new_name in native_names or new_name in s2_by_name:
                raise ValueError(f'{name} -> {new_name}: needs a native scene and an unused name')
            kind, obj = native_objects[scene_id(rec)]
            sid = scene_name_id(new_name)
            if sid in used_ids:
                raise ValueError(f'{new_name}: its scene id {sid:#010x} is already used')
            used_ids.add(sid)
            count, first = struct.unpack_from('>HH', rec, 0x24)
            new = bytearray(rec)
            struct.pack_into('>I', new, 0, sid)
            new[SCENE_NAME_AT:SCENE_NAME_AT + SCENE_NAME_SIZE] = new_name.encode('ascii').ljust(SCENE_NAME_SIZE, b'\0')
            struct.pack_into('>HH', new, 0x24, count, len(assets))
            scene_assets, sources, notes = port(assets[first:first + count] if count else [])
            assets += scene_assets
            records.append(bytes(new))
            copy = bytearray(obj)
            struct.pack_into('<I', copy, 8, sid)
            shots = 0
            if name in single:
                copy, shots = single_shots(bytes(copy))
            next(b for b in blocks if b[0] == kind)[1].append(bytes(copy))
            added.append(new_name)
            report[new_name] = dict(id=f'{sid:08X}', type=scene_type(rec), block=f'{kind:08X}',
                                    object_bytes=len(obj), renamed_from=name, native_id=f'{scene_id(rec):08X}',
                                    single_shots=shots,
                                    anim_sources=sources, asset_notes=notes,
                                    anim_actors={p: actors[p] for p in sources},
                                    odd_anims=odd_anims(scene_assets),
                                    assets=[asset_strings(a) for a in scene_assets], lines=audio_lines(obj))
            continue
        if name in report:
            continue
        rec = s2_by_name.get(name)
        if rec is None:
            raise KeyError(f'Skate 2 scene {name} not found')
        sid = scene_id(rec)
        if sid != scene_name_id(name):
            raise ValueError(f'{name}: scene id {sid:#010x} is not its name hash {scene_name_id(name):#010x}')
        if name in native_names or sid in native_ids:
            raise ValueError(f'{name}: name or id {sid:#010x} already used by Skate 3')
        if sid not in s2_objects:
            raise KeyError(f'{name}: ICE object {sid:#010x} missing')
        kind, obj = s2_objects[sid]
        count, first = struct.unpack_from('>HH', rec, 0x24)
        new = bytearray(rec)
        struct.pack_into('>HH', new, 0x24, count, len(assets))      # retail: next free asset index
        retyped_from = None
        if not any(b[0] == kind for b in blocks) and kind in RETYPE_BLOCKS:
            # A scene class Skate 3 ships no scene of, played as the class it does (see RETYPE_BLOCKS).
            retyped_from = f'type {new[4]} block {kind:08X}'
            kind, new[4] = RETYPE_BLOCKS[kind]
        scene_assets, sources, notes = port(s2_assets[first:first + count] if count else [])
        assets += scene_assets
        records.append(bytes(new))
        target = next((b for b in blocks if b[0] == kind), None)
        if target is None:
            raise ValueError(f'{name}: no native ICE block {kind:#x}')
        ported, inserted = skate3_channel_layout(obj)
        shots = 0
        if name in single:
            ported, shots = single_shots(ported)
        target[1].append(restamp(ported, s2_stamp, stamp))
        added.append(name)
        report[name] = dict(id=f'{sid:08X}', type=new[4], block=f'{kind:08X}',
                            **({'retyped_from': retyped_from} if retyped_from else {}),
                            object_bytes=len(ported), channel_bytes_added=inserted, single_shots=shots,
                            header_16=f'{struct.unpack_from("<I", obj, 16)[0]:08X}',
                            stamp=f'{s2_stamp:08X}->{stamp:08X}', anim_sources=sources, asset_notes=notes,
                            anim_actors={p: actors[p] for p in sources},
                            odd_anims=odd_anims(scene_assets),
                            assets=[asset_strings(a) for a in scene_assets], lines=audio_lines(obj))
    scene, ice = write_scene_table(records, assets), write_ice(blocks)
    verify_superset(native_scene, native_ice, scene, ice, len(added))
    return scene, ice, report


def verify_superset(native_scene, native_ice, scene, ice, added):
    """The merged files hold every native record, asset and object unchanged and in order."""
    r0, a0 = read_scene_table(native_scene)
    r1, a1 = read_scene_table(scene)
    if r1[:len(r0)] != r0 or len(r1) != len(r0) + added or a1[:len(a0)] != a0:
        raise ValueError('merged scene table does not preserve the native records')
    b0, b1 = read_ice(native_ice), read_ice(ice)
    if [k for k, _ in b0] != [k for k, _ in b1]:
        raise ValueError('merged ICE changed the block order')
    extra = 0
    for (k, objs0), (_, objs1) in zip(b0, b1):
        if objs1[:len(objs0)] != objs0:
            raise ValueError(f'merged ICE block {k:#x} changed a native object')
        extra += len(objs1) - len(objs0)
    if extra != added:
        raise ValueError('merged ICE object count mismatch')
    names = [scene_name(r) for r in r1]
    if len(set(names)) != len(names) or len({scene_id(r) for r in r1}) != len(r1):
        raise ValueError('merged scene table has duplicate names or ids')


# ---- resident archives (retail EB3 family 0x00100400) -----------------------------------------
def resident_archive(files) -> bytes:
    """[('./name.snr', 8-byte header)] -> resident .big like retail nisresident/dlc_*_resident.

    Same EB3 table as build_nsv_dlc.eb3_archive, but family 0x00100400: 16-byte
    data alignment (offsets >> 4) and no directory tree.
    """
    count = len(files)
    dir_order = []
    for path, _ in files:
        folder = path.rsplit('/', 1)[0]
        if folder not in dir_order:
            dir_order.append(folder)
    width = max(len(p.rsplit('/', 1)[1]) for p, _ in files) + 3
    dwidth = max(len(d) for d in dir_order) + 1
    names_at = align(48 + 17 * count, 16)
    dirs_at = align(names_at + count * width, 16)
    names_end = align(dirs_at + len(dir_order) * dwidth, 16)
    offsets, cursor = [], names_end
    for _, data in files:
        offsets.append(cursor)
        cursor = align(cursor + len(data), 16)
    out = bytearray(cursor)
    struct.pack_into('>4s8I', out, 0, b'EB\0\3', count, 0x00100400, names_at, names_end - names_at,
                     (width << 24) | (dwidth << 16) | len(dir_order), 0, cursor, 0)
    for slot, i in enumerate(sorted(range(count), key=lambda i: dlc.path_hash(files[i][0]))):
        path, data = files[i]
        struct.pack_into('>4I', out, 48 + 16 * slot, offsets[i] >> 4, 0, len(data), dlc.path_hash(path))
        folder, name = path.rsplit('/', 1)
        entry = struct.pack('>H', dir_order.index(folder)) + name.encode('ascii') + b'\0'
        out[names_at + slot * width:names_at + slot * width + len(entry)] = entry
    for i, folder in enumerate(dir_order):
        entry = folder.encode('ascii') + b'\0'
        out[dirs_at + i * dwidth:dirs_at + i * dwidth + len(entry)] = entry
    for (_, data), offset in zip(files, offsets):
        out[offset:offset + len(data)] = data
    return bytes(out)


def read_resident(data: bytes):
    """{name: bytes} of a resident archive (retail family 0x00100400)."""
    magic, count, family, names_at, names_size, meta, _, total, tree = struct.unpack_from('>4s8I', data, 0)
    if magic != b'EB\0\3' or family != 0x00100400 or total != len(data) or tree:
        raise ValueError('not a resident archive')
    width, dwidth, ndirs = meta >> 24, (meta >> 16) & 255, meta & 0xFFFF
    dirs_at = align(names_at + count * width, 16)
    dirs = [data[dirs_at + i * dwidth:dirs_at + (i + 1) * dwidth].split(b'\0', 1)[0].decode('ascii')
            for i in range(ndirs)]
    out = {}
    for i in range(count):
        block, _, size, hashed = struct.unpack_from('>4I', data, 48 + 16 * i)
        slot = data[names_at + i * width:names_at + (i + 1) * width]
        name = dirs[struct.unpack_from('>H', slot)[0]] + '/' + slot[2:].split(b'\0', 1)[0].decode('ascii')
        if hashed != dlc.path_hash(name):
            raise ValueError(f'resident hash mismatch: {name}')
        out[name] = data[block << 4:(block << 4) + size]
    return out


def subtitle_label(stream_name: str) -> str:
    """Label Skate 3 looks up for a cutscene line (sub_82481FE8)."""
    base = stream_name.rsplit('/', 1)[-1]
    return 'SPEECH_SCRIPTED_' + base.rsplit('.', 1)[0].upper()
