"""Skate 2's single-player races and follow-the-leader goals for the New San Van goals package.

RACES (race_shared, ChallengeType 19 in both games): Fabio's memorial runs, the Urban Res deathraces,
the skatepark series and King of the Mountain (r_*). Skate 2 keeps the course in challenge_race_heats ->
challenge_race_legs -> challenge_race_gates records (Skate 3's own classes), the gates of a leg as
'RandomGates' (Skate 2's 'race to the finish gate': the in-between gates are guides). Each race clones
Skate 3's race_dwtn_01 family under nsv_goals_races: global data takes Skate 2's title, description,
locators, mission hulls (the race hull and its props hull), competitors Skate 3 has, character spawns
and its own AI route (Skate 2 aipaths r_<N>a_<NN>_deathrace, shipped as ch_race_dwtn_NN); the local
vault takes Skate 2's start locator, visual indicators (same tVisualEditorData in both games) and the
course, its gates as Skate 3 'Gates', and Skate 2's RaceType / RaceTrickForTimeMultiplier / RaceGateSkipable
(the skatepark series are trick-for-time races; see A_RACE_TYPE).

FOLLOW THE LEADER (follow_the_leader, type 23): the pro skates his Skate 2 route (aipaths
m_<N><x>_<NN>_follow -> ch_ftl_dwtn_NN) and the player follows to the finish volume. Skate 3's FTL
(ftl_dwtn_01) keeps no course records: its local data names the finish trigger (2C472E95B68241D5);
Skate 2's is the single gate of its course (and its split-time trigger).
"""
from __future__ import annotations

import struct
from dataclasses import dataclass, field

import build_skate2_goals as G
import skate2_photo_goals as P
from vlt64 import h64

KINDS = {
    'race': dict(template='race_dwtn_01', s3_group='races', group='nsv_goals_races', prefix='nsv_rce_',
                 route_token='deathrace'),
    'ftl': dict(template='ftl_dwtn_01', s3_group='follow_the_leaders', group='nsv_goals_ftl', prefix='nsv_ftl_',
                route_token='follow'),
}
A_COMPETITORS = h64('Competitors')
A_SPAWN_CHARACTERS = 0x555C505A36C3353A      # Sk8::Challenge::tGlobalSpawnCharacterInfo
A_RACE_HEATS = h64('RaceHeats')
A_LEGS = h64('Legs')
A_GATES = h64('Gates')
A_RANDOM_GATES = h64('RandomGates')
A_GATE_VOLUME = h64('GateVolume')
A_TIME_BONUS = h64('Time_Bonus')
A_TIME_LIMIT = h64('TimeLimit')
A_TIME_LIMIT_WARNING = h64('TimeLimitWarning')
A_END_TIME_BONUS = h64('EndTimeBonus')
# Kill It (round 408, user: "Own It only, remove the Kill It line too"). Skate 3's race_shared shows a 'Killed It
# Time' box (ID_CHALLENGE_RACE_KILLED_IT_TIME) and awards Kill It for a win within the heat's KilledItTime when
# it is above 0; the sign-up lists "Win The Race In Under" + the challenge_global_data copy 59D3D4996319A190
# (sub_82641F58, ChallengeType 19). Every Skate 3 race sets both (race_dwtn_01: 90 s on a 180 s clock); Skate 2's
# races have no Kill It time (no KilledItTime in its data, its race script never reads one: not found yet), so
# our races showed race_dwtn_01's 1:30 on every Skate 2 race (user, 407: read as Dueling Snakerace's limit).
# Ours set both to 0.0: no box, no Kill It award (Own It = win, as race_shared's 'races' heat default 0.0);
# the sign-up copy is inherited from Skate 3's 'races' group (120) when absent, so skate3_world_loading's
# sub_82641F58 override reports a Kill It time of 0 as none: no Kill It line and no Kill It tier.
A_KILLED_IT_TIME = h64('KilledItTime')
A_SIGNUP_KILLED_IT_TIME = 0x59D3D4996319A190      # challenge_global_data (name not found yet)
# Race type (round 409, user: Dueling Snakerace "I'm always in first place ... yet I can never complete the
# objective"). Both games' race_shared read three race attributes from the challenge (Skate 3: its
# challenge_local_data record; Skate 2: the challenge record), same type hashes and inline encoding in both:
#   RaceType (Race.eRaceType: StandAlone 0, TrickForTime 1, ...): TrickForTime marks each gate a trick spot
#     (run_heat OnTriggerEnterCollision stores TrickSpotTick / InTrickSpot) and OnSequenceComplete adds
#     floor(SequenceScore / RaceTrickForTimeMultiplier) seconds to the clock ("+X added!") for a trick sequence
#     started in a gate (Skate 2 ChallengeCore chunk 476.0, Skate 3 race_shared chunk 33.0, the same code).
#   RaceTrickForTimeMultiplier (16-bit, high half): trick points per second, race_shared default 10.
#   RaceGateSkipable (Bool): false = a leg starts with only its first gate open (HeatGateFlags) and each gate hit
#     opens the next, so the gates count in order; a trick sequence pays only in an open gate.
# The skatepark series are trick-for-time: Bonus Dueling Snakerace 1 / 65 / false, Lighthouse Rally and
# Slappy's Circuit 1 / 50 / false; their clocks (75, 60, 83 s) leave no time for the course without tricks
# (Skate 2's own AI recordings of Dueling Snakerace: about 96 s at their fastest). The other 11 resolve to
# race_shared's 0 / 10 and race_based's true. Our races cloned race_dwtn_01's local data (0 / 10 / true), so
# the series ran as plain races and no trick ever added time. Each race now carries Skate 2's resolved values.
A_RACE_TYPE = h64('RaceType')
A_TRICK_FOR_TIME_MULTIPLIER = h64('RaceTrickForTimeMultiplier')
A_GATE_SKIPABLE = h64('RaceGateSkipable')
RACE_SETUP = (A_RACE_TYPE, A_TRICK_FOR_TIME_MULTIPLIER, A_GATE_SKIPABLE)
A_INCLUDE_321 = h64('Include321')
A_NIS_START = h64('NISFlythroughDefinition')
A_NIS_END = h64('NISOutroDefinition')
NIS_LABELS = {A_NIS_START: 'start', A_NIS_END: 'end'}
A_INTRO_EVENTS = h64('IntroPresentationEvents')
A_PREFILM_TIME = h64('PrefilmTime')
COUNTDOWN_321 = 0x40400000                      # 3.0f: race_shared's CountdownTime (Include321)
A_SPLIT_TRIGGERS = h64('SplitTimeTriggers')
A_FTL_FINISH = 0x2C472E95B68241D5
# Follow the leader (round 432; user, log 525: Busenitz Blitz had no end marker and could not be completed). Every
# FTL goal inherited Skate 3's ftl_dwtn_01_0 objective (the global data's ObjectivesOwned names its group), whose
# condition is ObjectiveTrigger.EnteredVolume on Downtown's ftl_dwtn_01_spotvolume_01 and whose marker stands at
# Downtown's locator ftl_dwtn_01_vi_01: neither is in New San Van, so reaching our finish (logged in the volume)
# never completed the goal and it failed when the leader's finish timer ran out. Skate 2's follow mode
# (race_shared FollowMe) wins on the finish split trigger, fails past FollowMeLimit metres from the leader and
# marks the finish with VisualIndicators.AddTriggerIndicator on that trigger (eChallengeIndicators.FollowMeTarget).
# Each goal now owns a copy of the objective (<goal>_0, its own objectives group) on Skate 2's finish volume and
# limit, marked by a trigger indicator on the finish (Skate 3's indicator element with a volume and no locator,
# as tut_sksc_01's gate); the template's race_final events at the Downtown locator are left out.
A_FOLLOW_LIMIT = h64('FollowMeLimit')                   # Skate 2 heat: fail past this distance from the leader
A_FOLLOW_TIMER = h64('FollowMeRemainingTimelimit')      # Skate 2 heat: seconds left once the leader finishes
A_OBJ_FAILURE = 0x40D40861DD9A6CC6                      # challenge_objective failure condition (Lua at +8)
A_OBJ_EVENTS_A = 0xE73C9CF0F75A6FCD     # objective presentation events (ftl_dwtn_01_0: 0x42 race_final at its locator)
A_OBJ_EVENTS_B = 0xD404BA3319E2C389     # objective presentation events (ftl_dwtn_01_0: 0x15, 0x43 race_final)
A_FTL_DISTANCE = 0xDB80C761B8EBE94D     # FTL local data float (name not found yet): 40.0 = ftl_dwtn_01_0's failure
FTL_OBJECTIVE = 'ftl_dwtn_01_0'
FTL_FINISH_CALL = 'ObjectiveTrigger.EnteredVolume("3202084649600222137", "DIST_DownTown|ftl_dwtn_01_spotvolume_01" )'
FTL_FAILURE = 'Leader.GetDistanceToNearestAISkater() >= 40;'
INDICATOR_SIZE = 80                     # tVisualEditorData element: +0 1 = on a trigger volume, +8 its debug name,
                                        # +16 its id, +24 locator name, +32 indicator type
A_ROUTE_DIGIT = 0xB017C5144A4BE44F           # Skate 2 local: route number (high byte)
A_ROUTE_LETTER = 0x7C99551D913FCB8F          # Skate 2 local: route letter ('j'), default 'a'
A_ROUTE_INDEX = 0xED61FAD882B39551
CLS_HEATS, CLS_LEGS, CLS_GATES = 'challenge_race_heats', 'challenge_race_legs', 'challenge_race_gates'
# Skate 3 template attributes that name its own spot, speech, pros or online setup. Teams (Bool): Skate 3's
# team challenges (your recruited teammates skate with you; vert_dwtn_01, street_dwtn_02, race_dwtn_03 ... set
# it, 'contests' and 'races' default it to false). Skate 2 has no teams (no record of either game's Skate 2
# data names it). Log 413: the 13 jams cloned vert_dwtn_01's Teams = true, so the Challenge Map treated them as
# team challenges; selecting Monster Open called GetSelectedTeammates (sub_825C3128), whose teammate list was
# never set up for it: count garbage, a size -1 allocation (sub_8298E2E8 -> sub_82990768) and a crash.
GD_DROP = {h64('MapCategoryTags'), 0x598056F37D38D27A, 0x915C7BF8B06D5A58, 0x7FDD51505C384C8E,
           0xD94A3802549310F3, 0xB4F74CB7A94FC13B, h64('Teams')}
LD_DROP = {h64('IntroPresentationEvents'), h64('OnlineEndCameraLocation'), h64('AudioCharacterOverride'),
           h64('AudioPhotographerSetupPlayerSpeech'), h64('AudioPlayerFailedChallenge'),
           h64('AudioPlayerQuitChallenge'), h64('AudioPlayerRestartChallenge'), h64('AudioPlayerSucceedChallenge')}
FIRST_ROUTE = 10
# Course defaults: every Skate 3 race vault carries its own copy of the course class chain (heats/legs
# 'races' <- 0x316A03931530B5E6 (empty) <- 'default'; gates 'default' holds GateVolume, IndicatorType,
# RibbonInstance, Time_Bonus). Our goal vaults parented their course records to 'races' without that chain,
# so every inherited heat field read nil: run_heat's first check 'TimeLimitWarning < TimeLimit' raised a
# Lua error outside a pcall and the game exited (log 401: "[string "?"]:29: attempt to compare nil with
# number"). Each race vault now carries the chain, copied from the template's (the empty middle link is
# skipped: it holds no attributes). Two of its data types are unnamed; their sizes, the same in every Skate
# 3 race vault (registered in build_skate2_goals.TYPE_SIZE): AIPaths 808 bytes;
# RibbonInstance = two {class, collection, cache} references (48 bytes).
COURSE_DEFAULTS = [(CLS_HEATS, 'races', None), (CLS_LEGS, 'races', None), (CLS_GATES, 'default', None),
                   (CLS_GATES, 'races', 'default')]
# Heat timer: Skate 2's race_shared runs the whole TimeLimit on the HUD countdown from the start
# (AddHUDCountdownTimer(TimeLimit) in run_heat; a gate's Time_Bonus and a leg's EndTimeBonus add to it).
# Skate 3's run_heat starts a hidden timer for TimeLimit - TimeLimitWarning and shows the countdown only for
# the last TimeLimitWarning seconds ('races' default 30; every Skate 3 gate bonus is 0). A Skate 2 gate bonus
# taken in that hidden phase reads timer 0 (HeatTimerID not set yet) and restarts the countdown at the bonus
# alone (log 402: Cougar Mtn. Massacre failed 5 s after its first gate). Our heats set TimeLimitWarning to the
# time limit, which takes run_heat's own countdown-from-the-start branch: Skate 2's timer. No Skate 2 race
# has a 3-2-1 (Include321 0 in all 14, as in Skate 3).
#
# Cutscenes (user, 22 Nov: port every cutscene Skate 2 plays around these goals). Races: each Skate 2 heat
# names its start cutscene (NISFlythroughDefinition: RaceStarts_1 / _2_Slap / _2_Slap_02 / _3_TalkingSmack,
# played at the start line its 64-byte definition places) and its end cutscene (NISOutroDefinition:
# RaceEnd_TiredSkaters, Win_Med_4_RaceWin, _02, or blank). Skate 3's scene table still holds every one of
# them under the Skate 2 name, in Skate 3's ICE format with full animations (its own races play Sk3_
# copies sharing those animations), so the definitions are copied as they are and each name must resolve
# in the scene tables the game loads (build_race_records' scene_names). Follow the leader: five Skate 2
# FTL goals open with a pro challenge intro (IntroPresentationEvents, merged by build_intros like the film
# intros) and four count 3-2-1 (Include321); Skate 3's FTL runs objectives_shared, whose countdown state
# shows PrefilmTime seconds with the same HUD2.StartCountdown race_shared's 3-2-1 uses (Skate 3's FTL
# PrefilmTime is 0: no countdown), so those four set PrefilmTime 3.0.


@dataclass
class Race(P.Photo):
    kind: str = 'race'
    heats: list = field(default_factory=list)       # [{'time': int|None, 'start': str, 'legs': [[(vid, debug, bonus)]]}]
    finish: tuple = None                            # (volume id, debug name): FTL finish
    s2_competitors: list = field(default_factory=list)
    visual: object = None                           # Skate 2 tVisualEditorData Blob
    s2_route: str = ''
    intro_event: object = None                      # Skate 2 IntroPresentationEvents Blob (one event)
    race_setup: list = field(default_factory=list)  # [(key, type, flags, raw value)] (RACE_SETUP, resolved)
    dlc: str = 'race'


def race_name(source, prefix):
    """r_3_1_deathrace_kotm_1 -> nsv_rce_3_1_kotm_1; m_4j_01_pro_busenitz -> nsv_ftl_4j01_busenitz."""
    parts = [p for p in source.split('_')[1:] if p not in ('deathrace', 'dr', 'pro', 'follow', 'ftl', 'part1')]
    if source.startswith('m_'):
        parts = [parts[0] + parts[1]] + parts[2:]
    return (prefix + '_'.join(parts))[:G.HULL_NAME_MAX].rstrip('_')


def s2_races(s2, missions, kind):
    """(goals, {left-out source: reason}) of one kind from Skate 2's ChallengeCore."""
    k = KINDS[kind]
    names = {}
    for (cls, coll), r in s2.records.items():
        for e in r.entries:
            if e.key == h64('Name') and e.target is not None:
                names[coll] = s2.string(e.target)
    children = {}
    for (cls, coll), r in s2.records.items():
        if cls == G.CH:
            children.setdefault(r.parent, []).append(coll)

    def leaves(root):
        out, stack = [], list(children.get(h64(root), []))
        while stack:
            c = stack.pop()
            if c == h64('follow_the_leader') and kind == 'race':
                continue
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
        return s2.string(e.target) if e is not None and e.target is not None else ''

    def refs(e):
        raw = s2.entry_value(e)[1].raw
        return [struct.unpack_from('>QQ', raw, 8 + 24 * i) for i in range(struct.unpack_from('>H', raw)[0])]

    def record(pair):
        return s2.records.get(pair)

    def entry(r, key):
        return next((e for e in r.entries if e.key == key), None) if r is not None else None

    def inherited(r, key):
        while r is not None:
            e = entry(r, key)
            if e is not None:
                return e
            r = s2.records.get((r.cls, r.parent)) if r.parent else None
        return None

    root = 'follow_the_leader' if kind == 'ftl' else 'race_shared'
    present = {n.split('/')[3].lower(): n.split('/')[3] for n in missions}
    goals, left_out = [], {}
    for coll in sorted(leaves(root), key=lambda c: names.get(c, '')):
        source = names.get(coll, f'{coll:016X}')
        if source.endswith('_ol') or 'test' in source or 'dlc' in source:
            left_out[source] = 'online, test or DLC'
            continue
        if kind == 'race' and not source.startswith('r_'):
            left_out[source] = 'not a race'
            continue
        title, desc = text(coll, h64('Title')), text(coll, h64('Description'))
        location = text(coll, h64('Location')) or text(coll, h64('MapStartLocation'))
        start = text(coll, h64('StartLocation')) or location
        he = attr(coll, A_RACE_HEATS)
        hulls_e = attr(coll, G.A_HULLS)
        hulls = [s for _, s in s2.entry_value(hulls_e)[1].ptrs] if hulls_e is not None else []
        if not title or not desc or not location or he is None or not hulls:
            left_out[source] = 'no title, description, location, course or hull'
            continue
        # The archive's spelling (Fab_mem_2_props); folder names stop at 30 characters
        # (r_2a_05_deathrace_skatepark_series_2 -> r_2a_05_deathrace_skatepark_se).
        hulls = [present.get(h.lower(), present.get(h.lower()[:30], h)) for h in hulls]
        missing = [h for h in hulls if h.lower() not in present]
        if missing:
            left_out[source] = f'mission hull(s) {missing} not in Skate 2 missions'
            continue
        heats, finish = [], None
        for hpair in refs(he):
            heat = record(hpair)
            if heat is None:
                break
            tl = inherited(heat, A_TIME_LIMIT)
            hs = entry(heat, h64('StartLocation'))
            legs, splits, end_bonus = [], [], []
            le = entry(heat, A_LEGS)
            for lpair in (refs(le) if le is not None else []):
                leg = record(lpair)
                ge = entry(leg, A_GATES) or entry(leg, A_RANDOM_GATES)
                gates = []
                # race_shared's run_heat reads GateVolume and Time_Bonus as attributes, which resolve through the
                # gate's parent chain: King of the Mountain 2's gates hold only a volume and inherit Time_Bonus 10
                # from the race's own gate record. A gate whose volume resolves to 0 (race_shared's default; one in
                # KOTM 5) can't be hit and is left out.
                for gpair in (refs(ge) if ge is not None else []):
                    gate = record(gpair)
                    vol = inherited(gate, A_GATE_VOLUME)
                    if vol is None:
                        continue
                    blob = s2.entry_value(vol)[1]
                    vid = struct.unpack_from('>Q', blob.raw, 8)[0]
                    if not vid:
                        continue
                    bonus = inherited(gate, A_TIME_BONUS)
                    gates.append((vid, dict(blob.ptrs).get(0, ''), bonus.value if bonus is not None else 0))
                # SplitTimeTriggers: {debug name pointer, u64 volume id} x n; the last one is the leg's finish.
                split = entry(leg, A_SPLIT_TRIGGERS)
                leg_splits = []
                if split is not None:
                    sb = s2.entry_value(split)[1]
                    split_names = dict(sb.ptrs)
                    leg_splits = [(struct.unpack_from('>Q', sb.raw, 8 + 16 * i + 8)[0], split_names.get(8 + 16 * i, ''))
                                  for i in range(struct.unpack_from('>H', sb.raw)[0])]
                    if leg_splits and finish is None:
                        finish = leg_splits[-1]
                eb = inherited(leg, A_END_TIME_BONUS)
                legs.append(gates)
                splits.append(leg_splits)
                end_bonus.append(eb.value if eb is not None else 0)
            i321 = inherited(heat, A_INCLUDE_321)
            nis = {k: inherited(heat, k) for k in (A_NIS_START, A_NIS_END)}
            follow = {name: inherited(heat, key) for name, key in (('follow_limit', A_FOLLOW_LIMIT),
                                                                    ('follow_timer', A_FOLLOW_TIMER))}
            heats.append(dict(time=tl.value if tl is not None else None,
                              **{name: e.value if e is not None else None for name, e in follow.items()},
                              start=s2.string(hs.target) if hs is not None and hs.target is not None else start,
                              legs=legs, splits=splits, end_bonus=end_bonus,
                              include321=bool(i321 is not None and i321.value),
                              nis={k: s2.entry_value(e)[1] for k, e in nis.items() if e is not None}))
        # Gates whose volume another challenge's hull holds (r_1_2's 0004A030 is in the best trick
        # contest c_1a_01's) are left out: only the goal's own hulls are packaged and streamed.
        own = set()
        for h in hulls:
            own |= set(G.cell_contents(missions[f'data/content/missions/{h}/cSim_Global.xsf'])[1])
        stray = sorted({x[0] for heat in heats for leg in heat['legs'] for x in leg if x[0] not in own})
        for heat in heats:
            heat['legs'] = [[x for x in leg if x[0] in own] for leg in heat['legs']]
        stray_note = (f'gate volume(s) {[f"{v:016X}" for v in stray]} in another challenge\'s hull; left out'
                      if stray else '')
        if finish is not None and finish[0] not in own:
            finish = None
        # race_shared passes each leg's last split trigger (SplitTimeTriggers[Count]) to Map.AddRaceCheckPoint /
        # AddRaceFinish; an empty list makes that nil, a Lua error with no protected call, and the game exits
        # (log 399: Cougar Mtn. Massacre). Splits outside the goal's hulls are left out; a leg left without one
        # ends on its last gate.
        split_notes = []
        for hi, heat in enumerate(heats):
            for li, leg in enumerate(heat['legs']):
                kept = [x for x in heat['splits'][li] if x[0] in own]
                if len(kept) != len(heat['splits'][li]):
                    split_notes.append(f'heat {hi} leg {li}: {len(heat["splits"][li]) - len(kept)} split trigger(s) '
                                       f"outside the goal's hulls left out")
                if not kept and leg:
                    kept = [(leg[-1][0], leg[-1][1])]
                    split_notes.append(f'heat {hi} leg {li}: no split trigger in the hulls; ends on its last gate')
                heat['splits'][li] = kept
        gates = [g for h in heats for leg in h['legs'] for g in leg]
        if kind == 'ftl' and finish is None and gates:
            finish = (gates[-1][0], gates[-1][1])
        if not gates and not (kind == 'ftl' and finish):
            left_out[source] = 'no course gates'
            continue
        if not gates:
            gates = [(finish[0], finish[1], 0)]
        comp_e = attr(coll, A_COMPETITORS)
        comps = [s for _, s in s2.entry_value(comp_e)[1].ptrs] if comp_e is not None else []
        if kind == 'ftl' and not comps:
            left_out[source] = 'no leader (competitor) to follow'
            continue
        vis = attr(coll, h64('VisualIndicators'))
        vnames = []
        visual = s2.entry_value(vis)[1] if vis is not None else None
        if visual is not None:
            for i in range(struct.unpack_from('>H', visual.raw)[0]):
                t = dict(visual.ptrs).get(8 + 80 * i + 24)
                if t:
                    vnames.append(t)
        spawn = attr(coll, A_SPAWN_CHARACTERS)
        digit = attr(coll, A_ROUTE_DIGIT)
        letter = attr(coll, A_ROUTE_LETTER)
        index = attr(coll, A_ROUTE_INDEX)
        lt = s2.string(letter.target) if letter is not None and letter.target is not None else 'a'
        route = (f"{source.split('_')[0]}_{(digit.value >> 24) if digit else 1}{lt}_"
                 f"{(index.value >> 24) if index else 1:02d}_{KINDS[kind]['route_token']}")
        # The first heat's start locator is the race's own (r_1_1_fabio_mem1's StartLocation names mem2's).
        start = heats[0]['start'] if heats and heats[0]['start'] else start
        # Intro cutscene: one presentation event {type, scene name, ''} (the FTL pro challenge intros, type 5;
        # Slappy's goto fly-by, type 29; Skate 2's races list none). Skate 2's elements are 12 bytes, Skate 3's
        # 16: build_race_records writes Skate 3's {5, scene, ''} (G.intro_event's shape, the film intros').
        intro, intro_event = '', None
        ie = attr(coll, A_INTRO_EVENTS)
        if ie is not None:
            blob = s2.entry_value(ie)[1]
            count = struct.unpack_from('>H', blob.raw)[0]
            if count == 1 and struct.unpack_from('>I', blob.raw, 8)[0] in (5, 29) and dict(blob.ptrs).get(12):
                intro, intro_event = dict(blob.ptrs)[12], blob
            elif count:
                raise ValueError(f'{source}: unexpected intro presentation events')
        setup = []
        if kind == 'race':
            for key in RACE_SETUP:
                e = attr(coll, key)
                if e is None or e.value is None:
                    raise ValueError(f'{source}: no inline {key:016X} in its challenge chain')
                setup.append((key, e.type, e.flags, e.value))
        g = Race(source=source, name=race_name(source, k['prefix']), title_label=title, desc_label=desc,
                 location=location, start_location=start, hull_sources=hulls,
                 boundary=(finish[0] if finish else gates[-1][0], finish[1] if finish else gates[-1][1]),
                 spawn=s2.entry_value(spawn)[1] if spawn is not None else None, photographer=None,
                 intro=intro, indicators=vnames, lua='', killed=0, missions=missions, kind=kind, heats=heats,
                 finish=finish, s2_competitors=comps, visual=visual, s2_route=route,
                 intro_event=intro_event, race_setup=setup)
        g.dlc = kind
        if stray_note:
            g.notes.append(stray_note)
        g.notes += split_notes
        g.volumes = [x[0] for x in gates if x[0] != g.boundary[0]]
        goals.append(g)
    return goals, left_out


def trigger_array(triggers):
    """tTriggerVolumeInstanceID array: {debug name pointer, u64 volume id} per element (16 bytes)."""
    raw = struct.pack('>HHHH', len(triggers), len(triggers), 16, 0) + b''.join(
        bytes(8) + struct.pack('>Q', vid) for vid, _ in triggers)
    return ('blob', G.Blob(raw, [(8 + 16 * i, name) for i, (_, name) in enumerate(triggers) if name]))


def competitors_blob(names):
    raw = struct.pack('>HHHH', len(names), len(names), 8, 0) + bytes(8 * len(names))
    return ('blob', G.Blob(raw, [(8 + 8 * i, n) for i, n in enumerate(names)]))


def assign_routes(goals, routes, kind):
    """Skate 2's route of each goal (decoded .rx2), shipped as ch_<race|ftl>_dwtn_NN from NN = 10."""
    files = []
    index = FIRST_ROUTE
    for g in sorted(goals, key=lambda g: g.name):
        data = routes.get(f'{P.ROUTE_DIR}/AIPATH_Challenge_{g.s2_route}.rx2')
        if data is None:
            g.notes.append(f'no Skate 2 AI route {g.s2_route}')
            continue
        g.route_index = index
        # Path keys rewritten to Skate 3's (skate2_photo_goals.skate3_route): Skate 2's never match.
        files.append((f'{P.ROUTE_DIR}/AIPATH_Challenge_ch_{kind}_dwtn_{index:02d}.rx2',
                      P.skate3_route(data, kind, index)))
        g.notes.append(f'Skate 2 AI route {g.s2_route} shipped as ch_{kind}_dwtn_{index:02d}')
        index += 1
    return files


def ftl_objective(main, g, n):
    """[objective, objectives group] <n>_0 for an FTL goal: Skate 3's ftl_dwtn_01_0 on Skate 2's finish volume
    and FollowMeLimit, marked by a trigger indicator on the finish (see A_FOLLOW_LIMIT)."""
    limit = g.heats[0].get('follow_limit') if g.heats else None
    if g.finish is None or limit is None or not 0 < limit < 1000:
        raise ValueError(f'{n}: no finish volume or FollowMeLimit ({limit})')
    vid, debug = g.finish
    name = debug if debug.count('|') < 2 else debug.rsplit('|', 1)[0]     # 'stream|volume', as Skate 3 writes it
    entries = {e.key: e for e in main.record('challenge_objective', FTL_OBJECTIVE).entries}
    od = main.entry_value(entries[G.A_OBJ_DEF])[1]
    texts = dict(od.ptrs)
    if texts.get(0, '').count(FTL_FINISH_CALL) != 1 or texts.get(16) != '40':
        raise ValueError(f'{FTL_OBJECTIVE}: unexpected condition {texts}')
    texts[0] = texts[0].replace(FTL_FINISH_CALL, f'ObjectiveTrigger.EnteredVolume("{vid}", "{name}" )')
    texts[16] = str(limit)
    fail = main.entry_value(entries[A_OBJ_FAILURE])[1]
    fail_texts = dict(fail.ptrs)
    if fail_texts.get(8, '').count(FTL_FAILURE) != 1:
        raise ValueError(f'{FTL_OBJECTIVE}: unexpected failure condition {fail_texts}')
    fail_texts[8] = fail_texts[8].replace(FTL_FAILURE, f'Leader.GetDistanceToNearestAISkater() >= {limit};')
    vi = main.entry_value(entries[h64('VisualIndicators')])[1]
    raw = bytearray(vi.raw)
    if (struct.unpack_from('>HHH', raw) != (1, 1, INDICATOR_SIZE) or len(raw) != 8 + INDICATOR_SIZE
            or dict(vi.ptrs) != {16: '', 32: 'ftl_dwtn_01_vi_01'}):
        raise ValueError(f'{FTL_OBJECTIVE}: unexpected visual indicators {vi}')
    struct.pack_into('>I', raw, 8, 1)
    struct.pack_into('>Q', raw, 8 + 16, vid)
    events = main.entry_value(entries[A_OBJ_EVENTS_B])[1]
    if struct.unpack_from('>HHHHI', events.raw) != (2, 2, 16, 0, 0x15) or dict(events.ptrs).get(28) != 'race_final':
        raise ValueError(f'{FTL_OBJECTIVE}: unexpected presentation events {events}')
    obj = main.clone('challenge_objective', FTL_OBJECTIVE, f'{n}_0', h64(n), set_={
        h64('Name'): G.v_str(f'{n}_0'),
        G.A_OBJ_DEF: ('blob', G.Blob(bytes(od.raw), [(o, texts[o]) for o, _ in od.ptrs])),
        A_OBJ_FAILURE: ('blob', G.Blob(bytes(fail.raw), [(o, fail_texts[o]) for o, _ in fail.ptrs])),
        h64('VisualIndicators'): ('blob', G.Blob(bytes(raw), [(16, debug), (32, '')])),
        A_OBJ_EVENTS_B: ('blob', G.Blob(struct.pack('>HHHH4I', 1, 1, 16, 0, 0x15, 0, 0, 0), [(12, ''), (16, '')]))},
        drop={A_OBJ_EVENTS_A})
    group = G.Rec('challenge_objectives_group', f'{n}_0', h64(n), [
        (h64('Objectives'), *next((e.type, e.flags) for e in main.records[(G.OG, h64(FTL_OBJECTIVE))].entries
                                  if e.key == h64('Objectives')),
         G.refspec_array([('challenge_objective', f'{n}_0')]))], source=f'Skate 3 {FTL_OBJECTIVE} group')
    g.notes.append(f'objective {n}_0: finish {vid:016X} ({name}), fail past {limit} m, trigger indicator on the finish')
    return [obj, group]


def build_race_records(main, framework, local_template, goals, kind, ai_characters=frozenset(), known=None,
                       scene_names=None):
    """(bank records, framework records, {goal: [local vault records]}).

    scene_names: every scene name in the scene tables the game loads with the package (the package's
    superset table); a cutscene a goal names must be one of them."""
    def require_scene(goal, name, what):
        if name and scene_names is not None and name not in scene_names:
            raise ValueError(f'{goal}: {what} {name} is in no scene table the game loads')
    k = KINDS[kind]
    T, S3G, GROUP = k['template'], k['s3_group'], k['group']
    root = h64(G.ROOT)
    # Global data under Skate 3's own group: its Challenge Map filter (map_filter <type>, attribute
    # 1926B6BCBBB2221A) lists only challenges whose global data descends from that group (log 384:
    # no S.K.A.T.E. category; Own the Spots, whose filter names no group, were listed).
    bank = [main.clone('challenges', S3G, GROUP, root, set_={
        h64('Name'): G.v_str(GROUP), G.A_GLOBAL_REF: G.refspec('challenge_global_data', GROUP),
        G.A_LOCAL_REF: G.vaulted('challenge_local_data', GROUP)}),
        main.clone('challenge_global_data', S3G, GROUP, h64(S3G)),
        main.clone('challenge_objective', S3G, GROUP, root, set_={h64('Name'): G.v_str(GROUP)})]
    if (G.OG, h64(S3G)) in main.records:
        bank.append(main.clone('challenge_objectives_group', S3G, GROUP, root))
    # The group's local data inherits Skate 3's own (its framework record holds types the cloner cannot size).
    fw = [G.Rec('challenge_local_data', GROUP, h64(S3G) if (G.LD, h64(S3G)) in framework.records else root, [],
                source=f'Skate 3 {S3G} (inherited)')]
    gd_t = {e.key: e for e in main.record(G.GD, T).entries}
    hull_e = next(e for e in main.record(G.GD, 'ots_dwtn_01').entries if e.key == G.A_HULLS)
    ld_t = {e.key: e for e in local_template.record(G.LD, T).entries}
    heat_t = leg_t = gate_t = None
    if kind == 'race':
        heat_t = f'{T}_0'
        heat_keys = [e.key for e in local_template.record(CLS_HEATS, heat_t).entries]
        leg_t = {e.key: e for e in local_template.record(CLS_LEGS, f'{T}_0').entries}
        if A_SPLIT_TRIGGERS not in leg_t:
            raise ValueError(f'{T}_0 leg has no SplitTimeTriggers')
        gate_t = {e.key: e for e in local_template.record(CLS_GATES, f'{T}_1').entries}
        races_heat = {e.key: e for e in local_template.record(CLS_HEATS, 'races').entries}
        tlw_t = races_heat[A_TIME_LIMIT_WARNING]
        nis_t = {k: races_heat[k] for k in (A_NIS_START, A_NIS_END)}
        etb_t = next(e for e in local_template.record(CLS_LEGS, 'races').entries if e.key == A_END_TIME_BONUS)
    locals_ = {}
    for g in goals:
        n = g.name
        bank.append(main.clone('challenges', T, n, h64(GROUP), set_={
            h64('Name'): G.v_str(n), G.A_GLOBAL_REF: G.refspec('challenge_global_data', n),
            G.A_LOCAL_REF: G.vaulted('challenge_local_data', n)}))
        set_ = {h64('Title'): G.v_str(g.title), h64('Description'): G.v_str(g.desc),
                h64('Location'): G.v_str(g.location), h64('MapStartLocation'): G.v_str(g.location),
                h64('World'): G.world_ref(G.WORLD_KEY)}
        drop, add = set(GD_DROP) & set(gd_t), [(G.A_HULLS, hull_e.type, hull_e.flags, G.hull_array(g.hulls))]
        pros = [c for c in g.s2_competitors if h64(c) in ai_characters]
        if pros != g.s2_competitors:
            g.notes.append(f'Skate 2 competitor(s) not in Skate 3 left out: '
                           f'{[c for c in g.s2_competitors if c not in pros]}')
        if pros:
            set_[A_COMPETITORS] = competitors_blob(pros)
        elif A_COMPETITORS in gd_t:
            drop.add(A_COMPETITORS)
        if g.spawn is not None and (known is None or P.spawn_known(g.spawn, known)):
            set_[A_SPAWN_CHARACTERS] = ('blob', g.spawn)
        elif A_SPAWN_CHARACTERS in gd_t:
            drop.add(A_SPAWN_CHARACTERS)
            if g.spawn is not None:
                g.notes.append('Skate 2 character spawns left out (a character not in Skate 3)')
        if g.route_index:
            set_[A_ROUTE_INDEX] = G.v_int(g.route_index << 24)
        if kind == 'race':
            set_[A_SIGNUP_KILLED_IT_TIME] = G.v_float(0)     # no Kill It (see A_KILLED_IT_TIME)
        if kind == 'ftl':
            if G.A_OWN_GROUP not in gd_t:
                raise ValueError(f'{T} global data has no ObjectivesOwned')
            set_[G.A_OWN_GROUP] = G.refspec_array([('challenge_objectives_group', f'{n}_0')])
        # The fixed camera (the walk-up sign-up's background): Skate 3 authors one per race; the template's
        # vectors are dropped (GD_DROP) and its flag kept, so the camera stood at the world origin (log 453:
        # Skate 3's Downtown behind the sign-up). Ours looks at the race's first gates, else the flag is off.
        cam_set, cam_drop = P.camera_set_drop(main, T, g, volumes=g.volumes[:P.RACE_CAMERA_GATES], keep_out=True)
        set_.update(cam_set)
        drop = (drop | cam_drop) - set(cam_set)
        # Career rewards as the photos' (Skate 3's retail own-it amounts, killed-it = 4x).
        own_reward, kill_reward = g.rewards
        for key, value in ((G.A_REWARD, G.v_int(own_reward)), (G.A_OWN_REWARD, G.reward(own_reward)),
                           (G.A_KILL_REWARD, G.reward(kill_reward))):
            if key in gd_t:
                set_[key] = value
        # Attributes the template inherits (race_dwtn_01 has no Description) are added with the type
        # another retail global record gives them.
        for key in [k for k in set_ if k not in gd_t]:
            t = next((e.type, e.flags) for r in main.records.values() if r.cls == G.GD
                     for e in r.entries if e.key == key)
            add.append((key, *t, set_.pop(key)))
        bank.append(main.clone('challenge_global_data', T, n, h64(GROUP), set_=set_, drop=drop, add=add))
        if (G.OBJ, h64(T)) in main.records:
            bank.append(main.clone('challenge_objective', T, n, h64(GROUP), set_={h64('Name'): G.v_str(n)}))
        if (G.OG, h64(T)) in main.records:
            bank.append(main.clone('challenge_objectives_group', T, n, h64(GROUP)))
        if kind == 'ftl':
            bank += ftl_objective(main, g, n)
        # Local vault: the goal's local data and (races) its course.
        lset = {h64('StartLocation'): G.v_str(g.start_location)}
        ldrop = set(LD_DROP) & set(ld_t)
        ladd = []
        if g.visual is not None and h64('VisualIndicators') in ld_t:
            lset[h64('VisualIndicators')] = ('blob', G.Blob(G.skate2_marker_colours(g.visual.raw),
                                                            list(g.visual.ptrs)))
        # Skate 2's intro cutscene (merged by build_intros, which may have renamed it): its own event.
        if g.intro:
            if A_INTRO_EVENTS not in ld_t:
                raise ValueError(f'{T} local data has no IntroPresentationEvents')
            require_scene(n, g.intro, 'intro scene')
            template = local_template.entry_value(ld_t[A_INTRO_EVENTS])[1]
            event = struct.pack('>HHHH4I', 1, 1, 16, 0, 5, 0, 0, 0)
            if len(template.raw) != len(event) or [o for o, _ in template.ptrs] != [12, 16]:
                raise ValueError(f'{T}: unexpected intro presentation event template {template}')
            ldrop.discard(A_INTRO_EVENTS)
            lset[A_INTRO_EVENTS] = ('blob', G.Blob(event, [(12, g.intro), (16, '')]))
        # Skate 2's 3-2-1 (Include321) on the FTL objectives countdown (see the cutscene note above).
        if kind == 'ftl' and any(h.get('include321') for h in g.heats):
            if A_PREFILM_TIME in ld_t:
                lset[A_PREFILM_TIME] = G.v_float(COUNTDOWN_321)
            else:
                pt = next(e for r in framework.records.values() for e in r.entries if e.key == A_PREFILM_TIME)
                ladd.append((A_PREFILM_TIME, pt.type, pt.flags, G.v_float(COUNTDOWN_321)))
        recs = []
        if kind == 'race':
            lset[A_RACE_HEATS] = G.refspec_array([(CLS_HEATS, f'{n}_h{i}') for i in range(len(g.heats))])
            # Skate 2's race type, trick points per second and gate skipping (see A_RACE_TYPE).
            for key, typ, flags, value in g.race_setup:
                if key in ld_t:
                    if ld_t[key].type != typ:
                        raise ValueError(f'{n}: {key:016X} type {typ:#x}, Skate 3 {ld_t[key].type:#x}')
                    lset[key] = G.v_int(value)
                else:
                    ladd.append((key, typ, flags, G.v_int(value)))
            for cls, coll, parent in COURSE_DEFAULTS:
                if parent is None:
                    recs.append(local_template.clone(cls, coll, coll, 0))
                else:   # an empty link in the template ('races' gates <- 0x316A... <- 'default')
                    recs.append(G.Rec(cls, coll, h64(parent), [], source=f'Skate 3 {T} ({cls} {coll})'))
            for cls in (CLS_HEATS, CLS_LEGS, CLS_GATES):
                recs.append(G.Rec(cls, n, h64(S3G), [], source=f'Skate 3 {T} ({cls} root)'))
            for i, heat in enumerate(g.heats):
                hset = {A_LEGS: G.refspec_array([(CLS_LEGS, f'{n}_h{i}_l{j}') for j in range(len(heat['legs']))]),
                        h64('StartLocation'): G.v_str(heat['start'])}
                # Skate 2's timer (see the heat timer note at COURSE_DEFAULTS): no TimeLimit = no timer, as there.
                time_limit = heat['time'] or 0
                hset[A_TIME_LIMIT] = G.v_int(time_limit)
                hadd = []
                if A_KILLED_IT_TIME in heat_keys:
                    hset[A_KILLED_IT_TIME] = G.v_float(0)        # no Kill It (see A_KILLED_IT_TIME)
                if A_TIME_LIMIT_WARNING in heat_keys:
                    hset[A_TIME_LIMIT_WARNING] = G.v_int(time_limit)
                else:
                    hadd.append((A_TIME_LIMIT_WARNING, tlw_t.type, tlw_t.flags, G.v_int(time_limit)))
                # The template heat's online start NIS is placed at Downtown's race_dwtn_01 course: dropped
                # (the 'races' default). Start and end cutscenes: Skate 2's definitions, placement included
                # (see the cutscene note at COURSE_DEFAULTS); without one, the template's is dropped too.
                hdrop = {A_NIS_END, h64('NISFlythroughDefinitionOnline')} & set(heat_keys)
                for key, blob in heat['nis'].items():
                    template_raw = local_template.entry_value(nis_t[key])[1].raw
                    if len(blob.raw) != len(template_raw) or [o for o, _ in blob.ptrs] not in ([0], []):
                        raise ValueError(f'{n} heat {i}: unexpected Skate 2 cutscene definition {blob}')
                    require_scene(n, dict(blob.ptrs).get(0, ''), 'race cutscene')
                    value = ('blob', G.Blob(bytes(blob.raw), list(blob.ptrs)))
                    if key in heat_keys:
                        hdrop.discard(key)
                        hset[key] = value
                    else:
                        hadd.append((key, nis_t[key].type, nis_t[key].flags, value))
                recs.append(local_template.clone(CLS_HEATS, heat_t, f'{n}_h{i}', h64(n), set_=hset, drop=hdrop,
                                                 add=hadd))
                for j, leg in enumerate(heat['legs']):
                    gname = [f'{n}_h{i}_l{j}_g{x}' for x in range(len(leg))]
                    ge = leg_t[A_GATES]
                    st = leg_t[A_SPLIT_TRIGGERS]
                    if not heat['splits'][j]:
                        raise ValueError(f'{n} heat {i} leg {j}: no split trigger (race_shared needs its last one)')
                    leg_entries = [
                        (A_GATES, ge.type, ge.flags, G.refspec_array([(CLS_GATES, x) for x in gname])),
                        (A_SPLIT_TRIGGERS, st.type, st.flags, trigger_array(heat['splits'][j]))]
                    if heat['end_bonus'][j]:
                        leg_entries.append((A_END_TIME_BONUS, etb_t.type, etb_t.flags,
                                            G.v_int(heat['end_bonus'][j])))
                    recs.append(G.Rec(CLS_LEGS, f'{n}_h{i}_l{j}', h64(n), leg_entries, source='Skate 2 leg'))
                    for x, (vid, debug, bonus) in zip(gname, leg):
                        recs.append(G.Rec(CLS_GATES, x, h64(n), [
                            (A_GATE_VOLUME, gate_t[A_GATE_VOLUME].type, gate_t[A_GATE_VOLUME].flags,
                             G.trigger(vid, debug)),
                            (A_TIME_BONUS, gate_t[A_TIME_BONUS].type, gate_t[A_TIME_BONUS].flags, G.v_int(bonus))],
                            source='Skate 2 gate'))
        elif g.finish is not None and A_FTL_FINISH in ld_t:
            lset[A_FTL_FINISH] = G.trigger(*g.finish)
            # The template's 40.0 beside its failure distance 40: Skate 2's limit in both places.
            if A_FTL_DISTANCE in ld_t:
                lset[A_FTL_DISTANCE] = G.v_float(struct.unpack('>I', struct.pack('>f', float(g.heats[0]['follow_limit'])))[0])
        locals_[n] = [local_template.clone(G.LD, T, n, h64(GROUP), set_=lset, drop=ldrop, add=ladd)] + recs
    return bank, fw, locals_
