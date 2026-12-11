"""Skate 2's single-player contests for the New San Van goals package.

BEST TRICK (contest_besttrick, ChallengeType 8 in both games), BOWL SERIES AND JAMS (contest_jam, 15) and
DEMOS (contest_demo, 2). Skate 3 plays the same three types with its own families (street_dwtn_01,
vert_dwtn_01, demo_indu_01: the contest_shared state graph both games ship, which references the same
Contest.eContestType members), and the records match: a contest's ContestRounds name
challenge_contest_round records holding each round's Paths (the AI competitors' lines), RoundBoundary,
SpotVolumes, SpectatorWaypoints (the crowd), StartLocation, VisualIndicators, RoundTime, ContestVariant and
its round intro cutscene (IntroPresentationEvents). Skate 2 keeps ContestRounds on the challenge record,
Skate 3 on its local data. Each contest clones Skate 3's family of its type under nsv_goals_<type>:

- global data: Skate 2's title, description, signup locator, mission hulls (the contest's and its rounds'
  props hulls), competitors Skate 3 has, character spawns and its AI route (ch_<type>_dwtn_NN);
- local data: ContestRounds naming the goal's rounds, Skate 2's outro cutscene (the Win_* scenes Skate 3
  still ships under Skate 2's names) and its contest settings; the template's Downtown fly-through and
  crowd placement are dropped;
- rounds: each Skate 3 contest vault carries its own round class chain (default <- main <- contests <-
  street ...), copied as races copy their course defaults; the goal's rounds hold Skate 2's round values.
  A round's intro cutscene (besttrick_<contest>_<n>, Skate 2's scenes, merged by build_intros) is written
  in Skate 3's 16-byte event shape; the contest's own intro (Skate 2 keeps it on the challenge) opens round
  one when round one names none.

AI paths: Skate 2's AIPATH_Challenge_<stem>.rx2 (keys {kind, digit, letter, type, index, tag, number}; a
round names its paths <stem>_<tag>_<number>) ships as AIPATH_Challenge_ch_<type>_dwtn_NN.rx2 with Skate 3's
keys (skate2_photo_goals.skate3_route keeps the tag and number), and the rounds name ch_<type>_dwtn_NN_<tag>_
<number>, as Skate 3's own contests do (ch_street_dwtn_01_AA_0).
"""
from __future__ import annotations

import struct
from dataclasses import dataclass, field

import build_skate2_goals as G
import skate2_photo_goals as P
import skate2_race_goals as R
from vlt64 import h64

KINDS = {
    'street': dict(roots=('contest_besttrick',), template='street_dwtn_01', s3_group='street',
                   group='nsv_goals_street', prefix='nsv_bt_', route='street'),
    'vert': dict(roots=('contest_jam',), template='vert_dwtn_01', s3_group='vert',
                 group='nsv_goals_vert', prefix='nsv_jam_', route='vert'),
    'demo': dict(roots=('contest_demo',), template='demo_indu_01', s3_group='demos',
                 group='nsv_goals_demos', prefix='nsv_demo_', route='demo'),
}
CLS_ROUND = 'challenge_contest_round'
A_ROUNDS = h64('ContestRounds')
A_COMPETITORS = h64('Competitors')
A_PATHS = h64('Paths')
A_ROUND_HULLS = h64('RequiredChallengeHulls')
A_ROUND_INTRO = h64('IntroPresentationEvents')
A_START = h64('StartLocation')
A_WAIT = h64('WaitLocation')
A_BOUNDARY = h64('RoundBoundary')
A_SPOTS = h64('SpotVolumes')
A_INDICATORS = h64('VisualIndicators')
A_OUTRO = h64('OutroNIS')
A_INTRO_NIS = h64('IntroNIS')
A_ONLINE_OUTRO = h64('OnlineOutroNIS')
A_MAP_START = h64('MapStartLocation')
# Skate 2 scores a whole contest cumulatively when its challenge chain says so (ContestCumulativeScoring: every jam,
# bowl series and demo, and the street GvR); Skate 3 reads the flag per round (contest_shared UpdateScore:
# CurRound.CumulativeScoring adds every landed line to the round score, else only the best line counts). Round 429:
# San Van-A-Slamma's solo runs kept one line, so the pros' 10500-17500 could not be beaten.
A_S2_CUMULATIVE = h64('ContestCumulativeScoring')
A_CUMULATIVE = h64('CumulativeScoring')
# Skate 2 contest values copied onto the goal's local data when its template has them.
LD_COPY = (h64('OutOfBoundsTime'), 0xFAF18C29FE10A934, 0x232D684A392208D4, 0x16BD53ABB0F7D19D)
# Template round attributes that place it in Downtown (crowd, its props hull, the AI out-of-bounds volume).
ROUND_DROP = {h64('LargeCrowdData'), h64('AIOutOfBoundsVolumes'), A_ROUND_HULLS, A_ROUND_INTRO, A_WAIT}
PLAY_SCENE = 5                                     # presentation event: play the named scene
FIRST_ROUTE = 10
CONTEST_REWARD = 5000                              # Skate 3's contest reward (street_dwtn_01)
# Skate 2 competitor names Skate 3 keeps under another ai_characters name (the same pros).
COMPETITOR_ALIASES = {'johnson_general': 'johnson', 'brown_general': 'brown'}
# Online-only contests have no AI competitors of their own; where Skate 2's single-player version of the same
# contest has no place of its own (no hull: the mega park's GVR world stream), the online one is played with
# the single-player version's pros, title and description (the GvR online description label has no text).
ONLINE_PROS_FROM = {'c_3a_01_jam_mega_ol': 'c_3a_01_jam_mega', 'c_3a_01_besttrick_street_gvr_ol': 'c_3a_01_street_gvr'}
# Round 436 (user, TEST 435: "Am I meant to be the only contestant in round 1?"): Skate 2's six online-only contests
# carry no Competitors, AI paths or solo-run values (Skate 2 played them against other players online). Skate 2's
# own single-player contests turn such rounds into solo runs: c_2a_03_jam_branded round 3 is its online twin's
# timed round as a SoloRun (3 runs, AI 2000-5000 a run), c_3a_01_jam_mega round 1 the online TimedRunMulti (3 runs,
# 120 s) as a SoloRunCycle (4 runs, 45 s each, AI 10500-17500). Skate 3's contest_shared plays a solo run in single
# player without AI paths (IsAIActive false): at the run's start each pro gets
# Random.GetRandomNumberRange(SoloRunAIScoreMin, SoloRunAIScoreMax) on the leaderboard and waits, pinned, at the
# round's WaitLocation (here its start locators, as Skate 3's street_univ_01 / vert_univ_01 solo rounds); the
# player's best run (BestSoloRunScore) is their round score. So each online-only round becomes a solo run: a timed
# round one run of its own length, the TimedRunMulti round (Fun Track Jam round 3) a SoloRunCycle of its runs, the
# round time shared out as the Mega Jam's. The pros are those of the Skate 2 contest of the same kind in the same
# district (Old Town has none: the street best trick contest the other two leave).
ONLINE_SOLO_PROS = {
    'ol_bt_01_dt_atthemovies': 'c_2a_02_besttrick_street',      # Downtown
    'ol_bt_02_ot_cityhall': 'c_1a_05_besttrick_street',         # Old Town: none there
    'ol_bt_03_svm_oldspillway': 'c_2a_01_besttrick_street',     # San Van Mountain
    'ol_jam_01_pj_jamslappy': 'c_1a_03_bowl_series',            # Projects
    'ol_jam_02_svm_junglejam': 'c_2a_01_jam_branded',           # San Van Mountain
    'ol_jam_03_svm_newmega': 'c_1a_01_bowl_series',             # San Van Mountain (the other one there)
}
# The pros' score range a run (no Skate 2 value exists for these rounds), from the solo round of the same shape:
SOLO_BEST_LINE = (1450, 2050)    # best line (best trick): Skate 3 vert_mmcp_01's best-line solo round, its only one
SOLO_JAM_90S = (4000, 6000)      # one long run, every line adds (jams): Skate 3 vert_univ_01's 90 s run, scaled
SOLO_JAM_RUN = (2000, 5000)      # 45 s jam runs into an end volume: Skate 2 c_2a_03_jam_branded round 3
# Round 438 (user, TEST 437: Fun Track Jam's pros "too easy to beat ... maybe 2.5x the current numbers. So if the score
# was ~6000 it would become ~15000"): every range above times SOLO_SCORE_SCALE, to the nearest 50.
SOLO_SCORE_SCALE = 2.5


def solo_score(lo_hi, scale=1.0):
    """A solo round's pro score range (SoloRunAIScoreMin / Max, int16 values): lo_hi times scale (the round's share of
    a 90 s run) times SOLO_SCORE_SCALE, each to the nearest 50."""
    return tuple(int(v * scale * SOLO_SCORE_SCALE / 50 + 0.5) * 50 for v in lo_hi)
RUN_TIMED, RUN_SOLO, RUN_SOLO_CYCLE, RUN_TIMED_MULTI = 0, 1, 2, 4      # Contest.eRunType as both games' data key it
A_RUN_TYPE, A_SOLO_RUNS = h64('RunType'), h64('SoloRunNum')
A_SOLO_MIN, A_SOLO_MAX, A_ROUND_TIME = h64('SoloRunAIScoreMin'), h64('SoloRunAIScoreMax'), h64('RoundTime')


@dataclass
class Contest(P.Photo):
    kind: str = 'street'
    rounds: list = field(default_factory=list)      # [{key: (type, flags, value)}] (Skate 2 round values)
    round_root: dict = field(default_factory=dict)  # Skate 2's per-contest round record values
    round_scenes: list = field(default_factory=list)  # [[scene names]] per round (merged by build_intros)
    intro_events: list = field(default_factory=list)  # the challenge's own intro events [(type, str, str)]
    round_events: list = field(default_factory=list)  # [events or None] per round, as Skate 2 resolves them
    intro_scenes: list = field(default_factory=list)  # the scenes intro_events plays
    s2_competitors: list = field(default_factory=list)
    ld_values: dict = field(default_factory=dict)   # {key: (type, flags, value)}
    outro: object = None                            # Skate 2 OutroNIS Blob
    route_stem: str = ''                            # Skate 2 AIPATH_Challenge_<stem>.rx2 (assign_routes)
    path_names: list = field(default_factory=list)  # every Skate 2 path name its rounds use
    locators: list = field(default_factory=list)    # round start locators (validated against hulls/arenas)
    online: bool = False
    cumulative: bool = False                        # Skate 2's ContestCumulativeScoring (rounds add every line)
    solo_runs: list = field(default_factory=list)   # round 436: online-only rounds as solo runs [dict per round]
    dlc: str = 'contest'


@dataclass
class RoundIntro:
    """build_intros' view of one contest round's cutscene."""
    name: str
    intro: str
    dlc: str = 'contest'
    nis_number: int = 0
    notes: list = field(default_factory=list)


# The DLC packages' contest groups (round 393), by kind: Skate 2's contests on the DLC maps.
DLC_ROOTS = {'street': ('dlc_contest_besttrick_skate1_classic', 'dlc_contest_besttrick_maloof'),
             'vert': ('dlc_contest_jam_skate1_classic', 'dlc_contest_jam_rob_fantasy_plaza',
                      'dlc_contest_jam_maloof'),
             'demo': ()}


def contest_name(source, prefix):
    """c_1a_01_besttrick_street -> nsv_bt_1a01_street; m_7a_02_jam_monster_public_park -> nsv_jam_7a02_monster_..."""
    parts = [p for p in source.split('_')[1:] if p not in ('besttrick', 'jam', 'demo', 'bowl', 'contest')]
    parts = [parts[0] + parts[1]] + parts[2:]
    return (prefix + '_'.join(parts))[:G.HULL_NAME_MAX].rstrip('_')


def intro_scene(blob):
    """The scene a Skate 2 presentation event list plays ('' for none); other event types are ignored."""
    if blob is None:
        return ''
    count, _, size = struct.unpack_from('>HHH', blob.raw)
    ptrs = dict(blob.ptrs)
    for i in range(count):
        at = 8 + size * i
        if struct.unpack_from('>I', blob.raw, at)[0] == PLAY_SCENE and ptrs.get(at + 4):
            return ptrs[at + 4]
    return ''


def event_blob(scene):
    """Skate 3's 16-byte presentation event list playing one scene (build_race_records' shape)."""
    return ('blob', G.Blob(struct.pack('>HHHH4I', 1, 1, 16, 0, PLAY_SCENE, 0, 0, 0), [(12, scene), (16, '')]))


_hull_index = {}


def hull_index(missions):
    """{hull: (locator names, volume ids)} of every Skate 2 mission hull read (cached per missions dict)."""
    key = id(missions)
    if key not in _hull_index:
        out = {}
        for path, data in missions.items():
            parts = path.split('/')
            if len(parts) == 5 and parts[4] == 'cSim_Global.xsf':
                locs, vols = G.cell_contents(data)
                out[parts[3]] = ({n.split('::')[0] for _, n, _, _ in locs}, set(vols))
        _hull_index[key] = out
    return _hull_index[key]


def s2_contests(s2, missions, kind, online=False, package='', roots=None):
    """(goals, {left-out source: reason}) of one kind from Skate 2's ChallengeCore.

    package: a Skate 2 DLC package (round 393): s2 is its vault chained to the base ChallengeCore
    (G.VaultChain), roots its contest groups (DLC_ROOTS), and each contest runs on the DLC map its
    global data names (A_FE_LOCATION)."""
    k = KINDS[kind]
    names = {}
    for (cls, coll), r in s2.records.items():
        for e in r.entries:
            if e.key == h64('Name') and e.target is not None:
                names[coll] = s2.entry_string(e)
    children = {}
    for (cls, coll), r in s2.records.items():
        if cls == G.CH:
            children.setdefault(r.parent, []).append(coll)

    def leaves(root):
        out, stack = [], list(children.get(h64(root), []))
        while stack:
            c = stack.pop()
            if children.get(c):
                stack += children[c]
            else:
                out.append(c)
        return out

    def attr(coll, key, classes=(G.CH, G.GD, G.LD)):
        for cls in classes:
            c = coll
            while c:
                r = s2.records.get((cls, c))
                if r is None:
                    break
                for e in r.entries:
                    if e.key == key:
                        return e
                c = r.parent
        return None

    def text(coll, key):
        e = attr(coll, key)
        return s2.entry_string(e) if e is not None and e.target is not None else ''

    def blob_of(e):
        return s2.entry_value(e)[1] if e is not None and e.target is not None else None

    def values(r, notes):
        out = {}
        for e in r.entries:
            try:
                out[e.key] = (e.type, e.flags, s2.entry_value(e))
            except ValueError as ex:
                notes.append(f'round attribute {e.key:016X} left out ({ex})')
        return out

    present = {n.split('/')[3].lower(): n.split('/')[3] for n in missions}
    goals, left_out = [], {}
    solo_types = {}

    def solo_type(key):
        """(type, flags) of a round value Skate 2's own solo rounds carry (ONLINE_SOLO_PROS)."""
        if not solo_types:
            keys = {A_RUN_TYPE, A_SOLO_RUNS, A_SOLO_MIN, A_SOLO_MAX, A_ROUND_TIME}
            for r in s2.records.values():
                for e in r.entries:
                    if e.key in keys:
                        solo_types.setdefault(e.key, (e.type, e.flags))
        return solo_types[key]

    def solo_runs(g):
        """The online-only contest's rounds as solo runs (ONLINE_SOLO_PROS); returns one dict a round."""
        out = []
        for i, rd in enumerate(g.rounds):
            time_e = rd.get(A_ROUND_TIME) or g.round_root.get(A_ROUND_TIME)
            seconds = time_e[2][1] >> 16
            kind = rd[A_RUN_TYPE][2][1] if A_RUN_TYPE in rd else RUN_TIMED
            if kind == RUN_TIMED_MULTI:
                runs = rd[A_SOLO_RUNS][2][1] >> 16
                run = dict(run_type=RUN_SOLO_CYCLE, runs=runs, seconds=seconds // runs, score=solo_score(SOLO_JAM_RUN))
            elif kind == RUN_TIMED and A_SOLO_RUNS not in rd:
                score = solo_score(SOLO_JAM_90S, seconds / 90) if g.cumulative else solo_score(SOLO_BEST_LINE)
                run = dict(run_type=RUN_SOLO, runs=1, seconds=seconds, score=score)
            else:
                raise ValueError(f'{g.source} round {i}: run type {kind} has no solo form')
            rd[A_RUN_TYPE] = (*solo_type(A_RUN_TYPE), G.v_int(run['run_type']))
            rd[A_SOLO_RUNS] = (*solo_type(A_SOLO_RUNS), G.v_int(run['runs'] << 16))
            rd[A_SOLO_MIN] = (*solo_type(A_SOLO_MIN), G.v_int(run['score'][0] << 16))
            rd[A_SOLO_MAX] = (*solo_type(A_SOLO_MAX), G.v_int(run['score'][1] << 16))
            rd[A_ROUND_TIME] = (time_e[0], time_e[1], G.v_int(run['seconds'] << 16))
            out.append(dict(run, score=list(run['score'])))
        return out
    roots = [c for root in (k['roots'] if roots is None else roots) for c in leaves(root)]
    by_name = {names.get(c, ''): c for c in roots}
    ported = set()
    # Online versions standing in for a single-player contest come last, after that contest had its chance.
    for coll in sorted(roots, key=lambda c: (names.get(c, '') in ONLINE_PROS_FROM, names.get(c, ''))):
        source = names.get(coll, f'{coll:016X}')
        is_online = source.startswith('ol_') or '_ol' in source
        if 'test' in source or ('dlc' in source and not package):
            left_out[source] = 'test or DLC'
            continue
        if is_online and not online:
            left_out[source] = 'online'
            continue
        twin = source[:-3] if source.endswith('_ol') else None
        if twin in by_name and source not in ONLINE_PROS_FROM:
            left_out[source] = f'online twin of {twin} (same place; the single-player contest is ported)'
            continue
        if ONLINE_PROS_FROM.get(source) in ported:
            left_out[source] = f'online version of {ONLINE_PROS_FROM[source]}, which is ported'
            continue
        if source.endswith(('_ol_air', '_ol_grind', '_ol_regular')):
            left_out[source] = 'online bowl series heat (part of its _ol series)'
            continue
        title, desc = text(coll, h64('Title')), text(coll, h64('Description'))
        sp = by_name.get(ONLINE_PROS_FROM.get(source, ''))
        if sp is not None:
            title, desc = text(sp, h64('Title')) or title, text(sp, h64('Description')) or desc
        location = text(coll, h64('Location'))
        re_ = attr(coll, A_ROUNDS)
        if not title or not desc or not location or re_ is None:
            left_out[source] = 'no title, description, location or rounds'
            continue
        notes = []
        raw = s2.entry_value(re_)[1].raw
        rounds, root_values, hulls, round_events = [], {}, [], []

        def round_list(rc, rcoll):
            """A round's intro events as Skate 2 resolves them: its own list, else its round class chain's
            (Danny's jam: its rounds inherit the round root's {20 'ID_CHALLENGE_RUN_END'} tip)."""
            c = rcoll
            while c:
                rr = s2.records.get((rc, c))
                if rr is None:
                    return None
                for e in rr.entries:
                    if e.key == A_ROUND_INTRO:
                        return G.presentation_events(blob_of(e), f'{source} round {len(rounds)}')
                c = rr.parent
            return None
        he = attr(coll, G.A_HULLS)
        hulls = [s for _, s in s2.entry_value(he)[1].ptrs] if he is not None and he.target is not None else []
        for i in range(struct.unpack_from('>H', raw)[0]):
            rc, rcoll = struct.unpack_from('>QQ', raw, 8 + 24 * i)
            r = s2.records.get((rc, rcoll))
            if r is None:
                break
            parent = s2.records.get((rc, r.parent))
            if parent is not None and not root_values and parent.collection == coll:
                root_values = values(parent, notes)
            own = values(r, notes)
            hl = own.get(A_ROUND_HULLS)
            if hl is not None:
                hulls += [s for _, s in hl[2][1].ptrs if s and s not in hulls]
            round_events.append(round_list(rc, rcoll))
            rounds.append(own)
        if not rounds:
            left_out[source] = 'no round records'
            continue
        hulls = [present.get(h.lower(), present.get(h.lower()[:30], h)) for h in dict.fromkeys(hulls)]
        missing = [h for h in hulls if h.lower() not in present]
        if missing:
            # A props hull Skate 2 never shipped (m_7a_02_jam_rd3_props) or a world placeholder
            # (m_6p_01_{0:DemoWorld}, GVR: the mega park's world stream): the round runs without it.
            notes.append(f'mission hull(s) {missing} not in Skate 2 missions; left out')
            hulls = [h for h in hulls if h not in missing]
        # Round start locators and the round boundary must be in a packaged hull: a hull the record does not
        # name but which holds them (c_2a_01 names only its rounds' props hulls; its locators are in
        # c_2a_01_besttrick_street) is added.
        index = hull_index(missions)
        want_locs = {s[2][1] for rd in rounds for s in [rd.get(A_START) or root_values.get(A_START)]
                     if s is not None and s[2][0] == 'str'}
        want_vols = set()
        for rd in rounds:
            bv = rd.get(A_BOUNDARY) or root_values.get(A_BOUNDARY)
            if bv is not None:
                want_vols.add(struct.unpack_from('>Q', bv[2][1].raw, 8)[0])
        have_locs = set().union(*(index[h][0] for h in hulls if h in index)) if hulls else set()
        have_vols = set().union(*(index[h][1] for h in hulls if h in index)) if hulls else set()
        for h, (locs, vols) in sorted(index.items()):
            if h in hulls:
                continue
            if ((want_locs - have_locs) & locs) or ((want_vols - have_vols) & vols):
                hulls.append(h)
                have_locs |= locs
                have_vols |= vols
                notes.append(f'hull {h} holds its round locators/volumes (the record does not name it); added')
        if not hulls:
            left_out[source] = (f'no mission hull of its own (Skate 2 names {missing}: its volumes and locators are '
                                'in the world stream)' if missing else 'no mission hull (its volumes and locators '
                                'are in the world stream)')
            continue

        def first(key):
            for rd in rounds:
                v = rd.get(key) or root_values.get(key)
                if v is not None:
                    return v
            return None
        boundary = first(A_BOUNDARY)
        if boundary is None:
            left_out[source] = 'no round boundary'
            continue
        b = boundary[2][1]
        boundary = (struct.unpack_from('>Q', b.raw, 8)[0], dict(b.ptrs).get(0, ''))
        starts = []
        for rd in rounds:
            s = rd.get(A_START) or root_values.get(A_START)
            starts.append(s[2][1] if s is not None and s[2][0] == 'str' else '')
        if not starts[0]:
            left_out[source] = 'no round start locator'
            continue
        volumes = []
        for rd in rounds:
            for key in (A_BOUNDARY, A_SPOTS):
                v = rd.get(key) or root_values.get(key)
                if v is None:
                    continue
                bb = v[2][1]
                if key == A_BOUNDARY:
                    volumes.append(struct.unpack_from('>Q', bb.raw, 8)[0])
                else:
                    n = struct.unpack_from('>H', bb.raw)[0]
                    volumes += [struct.unpack_from('>Q', bb.raw, 8 + 16 * j + 8)[0] for j in range(n)]
        indicators = []
        for rd in rounds + [root_values]:
            v = rd.get(A_INDICATORS)
            if v is None:
                continue
            vb = v[2][1]
            for j in range(struct.unpack_from('>H', vb.raw)[0]):
                t = dict(vb.ptrs).get(8 + 80 * j + 24)
                if t and t not in indicators:
                    indicators.append(t)
        # Intro presentation, as both games' contest_shared plays it: the challenge's own IntroPresentationEvents
        # first (ChallengeIntroPresentationGroup, state nis_overview, before the asset wait and round setup), then
        # each round's (RoundIntroPresentationGroups[round]). Until 339 the challenge's scene stood in for round
        # one's when round one had none, and was dropped when it had one: the Mega Jam's Danny Way cutscene
        # (05b_DWay_VertChallenge) never played, nor round lists' waits and tips (c_2a_03 round 3, Danny's).
        intro_events = G.presentation_events(blob_of(attr(coll, A_ROUND_INTRO, classes=(G.CH,))), source) or []
        for what, ev in [('challenge', intro_events)] + [(f'round {i}', e) for i, e in enumerate(round_events)]:
            if any(kind == G.EVENT_SCENE and not first for kind, first, _ in ev or ()):
                raise ValueError(f'{source} {what}: a scene event names no scene')
        scenes = [G.event_scenes(e) for e in round_events]
        # Paths: their route file is resolved against Skate 2's aipaths (assign_routes).
        path_names = []
        for rd in rounds + [root_values]:          # Danny's jam keeps them on its round root
            pv = rd.get(A_PATHS)
            if pv is not None:
                path_names += [s for _, s in pv[2][1].ptrs if s and s not in path_names]
        comp = attr(coll, A_COMPETITORS)
        if (comp is None or comp.target is None) and source in ONLINE_PROS_FROM:
            comp = attr(by_name[ONLINE_PROS_FROM[source]], A_COMPETITORS)
            notes.append(f'online-only: competitors of {ONLINE_PROS_FROM[source]}')
        elif (comp is None or comp.target is None) and source in ONLINE_SOLO_PROS:
            comp = attr(by_name[ONLINE_SOLO_PROS[source]], A_COMPETITORS)
            notes.append(f'online-only: solo runs against the pros of {ONLINE_SOLO_PROS[source]}')
        comps = [s for _, s in s2.entry_value(comp)[1].ptrs] if comp is not None and comp.target is not None else []
        comps = [COMPETITOR_ALIASES.get(c, c) for c in comps]
        ld = {}
        for key in LD_COPY:
            e = attr(coll, key)
            if e is not None:
                try:
                    ld[key] = (e.type, e.flags, s2.entry_value(e))
                except ValueError:
                    pass
        spawn = attr(coll, R.A_SPAWN_CHARACTERS)
        g = Contest(source=source, name=contest_name(source, k['prefix']), title_label=title, desc_label=desc,
                    location=location, start_location=starts[0], hull_sources=hulls, boundary=boundary,
                    spawn=s2.entry_value(spawn)[1] if spawn is not None and spawn.target is not None else None,
                    photographer=None, intro='', indicators=indicators, lua='', killed=0, missions=missions,
                    kind=kind, rounds=rounds, round_root=root_values, round_scenes=scenes, s2_competitors=comps,
                    intro_events=intro_events, round_events=round_events,
                    intro_scenes=G.event_scenes(intro_events),
                    ld_values=ld, outro=blob_of(attr(coll, A_OUTRO)), path_names=path_names,
                    locators=[s for s in dict.fromkeys(starts) if s], online=is_online)
        g.volumes = [v for v in dict.fromkeys(volumes) if v != boundary[0]]
        g.notes += notes
        ce = attr(coll, A_S2_CUMULATIVE, classes=(G.CH,))
        g.cumulative = ce is not None and s2.entry_value(ce)[1] != 0
        if source in ONLINE_SOLO_PROS:
            g.solo_runs = solo_runs(g)
        if package:
            fe = attr(coll, G.A_FE_LOCATION, classes=(G.GD,))
            key = (struct.unpack_from('>Q', s2.owner(fe).bin, fe.target + 8)[0]
                   if fe is not None and fe.target is not None else None)
            if key not in G.DLC_STREAMS:
                left_out[source] = f'unknown DLC map {key}'
                continue
            g.package, g.stream = package, G.DLC_STREAMS[key]
        goals.append(g)
        ported.add(source)
    return goals, left_out


def intro_entry_names(g):
    """[(build_intros entry name, scene)]: the challenge's own scenes <name>_c<j>, each round's <name>_r<i>
    (a further scene in one round's list <name>_r<i>_<j>)."""
    out = [(f'{g.name}_c{j}', s) for j, s in enumerate(g.intro_scenes)]
    for i, scenes in enumerate(g.round_scenes):
        out += [(f'{g.name}_r{i}' + (f'_{j}' if j else ''), s) for j, s in enumerate(scenes)]
    return out


def round_intros(goals):
    """One build_intros entry per contest cutscene (the challenge's own and every round's)."""
    return [RoundIntro(n, s) for g in goals for n, s in intro_entry_names(g)]


def path_stem(name, routes):
    """The Skate 2 route file a path name belongs to: the longest prefix with an AIPATH_Challenge_<prefix>.rx2
    (c_2a_01_besttrick_0 has no tag: the name alone cannot say where the stem ends)."""
    parts = name.split('_')
    for n in range(len(parts) - 1, 0, -1):
        stem = '_'.join(parts[:n])
        if f'{P.ROUTE_DIR}/AIPATH_Challenge_{stem}.rx2' in routes:
            return stem
    return None


def assign_routes(goals, routes, kind):
    """Skate 2's route file of each contest, shipped as ch_<type>_dwtn_NN from NN = 10 (Skate 3 ships 01-03).
    A contest loads one route file: paths its rounds take from another file are left out (noted)."""
    files, index = [], FIRST_ROUTE
    route = KINDS[kind]['route']
    for g in sorted(goals, key=lambda g: g.name):
        stems = {}
        for p in g.path_names:
            s = path_stem(p, routes)
            stems.setdefault(s, []).append(p)
        if None in stems:
            g.notes.append(f'{len(stems[None])} path(s) in no Skate 2 route file; left out')
            del stems[None]
        if not stems:
            continue
        g.route_stem = max(stems, key=lambda s: len(stems[s]))
        others = {s: len(v) for s, v in stems.items() if s != g.route_stem}
        if others:
            g.notes.append(f'paths from other route files left out: {others}')
        data = routes[f'{P.ROUTE_DIR}/AIPATH_Challenge_{g.route_stem}.rx2']
        g.route_index = index
        files.append((f'{P.ROUTE_DIR}/AIPATH_Challenge_ch_{route}_dwtn_{index:02d}.rx2',
                      P.skate3_route(data, route, index)))
        g.notes.append(f'Skate 2 AI route {g.route_stem} shipped as ch_{route}_dwtn_{index:02d}')
        index += 1
    return files


def renamed_paths(g, blob):
    """Paths blob with each Skate 2 name <stem>_<tag>_<n> renamed ch_<type>_dwtn_NN_<tag>_<n>."""
    if not g.route_index:
        return None
    prefix = f"ch_{KINDS[g.kind]['route']}_dwtn_{g.route_index:02d}"
    kept = [prefix + s[len(g.route_stem):] for _, s in blob.ptrs if s and s.startswith(g.route_stem + '_')]
    if not kept:
        return None
    # Slots stay packed from the first (a path list ends at its first empty slot).
    slots = [o for o, _ in blob.ptrs]
    return G.Blob(bytes(blob.raw), list(zip(slots, kept + [''] * (len(slots) - len(kept)))))


# Skate 3 groups between a contest type group and 'main' (our copies are nsv_goals_<name>).
PARENT_GROUPS = {h64('contests'): 'contests'}


def parent_groups(main, s3_group):
    """Skate 3's challenge groups between s3_group and 'main', top first ([] for demos, ['contests'] for street
    and vert), with our names for them (nsv_goals_<group>)."""
    out, c = [], main.record(G.CH, s3_group).parent
    while c and c != h64('main'):
        if c not in PARENT_GROUPS:
            raise ValueError(f'{s3_group}: unexpected Skate 3 parent group {c:016X}')
        out.append((PARENT_GROUPS[c], f'nsv_goals_{PARENT_GROUPS[c]}'))
        c = main.records[(G.CH, c)].parent
    return out[::-1]


def group_records(main, framework, s3, ours, parent):
    """Skate 3 group s3 as our group `ours` under parent: its challenges record (named, pointing at its own
    global and local data), global data inheriting Skate 3's, objective and objectives group where Skate 3
    has them, and an empty local data record inheriting Skate 3's. (bank, framework) records."""
    root = h64(G.ROOT)
    bank = [main.clone('challenges', s3, ours, parent, set_={
        h64('Name'): G.v_str(ours), G.A_GLOBAL_REF: G.refspec('challenge_global_data', ours),
        G.A_LOCAL_REF: G.vaulted('challenge_local_data', ours)}),
        main.clone('challenge_global_data', s3, ours, h64(s3))]
    if (G.OBJ, h64(s3)) in main.records:
        bank.append(main.clone('challenge_objective', s3, ours, root, set_={h64('Name'): G.v_str(ours)}))
    if (G.OG, h64(s3)) in main.records:
        bank.append(main.clone('challenge_objectives_group', s3, ours, root))
    fw = [G.Rec('challenge_local_data', ours, h64(s3) if (G.LD, h64(s3)) in framework.records else root, [],
                source=f'Skate 3 {s3} (inherited)')]
    return bank, fw


def build_contest_records(main, framework, local_template, goals, kind, ai_characters=frozenset(), known=None,
                          scene_names=None, renamed_scenes=None, emitted=None):
    """(bank records, framework records, {goal: [local vault records]}). emitted: the parent groups (shared by
    the types) already built by an earlier call, which this one then leaves out."""
    k = KINDS[kind]
    T, S3G, GROUP = k['template'], k['s3_group'], k['group']
    renamed_scenes = renamed_scenes or {}
    emitted = set() if emitted is None else emitted
    root = h64(G.ROOT)
    # Skate 3's street and vert groups sit under 'contests', whose StateGraph (challenge_stategraph/
    # contest_shared) they inherit; demos carries its own. Log 409: with nsv_goals_street and nsv_goals_vert
    # straight under the root (no state graph) none of the 22 best trick and jam contests became a challenge,
    # while both demos did. The groups between follow Skate 3's (nsv_goals_contests under the root).
    bank, fw, parent = [], [], root
    for s3, ours in parent_groups(main, S3G):
        if ours not in emitted:
            emitted.add(ours)
            b, f = group_records(main, framework, s3, ours, parent)
            bank += b
            fw += f
        parent = h64(ours)
    b, f = group_records(main, framework, S3G, GROUP, parent)
    bank += b
    fw += f
    gd_t = {e.key: e for e in main.record(G.GD, T).entries}
    hull_e = next(e for e in main.record(G.GD, 'ots_dwtn_01').entries if e.key == G.A_HULLS)
    route_e = next(e for r in main.records.values() if r.cls == G.GD for e in r.entries if e.key == P.A_ROUTE_INDEX)
    ld_t = {e.key: e for e in local_template.record(G.LD, T).entries}
    # The template's round class chain (every Skate 3 contest vault holds its own copy) and its first round.
    cr = h64(CLS_ROUND)
    rounds_t = [struct.unpack_from('>QQ', local_template.entry_value(ld_t[A_ROUNDS])[1].raw, 8 + 24 * i)[1]
                for i in range(struct.unpack_from('>H', local_template.entry_value(ld_t[A_ROUNDS])[1].raw)[0])]
    first_round = local_template.records[(cr, rounds_t[0])]
    contest_root = local_template.records[(cr, first_round.parent)]
    chain, c = [], contest_root.parent
    chain_names = {h64(x): x for x in (S3G, 'contests', 'main', 'default')}
    while c:
        if c not in chain_names:
            raise ValueError(f'{T}: unexpected round class {c:016X} in its chain')
        r = local_template.records[(cr, c)]
        chain.append(r)
        c = r.parent
    chain_keys = {e.key for r in [first_round, contest_root] + chain for e in r.entries}
    round_types = {e.key: (e.type, e.flags) for r in [first_round] + chain for e in r.entries}
    # The local data's own IntroPresentationEvents type (Skate 3's framework groups: photos, races, ...).
    ld_intro_type = next((e.type, e.flags) for r in framework.records.values() if r.cls == G.LD
                         for e in r.entries if e.key == A_ROUND_INTRO)
    locals_ = {}
    for g in goals:
        n = g.name
        bank.append(main.clone('challenges', T, n, h64(GROUP), set_={
            h64('Name'): G.v_str(n), G.A_GLOBAL_REF: G.refspec('challenge_global_data', n),
            G.A_LOCAL_REF: G.vaulted('challenge_local_data', n)}))
        set_ = {h64('Title'): G.v_str(g.title), h64('Description'): G.v_str(g.desc),
                h64('Location'): G.v_str(g.location), A_MAP_START: G.v_str(g.location),
                h64('World'): G.world_ref(G.WORLD_KEY)}
        drop, add = set(R.GD_DROP) & set(gd_t), [(G.A_HULLS, hull_e.type, hull_e.flags, G.hull_array(g.hulls))]
        drop.discard(G.A_HULLS)
        if G.A_HULLS in gd_t:
            drop.add(G.A_HULLS)
        pros = [c for c in g.s2_competitors if h64(c) in ai_characters]
        if pros != g.s2_competitors:
            g.notes.append(f'Skate 2 competitor(s) not in Skate 3 left out: '
                           f'{[c for c in g.s2_competitors if c not in pros]}')
        if pros:
            set_[A_COMPETITORS] = R.competitors_blob(pros)
        elif A_COMPETITORS in gd_t:
            drop.add(A_COMPETITORS)
        if g.spawn is not None and (known is None or P.spawn_known(g.spawn, known)):
            set_[R.A_SPAWN_CHARACTERS] = ('blob', g.spawn)
        elif R.A_SPAWN_CHARACTERS in gd_t:
            drop.add(R.A_SPAWN_CHARACTERS)
            if g.spawn is not None:
                g.notes.append('Skate 2 character spawns left out (a character not in Skate 3)')
        if g.route_index:
            set_[P.A_ROUTE_INDEX] = G.v_int(g.route_index << 24)
        # The fixed camera (the walk-up sign-up's background), as the races': the contest's spots, else off.
        cam_set, cam_drop = P.camera_set_drop(main, T, g, keep_out=True)
        set_.update(cam_set)
        drop = (drop | cam_drop) - set(cam_set)
        # Career rewards: Skate 3's contest amount (street_dwtn_01: 5000, killed it 4x). The templates' own
        # rewards may name an unlock (demo_indu_01's killed-it reward points at one): ours never do.
        own = CONTEST_REWARD
        for key, value in ((G.A_REWARD, G.v_int(own)), (G.A_OWN_REWARD, G.reward(own)),
                           (G.A_KILL_REWARD, G.reward(own * 4))):
            if key in gd_t:
                set_[key] = value
        for key in [k for k in set_ if k not in gd_t]:
            if key == P.A_ROUTE_INDEX:
                add.append((key, route_e.type, route_e.flags, set_.pop(key)))
                continue
            t = next((e.type, e.flags) for r in main.records.values() if r.cls == G.GD
                     for e in r.entries if e.key == key)
            add.append((key, *t, set_.pop(key)))
        bank.append(main.clone('challenge_global_data', T, n, h64(GROUP), set_=set_, drop=drop, add=add))
        if (G.OBJ, h64(T)) in main.records:
            bank.append(main.clone('challenge_objective', T, n, h64(GROUP), set_={h64('Name'): G.v_str(n)}))
        if (G.OG, h64(T)) in main.records:
            bank.append(main.clone('challenge_objectives_group', T, n, h64(GROUP)))
        # Local data: the rounds, Skate 2's contest settings and outro; the template's Downtown cutscenes go.
        lset = {A_ROUNDS: G.refspec_array([(CLS_ROUND, f'{n}_r{i}') for i in range(len(g.rounds))])}
        ldrop = (set(R.LD_DROP) | {A_INTRO_NIS, A_ONLINE_OUTRO, A_OUTRO}) & set(ld_t)
        ladd = []
        for key, (t, f, v) in g.ld_values.items():
            if key in ld_t:
                lset[key] = v
        if g.outro is not None and A_OUTRO in ld_t:
            scene = dict(g.outro.ptrs).get(0, '')
            if scene and (scene_names is None or scene in scene_names):
                ldrop.discard(A_OUTRO)
                lset[A_OUTRO] = ('blob', G.Blob(bytes(g.outro.raw), list(g.outro.ptrs)))
            elif scene:
                g.notes.append(f'outro cutscene {scene} is in no scene table the game loads; left out')

        def ported_events(events, where):
            """Skate 2 events in Skate 3's shape, scenes under the names the package appends them as."""
            out = []
            for kind, first, second in events or ():
                if kind == G.EVENT_SCENE:
                    first = renamed_scenes.get(first, first)
                    if scene_names is not None and first not in scene_names:
                        raise ValueError(f'{n} {where}: intro scene {first} is in no scene table the game loads')
                out.append((kind, first, second))
            return G.events_blob(out)
        # The challenge's own intro list (contest_shared's ChallengeIntroPresentationGroup reads the challenge's
        # IntroPresentationEvents; Skate 3's street/vert/demo templates leave it to their groups, which hold none).
        if g.intro_events:
            if A_ROUND_INTRO in ld_t:
                ldrop.discard(A_ROUND_INTRO)
                lset[A_ROUND_INTRO] = ported_events(g.intro_events, 'challenge')
            else:
                ladd.append((A_ROUND_INTRO, *ld_intro_type, ported_events(g.intro_events, 'challenge')))
        recs = [local_template.clone(CLS_ROUND, chain_names[r.collection], chain_names[r.collection], r.parent)
                for r in reversed(chain)]
        def round_values(values, keep=lambda key: True):
            """A Skate 2 round record's values for ours: paths renamed to the shipped route, hulls to ours."""
            out = []
            for key, (t, f, v) in values.items():
                if not keep(key):
                    continue
                if key == A_PATHS:
                    blob = renamed_paths(g, v[1])
                    if blob is None:
                        continue
                    v = ('blob', blob)
                elif key == A_ROUND_HULLS:
                    names = [s for _, s in v[1].ptrs if s]
                    v = G.hull_array([g.hulls[g.hull_sources.index(s)] for s in names if s in g.hull_sources])
                elif key == A_ROUND_INTRO:
                    continue
                elif key == A_INDICATORS:            # round 441: Skate 2's 'default' markers in Skate 3's orange
                    v = ('blob', G.Blob(G.skate2_marker_colours(v[1].raw), list(v[1].ptrs)))
                out.append((key, t, f, v))
            return out
        # The goal's round root holds Skate 2's per-contest round values (Skate 3's own keys; Danny's jam keeps
        # its paths there), its rounds their own.
        recs.append(G.Rec(CLS_ROUND, n, chain[0].collection, round_values(g.round_root, lambda key: key in chain_keys),
                          source=f'Skate 2 {g.source} round root'))
        for i, rd in enumerate(g.rounds):
            entries = round_values(rd)
            have = {e[0] for e in entries}
            # Every round names its list as Skate 2 resolves it (its own or its round chain's; none: an empty
            # list, the shape Skate 3's own round chain holds), so nothing of Skate 3's chain is inherited.
            entries.append((A_ROUND_INTRO, *round_types[A_ROUND_INTRO], ported_events(g.round_events[i], f'round {i}')))
            start = rd.get(A_START) or g.round_root.get(A_START)
            if start is not None and A_WAIT in round_types and A_WAIT not in have:
                entries.append((A_WAIT, *round_types[A_WAIT], start[2]))
            # Skate 2's contest-wide scoring on every round (A_CUMULATIVE above).
            if A_CUMULATIVE in have:
                raise ValueError(f'{g.source} round {i}: a CumulativeScoring of its own (Skate 2 scores per contest)')
            entries.append((A_CUMULATIVE, *round_types[A_CUMULATIVE], G.v_int(1 << 24 if g.cumulative else 0)))
            recs.append(G.Rec(CLS_ROUND, f'{n}_r{i}', h64(n), entries, source=f'Skate 2 {g.source} round {i}'))
        locals_[n] = [local_template.clone(G.LD, T, n, h64(GROUP), set_=lset, drop=ldrop, add=ladd)] + recs
    return bank, fw, locals_


def contest_row(x, texts):
    """Manifest row of a Skate 2 contest."""
    return dict(source=x.source, name=x.name, collection_key=f'{h64(x.name):016X}', kind=x.kind,
                title=texts['English'][x.title].decode('latin1'),
                description=texts['English'][x.desc].decode('latin1'),
                hulls=[dict(name=h, skate2_hull=s) for h, s in zip(x.hulls, x.hull_sources)],
                location=x.location, start_location=x.start_location, stream=x.stream, online=x.online,
                cumulative=x.cumulative, skate2_dlc_package=x.package or None,
                rounds=len(x.rounds), round_cutscenes=x.round_scenes, intro_cutscenes=x.intro_scenes,
                intro_events=[list(e) for e in x.intro_events],
                round_events=[None if e is None else [list(v) for v in e] for e in x.round_events],
                intro_entries=dict(intro_entry_names(x)),
                outro=dict(x.outro.ptrs).get(0, '') if x.outro is not None else '',
                boundary=f'{x.boundary[0]:016X}', competitors=x.s2_competitors, solo_runs=x.solo_runs,
                ai_route=f"ch_{KINDS[x.kind]['route']}_dwtn_{x.route_index:02d}" if x.route_index else None,
                camera=x.camera, notes=x.notes)
