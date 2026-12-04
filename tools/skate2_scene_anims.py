#!/usr/bin/env python3
"""Skate 2 cutscene animations (.abin) on Skate 3's skater skeleton.

An .abin is a 0x30-byte header (u32 size after the first 16 bytes, u32 1, format words) and chunks,
each a 0x30-byte header (u32 size incl. header, u32 kind, u32 flags, u32 0, name packed in 5 words)
followed by its data:

  kind 4  skeleton   u16 bones, u16 0, u32 groups; i32 parent per bone; i32 order per bone;
                     per group 9 words (name in 6 packed words, count, first bone, u16 animated flag);
                     per bone its name in 5 packed words (6 characters a word, base 38)
  kind 2  clip       the animation: one data block per animated group (flag 1), in group order;
                     a block addresses its bones by bit masks local to the group
  kind 3  pose       the skeleton's reference pose: u32 count, offsets, one block per group (every
                     group, animated or not); bones without animation data (the 'helperbones' group:
                     twists and helpers) and every bone length come from here

Skate 3's skater skeleton has four helper bones Skate 2's lacks (leftshoulderhlp, rightshoulderhlp:
parent spine3; leftupleghlp, rightupleghlp: parent hips) in its 12-bone helperbones group, and no
hair group. Skate 3's cutscene character code (SceneCharacterAnim::Init, sub_8282E138) looks the
helpers up by name, stores the index as a byte, and its arm/leg helper solver (sub_82474A80) writes
pose[index] of a buffer sized for the animation's skeleton: with a Skate 2 animation the index is 255
and the solver wrote past the buffer (logs 370/371: the heap free at the scene's end crashed), and the
character model's helper bones (shirt hems, shoulders) found no bone (pinched waists).

port() keeps a Skate 2 skater animation's skeleton, clip and reference pose byte for byte and appends
one group at the end: the 12 bones of a Skate 3 'helperbones' group (the four helpers under their own
names, its eight twist bones renamed nsv_<name> so Skate 2's own twists keep being found first) with
that group's Skate 3 reference pose block, from the same character's Skate 3 animation (the player's
CAC rig for current_player and its female copy). Every existing bone keeps its index: round 298 moved
Skate 2's face and helper groups to Skate 3's layout instead, and the film intro's faces came out
contorted and the scene crashed mid-conversation in the ICE track reader (log 373).
"""
from __future__ import annotations

import struct

HEADER = 0x30
SKELETON, CLIP, POSE = 4, 2, 3
HELPERS = ('leftshoulderhlp', 'rightshoulderhlp', 'leftupleghlp', 'rightupleghlp')
BOARD = 'skateboard_root'
PLAYER_SKELETONS = {'player': 'cac_male', 'female': 'cac_female'}
FALLBACK = 'cac_male'


def _char(code):
    if code == 0:
        return ''
    if code <= 10:
        return chr(code + 47)
    if code <= 36:
        return chr(code + 86)
    return '_'


def unpack_name(words) -> str:
    out = ''
    for w in words:
        for k in range(5, -1, -1):
            out += _char((w // 38 ** k) % 38)
    return out


def pack_name(text: str, words=5):
    """sub_82382B50 per 6 characters: digits 1-10, letters 11-36 (any case), anything else 37."""
    if len(text) > 6 * words:
        raise ValueError(f'{text}: longer than {6 * words} characters')
    out = []
    for at in range(0, 6 * words, 6):
        value, scale = 0, 38 ** 5
        for c in text[at:at + 6]:
            o = ord(c)
            code = o - 86 if o >= 97 else o - 47 if o <= 57 else o - 54 if o <= 90 else o - 58
            value += code * scale
            scale //= 38
        out.append(value)
    return out


def align(n, a=16):
    return (n + a - 1) // a * a


class Abin:
    def __init__(self, data: bytes):
        self.header = data[:HEADER]
        if struct.unpack_from('>I', data, 0)[0] != len(data) - 16:
            raise ValueError('abin: header size does not match the file')
        self.chunks = []
        at = HEADER
        while at + 16 <= len(data):
            size, kind = struct.unpack_from('>2I', data, at)
            if size == 0:
                break
            self.chunks.append([kind, data[at:at + size]])
            at += size
        self.tail = data[at:]

    def chunk(self, kind):
        hits = [c for k, c in self.chunks if k == kind]
        if len(hits) != 1:
            raise ValueError(f'abin: {len(hits)} chunks of kind {kind}')
        return hits[0]

    def replace(self, kind, data):
        for c in self.chunks:
            if c[0] == kind:
                c[1] = data

    def build(self) -> bytes:
        body = b''.join(c for _, c in self.chunks) + self.tail
        out = bytearray(self.header + body)
        struct.pack_into('>I', out, 0, len(out) - 16)
        return bytes(out)


def chunk_name(chunk) -> str:
    return unpack_name(struct.unpack_from('>5I', chunk, 16))


def renamed(chunk, name) -> bytes:
    out = bytearray(chunk)
    struct.pack_into('>5I', out, 16, *pack_name(name))
    return bytes(out)


class Skeleton:
    def __init__(self, chunk: bytes):
        self.chunk = chunk
        self.name = chunk_name(chunk)
        d = HEADER
        self.n, self.m = struct.unpack_from('>HxxI', chunk, d)
        self.parents = list(struct.unpack_from(f'>{self.n}i', chunk, d + 8))
        self.order = list(struct.unpack_from(f'>{self.n}i', chunk, d + 8 + 4 * self.n))
        g0 = d + 8 + 8 * self.n
        self.groups = [struct.unpack_from('>9I', chunk, g0 + 36 * k) for k in range(self.m)]
        n0 = g0 + 36 * self.m
        self.names = [unpack_name(struct.unpack_from('>5I', chunk, n0 + 20 * i)) for i in range(self.n)]
        if align(n0 + 20 * self.n) != len(chunk) or struct.unpack_from('>I', chunk, 0)[0] != len(chunk):
            raise ValueError(f'{self.name}: skeleton chunk size does not match its bones')

    def group_keys(self):
        """[(group name words, bone names, animated)] in order."""
        return [(g[:6], tuple(self.names[g[7]:g[7] + g[6]]), bool(g[8] >> 16)) for g in self.groups]

    def animated(self):
        return [(name, bones) for name, bones, flag in self.group_keys() if flag]

    def skater(self):
        return BOARD in self.names

    def complete(self):
        return all(h in self.names for h in HELPERS)


def pose_blocks(chunk) -> list:
    d = HEADER
    count = struct.unpack_from('>I', chunk, d)[0]
    offsets = list(struct.unpack_from(f'>{count}I', chunk, d + 4))
    ends = offsets[1:] + [len(chunk) - d]
    return [chunk[d + a:d + b] for a, b in zip(offsets, ends)]


def pose_chunk(header: bytes, blocks) -> bytes:
    table = struct.pack('>I', len(blocks))
    first = align(4 + 4 * len(blocks))
    offsets, at = [], first
    for b in blocks:
        offsets.append(at)
        at += len(b)
    table += struct.pack(f'>{len(blocks)}I', *offsets)
    data = table + bytes(first - len(table)) + b''.join(blocks)
    out = bytearray(header[:HEADER] + data)
    struct.pack_into('>I', out, 0, len(out))
    return bytes(out)


def block_masks_fit(block: bytes, count: int) -> bool:
    """A pose/clip block's bone masks (header +0x18 rotations, +0x20 translations) stay in its group."""
    if len(block) < HEADER:
        return False
    limit = (1 << count) - 1
    return all(struct.unpack_from('>I', block, at)[0] & ~limit == 0 for at in (0x18, 0x20))


class Template:
    def __init__(self, file, data):
        a = Abin(data)
        self.file = file
        self.skeleton = Skeleton(a.chunk(SKELETON))
        self.pose = a.chunk(POSE)
        self.blocks = dict(zip(self.skeleton.group_keys(), pose_blocks(self.pose)))
        self.by_group = {(name, bones): b for (name, bones, _), b in self.blocks.items()}


def female_clip_name(name: str) -> str:
    """The clip name a female skater's cutscene character asks for ('14b_prochall_player' ->
    '14b_prochall_female'), like Skate 3's own <scene>_Female1 clips."""
    low = name.lower()
    for token in ('_player', '_male'):
        if token in low:
            at = low.index(token)
            return low[:at] + '_female' + low[at + len(token):]
    raise ValueError(f'{name}: no _player/_male in the player clip name')


def templates(native_anims) -> list:
    """Skate 3 skater animations with complete skeletons ({file: bytes} of scene/anim)."""
    out = []
    for file, data in sorted(native_anims.items()):
        try:
            t = Template(file, data)
        except (ValueError, struct.error):
            continue
        if t.skeleton.skater() and t.skeleton.complete():
            out.append(t)
    return out


APPENDED_GROUP = 'nsv_helpers'
APPENDED_PREFIX = 'nsv_'


def port(data: bytes, native: list, role: str | None = None, character: str | None = None):
    """(data, note): a Skate 2 skater animation with Skate 3's helper bones appended (role 'player' or
    'female' for current_player's file and its female copy; character: the scene actor playing it), or
    the data unchanged with note None."""
    a = Abin(data)
    chunk = a.chunk(SKELETON)
    sk = Skeleton(chunk)
    if not sk.skater() or sk.complete():
        if role == 'female':
            clip = a.chunk(CLIP)
            a.replace(CLIP, renamed(clip, female_clip_name(chunk_name(clip))))
            return a.build(), 'female clip name only'
        return data, None
    # The player's own animation (and its female copy): Skate 3's cutscene code poses the player's CAC
    # model with that model's skeleton, and Skate 2's 148-bone skater rig (hair group, its own helpers) gave
    # a shrunken, skewed player (user, log 393: Hit And Bounce's intro showed a tiny floating piece where
    # the player stands; log 393 drew the player's shirt with row lengths 0.57/0.78/0.25; afterwards hair and
    # clothes distorted). The clip animates exactly the groups Skate 3's player skeletons animate (same group
    # names, same bones, same order; Skate 2's hair group is not animated), so it is kept byte for byte
    # inside the Skate 3 player skeleton and that skeleton's reference pose.
    if role in PLAYER_SKELETONS:
        target = PLAYER_SKELETONS[role]
        wanted = [(name, bones) for name, bones in sk.animated()]
        for t in native:
            if t.skeleton.name == target and t.skeleton.animated() == wanted and \
                    len(pose_blocks(t.pose)) == t.skeleton.m:
                a.replace(SKELETON, t.skeleton.chunk)
                a.replace(POSE, t.pose)
                if role == 'female':
                    # A female skater's cutscene character asks for the clip by the female name too (second
                    # _Player/_Male -> _Female rewrite, XEX 0x82198F40-F80 next to CAC_female): Skate 3's
                    # <scene>_Female1 files name their clip '<scene>_female'. Log 397: with Skate 2's
                    # '14b_prochall_player' the lookup failed, the player's pose buffer never changed and the
                    # player was missing from the intro (in both renderers), then distorted for the session.
                    clip = a.chunk(CLIP)
                    a.replace(CLIP, renamed(clip, female_clip_name(chunk_name(clip))))
                out = a.build()
                check = Skeleton(Abin(out).chunk(SKELETON))
                if check.animated() != wanted or not check.complete():
                    raise ValueError(f'{sk.name}: retargeted skeleton lost animated groups')
                note = (f'{sk.name} ({sk.n} bones) clip kept on Skate 3\'s {target} skeleton and reference pose '
                        f'({t.skeleton.n} bones, {t.file}): identical animated groups')
                return out, note
    pose = pose_blocks(a.chunk(POSE))
    if len(pose) != sk.m:
        raise ValueError(f'{sk.name}: {len(pose)} reference pose blocks for {sk.m} groups')
    people = [PLAYER_SKELETONS[role]] if role else [c for c in (character, sk.name) if c]
    donors = [t for p in people for t in native if t.skeleton.name in (p, p + '_prop')] +         [t for t in native if t.skeleton.name == FALLBACK]
    def adopt(t, k, bones):
        """(names, parents) of donor t's helper group k on the Skate 2 skeleton, or None (some Skate 3
        files leave the shoulder helpers unparented: ProsArrival_Reda1)."""
        group = t.skeleton.groups[k]
        names = [b if b in HELPERS else APPENDED_PREFIX + b for b in bones]
        if any(n in sk.names for n in names) or any(len(n) > 30 for n in names):
            return None
        parents = []
        for i, b in enumerate(bones):
            q = t.skeleton.parents[group[7] + i]
            parent = t.skeleton.names[q] if q >= 0 else None
            if parent in bones:
                parents.append(sk.n + bones.index(parent))
            elif parent in sk.names:
                parents.append(sk.names.index(parent))
            else:
                return None
        return names, parents
    hit = None
    for t in donors:
        for k, (name, bones, _) in enumerate(t.skeleton.group_keys()):
            if all(h in bones for h in HELPERS):
                got = adopt(t, k, bones)
                if got:
                    hit = (t, k, bones) + got
                break
        if hit:
            break
    if hit is None:
        raise ValueError(f'{sk.name}: no Skate 3 skater skeleton with a usable helper group')
    donor, k, bones, names, parents = hit
    group = donor.skeleton.groups[k]
    first = sk.n
    n2, m2 = sk.n + len(bones), sk.m + 1
    body = struct.pack('>HHI', n2, 0, m2)
    body += struct.pack(f'>{n2}i', *(sk.parents + parents))
    body += struct.pack(f'>{n2}i', *(sk.order + list(range(first, n2))))
    for g in sk.groups:
        body += struct.pack('>9I', *g)
    body += struct.pack('>9I', *pack_name(APPENDED_GROUP, 6), len(bones), first, group[8])
    # Bones Skate 3's skater skeletons never have (Skate 2's hair group, headend) are renamed nsv_<name>:
    # log 378, after Hit And Bounce the player's ponytail and hair stretched into spikes (a model bone of
    # that name bound to Skate 2's hair). Indices stay put.
    s3_names = set().union(*(t.skeleton.names for t in native))
    own = [n if n in s3_names else APPENDED_PREFIX + n for n in sk.names]
    if len(set(own + names)) != n2 or any(len(n) > 30 for n in own):
        raise ValueError(f'{sk.name}: renamed bones clash or are too long')
    for n in own + names:
        body += struct.pack('>5I', *pack_name(n))
    body += bytes(align(len(body)) - len(body))
    new = bytearray(chunk[:HEADER] + body)
    struct.pack_into('>I', new, 0, len(new))
    a.replace(SKELETON, bytes(new))
    block = donor.by_group[(group[:6], bones)]
    if not block_masks_fit(block, len(bones)):
        raise ValueError(f'{sk.name}: helper pose block does not fit its group')
    a.replace(POSE, pose_chunk(a.chunk(POSE)[:HEADER], pose + [block]))
    if role == 'female':
        # Same clip-name rule as the retargeted copies above (log 397).
        clip = a.chunk(CLIP)
        a.replace(CLIP, renamed(clip, female_clip_name(chunk_name(clip))))
    out = a.build()
    check = Skeleton(Abin(out).chunk(SKELETON))
    if check.names[:sk.n] != own or check.parents[:sk.n] != sk.parents or \
            check.animated() != sk.animated() or not check.complete():
        raise ValueError(f'{sk.name}: appended skeleton does not keep the Skate 2 bones')
    n_renamed = sum(1 for a, b in zip(sk.names, own) if a != b)
    note = (f'{sk.name} ({sk.n} bones): Skate 3 helper group appended ({len(bones)} bones from '
            f'{donor.skeleton.name}, {donor.file}); {n_renamed} Skate 2-only bones renamed nsv_*')
    return out, note
