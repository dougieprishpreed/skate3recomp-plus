"""Skate 2 single-player photo goals for the New San Van goals package (first attempt).

Both games run photo goals on the same state graph (challenge_stategraph/photo_skate2) with the
same attributes: photographer spawn (tGlobalSpawnCharacterInf), challenge boundary, intro event,
start locator, visual indicators and Lua objectives. Each Skate 2 photo with its own mission hull
and one objective clones Skate 3's photo_dwtn_01 family (as the Own the Spots clone ots_dwtn_01)
under the type group nsv_goals_photos (cloned from Skate 3's 'photos'):

  objectives group <goal>_0 (own it)    <- the Skate 2 condition (volume IDs quoted)
  objectives group <goal>_1             <- 'sequence points >= KilledItScore' (Skate 3's _1 shape)
  objectives group <goal>_2 (killed it) <- the Skate 2 condition and that points check

Left out for now (listed in the manifest): photos without a hull (their volumes are in the world
stream), photos with several objectives (Skate 2 runs them in sequence), test and DLC photos.
Skate 2's competitor cameos (tCompetitorInfo) and photo outro scenes are not carried over; Skate 3's
generic photo highlights play. No Skate 2 photo ships stream/boundary XML: both are generated around
the challenge locator and the challenge boundary volume.
"""
from __future__ import annotations

import re
import struct
from dataclasses import dataclass, field

import build_skate2_goals as G
from vlt64 import h64

TEMPLATE = 'photo_dwtn_01'
S3_GROUP = 'photos'
GROUP = 'nsv_goals_photos'
PREFIX = 'nsv_pho_'
S2_PARENT = 'spot_photo'                         # Skate 2 single-player photo type root
A_SPAWN = 0x555C505A36C3353A                     # tGlobalSpawnCharacterInf (photographer)
A_BOUNDARY = 0xB89481050D484ED9                  # challenge boundary (tTriggerVolumeInstanceID)
A_PHOTOGRAPHER = 0x74DE76CC1D5056B0              # eSk8Characters (local data)
A_DMO_RESET = 0x915C7BF8B06D5A58                 # tDMOResetInfo (Downtown's boundary in the template)
# The goal's fixed camera (global data, Math::Vector3 each): direction D94A..., position B4F7...,
# field of view 9BAF... (degrees), used while A972EAEFC6C106B6 is set (sub_825EDCE8 builds the camera
# from them). Skate 3 authors one for nearly every goal type (photos, films, races, 1-ups, Hall of
# Meat); Skate 2 has none. Clones that dropped both vectors kept the flag, so the camera was built
# from zeros (log 367: the photo goal's photos showed another part of the city). fixed_camera()
# derives one from the Skate 2 goal's own hull.
A_CAMERA_DIRECTION, A_CAMERA_POSITION = 0xD94A3802549310F3, 0xB4F74CB7A94FC13B
A_TEMPLATE_VECTORS = (A_CAMERA_DIRECTION, A_CAMERA_POSITION)
A_CAMERA_FLAG = 0xA972EAEFC6C106B6
CAMERA_EYE = 1.6                                 # m above the locator the camera stands on
CAMERA_RANGE = (6.0, 45.0)                       # horizontal distance to the target the camera may take
CAMERA_DISTANCE = 14.0                           # preferred distance
CAMERA_FACING = 0.6                              # locator forward . direction to target, at least
# Races, follow-the-leader and contests (round 372): the walk-up sign-up shows the goal's fixed camera, and the
# skater (and AI competitors) stand on the goal's start locators: no camera on them.
CAMERA_KEEP_OUT = 3.0                            # m (horizontal) from any start/spawn locator
RACE_CAMERA_GATES = 2                            # a race's camera frames its first gates
A_LOCAL_GROUP_REF = 0x52FC1A3F4D7EF1D8          # local data RefSpec naming the goal collection
A_TRIGGERS = 0xD4965ED3BD43EC44                 # tObjectiveTriggers (events that re-evaluate)
# Photo objective: where the photo editor's camera stands (144 bytes; the position is 3 big-endian floats
# at +0x20). Logs 375-380: kept from photo_dwtn_01_0/_2, the editor filmed from Downtown's (231.4, 27.7,
# 33.7) and New San Van unloaded around the skater. photo_univ_01_0 has none (inherits the group's zeros).
# +0 capture window (s), +4 step (s), then two 64-byte camera slots from +0x10: flags, camera position at
# +0x10, look-at point at +0x20 (Skate 2's m_1a_05_photo_rail_0: 2.5 s, 0.5 s, camera 1670.4 103.1 -521.5
# looking at 1667.7 103.2 -520.2). Log 381: our fixed camera's direction written there gave one live frame
# and an empty finished photo; Skate 2's own values are copied instead.
A_SHOT_CAMERA = 0x928F9D693922D585
SHOT_CAMERA_POSITION_AT = 0x20
A_COMPETITORS = 0xFA185F4F092802AA
# AI skater route index (high byte; sub_82566548 names the route ch_<type>_<district>_<index>, loaded
# from content/aipaths/AIPATH_Challenge_<name>.rx2). photo_dwtn_01 holds 1 << 24; film_dwtn_01 has none
# and inherits 1 from its group, so every ported goal asked for Downtown's (or a missing) route.
A_ROUTE_INDEX = 0xED61FAD882B39551
ROUTE_INDEX_TYPE = (0xC1FFB0AC6F9836A8, 16384)
ROUTE_INDEX_FIRST = 10                          # Skate 3 ships ch_photo_dwtn_01..04, ch_film_dwtn_05..06
ROUTE_DIR = 'data/content/aipaths'
# Local data RefSpec to a trick group (class 5B47469D2D895DDE in skatercollections: 'grinds', 'grabs', ...): the
# tricks ObjectiveInfo.NumUniqueTrickDone counts. Skate 3 reads it when it builds the objectives group
# (sub_82C5FE60 -> group +0x78, initialised to -1); the group's sequence handler (sub_82C6DB50) takes a trick as
# the new unique one only from that group, so without it NumUniqueTrickDone stays 0 (round 404: Duffy's Rail
# Termination, 'three different grinds', never registered a grind). Skate 3's film_univ_01 / film_indu_03 /
# film_dwtn_03 set it in local data; Skate 2 sets it on 13 goals (Duffy, Ladd, Rattray & Cole 1/2, Dyrdek 1a_02 /
# 1a_04, TM Burnette 2e_01..04, team films 6p_13/14, San Van Classic m_2x_02); the templates the converters
# clone have none (the framework default names no trick group).
A_UNIQUE_TRICK_GROUP = 0x70DB0D8920D16EFE
# Objective display (round 405). Skate 3 lists a goal's objectives (sub_82C6D5E8: the Challenge Map sign-up and
# the HUD) unless an objective's DisplayInHUD is false, and shows a count for one whose FractionTotal is above 1
# (the value ObjectiveGameInfo.SetFractionValue gives; sub_82C6F670 sums them). Skate 2 hides its helper
# objectives the same way: Duffy's Rail Termination clears DisplayInHUD on the goal's objective record and sets
# it with FractionTotal 3 on 'three different grinds' (its three grind checks inherit false), as Skate 3's own
# film_univ_01 does (FractionTotal 5). The converters' templates set neither, so every helper showed as an
# empty row (user, round 405: Duffy's 3 empty rows, Rail Hopping's 4).
A_DISPLAY_IN_HUD = 0x014F34B886D669A4            # 'DisplayInHUD', Bool
A_FRACTION_TOTAL = 0x2B245EC6D20A64AA            # 'FractionTotal', Int16
HUD_KEYS = (A_DISPLAY_IN_HUD, A_FRACTION_TOTAL)


@dataclass
class ExtraIntro:
    """build_intros' entry for a scene of a goal's intro list other than its own intro."""
    name: str
    intro: str                                   # renamed by build_intros when Skate 3 ships the name
    source: str = ''                             # the scene's Skate 2 name
    dlc: str = 'photo'
    nis_number: int = 0
    notes: list = field(default_factory=list)


def intro_list_blob(intro_template, p):
    """A goal's IntroPresentationEvents: Skate 3's one-event shape for a single scene (intro_event), else its
    whole Skate 2 list with the scenes under the names build_intros appended them as."""
    if [k for k, _, _ in p.intro_events] == [G.EVENT_SCENE]:
        return G.intro_event(intro_template, p.intro)
    names = {e.source: e.intro for e in p.extra_intros}
    names[p.intro_source] = p.intro
    return G.events_blob([(k, names.get(a, a) if k == G.EVENT_SCENE else a, b) for k, a, b in p.intro_events])


@dataclass
class Photo:
    source: str
    name: str
    title_label: str
    desc_label: str
    location: str
    start_location: str
    hull_sources: list
    boundary: tuple
    spawn: object                                # Blob or None
    photographer: int | None
    intro: str
    indicators: list
    lua: str
    killed: int
    competitors: object = None                   # Skate 2 tCompetitorInfo blob (pro cameos) or None
    volumes: list = field(default_factory=list)
    camera: dict = None                          # fixed camera (fixed_camera), for the manifest
    # Skate 2's objective text label per objective (tObjectiveDefinition +12; '' = none). The Challenge
    # Map lists each objective by its label: kept from the Skate 3 template, every goal read 'Gap the
    # Entrance Ramp' / 'Manual Across the Fountain Ribbon' (user, log 371 screenshot).
    s2_objective_labels: list = field(default_factory=list)
    # Skate 2's tObjectiveDefinition +16 per objective: the value its text shows (BLAOW's grind: '8' metres;
    # without it the text read '0.0m', user round 386).
    s2_objective_params: list = field(default_factory=list)
    # Skate 2's own photo shot camera (A_SHOT_CAMERA of its objective, 144 bytes) or None.
    s2_shot: bytes = None
    s2_shot_names: dict = field(default_factory=dict)   # {slot offset: Skate 2 replay scene name}
    # Skate 2's further objectives of a multi-objective photo, [(lua, text label, value)] (round 392): TM
    # Burnette's shoots (objective 0 counts the shots done, objectives 1-2 are the shots), SBM Braydon's.
    sequence: list = field(default_factory=list)
    # Skate 2's AI skater route for this goal (decoded .rx2) and the index it ships under (0 = none).
    route: bytes = field(default=None, repr=False)
    route_index: int = 0
    locator_file: str = ''
    notes: list = field(default_factory=list)
    # Skate 2's local-data trick group for unique tricks (A_UNIQUE_TRICK_GROUP RefSpec, 24 bytes) or None.
    unique_trick_group: bytes = None
    # Per objective, Skate 2's DisplayInHUD / FractionTotal through its parent records (objective_hud).
    s2_objective_hud: list = field(default_factory=list)
    # Skate 2's whole intro list [(type, str, str)] (G.presentation_events): intro is its last scene, every
    # earlier scene an ExtraIntro (m_2a_01: '09_Shut_Down_of_SanVan', wait 0.5, its photo intro).
    intro_events: list = field(default_factory=list)
    intro_source: str = ''                       # intro's Skate 2 name (build_intros may rename intro)
    extra_intros: list = field(default_factory=list)
    # build_intros reads these (shared with the Own the Spot goals)
    dlc: str = 'photo'
    nis_number: int = 0
    missions: dict = field(default=None, repr=False)
    stream: str = 'BAM'
    package: str = ''

    @property
    def hulls(self):
        return [self.name] + [f'{self.name[:28]}_{chr(ord("b") + i)}' for i in range(len(self.hull_sources) - 1)]

    @property
    def title(self):
        return f'ID_CHALLENGE_{self.name.upper()}_TITLE'

    def objective_label(self, i):
        """Our label for objective i's text ('' where Skate 2's objective has none)."""
        s2 = self.s2_objective_labels[i] if i < len(self.s2_objective_labels) else ''
        return f'ID_CHALLENGE_{self.name.upper()}_OBJ_{i}' if s2 else ''

    def objective_param(self, i):
        """Skate 2's text parameter of objective i ('' when it has none)."""
        return self.s2_objective_params[i] if i < len(self.s2_objective_params) else ''

    @property
    def desc(self):
        return f'ID_CHALLENGE_{self.name.upper()}_DESC'

    @property
    def rewards(self):
        own = 1875 if self.killed <= 1100 else 2500 if self.killed <= 1600 else 3125
        return own, own * 4


def photo_name(source):
    """m_1a_05_photo_rail -> nsv_pho_1a05_rail (hull folder names stay within 30 characters)."""
    parts = source.split('_')
    rest = [p for p in parts[3:] if p != 'photo']
    name = PREFIX + parts[1] + parts[2] + ''.join('_' + p for p in rest)
    return name[:G.HULL_NAME_MAX].rstrip('_')


_boundary_hulls = {}


def fallback_hull(source, boundary_id, missions):
    """A goal record that names no hull uses the mission collection named after it (as Skate 2's
    Own the Spots do), else the one hull whose cells hold its challenge boundary."""
    present = {n.split('/')[3] for n in missions}
    if source in present:
        return [source]
    key = id(missions)
    if key not in _boundary_hulls:
        index = {}
        for path, data in missions.items():
            if path.endswith('/cSim_Global.xsf'):
                for vid in G.cell_contents(data)[1]:
                    index.setdefault(vid, set()).add(path.split('/')[3])
        _boundary_hulls[key] = index
    hulls = sorted(_boundary_hulls[key].get(boundary_id, ()))
    return hulls if len(hulls) == 1 else []


_LUA_LONG_OPEN = re.compile(r'\[(=*)\[')


def strip_lua_comments(text):
    """text without its Lua 5.1 comments: '--' to the end of the line, '--[[ ... ]]' (any '=' level) whole;
    strings and long strings kept. Skate 2 keeps old versions of some conditions in block comments whose
    '--[[' and ']]--' sit on lines of their own: dropping only '--' lines (before round 387) kept the old
    code and a stray ']]', the condition failed to compile and Skate 3 counts a condition that fails to
    load as met (sub_82C75EC8 returns the definition's default; user: BLAOW's transfer completed at once,
    13 film objectives)."""
    out, i, n = [], 0, len(text)
    while i < n:
        c = text[i]
        if c in '"\'':
            j = i + 1
            while j < n and text[j] != c and text[j] != '\n':
                j += 2 if text[j] == '\\' else 1
            out.append(text[i:j + 1])
            i = j + 1
            continue
        long_open = _LUA_LONG_OPEN.match(text, i + 2) if text.startswith('--', i) else \
            _LUA_LONG_OPEN.match(text, i) if c == '[' else None
        if long_open is not None:
            close = ']' + long_open.group(1) + ']'
            j = text.find(close, long_open.end())
            j = n if j < 0 else j + len(close)
            out.append('\n' * text.count('\n', i, j) if c == '-' else text[i:j])
            i = j
        elif text.startswith('--', i):
            j = text.find('\n', i)
            i = n if j < 0 else j
        else:
            out.append(c)
            i += 1
    return ''.join(out)


UNQUOTED_VOLUME_ID = re.compile(r'ObjectiveTrigger\s*\.\s*\w+\s*\([^()]*(?<!["\w])\d{6,}')


def quote_volume_ids(text, source):
    """ObjectiveTrigger volume IDs as strings, the way Skate 3's objectives write them (log 360);
    comments (Skate 2 keeps old versions of some conditions commented out) dropped."""
    text = '\n'.join(line for line in strip_lua_comments(text).split('\n') if line.strip())

    def call(m):
        return m.group(1) + re.sub(r'(?<!["\w])(\d{6,})(?!["\w])', r'"\1"', m.group(2))
    # 'ObjectiveTrigger.EnteredVolumesInOrder ( 1608379418248966, ... )': Skate 2 also writes a space before
    # the bracket (round 389: 32 such ids were left as numbers; Skate 3's Lua numbers are floats).
    text = re.sub(r'(ObjectiveTrigger\s*\.\s*\w+\s*\()([^()]*)', call, text)
    if UNQUOTED_VOLUME_ID.search(text):
        raise ValueError(f'{source}: unquoted volume ID left in {text!r}')
    return text


def objective_definition_entry(s2, cls, coll):
    """A Skate 2 objective record's tObjectiveDefinition, inherited from its parent records the way Skate 2's
    attributes are (round 391: m_6p_14's second objective has none of its own; the goal's objective record,
    its parent, holds it)."""
    seen = set()
    while coll and coll not in seen:
        seen.add(coll)
        r = s2.records.get((cls, coll))
        if r is None:
            return None
        e = next((e for e in r.entries if e.key == G.A_OBJ_DEF and e.target is not None), None)
        if e is not None:
            return e
        coll = r.parent
    return None


def objective_hud(s2, cls, coll):
    """{key: inline value} of a Skate 2 objective's DisplayInHUD / FractionTotal, each from the nearest record of
    its parent chain that sets it (none: Skate 3 shows it, without a count)."""
    out, seen = {}, set()
    while coll and coll not in seen:
        seen.add(coll)
        r = s2.records.get((cls, coll))
        if r is None:
            break
        for e in r.entries:
            if e.key in HUD_KEYS and e.key not in out:
                if e.target is not None:
                    raise ValueError(f'{coll:016X}: display attribute {e.key:016X} is not inline')
                out[e.key] = e.value
        coll = r.parent
    return out


def hud_shown(hud):
    """Whether Skate 3 lists an objective with these display attributes (sub_82C6D5E8)."""
    return hud.get(A_DISPLAY_IN_HUD, G.BOOL_TRUE) != 0


def hud_fraction(hud):
    return (hud.get(A_FRACTION_TOTAL, 0) >> 16) & 0xFFFF


def hud_set_add(main, template, hud):
    """(set_, add) giving a clone of Skate 3 objective record <template> a Skate 2 objective's display
    attributes, typed as Skate 3's objective records declare them."""
    own = {e.key for e in main.record('challenge_objective', template).entries}
    types = getattr(main, '_hud_types', None)
    if types is None:
        types = main._hud_types = {}
        for r in main.records.values():
            for e in r.entries:
                if r.cls == G.OBJ and e.key in HUD_KEYS:
                    types.setdefault(e.key, (e.type, e.flags))
    set_, add = {}, []
    for key, value in hud.items():
        if key in own:
            set_[key] = G.v_int(value)
        else:
            add.append((key, *types[key], G.v_int(value)))
    return set_, add


def unique_trick_group(s2, coll):
    """A Skate 2 goal's A_UNIQUE_TRICK_GROUP through its local data chain (24 raw RefSpec bytes), or None when
    the chain names no trick group (objectives_shared's default has a zero collection)."""
    seen = set()
    while coll and coll not in seen:
        seen.add(coll)
        r = s2.records.get((G.LD, coll))
        if r is None:
            return None
        e = next((e for e in r.entries if e.key == A_UNIQUE_TRICK_GROUP and e.target is not None), None)
        if e is not None:
            kind, value = s2.entry_value(e)
            if kind != 'blob' or len(value.raw) != 24 or value.ptrs:
                raise ValueError(f'{coll:016X}: unique trick group is not a 24-byte RefSpec')
            return value.raw if struct.unpack_from('>Q', value.raw, 8)[0] else None
        coll = r.parent
    return None


def unique_trick_local(framework, local_template, template, raw):
    """(set_, add) for a goal's local data clone carrying Skate 2's trick group (raw RefSpec, None = nothing),
    typed as Skate 3's framework declares A_UNIQUE_TRICK_GROUP (Attrib::RefSpec)."""
    if raw is None:
        return {}, []
    decl = next(e for r in framework.records.values() if r.cls == G.LD for e in r.entries
                if e.key == A_UNIQUE_TRICK_GROUP)
    if framework.entry_value(decl)[1].raw[:8] != raw[:8]:
        raise ValueError(f'trick group class {raw[:8].hex()} is not Skate 3\'s')
    value = ('blob', G.Blob(bytes(raw[:16]) + bytes(8)))
    if any(e.key == A_UNIQUE_TRICK_GROUP for e in local_template.record(G.LD, template).entries):
        return {A_UNIQUE_TRICK_GROUP: value}, []
    return {}, [(A_UNIQUE_TRICK_GROUP, decl.type, decl.flags, value)]


def counts_objectives(lua):
    """A condition that only counts the group's completed objectives (TM Burnette's objective 0:
    ObjectiveInfo.GetTotalNumCompletedObjectives counts within the calling objective's group, sub_82C6F5A8)."""
    return 'GetTotalNumCompletedObjectives' in lua


def killed_lua(own, points, source):
    """The own-it condition (a Lua 'do ... end' block) wrapped in a local function, and Skate 2's
    KilledItScore on top: conditions with several returns or state variables keep working."""
    m = re.fullmatch(r'\s*do\b(.*)\bend\s*;?\s*', own, re.S)
    if m is None:
        raise ValueError(f'{source}: condition is not one do ... end block')
    return (f'do\n\tlocal function own_it()\n{m.group(1)}\n\tend\n'
            f'\treturn own_it() and ObjectivePoints.GetSequencePoints() >= {points};\nend;')


def s2_photos(s2, missions, roots=None, package=''):
    """(photos, {left-out source: reason}) from Skate 2's ChallengeCore."""
    names = {}
    for (cls, coll), r in s2.records.items():
        for e in r.entries:
            if e.key == h64('Name') and e.target is not None:
                names[(cls, coll)] = s2.string(e.target)

    def chain(cls, coll):
        while coll:
            r = s2.records.get((cls, coll))
            if r is None:
                return
            yield r
            coll = r.parent

    def attr(coll, key, classes=(G.CH, G.GD, G.LD)):
        for cls in classes:
            for r in chain(cls, coll):
                for e in r.entries:
                    if e.key == key:
                        return e
        return None

    def string_array(e, stride, offset):
        n = struct.unpack_from('>H', s2.bin, e.target)[0]
        out = []
        for i in range(n):
            t = s2.v.pointers.get(('bin', e.target + 8 + stride * i + offset))
            out.append(s2.string(t) if t is not None else '')
        return out

    root_keys = {h64(r) for r in (roots or [S2_PARENT])}
    children = {}
    for (cls, coll), r in s2.records.items():
        if cls == G.CH:
            children.setdefault(r.parent, []).append(coll)
    hulls_present = {n.split('/')[3] for n in missions}
    photos, left_out = [], {}
    for (cls, coll), r in sorted(s2.records.items(), key=lambda kv: names.get(kv[0], '')):
        if cls != G.CH or children.get(coll) or not any(p.collection in root_keys for p in chain(G.CH, r.parent)):
            continue
        source = names[(cls, coll)]
        if 'test' in source or ('dlc' in source and not package):
            left_out[source] = 'test or DLC photo'
            continue
        objectives = attr(coll, h64('Objectives'), (G.CH,))
        count = struct.unpack_from('>H', s2.bin, objectives.target)[0] if objectives else 0
        if count < 1:
            left_out[source] = 'no objectives'
            continue
        hull_entry = attr(coll, G.A_HULLS)
        hulls = string_array(hull_entry, 4, 0) if hull_entry else []
        hulls = list(dict.fromkeys(h for h in hulls if h))
        boundary_probe = attr(coll, A_BOUNDARY)
        if not hulls and boundary_probe is not None:
            hulls = fallback_hull(source, struct.unpack_from('>Q', s2.bin, boundary_probe.target + 8)[0], missions)
        if not hulls or any(h not in hulls_present for h in hulls):
            left_out[source] = f'no mission hull of its own ({hulls}); volumes in the world stream'
            continue
        ocls, ocoll = struct.unpack_from('>QQ', s2.bin, objectives.target + 8)
        orec = s2.records.get((ocls, ocoll))
        definition = objective_definition_entry(s2, ocls, ocoll) if orec else None
        if definition is None:
            left_out[source] = 'its objective record or condition is missing from Skate 2 data'
            continue
        # Further objectives (round 392): their conditions, text labels and values (Skate 2 keeps the shot
        # camera on objective 0, as Skate 3's own two-objective photo photo_univ_07 does).
        sequence = []
        huds = [objective_hud(s2, ocls, ocoll)]
        for i in range(1, count):
            c2, k2 = struct.unpack_from('>QQ', s2.bin, objectives.target + 8 + 24 * i)
            d2 = objective_definition_entry(s2, c2, k2)
            if d2 is None:
                break
            huds.append(objective_hud(s2, c2, k2))
            p2 = dict(s2.entry_value(d2)[1].ptrs)
            sequence.append((quote_volume_ids(p2.get(0, ''), source), p2.get(OBJ_TEXT_AT, ''),
                             p2.get(OBJ_PARAM_AT, '')))
        if len(sequence) != count - 1:
            left_out[source] = 'an objective without a condition (none inherited either)'
            continue
        ptrs = dict(s2.entry_value(definition)[1].ptrs)
        lua = quote_volume_ids(ptrs.get(0, ''), source)
        boundary = attr(coll, A_BOUNDARY)
        intro = attr(coll, h64('IntroPresentationEvents'))
        try:
            events = G.presentation_events(s2.entry_value(intro)[1], source) \
                if intro is not None and intro.target is not None else None
        except ValueError as ex:
            left_out[source] = str(ex)
            continue
        scenes = G.event_scenes(events)
        if boundary is None or not scenes or not all(scenes):
            left_out[source] = 'no challenge boundary or intro'
            continue
        debug = s2.v.pointers.get(('bin', boundary.target))
        spawn = attr(coll, A_SPAWN)
        photographer = attr(coll, A_PHOTOGRAPHER)
        vis = attr(coll, h64('VisualIndicators'))
        killed = attr(coll, h64('KilledItScore'))
        location = attr(coll, h64('Location')) or attr(coll, h64('MapStartLocation'))
        start = attr(coll, h64('StartLocation'))
        p = Photo(
            source=source, name=photo_name(source),
            title_label=s2.string(attr(coll, h64('Title')).target),
            desc_label=s2.string(attr(coll, h64('Description')).target),
            location=s2.string(location.target),
            start_location=s2.string(start.target) if start else s2.string(location.target),
            hull_sources=hulls,
            boundary=(struct.unpack_from('>Q', s2.bin, boundary.target + 8)[0],
                      s2.string(debug) if debug is not None else ''),
            spawn=s2.entry_value(spawn)[1] if spawn else None,
            photographer=photographer.value if photographer else None,
            intro=scenes[-1], intro_source=scenes[-1], intro_events=events,
            indicators=[n for n in (string_array(vis, 80, 24) if vis else []) if n],
            lua=lua, killed=killed.value if killed else 0, missions=missions,
            s2_objective_labels=[ptrs.get(12, '')],
            s2_objective_params=[ptrs.get(OBJ_PARAM_AT, '')],
            s2_shot=next((bytes(s2.bin[e.target:e.target + 144]) for e in orec.entries
                          if e.key == A_SHOT_CAMERA and e.target is not None), None))
        p.extra_intros = [ExtraIntro(f'{p.name}_c{j}', s, s) for j, s in enumerate(scenes[:-1])]
        p.volumes = [int(v) for v in re.findall(r'Volume\w*\("(\d+)"', lua)]
        p.sequence = sequence
        p.s2_objective_labels += [label for _, label, _ in sequence]
        p.s2_objective_params += [param for _, _, param in sequence]
        p.s2_shot_names = next((dict(s2.entry_value(e)[1].ptrs) for e in orec.entries
                                if e.key == A_SHOT_CAMERA and e.target is not None), {})
        if competitors := attr(coll, A_COMPETITORS):
            p.competitors = s2.entry_value(competitors)[1]
        p.unique_trick_group = unique_trick_group(s2, coll)
        p.s2_objective_hud = huds
        p.package = package
        if package:
            fe = attr(coll, G.A_FE_LOCATION, (G.GD,))
            key = struct.unpack_from('>Q', s2.bin, fe.target + 8)[0] if fe and fe.target is not None else None
            if key not in G.DLC_STREAMS:
                left_out[source] = 'unknown DLC map'
                continue
            p.stream = G.DLC_STREAMS[key]
        photos.append(p)
    return photos, left_out


def build_photo_records(main, framework, local_template, photos, ai_characters=frozenset(), known=None):
    """(bank records, framework records, {name: local record}) for the photo goals.

    ai_characters: Skate 3's ai_characters collection keys; a Skate 2 pro cameo list is carried over
    (global data, where Skate 3's races and contests keep theirs) only when every pro exists there."""
    root = h64(G.ROOT)
    bank = [main.clone('challenges', S3_GROUP, GROUP, root, set_={
        h64('Name'): G.v_str(GROUP), G.A_GLOBAL_REF: G.refspec('challenge_global_data', GROUP),
        G.A_LOCAL_REF: G.vaulted('challenge_local_data', GROUP)}),
        main.clone('challenge_global_data', S3_GROUP, GROUP, root),
        main.clone('challenge_objective', S3_GROUP, GROUP, root, set_={h64('Name'): G.v_str(GROUP)}),
        main.clone('challenge_objectives_group', S3_GROUP, GROUP, root)]
    fw = [framework.clone('challenge_local_data', S3_GROUP, GROUP, root)]

    hull_type = next(e for e in main.record('challenge_global_data', 'ots_dwtn_01').entries if e.key == G.A_HULLS)
    t_local = local_template.record(G.LD, TEMPLATE)
    vi_template = local_template.entry_value(next(e for e in t_local.entries if e.key == h64('VisualIndicators')))[1]
    intro_template = local_template.entry_value(
        next(e for e in t_local.entries if e.key == h64('IntroPresentationEvents')))[1]
    group_ref = local_template.entry_value(next(e for e in t_local.entries if e.key == A_LOCAL_GROUP_REF))[1]
    triggers = {}
    for sfx in ('_0', '_2'):
        e = next(e for e in main.record('challenge_objective', TEMPLATE + sfx).entries if e.key == A_TRIGGERS)
        triggers[sfx] = main.entry_value(e)[1].raw
    union = bytes(a | b for a, b in zip(triggers['_0'], triggers['_2']))
    competitor_type = None
    for r in main.records.values():
        e = next((e for e in r.entries if e.key == A_COMPETITORS), None)
        if r.cls == G.GD and e is not None:
            competitor_type = (e.type, e.flags)
            break
    locals_ = {}
    for p in photos:
        n = p.name
        own_reward, kill_reward = p.rewards
        bank.append(main.clone('challenges', TEMPLATE, n, h64(GROUP), set_={
            h64('Name'): G.v_str(n), G.A_GLOBAL_REF: G.refspec('challenge_global_data', n),
            G.A_LOCAL_REF: G.vaulted('challenge_local_data', n)}))
        gd_set = {
            G.A_REWARD: G.v_int(own_reward), G.A_OWN_REWARD: G.reward(own_reward),
            G.A_KILL_REWARD: G.reward(kill_reward),
            h64('Description'): G.v_str(p.desc), h64('Title'): G.v_str(p.title),
            h64('Location'): G.v_str(p.location), h64('MapStartLocation'): G.v_str(p.location),
            G.A_OWN_GROUP: G.refspec_array([('challenge_objectives_group', n + '_0')]),
            G.A_KILL_GROUP: G.refspec_array([('challenge_objectives_group', n + '_2')]),
            h64('World'): G.world_ref(G.WORLD_KEY)}
        camera_set, drop = camera_set_drop(main, TEMPLATE, p)
        gd_set.update(camera_set)
        route_add = route_attr(main, TEMPLATE, p, gd_set)
        drop.add(A_DMO_RESET)
        if p.spawn is not None and (known is None or spawn_known(p.spawn, known)):
            gd_set[A_SPAWN] = ('blob', p.spawn)
        else:
            if p.spawn is not None:
                p.notes.append('Skate 2 character spawn left out (character not in Skate 3)')
            drop.add(A_SPAWN)
        add = [(G.A_HULLS, hull_type.type, hull_type.flags, G.hull_array(p.hulls))] + route_add
        if p.competitors is not None:
            pros = [x for _, x in p.competitors.ptrs if x]
            if competitor_type and pros and all(h64(x) in ai_characters for x in pros):
                add.append((A_COMPETITORS, *competitor_type, ('blob', p.competitors)))
                p.notes.append(f'Skate 2 pro cameo(s) carried over: {pros}')
            else:
                p.notes.append(f'Skate 2 pro cameo(s) left out (not all in Skate 3 ai_characters): {pros}')
        bank.append(main.clone('challenge_global_data', TEMPLATE, n, h64(GROUP), set_=gd_set, drop=drop,
                               add=add))
        bank.append(main.clone('challenge_objectives_group', TEMPLATE, n, h64(GROUP)))
        bank.append(main.clone('challenge_objective', TEMPLATE, n, h64(GROUP), set_={h64('Name'): G.v_str(n)}))
        points = f'do\n\treturn ObjectivePoints.GetSequencePoints() >= {p.killed};\nend;'

        def killed(lua):
            # A counting objective stays as it is: in the killed-it group it counts the killed-it shots.
            return lua if counts_objectives(lua) else killed_lua(lua, p.killed, p.source)
        conditions = {'_0': p.lua, '_1': points, '_2': killed(p.lua)}
        for sfx, lua in conditions.items():
            # Multi-objective photos (round 392): own it (_0) and killed it (_2) list every Skate 2 objective,
            # as Skate 3's photo_univ_07 lists both of its objectives in each group.
            extra = [f'{n}{sfx}_p{i}' for i in range(1, len(p.sequence) + 1)] if sfx != '_1' else []
            bank.append(main.clone('challenge_objectives_group', TEMPLATE + sfx, n + sfx, h64(n), set_={
                h64('Objectives'): G.refspec_array([('challenge_objective', x) for x in [n + sfx] + extra])}))
            for i, (name, (part_lua, _, _)) in enumerate(zip(extra, p.sequence), 1):
                part_set = {h64('Name'): G.v_str(name),
                            G.A_OBJ_DEF: objective_definition(main, TEMPLATE + sfx,
                                                              part_lua if sfx == '_0' else killed(part_lua),
                                                              p.objective_label(i), p.objective_param(i)),
                            A_TRIGGERS: ('blob', G.Blob(union))}
                part_drop = {h64('VisualIndicators')}
                if p.indicators:
                    part_set[h64('VisualIndicators')] = G.visual_indicators(vi_template, p.indicators)
                    part_drop = set()
                if any(e.key == A_SHOT_CAMERA for e in main.record('challenge_objective', TEMPLATE + sfx).entries):
                    part_drop.add(A_SHOT_CAMERA)
                hud_set, hud_add = hud_set_add(main, TEMPLATE + sfx, p.s2_objective_hud[i])
                part_set.update(hud_set)
                bank.append(main.clone('challenge_objective', TEMPLATE + sfx, name, h64(n), set_=part_set,
                                       drop=part_drop, add=hud_add))
            # Every one shows Skate 2's objective text (own it, the points step, killed it: the same spot
            # with more points); the template's said 'Gap the Entrance Ramp'.
            obj_set = {h64('Name'): G.v_str(n + sfx),
                       G.A_OBJ_DEF: objective_definition(main, TEMPLATE + sfx, lua, p.objective_label(0),
                                                         p.objective_param(0))}
            obj_drop = set()
            if sfx != '_1':
                obj_set[A_TRIGGERS] = ('blob', G.Blob(union))
            if p.indicators:
                obj_set[h64('VisualIndicators')] = G.visual_indicators(vi_template, p.indicators)
            else:
                obj_drop.add(h64('VisualIndicators'))
            shot = shot_camera(main, TEMPLATE + sfx, p)
            if shot is not None:
                obj_set[A_SHOT_CAMERA] = shot
            elif any(e.key == A_SHOT_CAMERA for e in main.record('challenge_objective', TEMPLATE + sfx).entries):
                obj_drop.add(A_SHOT_CAMERA)
            # Skate 2 objective 0's display attributes where its condition runs (own it, killed it); the points
            # step (_1, Skate 3's shape: no SetFractionValue) keeps the template's.
            hud_add = []
            if sfx != '_1':
                hud_set, hud_add = hud_set_add(main, TEMPLATE + sfx, p.s2_objective_hud[0])
                obj_set.update(hud_set)
            bank.append(main.clone('challenge_objective', TEMPLATE + sfx, n + sfx, h64(n), set_=obj_set,
                                   drop=obj_drop, add=hud_add))
        local_set = {A_BOUNDARY: G.trigger(*p.boundary), h64('StartLocation'): G.v_str(p.start_location),
                     h64('IntroPresentationEvents'): intro_list_blob(intro_template, p),
                     A_LOCAL_GROUP_REF: ('blob', G.Blob(group_ref.raw[:8] + struct.pack('>Q', h64(magazine(p))) +
                                                       group_ref.raw[16:], list(group_ref.ptrs)))}
        local_drop = set()
        if p.photographer is not None:
            local_set[A_PHOTOGRAPHER] = G.v_int(p.photographer)
        if p.indicators:
            local_set[h64('VisualIndicators')] = G.visual_indicators(vi_template, p.indicators)
        else:
            local_drop.add(h64('VisualIndicators'))
        utg_set, utg_add = unique_trick_local(framework, local_template, TEMPLATE, p.unique_trick_group)
        local_set.update(utg_set)
        if p.unique_trick_group is not None:
            p.notes.append(f'Skate 2 unique-trick group {p.unique_trick_group[8:16].hex().upper()} carried (local '
                           'data): NumUniqueTrickDone counts its tricks')
        locals_[n] = local_template.clone('challenge_local_data', TEMPLATE, n, h64(GROUP),
                                          set_=local_set, drop=local_drop, add=utg_add)
    return bank, fw, locals_


def hull_geometry(missions, hulls):
    """({volume id: (min xyz, max xyz)}, [(kind, name, parent, 16 floats)]) of the named Skate 2 hulls."""
    boxes, locators = {}, []
    for path, data in missions.items():
        parts = path.split('/')
        if len(parts) < 5 or parts[3] not in hulls or not path.endswith('.xsf'):
            continue
        for _, _, (arena, _) in G.assets(data):
            for ent in G.dictionary(arena):
                if ent['kind'] != 0xEB0019:
                    continue
                o = ent['pointer']
                _, _, count = struct.unpack_from('>III', arena, o)
                for i in range(count):
                    v = o + 0x10 + 0xF0 * i
                    boxes[struct.unpack_from('>Q', arena, v + 0xC8)[0]] = (
                        struct.unpack_from('>3f', arena, v + 80), struct.unpack_from('>3f', arena, v + 96))
            locators += G.eb0009_locators(arena)
    return boxes, locators


def _norm(v):
    length = sum(c * c for c in v) ** 0.5
    return tuple(c / length for c in v) if length > 1e-6 else None


def fixed_camera(p, volumes=None, keep_out=False):
    """(position, direction, note) of a camera on the goal's spot, from its Skate 2 hull: the target is
    the box around the volumes its conditions name (else its indicators, else its boundary); the camera
    stands at eye height on the hull locator that faces the target best within CAMERA_RANGE (Skate 2
    places its photographer and observers on such locators), else 14 m back from the start locator.
    volumes: the target volumes instead of p.volumes (a race's first gates). keep_out: no camera within
    CAMERA_KEEP_OUT of the goal's start locators (and their spawn children), where the skaters stand."""
    boxes, locators = hull_geometry(p.missions or {}, set(p.hull_sources))
    locators = locators + list(getattr(p, 'arena_locators', []))   # its challenge/start locators
    named = {n: m for _, n, _, m in locators}
    stands = [m[12:15] for _, n, _, m in locators if n.split('::')[0] in (p.location, p.start_location)] \
        if keep_out else []

    def crowded(pos):
        return any((pos[0] - q[0]) ** 2 + (pos[2] - q[2]) ** 2 < CAMERA_KEEP_OUT ** 2 for q in stands)

    picked = [boxes[v] for v in (p.volumes if volumes is None else volumes) if v in boxes]
    if picked:
        lo = [min(b[0][k] for b in picked) for k in range(3)]
        hi = [max(b[1][k] for b in picked) for k in range(3)]
        how = 'condition volumes'
    else:
        points = [named[i][12:15] for i in p.indicators if i in named]
        if not points and p.boundary[0] in boxes:
            points = list(boxes[p.boundary[0]])
        if not points:
            return None
        lo = [min(q[k] for q in points) for k in range(3)]
        hi = [max(q[k] for q in points) for k in range(3)]
        how = 'indicators' if p.indicators else 'boundary'
    target = tuple((a + b) / 2 for a, b in zip(lo, hi))
    best = None
    for kind, name, _, m in locators:
        pos, fwd = m[12:15], _norm((m[8], 0.0, m[10]))
        to = (target[0] - pos[0], 0.0, target[2] - pos[2])
        dist = (to[0] ** 2 + to[2] ** 2) ** 0.5
        # Many Skate 2 photos and films name their photographer's spot (*photographer_locator*).
        photographer = 'photographer' in name.lower()
        if fwd is None or not (3.0 if photographer else CAMERA_RANGE[0]) <= dist <= CAMERA_RANGE[1]:
            continue
        if all(lo[k] <= pos[k] <= hi[k] for k in range(3)):
            continue
        facing = (fwd[0] * to[0] + fwd[2] * to[2]) / dist
        if facing < CAMERA_FACING and not photographer:
            continue
        if crowded(pos):
            continue
        score = (not photographer, abs(dist - CAMERA_DISTANCE), -facing)
        if best is None or score < best[0]:
            best = (score, name, pos)
    if best is not None:
        position = (best[2][0], best[2][1] + CAMERA_EYE, best[2][2])
        note = f'camera on locator {best[1]} looking at the {how}'
    else:
        start = named.get(p.start_location) or named.get(p.location)
        if start is None:
            return None
        away = _norm((start[12] - target[0], 0.0, start[14] - target[2])) or (0.0, 0.0, 1.0)
        position = (target[0] + away[0] * CAMERA_DISTANCE, target[1] + 4.0, target[2] + away[2] * CAMERA_DISTANCE)
        note = f'camera {CAMERA_DISTANCE:g} m from the {how} toward the start locator'
    direction = _norm(tuple(t - c for t, c in zip(target, position)))
    if direction is None:
        return None
    return position, direction, note


def camera_values(p, volumes=None, keep_out=False):
    """{attribute: value} for the goal's fixed camera, or {} (the caller then clears the flag)."""
    cam = fixed_camera(p, volumes, keep_out)
    if cam is None:
        p.notes.append('no fixed camera (no target or locator in its hull): camera flag cleared')
        return {}
    position, direction, note = cam
    p.notes.append(note)
    p.camera = dict(position=[round(c, 3) for c in position], direction=[round(c, 4) for c in direction])
    return {A_CAMERA_POSITION: ('blob', G.Blob(struct.pack('>4f', *position, 0.0))),
            A_CAMERA_DIRECTION: ('blob', G.Blob(struct.pack('>4f', *direction, 0.0)))}


def camera_set_drop(main, template, p, volumes=None, keep_out=False):
    """(set_, drop) for the camera attributes of a clone of template's global data."""
    values = camera_values(p, volumes, keep_out)
    if values:
        return values, set()
    flag = next((e for e in main.record('challenge_global_data', template).entries if e.key == A_CAMERA_FLAG), None)
    # A bool reads back as its word (true = 0x01000000), so false is word 0.
    return ({A_CAMERA_FLAG: G.v_int(0)} if flag is not None else {}), set(A_TEMPLATE_VECTORS)


def spawn_known(blob, known):
    """True when every character a tGlobalSpawnCharacterInf entry spawns exists in Skate 3."""
    n, _, stride = struct.unpack_from('>HHH', blob.raw, 0)
    return all(struct.unpack_from('>QQ', blob.raw, 8 + stride * i) in known for i in range(n))


def magazine(p):
    """Skate 3 magazine layout record (skatercollections, class 60510D20032AEBE9) the finished photo
    prints in: each retail photo has its own; Skate 2's are Thrasher or SBM shoots, so the matching
    generic single-page layout."""
    if 'thrasher' in p.source:
        return 'magazine_singlepage_thrasher'
    if '_sbm' in p.source or '_sm_' in p.source:
        return 'magazine_singlepage_sbm'
    return 'magazine_singlepage_fullpage'


def route_kind(p):
    return 'film' if p.dlc == 'film' else 'photo'


def route_name(p):
    """Skate 3's route name for this goal (sub_82566548), or None without a route."""
    return f'ch_{route_kind(p)}_dwtn_{p.route_index:02d}' if p.route_index else None


def route_path(p):
    return f'{ROUTE_DIR}/AIPATH_Challenge_{route_name(p)}.rx2'


# Each AIPATH arena's 0x00EB0014 object holds N path records of 0x60 bytes; record +0x20 is the path's 16-byte
# key. Skate 3 (sub_82566548 builds the selector at route object +20: 01, district, type, index, '*', path -1):
#   01 | district 4 chars ('dwtn') | type | route index | variant tag, 8 bytes | path number
# with type 0 1-Up, 1 cap, 3 demo, 5 film, 6 FTL, 11 photo, 12 race, 15 street, 16 vert (every Skate 3 route).
# Skate 2's key is 01/03 | chapter | letter | Skate 2 kind | goal number | variant tag, 10 bytes | path number
# (Hit And Bounce m_4e_01: 01 04 'e' 12 01 'A'...). Log 397: its route loaded (ch_film_dwtn_10), the script
# spawned both pros and ran StartPath, and no path matched: the pros stood still. Path records and their
# 44-byte nodes have the same layout in both games; only the key is rewritten.
ROUTE_TYPES = {'1up': 0, 'cap': 1, 'demo': 3, 'film': 5, 'ftl': 6, 'photo': 11, 'race': 12, 'skate': 13,
               'street': 15, 'vert': 16}
ROUTE_DISTRICT = b'dwtn'
AIPATH_TYPE = 0x00EB0014
AIPATH_RECORD = 0x60
AIPATH_KEY_AT = 0x20


def skate3_route(data: bytes, kind: str, index: int) -> bytes:
    """Skate 2 AIPATH arena with every path key rewritten to Skate 3's ch_<kind>_dwtn_<index> key."""
    if data[:8] != b'\x89RW4xb2\0':
        raise ValueError('AI route: not an RW4 arena')
    out = bytearray(data)
    count, dictionary = struct.unpack_from('>I', data, 0x20)[0], struct.unpack_from('>I', data, 0x30)[0]
    objects = [struct.unpack_from('>I', data, dictionary + i * 0x18)[0] for i in range(count)
               if struct.unpack_from('>I', data, dictionary + i * 0x18 + 20)[0] == AIPATH_TYPE]
    if len(objects) != 1:
        raise ValueError(f'AI route: {len(objects)} path objects')
    base = objects[0]
    paths, first = struct.unpack_from('>II', data, base)
    for i in range(paths):
        at = base + first + i * AIPATH_RECORD + AIPATH_KEY_AT
        key = data[at:at + 16]
        if key[0] in (0, 1) and key[1:5] == ROUTE_DISTRICT:
            raise ValueError('AI route: already a Skate 3 key')
        tag = key[5:15].rstrip(b'\0')
        if len(tag) > 8:
            raise ValueError(f'AI route: variant tag {tag!r} longer than 8 bytes')
        out[at:at + 16] = (bytes([1]) + ROUTE_DISTRICT + bytes([ROUTE_TYPES[kind], index]) +
                           tag.ljust(8, b'\0') + key[15:16])
    return bytes(out)


def s2_route_path(source, kind):
    """m_4e_01_spotfilm -> data/content/aipaths/AIPATH_Challenge_m_4e_01_spotfilm.rx2."""
    return f"{ROUTE_DIR}/AIPATH_Challenge_{'_'.join(source.split('_')[:3])}_{kind}.rx2"


def assign_routes(goals, routes):
    """Give each goal with a Skate 2 route its payload and a unique index (per type, by name)."""
    by_kind = {}
    for p in goals:
        kinds = ('spotfilm', 'film') if route_kind(p) == 'film' else ('photo',)
        data = next((routes[s2_route_path(p.source, k)] for k in kinds if s2_route_path(p.source, k) in routes), None)
        if data is not None:
            by_kind.setdefault(route_kind(p), []).append((p, data))
    for kind, items in by_kind.items():
        for i, (p, data) in enumerate(sorted(items, key=lambda x: x[0].name)):
            p.route, p.route_index = data, ROUTE_INDEX_FIRST + i
            p.notes.append(f'Skate 2 AI skater route shipped as {route_name(p)}')


def route_attr(main, template, p, gd_set):
    """Sets (or returns the add entry for) the route index; [] when the goal has no route."""
    if not p.route_index:
        return []
    value = G.v_int(p.route_index << 24)
    if any(e.key == A_ROUTE_INDEX for e in main.record('challenge_global_data', template).entries):
        gd_set[A_ROUTE_INDEX] = value
        return []
    return [(A_ROUTE_INDEX, *ROUTE_INDEX_TYPE, value)]


def shot_camera(main, template, p):
    """The objective's HighlightDefinition (A_SHOT_CAMERA): the replay of the trick and its photo shots, or
    None (dropped, inheriting the group's) when Skate 2 has none or the template objective lacks it."""
    e = next((e for e in main.record('challenge_objective', template).entries if e.key == A_SHOT_CAMERA), None)
    if e is None or p.s2_shot is None:
        return None
    if len(p.s2_shot) != 144 or main.span(e.target) < 144:
        raise ValueError(f'{p.source}: unexpected photo shot camera size')
    return ('blob', skate3_highlight(main, main.entry_value(e)[1], p))


SHOT_SLOTS = (0x10, 0x50)        # 64-byte slots: +0 scene name, +4 flags, +0x10 position, +0x20 aim


def skate3_scene_names(main):
    """Every replay scene Skate 3's own highlights name (photo_generic_wide, highlight_generic_front, ...)."""
    names = set()
    for r in main.records.values():
        for e in r.entries:
            if e.key == A_SHOT_CAMERA and e.target is not None:
                names |= {name for _, name in main.entry_value(e)[1].ptrs if name}
    return names


def skate3_highlight(main, template, p):
    """HighlightDefinition: +0 window (s), +4 step, two 64-byte slots at +0x10 / +0x50, each a replay scene
    name (+0, the camera sequence with the photo flashes), flags (+4), camera position (+0x10) and aim
    (+0x20: Skate 3 a unit direction or zero, Skate 2 a look-at point).
    Log 385: Skate 2's struct copied as bytes had lost its scene names (photo_out_m_1a_05_photo_rail ...,
    Skate 2 scenes Skate 3 lacks), so no shot sequence ran; logs 378/380 had choices because the template's
    'photo_generic_wide' was still there. Now: the template's timing and scene names (a Skate 2 name only
    where Skate 3's own highlights use it), Skate 2's slot flags and camera positions, zero aim (Skate 3's
    default framing, as photo_dwtn_01_0)."""
    known = getattr(main, '_skate3_scene_names', None)
    if known is None:
        known = main._skate3_scene_names = skate3_scene_names(main)
    raw = bytearray(template.raw)
    names = dict(template.ptrs)
    s2_names = dict(getattr(p, 's2_shot_names', {}))
    for slot in SHOT_SLOTS:
        struct.pack_into('>I', raw, slot + 4, struct.unpack_from('>I', p.s2_shot, slot + 4)[0])
        struct.pack_into('>3f', raw, slot + 0x10, *struct.unpack_from('>3f', p.s2_shot, slot + 0x10))
        struct.pack_into('>3f', raw, slot + 0x20, 0.0, 0.0, 0.0)
        if s2_names.get(slot) in known:
            names[slot] = s2_names[slot]
    return G.Blob(bytes(raw), sorted(names.items()))


OBJ_TEXT_AT = 12                                 # tObjectiveDefinition: +0 Lua condition, +12 text label
OBJ_PARAM_AT = 16                                # +16 text parameter (Skate 3: e.g. '60000'; Skate 2: '8')


def objective_definition(main, template, lua, label=None, param=None):
    """The template's tObjectiveDefinition with its condition (+0) and, unless None, its text label (+12) and
    text parameter (+16) replaced."""
    entry = next(e for e in main.record('challenge_objective', template).entries if e.key == G.A_OBJ_DEF)
    kind, blob = main.entry_value(entry)
    offsets = dict(blob.ptrs) if kind == 'blob' else {}
    if kind != 'blob' or 0 not in offsets or (label is not None and OBJ_TEXT_AT not in offsets) or \
            (param is not None and OBJ_PARAM_AT not in offsets):
        raise ValueError(f'{template}: unexpected objective definition')
    new = {0: lua, **({OBJ_TEXT_AT: label} if label is not None else {}),
           **({OBJ_PARAM_AT: param} if param is not None else {})}
    return ('blob', G.Blob(blob.raw, [(o, new.get(o, s)) for o, s in blob.ptrs]))


def photo_files(photos, arenas):
    """Hull files (renamed), location tables, generated stream tiles and boundaries; {name: (cells,
    volumes)} of each photo's hulls and the arena of each challenge locator."""
    files, cells, used = [], {}, set()
    for p in photos:
        homes = [a for a, (_, locs) in arenas.items() if any(k == 'G' and n == p.location for k, n, _, _ in locs)]
        if getattr(p, 'location_arena', None) in homes:
            homes = [p.location_arena]          # several copies, all moved onto this one (build_package)
        if len(homes) != 1:
            raise ValueError(f'{p.source}: challenge locator {p.location} in {homes}')
        p.locator_file = homes[0]
        used.add(homes[0])
        locs, vols, boxes = [], [], {}
        for hull, source_hull in zip(p.hulls, p.hull_sources):
            prefix = f'data/content/missions/{source_hull}/'
            cell = p.missions[prefix + 'cSim_Global.xsf']
            l, v = G.cell_contents(cell)
            locs += l
            vols += v
            boxes.update(G.eb0019_boxes_of(cell))
            for path in sorted(x for x in p.missions if x.startswith(prefix)):
                leaf = path[len(prefix):]
                if leaf.lower().startswith(source_hull.lower() + '_'):
                    leaf = hull + leaf[len(source_hull):]
                if leaf == f'{hull}_Sim.loc':
                    continue
                files.append((f'data/content/missions/{hull}/{leaf}', p.missions[path]))
            files.append((f'data/content/missions/{hull}/{hull}_Sim.loc',
                          G.loc_xml([x for x in l if x[0] == 'G'], True)))
        cells[p.name] = (locs, vols)
        known = {n for _, n, _, _ in locs} | {n for _, n, _, _ in arenas[homes[0]][1]}
        missing = [n for n in p.indicators if n not in known]
        if missing:
            p.indicators = [n for n in p.indicators if n in known]
            p.notes.append(f'indicator locator(s) {missing} in no packaged hull or arena; left out')
        loc = next(m for k, n, _, m in arenas[homes[0]][1] if k == 'G' and n == p.location)
        points = [(loc[12], loc[14])]
        for vid in [p.boundary[0]] + p.volumes:
            if vid in boxes:
                lo, hi = boxes[vid]
                points += [(lo[0], lo[2]), (hi[0], hi[2])]
        files.append((f'data/stream/{p.name}.xml', G.generated_stream_xml(points)))
        files.append((f'data/boundary/{p.name}.xml', G.generated_boundary_xml(points, margin=40.0)))
    return files, cells, used


# Skate 2 career tokens Skate 3's text formatter does not fill. {0:DEMOSPONSOR} (the demo contest m_6p_01:
# Skate 2 names the board company that invited you) reads as a plain sponsor. Per language, in order.
CAREER_TOKENS = {
    'English': [(b'{0:DEMOSPONSOR} Demo', b'Sponsor Demo'), (b'{0:DEMOSPONSOR}', b'a sponsor')],
    'French': [(b' comme {0:DEMOSPONSOR}', b''), (b'{0:DEMOSPONSOR}', b'sponsor')],
    'German': [(b'nimmt {0:DEMOSPONSOR} dich', b'nimmt dich ein Sponsor'), (b'{0:DEMOSPONSOR}-Demo', b'Sponsoren-Demo'),
               (b'{0:DEMOSPONSOR}', b'Sponsor')],
    'Italian': [(b'{0:DEMOSPONSOR}', b'sponsor')],
    'Spanish': [(b'un patrocinio de {0:DEMOSPONSOR}', b'un patrocinio'), (b'{0:DEMOSPONSOR}', b'patrocinadores')],
    'Dutch': [(b'voor {0:DEMOSPONSOR} ', b'voor sponsors'), (b'bij {0:DEMOSPONSOR}', b'bij een sponsor'),
              (b'{0:DEMOSPONSOR}', b'sponsor')],
}


def career_text(text, lang):
    for old, new in CAREER_TOKENS.get(lang, ()):
        text = text.replace(old, new)
    return text


def photo_texts(photos, misc_boot, dlc_packs=None):
    """{language: {label: text}}: Skate 2's own title and description (a DLC goal's from its package)."""
    tables = {lang: G.read_label_table(misc_boot[f'data/fe/languages/{lang.lower()}/LANGUAGE_{lang}_Global_skate2ng.BIN'])
              for lang in G.EUROPEAN}
    import build_nsv_dlc as dlc
    texts = {lang: {} for lang in dlc.LANGUAGES}
    pack_tables = {}
    for archive, pk in (dlc_packs or {}).items():
        lp = pk['lang_pack']
        pack_tables[archive] = {lang: G.read_label_table(pk['languages'][
            f'data/fe/languages/{lang.lower()}/LANGUAGE_{lang}_{lp}_skate2ng-dlc_{lp}.BIN']) for lang in G.EUROPEAN}
    for p in photos:
        src = pack_tables[p.package] if getattr(p, 'package', '') else tables
        en = src['English']
        for lang in G.EUROPEAN:
            t = src[lang]
            title = t.get(dlc.label_id(p.title_label)) or en.get(dlc.label_id(p.title_label)) or b''
            desc = t.get(dlc.label_id(p.desc_label)) or en.get(dlc.label_id(p.desc_label)) or b''
            if not title or not desc:
                raise ValueError(f'{p.source}: missing {lang} text')
            texts[lang][p.title], texts[lang][p.desc] = career_text(title, lang), career_text(desc, lang)
            for i, s2_label in enumerate(p.s2_objective_labels):
                if not s2_label:
                    continue
                text = t.get(dlc.label_id(s2_label)) or en.get(dlc.label_id(s2_label)) or b''
                if not text:
                    raise ValueError(f'{p.source}: objective text {s2_label} missing ({lang})')
                texts[lang][p.objective_label(i)] = text
        for label in [p.title, p.desc] + [p.objective_label(i) for i, s in enumerate(p.s2_objective_labels) if s]:
            texts['Largest'][label] = max((texts[lang][label] for lang in G.EUROPEAN), key=len)
            texts['Japanese'][label] = b''
            texts['Labels'][label] = label.encode()
    return texts


def validate_photos(data, photos, cells, arenas):
    for p in photos:
        locs, vols = cells[p.name]
        if p.boundary[0] not in vols:
            raise ValueError(f'{p.name}: challenge boundary {p.boundary[0]:016X} not in its hulls')
        missing = [v for v in p.volumes if v not in vols]
        if missing:
            p.notes.append('condition volume(s) outside its hulls: ' + ', '.join(f'{v:016X}' for v in missing))
        names = {n for _, n, _, _ in locs} | {n for _, n, _, _ in arenas[p.locator_file][1]}
        for n in p.indicators + [p.start_location] + list(getattr(p, 'locators', [])):
            if n not in names:
                raise ValueError(f'{p.name}: locator {n} not in its hulls or arena')
        for h in p.hulls:
            if len(h) > G.HULL_NAME_MAX or f'data/content/missions/{h}/cSim_Global.xsf' not in data:
                raise ValueError(f'{p.name}: hull {h} not packaged')
    return f'{len(photos)} photo goals: boundaries in their hulls, start and indicator locators packaged'
