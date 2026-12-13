"""Skate 2 single-player photo goals for the New San Van goals package (first attempt).

Both games run photo goals on the same state graph (challenge_stategraph/photo_skate2) with the
same attributes: photographer spawn (tGlobalSpawnCharacterInf), challenge boundary, intro event,
start locator, visual indicators and Lua objectives. Each Skate 2 photo with its own mission hull
and one objective clones Skate 3's photo_dwtn_01 family (as the Own the Spots clone ots_dwtn_01)
under the type group nsv_goals_photos (cloned from Skate 3's 'photos'):

  objectives group <goal>_0 (own it)    <- the Skate 2 condition (volume IDs quoted)
  objectives group <goal>_1             <- 'sequence points >= KilledItScore' (Skate 3's _1 shape)
  objectives group <goal>_2 (killed it) <- the Skate 2 condition and that points check (one objective; with several,
                                           Skate 2's conditions and the group's PointRequirement, round 453)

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
# A fixed camera farther than this from the goal's sign-up locator stands in an area not loaded at the sign-up
# (round 429: San Van-A-Slamma's stadium interior, 3364 m; Mountain Mayhem's 605 m camera shows its contest).
SIGNUP_CAMERA_REACH = 1500.0                     # m
# Races, follow-the-leader and contests (round 372): the walk-up sign-up shows the goal's fixed camera, and the
# skater (and AI competitors) stand on the goal's start locators: no camera on them.
CAMERA_KEEP_OUT = 3.0                            # m (horizontal) from any start/spawn locator
RACE_CAMERA_GATES = 2                            # a race's camera frames its first gates
A_LOCAL_GROUP_REF = 0x52FC1A3F4D7EF1D8          # local data RefSpec naming the goal collection
A_TRIGGERS = 0xD4965ED3BD43EC44                 # tObjectiveTriggers (events that re-evaluate)
# tObjectiveTriggers (20 bytes): one byte per event on which the group evaluates the objective's condition, then a
# word no code of either game reads. The group evaluation (Skate 3 sub_82C6E4B0, Skate 2 sub_82B2E100) runs an
# objective only when sub_82C6FBB8 finds an event byte set in both the event and the objective. Each message
# handler sets its own byte (the same layout in both games): 1 SequenceComplete (the line lands, sub_82C6DB50),
# 2 TriggerEnter, 9 AirCompleted, 10 GrindCompleted, 12 every frame (sub_82C6F998), 4 the second pass after an
# objective completed. Round 429: Skate 2's photos evaluate on their own bytes (20 of 28 only when the line lands;
# the 8 that run every frame check ObjectiveLocomotion.SequenceCompleted themselves).
EV_SEQUENCE_COMPLETE, EV_UPDATE = 1, 12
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
# Which awarded points an objective keeps (round 421, user: Boot Camp's ~440-point grind line gave 2856 / 3348):
# 'PointsValid', a Lua function (12-byte value: +0 text, +8 name) each objective evaluates when points are awarded;
# while it returns true the points go to the objective (GetAccumulatedPoints sums them). Skate 2's spot films
# inherit spot_film's 'return ObjectivePoints.IsSequenceCompletePoints();' (only the line that completes the
# objective counts; its DLC films dist_parkade_spotfilms etc. IsSequenceNewlyCompletePoints, spot photos
# spot_photo's too); our parts cloned film_dwtn_01_0, whose chain ends at Skate 3's default 'return true;' (every
# line since the countdown counted). IsSequenceCompletePoints / IsSequenceNewlyCompletePoints are the same code in
# both games (Skate 2 82B24160 / 82B241E0, Skate 3 82C65230 / 82C652A0: the sequence's complete byte +8, and
# +8 and +9). objective_hud() carries Skate 2's inherited text under this key; hud_set_add() writes it.
A_POINTS_VALID = 0x41CBF3F0889DE6B3              # 'PointsValid'


@dataclass
class ExtraIntro:
    """build_intros' entry for a scene of a goal's intro list other than its own intro."""
    name: str
    intro: str                                   # renamed by build_intros when Skate 3 ships the name
    source: str = ''                             # the scene's Skate 2 name
    dlc: str = 'photo'
    nis_number: int = 0
    notes: list = field(default_factory=list)


@dataclass
class ReelScene:
    """build_intros' entry for a Skate 2 photo reel scene (a HighlightDefinition slot's scene, the camera of the
    trick's replay and its photo shots): appended like the intros, or Skate 3's own copy when it still ships the
    name. build_intros sets available (False: in no Skate 2 scene table)."""
    name: str
    intro: str
    dlc: str = 'reel'
    nis_number: int = 0
    available: bool = None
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
    indicator_kinds: dict = field(default_factory=dict)  # {locator: Skate 2 type / colour} (G.indicator_kinds)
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
    # {slot offset: ReelScene} for every slot naming a Skate 2 scene: Skate 2's per-goal photo_out_* /
    # photo_killed_* scenes, eye on the goal's spot (round 431: No Mugshots Please's too, see skate3_highlight).
    reels: dict = field(default_factory=dict)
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
    # Per objective, Skate 2's tObjectiveTriggers (20 bytes, objective_triggers): the events it is evaluated on.
    s2_triggers: list = field(default_factory=list)
    # Per objective, (Skate 3 activation mode, ScoringBoundary Blob or None) from Skate 2's (objective_activation).
    s2_activation: list = field(default_factory=list)
    # The film parts' activation as built (film_part_activation; photos: unused).
    part_activation: list = field(default_factory=list)
    # Skate 2's challenge PointRequirement: its MakeObjectives (82B2BF70) appends the points objective to the
    # Objectives list when it is set (Poop Deck Pool 750), so Own It also needs that many points (0 = none).
    own_points: int = 0
    # Skate 2's session-marker restart flag (A_MARKER_RESETS; None = not set in its chain).
    marker_resets: object = None
    # Skate 2's KilledItScore where KILLED_IT_TARGETS sets killed (0 = killed is Skate 2's).
    s2_killed: int = 0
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
        kill = self.s2_killed or self.killed           # the tier of Skate 2's score (KILLED_IT_TARGETS)
        own = 1875 if kill <= 1100 else 2500 if kill <= 1600 else 3125
        return own, own * 4

    @property
    def own_points_label(self):
        """Our label for the Own It objective's text naming its point requirement ('' = Skate 2's text)."""
        return f'ID_CHALLENGE_{self.name.upper()}_OWN_0' if self.source in OWN_POINTS_TEXTS else ''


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
# Round 456 (user, log 544.1: Just Get Up There completed as soon as the skater pushed off): Skate 2 hands the DMO
# calls bare numbers (m_1a_06: DMOs.AddDMOVolumeTester(11020444654411825821), the goal's movable ramp
# 98F07C063D11C29D; DMOs.IsDMOInVolume(tester, 2051882036201222, 'DIST_Projects|...spotvolume05')). Skate 3's
# AddDMOVolumeTester takes a uint64 guid ('bad argument #1 to AddDMOVolumeTester (uint64_tMetaTable expected,
# got number)') and its scripts build it with DMOs.CreateGuid("<decimal>") and quote IsDMOInVolume's volume id; a
# condition that errors counts as met (sub_82C75EC8 returns the definition's default), so the error completed the
# goal. dmo_guid_args writes Skate 3's form.
UNQUOTED_DMO_ID = re.compile(r'DMOs\s*\.\s*\w+\s*\([^()]*(?<!["\w])\d{6,}(?!["\w])')


def dmo_guid_args(text):
    """Skate 2's DMOs calls in Skate 3's argument form: AddDMOVolumeTester(N) -> AddDMOVolumeTester(
    DMOs.CreateGuid("N")), IsDMOInVolume(tester, N, name) -> IsDMOInVolume(tester, "N", name)."""
    text = re.sub(r'(DMOs\s*\.\s*AddDMOVolumeTester\s*\(\s*)(\d{6,})(\s*\))', r'\1DMOs.CreateGuid("\2")\3', text)
    return re.sub(r'(DMOs\s*\.\s*IsDMOInVolume\s*\([^,()]*,\s*)(\d{6,})(?=\s*[,)])', r'\1"\2"', text)


# Round 456 (user, log 544: Train Hopping and Trees Are Your Friend never completed; The Bowels Of MongoCorp
# completed late and its reel held only the landing). Objective activation (challenge_objective attribute
# D7332063BE5CC0EB, read by sub_82C5FA58 / Skate 2 82B22798) says when an objective is evaluating (state 4) and
# collecting the volumes it enters (EnteredVolume / EnteredVolumesInOrder, list +1696). Skate 3 inserted a mode at 1,
# so Skate 2's numbers are one lower from 1 on (both games' handlers read, same layout):
#   Skate 3 0 = Skate 2 0  always evaluating (restart sub_82C75850 / 82B34A28: state 4, else state 2)
#   Skate 3 1 = (none)     the script turns it on (sub_82C61158)
#   Skate 3 2 = Skate 2 1  while inside the objective's ScoringBoundary (enter sub_82C74290 / 82B337FC, exit
#                          sub_82C74450: back to state 2, the list starting again)
#   Skate 3 3 = Skate 2 2  from entering the ScoringBoundary on
#   Skate 3 4 = Skate 2 3  from a wipeout (sub_82C71BD8 / 82B31490) to its end (sub_82C6D890 / 82B2D658)
#   Skate 3 5 = Skate 2 4  during a line: SequenceBegin (sub_82C6DA68 / 82B2D72C) to SequenceComplete
#                          (sub_82C6DB50 / 82B2D9FC), which also clears the volume list
# Every photo kept its template's 5 (photo_dwtn_01_0) on own it and 0 on killed it: Train Hopping (Skate 2 1:
# inside its trolley-bay boundary) needed all three gap volumes inside one line, and the line had ended by the
# second; Bowels (Skate 2 0) counts three frames after SequenceCompleted(), which under 5 ran in the NEXT line, so
# the goal completed there and the reel (latest SequenceBegin to the completion) held only that landing.
S2_ACTIVATION_TO_S3 = {0: 0, 1: 2, 2: 3, 3: 4, 4: 5}
A_ACTIVATION = G.A_ACTIVATION
A_SCORING_BOUNDARY = 0xFC7C6353408B885C          # 'ScoringBoundary' (tTriggerVolumeInstanceID; sub_82C5FCB0 / 82B22AD0)
BOUNDARY_MODES = (2, 3)                          # the Skate 3 modes that read ScoringBoundary


def objective_activation(s2, cls, coll):
    """(Skate 3 activation mode, Skate 2 ScoringBoundary Blob or None) of a Skate 2 objective, each from the nearest
    record of its parent chain that sets it (no record sets the mode: 0, the default both games read)."""
    mode, boundary, seen = None, None, set()
    while coll and coll not in seen:
        seen.add(coll)
        r = s2.records.get((cls, coll))
        if r is None:
            break
        for e in r.entries:
            if e.key == A_ACTIVATION and mode is None:
                mode = e.value
            elif e.key == A_SCORING_BOUNDARY and boundary is None and e.target is not None:
                boundary = s2.entry_value(e)[1]
        coll = r.parent
    mode = 0 if mode is None else mode
    if mode not in S2_ACTIVATION_TO_S3:
        raise ValueError(f'{coll:016X}: Skate 2 activation {mode} has no Skate 3 mode')
    return S2_ACTIVATION_TO_S3[mode], boundary


def own_point_requirement(s2, coll):
    """Skate 2's challenge PointRequirement through its parent chain (0 when none sets it or it is 0)."""
    seen = set()
    while coll and coll not in seen:
        seen.add(coll)
        r = s2.records.get((G.CH, coll))
        if r is None:
            break
        e = next((e for e in r.entries if e.key == h64('PointRequirement')), None)
        if e is not None:
            return max(int(e.value), 0)
        coll = r.parent
    return 0


def activation_set_add(main, template, activation):
    """(set_, add) giving a clone of Skate 3 objective record <template> a Skate 2 objective's activation, and its
    ScoringBoundary where the mode reads it, typed as Skate 3's records declare them."""
    mode, boundary = activation
    want = {A_ACTIVATION: G.v_int(mode)}
    if mode in BOUNDARY_MODES:
        if boundary is None:
            raise ValueError(f'{template}: activation {mode} needs a ScoringBoundary')
        want[A_SCORING_BOUNDARY] = ('blob', G.Blob(bytes(boundary.raw), list(boundary.ptrs)))
    own = {e.key for e in main.record('challenge_objective', template).entries}
    types = getattr(main, '_activation_types', None)
    if types is None:
        types = main._activation_types = {}
        for r in main.records.values():
            for e in r.entries:
                if r.cls == G.OBJ and e.key in (A_ACTIVATION, A_SCORING_BOUNDARY):
                    types.setdefault(e.key, (e.type, e.flags))
    set_, add = {}, []
    for key, value in want.items():
        if key in own:
            set_[key] = value
        else:
            add.append((key, *types[key], value))
    return set_, add

_LUA_TOKEN = re.compile(r'\s*(?:(?P<num>\d+(?:\.\d*)?(?:[eE][-+]?\d+)?)|(?P<name>[A-Za-z_]\w*)'
                        r'|(?P<str>"(?:[^"\\\n]|\\.)*"|\'(?:[^\'\\\n]|\\.)*\')'
                        r'|(?P<op>==|~=|<=|>=|\.\.\.|\.\.|[-+*/%^<>()\[\]{}.:,#=;]))')
LUA_ARITHMETIC_OPS = ('+', '-', '*', '/', '%', '^', '..')
LUA_COMPARISON_OPS = ('==', '~=', '<=', '>=', '<', '>')


def _lua_tokens(text):
    """[(kind, text, start, end)] of a comment-free Lua chunk (enough of Lua 5.1's lexer for conditions)."""
    toks, i = [], 0
    while i < len(text):
        m = _LUA_TOKEN.match(text, i)
        if m is None or m.lastgroup is None:
            i += 1
            continue
        toks.append((m.lastgroup, m.group(m.lastgroup), m.start(m.lastgroup), m.end()))
        i = m.end()
    return toks


def _lua_operand_end(toks, j):
    """Index past one Lua unary operand starting at toks[j]: unary operators, then a name, number, string or
    bracketed expression with its '.name', ':name', '(...)' and '[...]' suffixes."""
    while j < len(toks) and toks[j][1] in ('not', '-', '#'):
        j += 1
    if j >= len(toks):
        return j

    def close(j):
        opener = toks[j][1]
        closer, depth = {'(': ')', '[': ']'}[opener], 0
        while j < len(toks):
            depth += (toks[j][1] == opener) - (toks[j][1] == closer)
            j += 1
            if depth == 0:
                break
        return j
    if toks[j][1] == '(':
        j = close(j)
    elif toks[j][0] in ('name', 'num', 'str') and toks[j][1] not in _LUA_RESERVED:
        j += 1
    else:
        return j
    while j < len(toks):
        if toks[j][1] in ('.', ':') and j + 1 < len(toks) and toks[j + 1][0] == 'name':
            j += 2
        elif toks[j][1] in ('(', '['):
            j = close(j)
        else:
            break
    return j


_LUA_RESERVED = {'and', 'break', 'do', 'else', 'elseif', 'end', 'false', 'for', 'function', 'if', 'in', 'local',
                'nil', 'not', 'or', 'repeat', 'return', 'then', 'true', 'until', 'while'} - {'false', 'true', 'nil'}


def misparsed_not(text):
    """The 'not <operand> <binary operator> ...' expressions of a comment-free Lua condition: Lua 5.1's 'not'
    binds tighter than every binary operator but 'and' / 'or', so 'not X >= 3' is '(not X) >= 3', a boolean
    compared with a number: a run-time error, and Skate 2 and 3 both count a condition that errors as met
    (sub_82C75EC8 returns the definition's default, 1 for objectives). Round 412: Gonz Gap's three parts
    (m_2x_02_spotfilm_park_02_1..3, 'if( not ObjectiveInfo.NumUniqueTrickDone() >= k )') are the only ones in
    Skate 2 (base and DLC); all three were met by the first clean flip over the gap."""
    toks, out = _lua_tokens(text), []
    for j, t in enumerate(toks):
        if t[0] == 'name' and t[1] == 'not':
            k = _lua_operand_end(toks, j + 1)
            if k < len(toks) and toks[k][1] in LUA_ARITHMETIC_OPS + LUA_COMPARISON_OPS:
                end = _lua_operand_end(toks, k + 1)
                out.append(' '.join(text[t[2]:toks[min(end, len(toks)) - 1][3]].split()))
    return out


def fix_not_precedence(text):
    """text with each 'not <operand> <ordering or arithmetic operator> ...' (always a run-time error: see
    misparsed_not) read the way its author meant it: 'not X >= k' -> 'not (X >= k)'. The bracket closes after
    the comparison's right-hand side (its operand and any arithmetic / concatenation on it). 'not X == Y' is
    valid Lua and left alone."""
    toks = _lua_tokens(text)
    spans = []
    for j, t in enumerate(toks):
        if not (t[0] == 'name' and t[1] == 'not'):
            continue
        k = _lua_operand_end(toks, j + 1)
        if k >= len(toks) or toks[k][1] not in LUA_ARITHMETIC_OPS + ('<=', '>=', '<', '>'):
            continue

        def comparand(i):
            i = _lua_operand_end(toks, i)
            while i < len(toks) and toks[i][1] in LUA_ARITHMETIC_OPS:
                i = _lua_operand_end(toks, i + 1)
            return i
        end = comparand(j + 1)
        if end < len(toks) and toks[end][1] in LUA_COMPARISON_OPS:
            end = comparand(end + 1)
        spans.append((toks[j + 1][2], toks[end - 1][3]))
    for start, stop in sorted(spans, reverse=True):
        text = text[:start] + '(' + text[start:stop] + ')' + text[stop:]
    return text


# Round 432 (user, log 526: Alien Manual Shop's first objective completed on a plain manual on the flat): Skate 2's
# two-direction conditions follow each way through numbered vars (Launch / Launch2, Land / Land2, BadVol / BadVol2).
# m_4d_01's first objective completes its second way with 'not vars.BadVol', the first way's flag, never set on
# that way (it sets BadVol2), so the land -> launch way ignored the two bad volumes beside the obstacle; its second
# objective reads BadVol2. The only such slip in Skate 2's film, team film and photo conditions, base and DLC
# (scratchpad badvol432.py); read as its author meant it, as round 412's 'not X >= k'.
_DIRECTION_DONE = re.compile(r'(vars\.\w*?[A-Za-z_](\d+)\s*=(?!=)\s*)([^\n]*SequenceCompleted[^\n]*)')
_UNNUMBERED_VAR = re.compile(r'vars\.([A-Za-z_]+)\b')


def _own_copy(text, var, n):
    return re.search(rf'vars\.{var}{n}\s*=(?!=)', text) is not None


def crossed_directions(text):
    """(line, var) for each numbered completion 'vars.XN = ... SequenceCompleted() ...' of a comment-free condition
    that reads an unnumbered vars.Y although the condition also assigns vars.YN, that way's own copy."""
    return [(m.group(0).strip(), v) for m in _DIRECTION_DONE.finditer(text)
            for v in _UNNUMBERED_VAR.findall(m.group(3)) if _own_copy(text, v, m.group(2))]


def fix_crossed_directions(text):
    """text with each crossed_directions read replaced by that way's own copy (vars.BadVol -> vars.BadVol2)."""
    def line(m):
        n = m.group(2)
        return m.group(1) + _UNNUMBERED_VAR.sub(
            lambda v: f'vars.{v.group(1)}{n}' if _own_copy(text, v.group(1), n) else v.group(0), m.group(3))
    return _DIRECTION_DONE.sub(line, text)


def quote_volume_ids(text, source):
    """ObjectiveTrigger volume IDs as strings, the way Skate 3's objectives write them (log 360);
    comments (Skate 2 keeps old versions of some conditions commented out) dropped; a 'not X >= k' that always
    errors read as 'not (X >= k)' (fix_not_precedence, round 412: Gonz Gap); a second way's completion reads its
    own way's vars (fix_crossed_directions, round 432: Alien Manual Shop)."""
    text = '\n'.join(line for line in strip_lua_comments(text).split('\n') if line.strip())
    text = fix_not_precedence(text)
    text = fix_crossed_directions(text)

    def call(m):
        return m.group(1) + re.sub(r'(?<!["\w])(\d{6,})(?!["\w])', r'"\1"', m.group(2))
    # 'ObjectiveTrigger.EnteredVolumesInOrder ( 1608379418248966, ... )': Skate 2 also writes a space before
    # the bracket (round 389: 32 such ids were left as numbers; Skate 3's Lua numbers are floats).
    text = re.sub(r'(ObjectiveTrigger\s*\.\s*\w+\s*\()([^()]*)', call, text)
    if UNQUOTED_VOLUME_ID.search(text):
        raise ValueError(f'{source}: unquoted volume ID left in {text!r}')
    text = dmo_guid_args(text)
    if UNQUOTED_DMO_ID.search(text):
        raise ValueError(f'{source}: DMOs call with a bare number left in {text!r}')
    return text


def single_float(value):
    """A 64-bit id the way Skate 2's objective code compares it: converted to a single float (lua_Number)."""
    return struct.unpack('>f', struct.pack('>f', float(value)))[0]


def resolve_float_volume_ids(x, volumes):
    """Skate 2 matches a condition's ObjectiveTrigger volume ids as single floats (IsInVolume 82B34470,
    EnteredVolumesInOrder 82B24648: float(volume id) == the Lua number), so only the id's top 24 bits count;
    Skate 3 matches the quoted ids exactly. A quoted id that no volume of the goal's hulls has exactly, and
    whose single float exactly one of those volumes shares, becomes that volume's id: the volume Skate 2
    answered for. Round 418: Boot Camp's launch gap (m_1x_42 objective 1) names 0007FD4003E3AE16; its hull
    holds 0007FD4003E38706 (the first of the gap's three strips 0007FD40/41/42). Rewrites x.lua, x.sequence
    and x.parts (photos and films) and x.volumes; returns [(old id, new id)]."""
    exact = set(volumes)
    by_float = {}
    for v in exact:
        by_float.setdefault(single_float(v), set()).add(v)
    changes = {}

    def one(m):
        vid = int(m.group(1))
        hits = by_float.get(single_float(vid), set())
        if vid in exact or len(hits) != 1:
            return m.group(0)
        changes[vid] = next(iter(hits))
        return f'"{changes[vid]}"'

    def fix(text):
        # Every quoted id of each call (EnteredVolumesInOrder takes several); arguments hold no brackets
        # (quote_volume_ids reads them the same way).
        return re.sub(r'(ObjectiveTrigger\s*\.\s*\w+\s*\()([^()]*)',
                      lambda m: m.group(1) + re.sub(r'"(\d+)"', one, m.group(2)), text)

    if getattr(x, 'lua', ''):
        x.lua = fix(x.lua)
    if getattr(x, 'sequence', None):
        x.sequence = [(fix(lua), *rest) for lua, *rest in x.sequence]
    if getattr(x, 'parts', None):
        x.parts = [(fix(lua), *rest) for lua, *rest in x.parts]
    if changes:
        x.volumes = [changes.get(v, v) for v in x.volumes]
    return sorted(changes.items())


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
    its parent chain that sets it (none: Skate 3 shows it, without a count), and {A_POINTS_VALID: Lua text} the
    same way (round 421)."""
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
            elif e.key == A_POINTS_VALID and e.key not in out and e.target is not None:
                # Skate 2 types it #745729333f01809c (our reader has no size for it): +0 points at the text.
                src = s2.owner(e) if hasattr(s2, 'owner') else s2
                at = src.v.pointers.get(('bin', e.target))
                out[e.key] = src.bin[at:src.bin.index(b'\0', at)].decode('latin1') if at is not None else ''
        coll = r.parent
    return out


def objective_triggers(s2, cls, coll):
    """Skate 2's tObjectiveTriggers of an objective (the nearest record of its parent chain that sets it), as
    bytes. Without one the engine never evaluates the objective (the getter's default is all zero)."""
    start, seen = coll, set()
    while coll and coll not in seen:
        seen.add(coll)
        r = s2.records.get((cls, coll))
        if r is None:
            break
        for e in r.entries:
            if e.key == A_TRIGGERS:
                return bytes(s2.entry_value(e)[1].raw)
        coll = r.parent
    raise ValueError(f'{start:016X}: no tObjectiveTriggers in its chain')


def hud_shown(hud):
    """Whether Skate 3 lists an objective with these display attributes (sub_82C6D5E8)."""
    return hud.get(A_DISPLAY_IN_HUD, G.BOOL_TRUE) != 0


def hud_fraction(hud):
    return (hud.get(A_FRACTION_TOTAL, 0) >> 16) & 0xFFFF


def hud_set_add(main, template, hud):
    """(set_, add) giving a clone of Skate 3 objective record <template> a Skate 2 objective's display
    attributes and PointsValid, typed as Skate 3's objective records declare them."""
    own = {e.key for e in main.record('challenge_objective', template).entries}
    types = getattr(main, '_hud_types', None)
    if types is None:
        types = main._hud_types = {}
        for r in main.records.values():
            for e in r.entries:
                if r.cls == G.OBJ and (e.key in HUD_KEYS or e.key == A_POINTS_VALID):
                    types.setdefault(e.key, (e.type, e.flags))
    set_, add = {}, []
    for key, value in hud.items():
        # PointsValid: Skate 3's 12-byte value (global_points_objective's: +0 text, +4 0, +8 empty name).
        v = ('blob', G.Blob(bytes(12), [(0, value), (8, '')])) if key == A_POINTS_VALID else G.v_int(value)
        if key in own:
            set_[key] = v
        else:
            add.append((key, *types[key], v))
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


# Round 457 (user, log 545: Train Hopping completed on one trolley-bay gap; the other two volumes were entered on
# earlier tries that had ended in a session-marker return): both games' objective managers answer the session
# marker message (Skate 3 sub_82C722A0, Skate 2 82B31A60) by restarting every evaluating objective of the goal
# (clearing its entered-volume list: Skate 3 sub_82C6D460 -> sub_82C73EB8(objective, 1, 0), Skate 2 82B33408)
# when this flag is set. Skate 2 sets it in objectives_shared, which every photo and film inherits; Skate 3 sets it
# on the challenge_local_data of own_the_spots, hall_of_meats, films and anywhere_films but not on its photos, so
# our photos (photo_dwtn_01's local data) kept every volume entered since the start across marker returns.
A_MARKER_RESETS = 0xA2A0A85FD02759BF


def marker_resets(s2, coll):
    """Skate 2's 'a session marker restarts the objectives' flag for challenge <coll> (its parent chain)."""
    seen = set()
    while coll and coll not in seen:
        seen.add(coll)
        r = s2.records.get((G.CH, coll))
        if r is None:
            break
        e = next((e for e in r.entries if e.key == A_MARKER_RESETS), None)
        if e is not None:
            return e.value
        coll = r.parent
    return None


def marker_resets_local(framework, local_template, template, value):
    """(set_, add) giving a goal's local data clone Skate 2's flag value (None: nothing), typed as Skate 3's
    framework declares it (films' local data)."""
    if value is None:
        return {}, []
    decl = next(e for r in framework.records.values() if r.cls == G.LD for e in r.entries if e.key == A_MARKER_RESETS)
    if any(e.key == A_MARKER_RESETS for e in local_template.record(G.LD, template).entries):
        return {A_MARKER_RESETS: G.v_int(value)}, []
    return {}, [(A_MARKER_RESETS, decl.type, decl.flags, G.v_int(value))]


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


# Round 458 (user, Trees Are Your Friend: "change the points required to kill it to 1500 rather than 3000. 3000
# feels impossible for a single grind, 1500 is a good challenge"): Kill It targets the user set over Skate 2's
# KilledItScore. The rewards keep the tier of Skate 2's score.
KILLED_IT_TARGETS = {'m_1x_25_photo_scho': 1500}
# Round 458 (user, Trees Are Your Friend: "change the owned it objective text to mention the 700 point
# requirement"): Own It objective texts for photos whose Skate 2 text leaves out the Own It PointRequirement, made
# from Skate 2's own wording of the objective and of its line-scoring tutorial (ID_PRO_TUTORIAL_LINESCORING_OBJ2,
# 'Get {0:points} pts in a Line', French 'Marque {0:points}\u00a0pts en une ligne', German 'Hol mit einer Line
# {0:points} Punkte', Italian 'in una linea', Spanish 'en una l\u00ednea', Dutch 'in een lijn'); {0:points} is the
# objective's text parameter, the requirement. The Kill It objective keeps Skate 2's text (its page lists the
# 'Killed it' line).
OWN_POINTS_TEXTS = {'m_1x_25_photo_scho': {
    'English': 'Grind the Rail past the Tree in a {0:points} pt Line',
    'French': "Grinde le rail au-del\u00e0 de l'arbre en une ligne de {0:points}\u00a0pts",
    'German': 'Grinde die Rail bis hinter den Baum in einer {0:points}-Punkte-Line',
    'Italian': "Grinda il corrimano oltre l'albero in una linea da {0:points} punti",
    'Spanish': 'Grinda en el rail tras el \u00e1rbol en una l\u00ednea de {0:points}',
    'Dutch': 'Grind over de rail langs de boom in een lijn van {0:points}',
}}


def killed_lua(own, points, source):
    """The own-it condition (a Lua 'do ... end' block) wrapped in a local function, and Skate 2's
    KilledItScore on top: conditions with several returns or state variables keep working."""
    m = re.fullmatch(r'\s*do\b(.*)\bend\s*;?\s*', own, re.S)
    if m is None:
        raise ValueError(f'{source}: condition is not one do ... end block')
    return (f'do\n\tlocal function own_it()\n{m.group(1)}\n\tend\n'
            f'\treturn own_it() and ObjectivePoints.GetSequencePoints() >= {points};\nend;')


# One line per objective (round 423; user, round 422: Boot Camp's 3,500-point Kill It was passed after the first
# trick). Under Skate 2's spot_film PointsValid (IsSequenceCompletePoints) every landed line counts for every
# objective still open, so a four-objective film banks each line up to four times. Skate 2's Parkade DLC films
# (dist_parkade_spotfilms) count only the line that completes an objective: PointsValid
# IsSequenceNewlyCompletePoints, and the condition calls ObjectivePoints.AwardSequencePointsImmediately(true) when
# it is met (the objective event handler sub_82C752A8 then adds the sequence's points, sub_82C73E50 -> +60 -> +108,
# to the objective's total +700). Round 424 (user, log 514: Boot Camp's box stayed at the first objective's 902):
# the sequence's points are 0 until its line lands, so an award at a mid-line completion (Boot Camp's launch gap
# in the air, its ramp gap on touchdown) banked 0, and IsSequenceNewlyCompletePoints was never met for any part
# (no line-end award either). Every film and team film part therefore completes when the line that met it lands
# (ObjectiveLocomotion.SequenceCompleted, the rule of Skate 2's and Skate 3's own line objectives) and awards that
# line then; a bail or a session marker before the line lands drops it. The condition still runs every frame (its
# own state resets keep working); its own award calls wait for that moment (deferred_award).
# Round 431 (user, log 524: Duffy's Rail Termination, Over The Rainbow and Gonz Gap banked most tricks twice, some
# once; Duffy's Kill It (2000) passed after two grinds): a part that completes in the landing message's own group
# evaluation (sub_82C6DB50's event 1 pass; a new-trick count is only met there, as the handler sets the line's
# pending trick just before it) took its immediate award (sub_82C752A8: the skater's line points, still those of
# the line that landed) and then the line-end award as well (sub_82C6F2B8 offers the line to the objectives that
# completed in that pass; IsSequenceNewlyCompletePoints is true for them, sub_82C75690 adds it): twice ('PointsValid
# met 2' on those lines, Over The Rainbow 1196 -> 2898 for an 851 line). A part that completes in the every-frame
# pass of the landing frame, before the message, is on no such list and took the immediate award alone (Boot Camp's
# parts, round 424; Gonz Gap's first flip, 310). The immediate award is now the only one: PointsValid false.
ONE_LINE_POINTS_VALID = 'do\n\treturn false;\nend'
_AWARD_CALL = re.compile(r'ObjectivePoints\s*\.\s*AwardSequencePointsImmediately\s*\(')
# Round 431 (log 524): a part whose condition only counts the group's completed objectives (Skate 2's 'x / 3' line:
# GetTotalNumCompletedObjectives and SetFractionValue, nothing else) completes on the line of the part that fills
# it, which that part has already counted, so it awards nothing (Skate 2's own counter runs in the objective-
# completed pass, after the line-end award, and takes no line either). The count (sub_82C6F5A8) also took the
# Kill It group's 'Killed it' line (<goal>_kt) once that completed (Gonz Gap's and Duffy's counters completed after
# two parts there, adding a third copy of the line). A count in a group with a points requirement (group +0x4C,
# GetGroupPointsRequirement: the Kill It group's KilledItScore; Own It groups set none) leaves that line out once
# the requirement is met, as Skate 2's Kill It group (the same objectives, no such line) counts.
_COUNT_CALL = re.compile(r'ObjectiveInfo\s*\.\s*GetTotalNumCompletedObjectives\s*\(')
_COUNT_CALL_WHOLE = re.compile(r'ObjectiveInfo\s*\.\s*GetTotalNumCompletedObjectives\s*\([^()]*\)')
_LUA_CALL = re.compile(r'\b([A-Za-z_]\w*)\s*\.\s*([A-Za-z_]\w*)\s*\(')
_COUNTER_CALLS = {'ObjectiveInfo.GetTotalNumCompletedObjectives', 'ObjectiveGameInfo.SetFractionValue'}
_PARTS_COMPLETED = ('\tlocal function parts_completed( n )\n'
                    '\t\tlocal need = ObjectivePoints.GetGroupPointsRequirement()\n'
                    '\t\tif( need > 0 and ObjectivePoints.GetGroupAccumulatedPoints() >= need )then\n'
                    '\t\t\tn = n - 1\n\t\tend\n\t\treturn n\n\tend\n')


def count_parts(lua, source):
    """A counting condition (Skate 2's 'x / 2' objective of a multi-objective photo) with every count wrapped in
    parts_completed, so that in the Kill It group it leaves out the 'Killed it' line once that completed (round 453;
    the film counters' rule since round 431)."""
    body = _COUNT_CALL_WHOLE.sub(lambda m: f'parts_completed( {m.group(0)} )', lua)
    if len(_COUNT_CALL.findall(body)) != len(_COUNT_CALL_WHOLE.findall(body)):
        raise ValueError(f'{source}: GetTotalNumCompletedObjectives call with nested arguments')
    return f'do\n{_PARTS_COMPLETED}\tlocal function condition()\n{body}\n\tend\n\treturn condition()\nend'


def counts_only(lua):
    """True when a condition only counts the group's completed objectives (and shows the count)."""
    calls = {f'{a}.{b}' for a, b in _LUA_CALL.findall(strip_lua_comments(lua))}
    return 'ObjectiveInfo.GetTotalNumCompletedObjectives' in calls and calls <= _COUNTER_CALLS


def film_part_activation(activation, lua, every_frame):
    """(activation as built, kept at 0) for a film part with Skate 2's activation (mode, ScoringBoundary) and its
    condition lua (before one_line_points). Round 457: Skate 3's 5 (during a line) puts the objective to sleep at
    each line end, after that line end's evaluation (sub_82C6DB50 -> sub_82C75740 -> sub_82C73FC8 state 2), and
    wakes it at the next line's start (sub_82C6DA68 -> state 4). A part our one-line rule has to evaluate after a
    line end keeps 0: the manual hold (every_frame and not a counter: it looks past Skate 3's line end into a
    manual for 15 frames) and a part reading the group's completed-objective count (it rises when the other parts
    complete at their line ends); under 5 either would complete only once another line began."""
    mode, _ = activation
    if mode == 5 and ((every_frame and not counts_only(lua)) or _COUNT_CALL.search(lua)):
        return (0, None), True
    return activation, False
# Round 425 (user, log 515: Boot Camp's 'Manny both pads in sequence' never completed): Skate 3's engine ends a
# line at the touchdown of an ollie and engages a manual held through the landing 7 frames (0.116 s) later, as a
# new line (log 515, every attempt: 'SequenceComplete' at the landing on the second pad, 'Manual.IsManualing -> 1'
# and 'SequenceBegin' 0.116-0.117 s after). Skate 2 conditions that need a landing into a manual within one line
# (Boot Camp's two pads, the three Community Center pads of nsv_flm_1x43, the nollie into a nose manual of
# nsv_flm_1x21) cleared their progress at that line end and could never complete. For a condition that checks a
# manual, a line end followed by a manual within MANNY_LINK_FRAMES evaluations puts back the condition's state
# from before that line end (its vars, saved under MannyLink_<name>), so the landing into a manual continues it.
# Its line award is the line the manual starts (Skate 3 scores the two lines apart).
# Round 434 (user, log 529: Alien Manual Shop's two parts completed at the touchdown of the manual-to-manual hop up
# the ledge and over the gap, before the second manual, "rather than when I land after a manual-to-manual"): the
# same split ended the line for its every-frame Skate 2 condition (launch area, land area, then SequenceCompleted;
# it checks no manual itself). Every part evaluated every frame (skate2_film_goals.own_events false) now holds a
# line end that its line had not already met: the condition still sees the line end, but for MANNY_LINK_FRAMES
# evaluations a manual puts back its state from before that line end (the line goes on, as on Skate 2's engine) and
# the completion waits; the line end stands when the window passes without a manual, or at the next line end, and a
# part met at it completes and awards then. A part met earlier in its line (in the air, Boot Camp's gaps) still
# completes at the touchdown with that line's award (Skate 2 ticks those mid-line). A held completion's award is the
# line that ends the linked line (Skate 3 scores the two lines apart, round 425). Parts on Skate 2's own events
# (line lands / air completed, round 432) run no frames in between and keep completing at the touchdown.
# The window counts evaluations, one a frame: log 530 has 634 group evaluations in each 5 s summary over two groups
# (2 and 4 objectives, 3.0 objective states an evaluation), and the Dill part's condition ran 602 times in 5 s over its
# two objectives. MANNY_LINK_FRAMES 15 = 0.25 s, about twice the manual's 0.116 s engage. Round 434 read the same
# summaries as 120 evaluations a second and set 30, which was 0.5 s: Alien Manual Shop's first part (log 530)
# completed 0.48 s after a line end, in the air of the next line, before its second manual.
# Round 435 (user, log 530: Alien Manual Shop's second part never completed, manual to manual over the gap): popping
# out of a manual splits the line too. SequenceComplete and the manual's end come on one frame, then SequenceBegin 1-2
# frames later (16-33 ms; every pop in the log); on Skate 2's engine the line goes on through the pop. A line end
# out of a manual (manualing at the evaluation before it, or at it), followed by a new line
# (ObjectiveLocomotion.IsInSequence) within MANNY_POP_FRAMES evaluations, now puts back the state from before
# that line end, as a manual within the window does. A landing followed by an ollie with no manual still ends the
# line: Skate 2 ends that one as well.
# A held completion's immediate award reads the skater's sequence points then: 0 during a line and the landed
# line's total at its landing (round 424).
# Round 439 (user, log 534: Emergency Exit, Gonz Gap, Rail Hopping, Pad Hopping, SBM Mag Minute (pool), The Streets
# Are Calling, Three Stair Alley and Who Needs Hubbas kept a points box of 0 through every part): the award
# (objective event handler sub_82C752A8, byte +0xF88) adds the scorer's line score (sub_82C73E50 -> +0x3C ->
# +0x6C, the value GetFinishedSequenceScore returns while +0x3923 is 1) to the objective's +0x2BC in the same
# evaluation, and by the time a hold passes that score is 0 (every held completion in log 534 sent the box 0;
# the parts completing on the landing frame itself, PJ's Stair Session, Double the Grinds, Closing the Circuit,
# banked their lines). A part met at the line end that starts its hold (Skate 2's 'SequenceCompleted() and
# <state>' conditions, most every-frame parts) now takes its award in that evaluation and completes when the
# hold passes, without a second award. A manual that continues the line puts back the state and clears the
# award taken, so the part takes the next line end's award as well (both Skate 3 lines: Skate 2's one line).
_MANUAL_CHECK = re.compile(r'Manual\s*\.\s*Is(?:Nose|Tail)?Manualing\s*\(')
MANNY_LINK_FRAMES = 15
MANNY_POP_FRAMES = 6
_WRAPPER_VARS = ('OneLineMet', 'MannyLinkWait', 'MannyLinkGap', 'MannyLinkManny', 'MannyLinkPop', 'MannyLinkPaid')


def _manny_link(lua, indent='\t\t'):
    """(save, restore) Lua statements for the vars a condition uses (vars.<name>, InitVars(vars, "<name>", ...))."""
    names = sorted(set(re.findall(r'\bvars\s*\.\s*([A-Za-z_]\w*)', lua)) |
                   set(re.findall(r'InitVars\s*\(\s*vars\s*,\s*"([A-Za-z_]\w*)"', lua)))
    names = [n for n in names if n not in _WRAPPER_VARS and not n.startswith('MannyLink_')]
    save = ''.join(f'{indent}vars.MannyLink_{n} = vars.{n}\n' for n in names)
    restore = ''.join(f'{indent}vars.{n} = vars.MannyLink_{n}\n' for n in names)
    return save, restore


# Round 432 (user, log 526: Alien Manual Shop's first part completed on a plain manual on the flat ground in front of
# its marker). Its Skate 2 condition (m_4d_01_spotfilm_dill_dyrdek_0, every frame) follows the skater through
# volumes across frames in vars: the launch volume, then the land volume before the line lands, or the way back
# (land, then launch). Skate 3's film framework teleports the skater to the start locator after a bail, and a
# session-marker return moves them too: lying in the land volume before the respawn armed the way back, the teleport
# into the launch volume finished it, and the next line landed it. In New San Van the game answers
# ObjectiveSessionMarker.JustUsedSessionMarker() true for 0.5 s after the player's teleport (src/
# skate3_world_loading.cpp, sub_82D54EB0; settings skate3_skate2_teleport_resets_lines), the signal Skate 3's own
# line objectives reset on. A condition that checks volumes and keeps vars then has every var it uses put back to
# its InitVars value (nil without one) each evaluation of that window, so no volume state spans the jump (Dill's own
# session-marker reset is only reached when no line is armed).
_VOLUME_CHECK = re.compile(r'ObjectiveTrigger\s*\.\s*(?:IsInVolume|EnteredVolume|EnteredVolumesInOrder)\s*\(')
_INIT_VAR = re.compile(r'InitVars\s*\(\s*vars\s*,\s*["\']([A-Za-z_]\w*)["\']\s*,\s*([^(),]*?)\s*\)')
_LUA_LITERAL = re.compile(r'true|false|nil|-?\d+(?:\.\d+)?')


def reposition_reset(lua, source):
    """Lua statements putting back every var a volume-tracking condition uses (its InitVars value, else nil); ''
    for a condition that checks no volume or keeps no vars (see _VOLUME_CHECK)."""
    code = strip_lua_comments(lua)
    names = set(re.findall(r'\bvars\s*\.\s*([A-Za-z_]\w*)', code))
    initial = {}
    for name, value in _INIT_VAR.findall(code):
        if not _LUA_LITERAL.fullmatch(value):
            raise ValueError(f'{source}: InitVars {name} starts at {value!r}, not a literal')
        initial.setdefault(name, value)
    names = sorted(v for v in names | set(initial)
                   if v not in _WRAPPER_VARS and not v.startswith('MannyLink_'))
    if not _VOLUME_CHECK.search(code) or not names:
        return ''
    return ''.join(f'\t\t\tvars.{v} = {initial.get(v, "nil")}\n' for v in names)


def one_line_points(lua, hud, source, every_frame=True):
    """(condition, display attributes) of a film part under the one-line rule: hud's PointsValid replaced and lua
    (a function body: Skate 2's are mostly one 'do ... end' block, Boot Camp's last part has a 'return false'
    after its block) wrapped so that, once met, it completes and awards when its line lands; a part evaluated
    every frame (every_frame; False for one on Skate 2's own events) holds a line end so that a landing into a
    manual, or a new line right after popping out of a manual, continues the line (rounds 425, 434, 435); a counter awards nothing and completes as soon as its count is met
    (Skate 2's own rule: its parts have already counted that line), and a count leaves out the Kill It group's
    'Killed it' line (round 431); a condition that follows the skater through volumes drops that state when the
    skater is moved (round 432, reposition_reset)."""
    if not lua.strip():
        raise ValueError(f'{source}: empty condition')
    counter = counts_only(lua)
    reset = '' if counter else reposition_reset(lua, source)
    hold = every_frame and not counter
    if counter:
        finish = '\tif( met )then\n\t\treturn true\n\tend\n'
    elif hold:
        # round 439: met at the line end that starts the hold -> its award now (the line score is gone later)
        finish = ('\tif( met )then\n'
                  '\t\tif( hold_start )then\n'
                  '\t\t\tObjectivePoints.AwardSequencePointsImmediately( true )\n'
                  '\t\t\tvars.MannyLinkPaid = true\n\t\tend\n'
                  '\t\tvars.OneLineMet = true\n\tend\n'
                  '\tif( vars.OneLineMet and ( line_end or (ObjectiveLocomotion.SequenceCompleted() and '
                  'vars.MannyLinkWait == 0) ) )then\n'
                  '\t\tif( not vars.MannyLinkPaid )then\n'
                  '\t\t\tObjectivePoints.AwardSequencePointsImmediately( true )\n\t\tend\n'
                  '\t\tvars.MannyLinkPaid = false\n'
                  '\t\treturn true\n\tend\n')
    else:
        finish = ('\tif( met )then\n\t\tvars.OneLineMet = true\n\tend\n'
                  '\tif( vars.OneLineMet and ObjectiveLocomotion.SequenceCompleted() )then\n'
                  '\t\tObjectivePoints.AwardSequencePointsImmediately( true )\n\t\treturn true\n\tend\n')
    body = _AWARD_CALL.sub('deferred_award(', lua)
    count = ''
    if _COUNT_CALL.search(body):
        # the native call stays as Skate 2 wrote it (its optional arguments default to true when left out)
        body = _COUNT_CALL_WHOLE.sub(lambda m: f'parts_completed( {m.group(0)} )', body)
        if len(_COUNT_CALL.findall(body)) != len(_COUNT_CALL_WHOLE.findall(body)):
            raise ValueError(f'{source}: GetTotalNumCompletedObjectives call with nested arguments')
        count = _PARTS_COMPLETED
    link = ''
    if hold:
        save, _ = _manny_link(lua)
        _, restore = _manny_link(lua, '\t\t\t')
        link = (f'\tInitVars(vars,"MannyLinkWait",0)\n'
                f'\tInitVars(vars,"MannyLinkGap",false)\n'
                f'\tInitVars(vars,"MannyLinkManny",false)\n'
                f'\tInitVars(vars,"MannyLinkPop",false)\n'
                f'\tInitVars(vars,"MannyLinkPaid",false)\n'
                f'\tlocal line_end = false\n'
                f'\tlocal hold_start = false\n'
                f'\tlocal manny_now = Manual.IsManualing() or Manual.IsNoseManualing() or Manual.IsTailManualing()\n'
                f'\tif( vars.MannyLinkWait > 0 )then\n'
                f'\t\tif( manny_now or (vars.MannyLinkPop and vars.MannyLinkWait <= {MANNY_POP_FRAMES} and '
                f'ObjectiveLocomotion.IsInSequence()) )then\n'
                f'{restore}\t\t\tvars.OneLineMet = false\n\t\t\tvars.MannyLinkWait = 0\n'
                f'\t\t\tvars.MannyLinkPaid = false\n'
                f'\t\telse\n'
                f'\t\t\tvars.MannyLinkWait = vars.MannyLinkWait + 1\n'
                f'\t\t\tif( vars.MannyLinkWait > {MANNY_LINK_FRAMES} or (vars.MannyLinkGap and '
                f'ObjectiveLocomotion.SequenceCompleted()) )then\n'
                f'\t\t\t\tvars.MannyLinkWait = 0\n\t\t\t\tline_end = true\n'
                f'\t\t\telseif( not ObjectiveLocomotion.SequenceCompleted() )then\n'
                f'\t\t\t\tvars.MannyLinkGap = true\n\t\t\tend\n'
                f'\t\tend\n\tend\n'
                f'\tif( vars.MannyLinkWait == 0 and not line_end and not vars.OneLineMet and '
                f'ObjectiveLocomotion.SequenceCompleted() )then\n'
                f'{save}\t\tvars.MannyLinkWait = 1\n\t\thold_start = true\n\t\tvars.MannyLinkGap = false\n'
                f'\t\tvars.MannyLinkPop = vars.MannyLinkManny or manny_now\n'
                f'\tend\n'
                f'\tvars.MannyLinkManny = manny_now\n')
    return (f'do\n\tInitVars(vars,"OneLineMet",false)\n\tlocal function deferred_award() end\n'
            f'{count}'
            f'\tlocal function condition()\n{body}\n\tend\n'
            f'{link}'
            f'\tlocal met = condition()\n'
            f'\tif( Wipeout.IsWipingOut() or ObjectiveSessionMarker.JustUsedSessionMarker() )then\n'
            f'\t\tvars.OneLineMet = false\n' +
            ('\t\tvars.MannyLinkWait = 0\n\t\tvars.MannyLinkPaid = false\n' if link else '') +
            (f'\t\tif( ObjectiveSessionMarker.JustUsedSessionMarker() )then\n{reset}\t\tend\n' if reset else '') +
            f'\t\treturn false\n\tend\n'
            f'{finish}'
            f'\treturn false\nend'), {**hud, A_POINTS_VALID: ONE_LINE_POINTS_VALID}


def s2_photos(s2, missions, roots=None, package='', inherit=None):
    """(photos, {left-out source: reason}) from Skate 2's ChallengeCore. inherit: where objective attributes
    resolve (round 421: a DLC package's vault in front of the base ChallengeCore, G.VaultChain); default s2."""
    inherit = inherit or s2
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
        huds = [objective_hud(inherit, ocls, ocoll)]
        triggers = [objective_triggers(inherit, ocls, ocoll)]
        activations = [objective_activation(inherit, ocls, ocoll)]
        for i in range(1, count):
            c2, k2 = struct.unpack_from('>QQ', s2.bin, objectives.target + 8 + 24 * i)
            d2 = objective_definition_entry(s2, c2, k2)
            if d2 is None:
                break
            huds.append(objective_hud(inherit, c2, k2))
            triggers.append(objective_triggers(inherit, c2, k2))
            activations.append(objective_activation(inherit, c2, k2))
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
        if source in KILLED_IT_TARGETS:
            p.s2_killed, p.killed = p.killed, KILLED_IT_TARGETS[source]
        p.indicator_kinds = G.indicator_kinds(s2, vis)
        p.volumes = [int(v) for v in re.findall(r'Volume\w*\("(\d+)"', lua)]
        p.sequence = sequence
        p.s2_objective_labels += [label for _, label, _ in sequence]
        p.s2_objective_params += [param for _, _, param in sequence]
        p.s2_shot_names = next((dict(s2.entry_value(e)[1].ptrs) for e in orec.entries
                                if e.key == A_SHOT_CAMERA and e.target is not None), {})
        if p.s2_shot is not None:
            p.reels = {slot: ReelScene(f'{p.name}_reel{slot:02x}', p.s2_shot_names[slot]) for slot in SHOT_SLOTS
                       if p.s2_shot_names.get(slot)}
        if competitors := attr(coll, A_COMPETITORS):
            p.competitors = s2.entry_value(competitors)[1]
        p.unique_trick_group = unique_trick_group(s2, coll)
        p.s2_objective_hud = huds
        p.s2_triggers = triggers
        p.s2_activation = activations
        p.own_points = own_point_requirement(inherit, coll)
        p.marker_resets = marker_resets(inherit, coll)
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
    # Round 429 (user, log 520: The Bank Job completed on the nollie flip onto the rail, box 0): each own it /
    # killed it objective is evaluated on its Skate 2 objective's own events (A_TRIGGERS). Before, every photo took
    # the union of the template's _0 (line lands) and _2 (every frame): conditions ran mid-line, completed before
    # the line landed (its points still 0) and skipped the 'back to the bank' part of the line.
    t_size = len(main.entry_value(next(e for e in main.record('challenge_objective', TEMPLATE + '_0').entries
                                       if e.key == A_TRIGGERS))[1].raw)

    def own_triggers(p, i):
        raw = p.s2_triggers[i]
        if len(raw) != t_size or not any(raw[:16]):
            raise ValueError(f'{p.source}: objective {i} triggers {raw.hex()} (size {t_size}, an event needed)')
        return ('blob', G.Blob(raw))
    point_type = next(e for e in main.record('challenge_objectives_group', 'ots_dwtn_01_0').entries
                      if e.key == h64('PointRequirement'))
    kill_has_points = any(e.key == h64('PointRequirement')
                          for e in main.record('challenge_objectives_group', TEMPLATE + '_2').entries)
    own_has_points = any(e.key == h64('PointRequirement')
                         for e in main.record('challenge_objectives_group', TEMPLATE + '_0').entries)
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
        bank.append(main.clone('challenge_objective', TEMPLATE, n, h64(GROUP), **goal_objective_values(main, p, n)))
        points = f'do\n\treturn ObjectivePoints.GetSequencePoints() >= {p.killed};\nend;'

        def killed(lua):
            # Round 453 (user: Remember This Pool? ended Owned It on two one-foot airs whose lines passed its 1750
            # together, and an owned replay never ticked either air): Skate 2 kills a photo when its objective
            # group's accumulated points reach KilledItScore (objectives_shared, round 419 / 420: one Objectives
            # list), so a photo with several objectives keeps Skate 2's own conditions in the killed-it group and
            # the group's PointRequirement / 'Killed it' line decide; the points check on every part asked each
            # line for the whole target. A single objective's line is the group's points: its points check
            # (Skate 3's photo shape) stays and lets an owned replay try line after line. A counting objective
            # counts the killed-it parts and leaves the 'Killed it' line out (round 431's film rule).
            if counts_objectives(lua):
                return count_parts(lua, p.source) if p.killed > 0 else lua
            if p.sequence and p.killed > 0:
                return lua
            return killed_lua(lua, p.killed, p.source)
        conditions = {'_0': p.lua, '_1': points, '_2': killed(p.lua)}
        for sfx, lua in conditions.items():
            # Multi-objective photos (round 392): own it (_0) and killed it (_2) list every Skate 2 objective,
            # as Skate 3's photo_univ_07 lists both of its objectives in each group.
            extra = [f'{n}{sfx}_p{i}' for i in range(1, len(p.sequence) + 1)] if sfx != '_1' else []
            # Killed it (_2): Skate 2's KilledItScore also as the group's PointRequirement (Skate 3's own photos keep
            # their Kill It points there: photo_univ_04_1 3500, photo_indu_02_2 11000), so photo_skate2 turns its
            # points box on (UseDPOHUD, the SpotPhoto icon) and the 'Killed it: <points> pts' line can show it.
            # The condition's own GetSequencePoints check stays (Skate 2's kill shot itself reaches the score).
            members = [n + sfx] + extra
            group_set, group_add = {}, []
            # Round 456 (user, log 544: The Poop Deck Pool owned on the first drop-in's 66 points): Skate 2's
            # MakeObjectives (82B2BF70) appends the points objective with the challenge's PointRequirement to the
            # Objectives list, so its Own It also needs that many points; Skate 3 appends it to a group that
            # carries PointRequirement (sub_82C60920 -> sub_82C6D4D8). Only m_2e_06 (750) and m_1x_25 (700) set one.
            if sfx == '_0' and p.own_points > 0:
                if own_has_points:
                    group_set[h64('PointRequirement')] = G.v_int(p.own_points)
                else:
                    group_add.append((h64('PointRequirement'), point_type.type, point_type.flags,
                                      G.v_int(p.own_points)))
            if sfx == '_2' and p.killed > 0:
                members.insert(0, kill_target_name(n))       # first (round 421, at KILL_TARGET_LABEL)
                if kill_has_points:
                    group_set[h64('PointRequirement')] = G.v_int(p.killed)
                else:
                    group_add.append((h64('PointRequirement'), point_type.type, point_type.flags,
                                      G.v_int(p.killed)))
            bank.append(main.clone('challenge_objectives_group', TEMPLATE + sfx, n + sfx, h64(n), set_={
                h64('Objectives'): G.refspec_array([('challenge_objective', x) for x in members]), **group_set},
                add=group_add))
            for i, (name, (part_lua, _, _)) in enumerate(zip(extra, p.sequence), 1):
                part_set = {h64('Name'): G.v_str(name),
                            G.A_OBJ_DEF: objective_definition(main, TEMPLATE + sfx,
                                                              part_lua if sfx == '_0' else killed(part_lua),
                                                              p.objective_label(i), p.objective_param(i)),
                            A_TRIGGERS: own_triggers(p, i)}
                part_drop = {h64('VisualIndicators')}
                if p.indicators:
                    part_set[h64('VisualIndicators')] = G.visual_indicators(vi_template, p.indicators,
                                                                            p.indicator_kinds)
                    part_drop = set()
                if any(e.key == A_SHOT_CAMERA for e in main.record('challenge_objective', TEMPLATE + sfx).entries):
                    part_drop.add(A_SHOT_CAMERA)
                hud_set, hud_add = hud_set_add(main, TEMPLATE + sfx, p.s2_objective_hud[i])
                part_set.update(hud_set)
                act_set, act_add = activation_set_add(main, TEMPLATE + sfx, p.s2_activation[i])
                part_set.update(act_set)
                bank.append(main.clone('challenge_objective', TEMPLATE + sfx, name, h64(n), set_=part_set,
                                       drop=part_drop, add=hud_add + act_add))
            # Every one shows Skate 2's objective text (own it, the points step, killed it: the same spot
            # with more points); the template's said 'Gap the Entrance Ramp'.
            label, param = p.objective_label(0), p.objective_param(0)
            if sfx == '_0' and p.own_points_label:            # round 458: Own It names its requirement
                if p.own_points <= 0:
                    raise ValueError(f'{p.source}: Own It text with {{0:points}} but no PointRequirement')
                label, param = p.own_points_label, str(p.own_points)
            obj_set = {h64('Name'): G.v_str(n + sfx),
                       G.A_OBJ_DEF: objective_definition(main, TEMPLATE + sfx, lua, label, param)}
            obj_drop = set()
            if sfx != '_1':
                obj_set[A_TRIGGERS] = own_triggers(p, 0)
            if p.indicators:
                obj_set[h64('VisualIndicators')] = G.visual_indicators(vi_template, p.indicators, p.indicator_kinds)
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
                # Skate 2 objective 0's activation (round 456) on own it and killed it alike: Skate 2 kills a
                # photo with the same objectives it owns it with (one Objectives list, round 419).
                act_set, act_add = activation_set_add(main, TEMPLATE + sfx, p.s2_activation[0])
                obj_set.update(act_set)
                hud_add = hud_add + act_add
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
            local_set[h64('VisualIndicators')] = G.visual_indicators(vi_template, p.indicators, p.indicator_kinds)
        else:
            local_drop.add(h64('VisualIndicators'))
        utg_set, utg_add = unique_trick_local(framework, local_template, TEMPLATE, p.unique_trick_group)
        local_set.update(utg_set)
        mr_set, mr_add = marker_resets_local(framework, local_template, TEMPLATE, p.marker_resets)
        local_set.update(mr_set)
        utg_add = utg_add + mr_add
        if p.unique_trick_group is not None:
            p.notes.append(f'Skate 2 unique-trick group {p.unique_trick_group[8:16].hex().upper()} carried (local '
                           'data): NumUniqueTrickDone counts its tricks')
        locals_[n] = local_template.clone('challenge_local_data', TEMPLATE, n, h64(GROUP),
                                          set_=local_set, drop=local_drop, add=utg_add)
        if p.killed > 0:
            bank.append(kill_target_objective(main, n, p.killed))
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
    # Round 429 (user, log 520: San Van-A-Slamma's walk-up sign-up showed a void, not the stadium): a goal played
    # in an area the city reaches only by teleport (the stadium interior, 3.4 km from its giver at the stadium
    # door) cannot be framed from its sign-up, where that area is not loaded. Skate 2 has no fixed sign-up camera
    # at all, so such a goal keeps none: the sign-up shows the live view at the giver, as Skate 3's own goals
    # without one (S.K.A.T.E.).
    sign_up = named.get(p.location)
    if sign_up is not None:
        far = sum((a - b) ** 2 for a, b in zip(position, sign_up[12:15])) ** 0.5
        if far > SIGNUP_CAMERA_REACH:
            return None, None, (f'no fixed camera: its spot is {far:.0f} m from the sign-up locator {p.location} '
                                '(reached by teleport); camera flag cleared')
    return position, direction, note


def camera_values(p, volumes=None, keep_out=False):
    """{attribute: value} for the goal's fixed camera, or {} (the caller then clears the flag)."""
    cam = fixed_camera(p, volumes, keep_out)
    if cam is None or cam[0] is None:
        p.notes.append(cam[2] if cam else 'no fixed camera (no target or locator in its hull): camera flag cleared')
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


def goal_objective_values(main, p, name):
    """clone() arguments of the goal's own objective record (parent of _0 / _1 / _2 / _kt and the parts): its name
    and the photo's HighlightDefinition.
    Round 437 (user: No Mugshots Please played 8 single shots, then offered one photo to choose): photo_skate2 sizes
    the photo selection from objective 0 of ValidGroupPointer, the group of the last objective completed (chunk
    0xdd0: Objectives.GetObjectiveNISPlaybackDefinition(group, 0) = sub_82C60368, that objective's
    HighlightDefinition slot +0x10; NIS.GetPhotoNISCount = sub_8285F220 counts the slot scene's FREEZE_CMD 4 keys).
    The Killed it line (_kt) leads the Kill It group (round 421) and had no HighlightDefinition of its own: it
    inherited nsv_goals_photos' highlight_generic_owned_left, which has no shots. Log 532: the owning line also
    reached the Kill It points (690 of 500), so _kt completed in the owned window, the group became the Kill It
    group, and the selection opened with one photo. Skate 3's photo_univ_02 keeps its reel on the goal's objective
    record (its _0 / _1 inherit it); here too, so every objective of the goal names the photo's scenes. _kt still
    asks for no highlight of its own (RequiresHighlight 0, round 430)."""
    values = {'set_': {h64('Name'): G.v_str(name)}}
    shot = shot_camera(main, TEMPLATE + '_0', p)
    if shot is not None:
        if any(e.key == A_SHOT_CAMERA for e in main.record('challenge_objective', TEMPLATE).entries):
            values['set_'][A_SHOT_CAMERA] = shot
        else:
            t = next(e for e in main.record('challenge_objective', TEMPLATE + '_0').entries if e.key == A_SHOT_CAMERA)
            values['add'] = [(A_SHOT_CAMERA, t.type, t.flags, shot)]
    return values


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
POSITION_USED = 0x100            # slot flag: the camera stands at the slot's position (else its scene's own eye)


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
    'photo_generic_wide' was still there. Then: the template's timing and scene names, Skate 2's slot flags
    and positions, zero aim (Skate 3's default framing, as photo_dwtn_01_0).
    Log 516 (user: Gold Medal Air's and Dunk Slam's 8 photo shots showed Skate 3's Downtown, 'photo flow
    camera (0.0, 0.0, 0.0)'): Skate 3's photo_generic_* keep their eye at the scene origin and always come
    with POSITION_USED and a position on the spot; Skate 2's slots without that flag (every photo but No
    Mugshots Please) name per-goal scenes whose own eye stands on the spot (photo_out_m_2e_05_tm_burnett:
    (1464.3, 83.1, -283.5), Gold Medal Air's photographer (1460.5, 84.2, -291.2)). Such a slot now names its
    Skate 2 scene (p.reels, appended by build_intros); with POSITION_USED the template's scene stays. A
    position-less slot whose Skate 2 scene is in no scene table stands at the goal's fixed camera instead.
    Round 431 (user: No Mugshots Please's photo selection offered one shot, every other photo eight): its slots
    (m_1a_05_photo_rail_0) are the one pair with POSITION_USED, a position on the spot and Skate 2's own scenes
    photo_out_ / photo_killed_m_1a_05_photo_rail; the template's photo_generic_wide kept there is one of Skate
    3's single-shot scenes (its own sequences are photo_generic_seq_*). Those slots now name Skate 2's scenes
    as the others do, played from their own eye: Skate 3's photo scenes with POSITION_USED key their eye at the
    scene origin and none of Skate 3's slots pairs it with a scene keyed on the world, so that pairing is left
    untried (Skate 2's position (1670.4, 103.1, -521.5) and the scene's eye (1674.2, 102.3, -518.4) are 4.8 m
    apart)."""
    known = getattr(main, '_skate3_scene_names', None)
    if known is None:
        known = main._skate3_scene_names = skate3_scene_names(main)
    raw = bytearray(template.raw)
    names = dict(template.ptrs)
    s2_names = dict(getattr(p, 's2_shot_names', {}))
    for slot in SHOT_SLOTS:
        flags = struct.unpack_from('>I', p.s2_shot, slot + 4)[0]
        position = struct.unpack_from('>3f', p.s2_shot, slot + 0x10)
        reel = p.reels.get(slot)
        if reel is not None and reel.available:
            names[slot] = reel.intro
            if flags & POSITION_USED:
                flags &= ~POSITION_USED
                position = (0.0, 0.0, 0.0)
                p.notes.append(f'photo reel slot {slot:#x}: Skate 2 scene {reel.intro} from its own eye (Skate 2 '
                               'POSITION_USED dropped)')
        elif s2_names.get(slot) in known:
            names[slot] = s2_names[slot]
        elif not flags & POSITION_USED:
            if not p.camera:
                raise ValueError(f'{p.source}: photo reel slot {slot:#x} has no scene of its own and no camera')
            flags |= POSITION_USED
            position = tuple(p.camera['position'])
            p.notes.append(f'photo reel scene {s2_names.get(slot)} in no Skate 2 scene table: slot {slot:#x} '
                           'stands at the fixed camera')
        struct.pack_into('>I', raw, slot + 4, flags)
        struct.pack_into('>3f', raw, slot + 0x10, *position)
        struct.pack_into('>3f', raw, slot + 0x20, 0.0, 0.0, 0.0)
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


# Kill It target line (round 420, user: show the Kill It target on the sign-up for every goal type that has one).
# Skate 2's photos and films kill it when the objective group's accumulated points reach KilledItScore
# (objectives_shared/challenge_running/objectivecomplete, ChallengeCore.bin chunk 0x181A24); our killed-it groups
# carry it as PointRequirement, which Skate 3 checks through a hidden objective the engine appends to the group
# (sub_82C6D4D8 instantiates 'global_points_objective': GetGroupAccumulatedPoints() >= GetGroupPointsRequirement(),
# text '#Global Points Objective'), so the sign-up's Kill It page listed only the parts. The line is a visible copy
# of that objective in the killed-it group, labelled with both games' sign-up text ID_CHALLENGE_SIGNUP_KILLEDIT
# ("Killed it: {0:points} pts") and the target as its text parameter: the same check, so the Kill It result is
# unchanged; it ticks when the points reach the target.
KILL_TARGET_TEMPLATE = 'global_points_objective'
KILL_TARGET_LABEL = 'ID_CHALLENGE_SIGNUP_KILLEDIT'
# Round 430 (user: No Mugshots Please, killed it, showed one live shot and no magazine cover): the line inherited
# RequiresHighlight true from the photo / film group (nsv_goals_photos), where global_points_objective inherits
# 'default's false. photo_skate2's objective-complete handler (chunk 0xd0a0) adds the completing objective's
# HighlightDefinition and, for a spot photo, first removes every other highlight; the line completes on the points
# award after the Kill It objective's landing, so its inherited highlight_generic_owned_left replaced the goal's
# photo shots. Like the engine's own points objective, the line asks for no highlight.
A_REQUIRES_HIGHLIGHT = 0xE0B77CDE569C8C0B
# Round 421 (user: Boot Camp's Kill It page showed no score line): the sign-up / map panel (fedata
# source/controls/challenge_info) has 4 objective rows, mObjective0-3; Boot Camp and four more films have 4 listed
# parts, so a fifth line was cut. The line goes first in the Kill It group. In goal the HUD lists the Own It group
# only (objectives_shared: MakeObjectivesFromGroup(..., 'ObjectivesKilledIt', 1, false, false)), so the order shows
# on the sign-up / map Kill It page alone; there the five 4-part films show the target and their first 3 parts (all
# 4 on the Own It page).


def kill_target_name(goal):
    return f'{goal}_kt'


def kill_target_objective(main, goal, points):
    """The '<goal>_kt' objective record (parent: the goal's objective record, as its parts) showing 'Killed it:
    <points> pts' in the killed-it group."""
    entry = next(e for e in main.record('challenge_objective', KILL_TARGET_TEMPLATE).entries if e.key == G.A_OBJ_DEF)
    lua = dict(main.entry_value(entry)[1].ptrs)[0]
    name = kill_target_name(goal)
    rh = next(e for e in main.record('challenge_objective', 'default').entries if e.key == A_REQUIRES_HIGHLIGHT)
    return main.clone('challenge_objective', KILL_TARGET_TEMPLATE, name, h64(goal), set_={
        h64('Name'): G.v_str(name),
        G.A_OBJ_DEF: objective_definition(main, KILL_TARGET_TEMPLATE, lua, KILL_TARGET_LABEL, str(int(points)))},
        add=[(A_REQUIRES_HIGHLIGHT, rh.type, rh.flags, G.v_int(0))])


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
            if getattr(p, 'own_points_label', ''):
                texts[lang][p.own_points_label] = OWN_POINTS_TEXTS[p.source][lang].encode('cp1252')
        own_label = [getattr(p, 'own_points_label', '')] if getattr(p, 'own_points_label', '') else []
        for label in [p.title, p.desc] + [p.objective_label(i) for i, s in enumerate(p.s2_objective_labels) if s] + \
                own_label:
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
