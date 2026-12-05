"""Skate 2 single-player spot films for the New San Van goals package (first attempt).

Skate 2 films (spot_film < film_skate2 < objectives_shared) and Skate 3 films (type 'films') run the
same state graph (objectives_shared): a list of part objectives the filmed line must hit, with the
filmer, a challenge boundary, an intro and a start locator. Each Skate 2 film with its own mission
hulls clones Skate 3's film_dwtn_01 family under nsv_goals_films (cloned from 'films'):

  objectives group <goal>_0 (own it):    the Skate 2 part objectives (one clone of film_dwtn_01_0
                                          each: Lua condition, indicators, Skate 2's text label)
  objectives group <goal>_1 (killed it): the same parts, with PointRequirement = Skate 2's
                                          KilledItScore

film_dwtn_01's other group members are Downtown's own parts (film_dwtn_01_3: 'Grab Over the Ribbon
Ramp', a DIST_DownTown volume; _4.._7 its killed-it parts), not shared objectives: in a New San Van
film they could never be met (sweep after logs 370-372).

Pro films keep their pro (tCompetitorInfo, global data) when Skate 3 has the pro's ai_characters
record. Left out (manifest): films without a hull of their own, test and DLC films.
"""
from __future__ import annotations

import re
import struct
from dataclasses import dataclass, field

import build_skate2_goals as G
import skate2_photo_goals as P
from vlt64 import h64

TEMPLATE = 'film_dwtn_01'
S3_GROUP = 'films'
GROUP = 'nsv_goals_films'
PREFIX = 'nsv_flm_'
S2_PARENT = 'spot_film'
A_SPOT_VOLUMES = 0x00EC6AFD7F8A76D8              # local data: Skate 3 film spot volumes (Downtown's)
A_OBJ_SCORING = 0xFC7C6353408B885C               # Skate 2 objective: scoring boundary (tTriggerVolumeInstanceID)
SKIP_WORDS = ('test', 'dlc', 'corex', 'anywhere', 'jr_interior', 'waterfront_film', 'core_x')


@dataclass
class Film(P.Photo):
    parts: list = field(default_factory=list)    # [(lua, indicators)] per Skate 2 part objective
    dlc: str = 'film'


def film_name(source):
    """m_4i_01_spotfilm_barbee -> nsv_flm_4i01_barbee (hull folder names stay within 30 characters)."""
    parts = source.split('_')
    rest = [p for p in parts[3:] if p not in ('spotfilm', 'film', 'pro')]
    return (PREFIX + parts[1] + parts[2] + ''.join('_' + p for p in rest))[:G.HULL_NAME_MAX].rstrip('_')


def s2_films(s2, missions, roots=None, package=''):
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

    def strings(e, stride, offset):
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
    films, left_out = [], {}
    for (cls, coll), r in sorted(s2.records.items(), key=lambda kv: names.get(kv[0], '')):
        if cls != G.CH or children.get(coll) or not any(p.collection in root_keys for p in chain(G.CH, r.parent)):
            continue
        source = names[(cls, coll)]
        if (not package and any(w in source for w in SKIP_WORDS)) or not source.startswith(('m_', 'd_')):
            left_out[source] = 'test, DLC or unused film'
            continue
        objectives = attr(coll, h64('Objectives'), (G.CH,))
        count = struct.unpack_from('>H', s2.bin, objectives.target)[0] if objectives else 0
        hull_entry = attr(coll, G.A_HULLS)
        hulls = list(dict.fromkeys(h for h in (strings(hull_entry, 4, 0) if hull_entry else []) if h))
        boundary = attr(coll, P.A_BOUNDARY)
        intro = attr(coll, h64('IntroPresentationEvents'))
        location = attr(coll, h64('Location')) or attr(coll, h64('MapStartLocation'))
        if not count:
            left_out[source] = 'no objectives'
            continue
        if not hulls and boundary is not None:
            hulls = P.fallback_hull(source, struct.unpack_from('>Q', s2.bin, boundary.target + 8)[0], missions)
        if not hulls or any(h not in hulls_present for h in hulls):
            left_out[source] = f'no mission hull of its own ({hulls}); volumes in the world stream'
            continue
        if boundary is None or intro is None or location is None or \
                struct.unpack_from('>H', s2.bin, intro.target)[0] != 1:
            left_out[source] = 'no challenge boundary, intro or locator'
            continue
        parts, volumes, labels, params, scoring, huds = [], [], [], [], [], []
        for i in range(count):
            ocls, ocoll = struct.unpack_from('>QQ', s2.bin, objectives.target + 8 + 24 * i)
            orec = s2.records.get((ocls, ocoll))
            # Inherited from the objective's parent records like every Skate 2 attribute (round 393: Hell On
            # Wheels m_2x_02's second objective has none of its own; as photos since round 391).
            definition = P.objective_definition_entry(s2, ocls, ocoll) if orec else None
            if definition is None:
                break
            huds.append(P.objective_hud(s2, ocls, ocoll))
            ptrs = dict(s2.entry_value(definition)[1].ptrs)
            lua = P.quote_volume_ids(ptrs.get(0, ''), source)
            vis = next((e for e in orec.entries if e.key == h64('VisualIndicators')), None)
            parts.append((lua, [n for n in (strings(vis, 80, 24) if vis else []) if n]))
            labels.append(ptrs.get(P.OBJ_TEXT_AT, ''))
            params.append(ptrs.get(P.OBJ_PARAM_AT, ''))
            boundary_e = next((e for e in orec.entries if e.key == A_OBJ_SCORING and e.target is not None), None)
            if boundary_e is not None:
                vid = struct.unpack_from('>Q', s2.bin, boundary_e.target + 8)[0]
                name_at = s2.v.pointers.get(('bin', boundary_e.target))
                if vid and vid not in [v for v, _ in scoring]:
                    scoring.append((vid, s2.string(name_at) if name_at is not None else ''))
            volumes += [int(v) for v in re.findall(r'Volume\w*\("(\d+)"', lua)]
        if len(parts) != count:
            left_out[source] = 'an objective without a condition'
            continue
        debug = s2.v.pointers.get(('bin', boundary.target))
        start = attr(coll, h64('StartLocation'))
        filmer = attr(coll, P.A_PHOTOGRAPHER)
        vis = attr(coll, h64('VisualIndicators'))
        killed = attr(coll, h64('KilledItScore'))
        spawn = attr(coll, P.A_SPAWN)
        f = Film(source=source, name=film_name(source),
                 title_label=s2.string(attr(coll, h64('Title')).target),
                 desc_label=s2.string(attr(coll, h64('Description')).target),
                 location=s2.string(location.target),
                 start_location=s2.string(start.target) if start else s2.string(location.target),
                 hull_sources=hulls,
                 boundary=(struct.unpack_from('>Q', s2.bin, boundary.target + 8)[0],
                           s2.string(debug) if debug is not None else ''),
                 spawn=s2.entry_value(spawn)[1] if spawn else None,
                 photographer=filmer.value if filmer else None,
                 intro=s2.string(s2.v.pointers[('bin', intro.target + 12)]),
                 indicators=[n for n in (strings(vis, 80, 24) if vis else []) if n],
                 lua='', killed=killed.value if killed else 0, missions=missions, parts=parts,
                 s2_objective_labels=labels, s2_objective_params=params)
        f.volumes = volumes
        f.spot_volumes = scoring
        if competitors := attr(coll, P.A_COMPETITORS):
            f.competitors = s2.entry_value(competitors)[1]
        f.unique_trick_group = P.unique_trick_group(s2, coll)
        f.s2_objective_hud = huds
        f.package = package
        if package:
            fe = attr(coll, G.A_FE_LOCATION, (G.GD,))
            key = struct.unpack_from('>Q', s2.bin, fe.target + 8)[0] if fe and fe.target is not None else None
            if key not in G.DLC_STREAMS:
                left_out[source] = 'unknown DLC map'
                continue
            f.stream = G.DLC_STREAMS[key]
        films.append(f)
    return films, left_out


def refspec_keys(pairs):
    raw = struct.pack('>HHHH', len(pairs), len(pairs), 24, 0)
    raw += b''.join(struct.pack('>QQQ', c, k, 0) for c, k in pairs)
    return ('blob', G.Blob(raw))


def build_film_records(main, framework, local_template, films, ai_characters=frozenset(), known=None):
    root = h64(G.ROOT)
    bank = [main.clone('challenges', S3_GROUP, GROUP, root, set_={
        h64('Name'): G.v_str(GROUP), G.A_GLOBAL_REF: G.refspec('challenge_global_data', GROUP),
        G.A_LOCAL_REF: G.vaulted('challenge_local_data', GROUP)}),
        main.clone('challenge_global_data', S3_GROUP, GROUP, root),
        main.clone('challenge_objective', S3_GROUP, GROUP, root, set_={h64('Name'): G.v_str(GROUP)}),
        main.clone('challenge_objectives_group', S3_GROUP, GROUP, root)]
    fw = [framework.clone('challenge_local_data', S3_GROUP, GROUP, root)]
    point_type = next(e for e in main.record('challenge_objectives_group', 'ots_dwtn_01_0').entries
                      if e.key == h64('PointRequirement'))
    triggers = [main.entry_value(next(e for e in main.record('challenge_objective', TEMPLATE + s).entries
                                      if e.key == P.A_TRIGGERS))[1].raw for s in ('_0', '_1', '_2')]
    union = bytes(a | b | c for a, b, c in zip(*triggers))
    obj_vi = main.entry_value(next(e for e in main.record('challenge_objective', TEMPLATE + '_0').entries
                                   if e.key == h64('VisualIndicators')))[1]
    hull_type = next(e for e in main.record('challenge_global_data', 'ots_dwtn_01').entries if e.key == G.A_HULLS)
    competitor_type = None
    for r in main.records.values():
        e = next((e for e in r.entries if e.key == P.A_COMPETITORS), None)
        if r.cls == G.GD and e is not None:
            competitor_type = (e.type, e.flags)
            break
    t_local = local_template.record(G.LD, TEMPLATE)
    intro_template = local_template.entry_value(
        next(e for e in t_local.entries if e.key == h64('IntroPresentationEvents')))[1]
    locals_ = {}
    for f in films:
        n = f.name
        own_reward, kill_reward = f.rewards
        bank.append(main.clone('challenges', TEMPLATE, n, h64(GROUP), set_={
            h64('Name'): G.v_str(n), G.A_GLOBAL_REF: G.refspec('challenge_global_data', n),
            G.A_LOCAL_REF: G.vaulted('challenge_local_data', n)}))
        gd_set = {
            G.A_REWARD: G.v_int(own_reward), G.A_OWN_REWARD: G.reward(own_reward),
            G.A_KILL_REWARD: G.reward(kill_reward),
            h64('Description'): G.v_str(f.desc), h64('Title'): G.v_str(f.title),
            h64('Location'): G.v_str(f.location), h64('MapStartLocation'): G.v_str(f.location),
            G.A_OWN_GROUP: G.refspec_array([('challenge_objectives_group', n + '_0')]),
            G.A_KILL_GROUP: G.refspec_array([('challenge_objectives_group', n + '_1')]),
            G.A_HULLS: G.hull_array(f.hulls), h64('World'): G.world_ref(G.WORLD_KEY)}
        add = []
        if f.spawn is not None and (known is None or P.spawn_known(f.spawn, known)):
            add.append((P.A_SPAWN, *spawn_type(main), ('blob', f.spawn)))
        elif f.spawn is not None:
            f.notes.append('Skate 2 character spawn left out (character not in Skate 3)')
        pro_film = False
        if f.competitors is not None:
            pros = [x for _, x in f.competitors.ptrs if x]
            if competitor_type and pros and all(h64(x) in ai_characters for x in pros):
                add.append((P.A_COMPETITORS, *competitor_type, ('blob', f.competitors)))
                f.notes.append(f'Skate 2 pro(s) carried over: {pros}')
                pro_film = True
            else:
                f.notes.append(f'Skate 2 pro(s) left out (not all in Skate 3 ai_characters): {pros}')
        camera_set, camera_drop = P.camera_set_drop(main, TEMPLATE, f)
        gd_set.update(camera_set)
        add += P.route_attr(main, TEMPLATE, f, gd_set)
        drop = set(camera_drop)
        if pro_film:
            # Skate 3 films with pros skating their AI route (film_dwtn_05/06) are of type 'pro', label the
            # pro 'Pro' and clear C1FC992A38DB8136; the spot-film template (film_dwtn_01) is type 'spotfilm'
            # with that bool set, and the game then never spawns the pros on a route (user, logs 380-393:
            # Hit And Bounce's pros stood idle; no route request was ever made for a film).
            own = {e.key for e in main.record(G.GD, TEMPLATE).entries}
            for key, value in PRO_FILM_ATTRS(main).items():
                if value is None:
                    drop.add(key)
                elif key in own:
                    gd_set[key] = value[2]
                else:
                    add.append((key, value[0], value[1], value[2]))
            f.notes.append("pro film (Skate 3 film_dwtn_05's type 'pro', label 'Pro'): its pros skate their route")
        if getattr(f, 'zone_guards', None):
            z_type, z_flags, z_spawn = f.zone_guards
            add.append((A_SPAWN_ON_WAYPOINT, z_type, z_flags, ('blob', z_spawn)))
        bank.append(main.clone('challenge_global_data', TEMPLATE, n, h64(GROUP), set_=gd_set,
                               drop=drop, add=add))
        bank.append(main.clone('challenge_objectives_group', TEMPLATE, n, h64(GROUP)))
        bank.append(main.clone('challenge_objective', TEMPLATE, n, h64(GROUP), set_={h64('Name'): G.v_str(n)}))
        part_keys = [(G.OBJ, h64(f'{n}_p{i}')) for i in range(len(f.parts))]
        bank.append(main.clone('challenge_objectives_group', TEMPLATE + '_0', n + '_0', h64(n), set_={
            h64('Objectives'): refspec_keys(part_keys)}))
        kill_rec = main.record('challenge_objectives_group', TEMPLATE + '_1')
        has_points = any(e.key == h64('PointRequirement') for e in kill_rec.entries)
        bank.append(main.clone('challenge_objectives_group', TEMPLATE + '_1', n + '_1', h64(n), set_={
            h64('Objectives'): refspec_keys(part_keys),
            **({h64('PointRequirement'): G.v_int(f.killed)} if has_points else {})},
            add=[] if has_points else [(h64('PointRequirement'), point_type.type, point_type.flags,
                                        G.v_int(f.killed))]))
        for i, (lua, indicators) in enumerate(f.parts):
            obj_set = {h64('Name'): G.v_str(f'{n}_p{i}'),
                       G.A_OBJ_DEF: P.objective_definition(main, TEMPLATE + '_0', lua, f.objective_label(i),
                                                           f.objective_param(i)),
                       P.A_TRIGGERS: ('blob', G.Blob(union))}
            drop = set()
            if indicators:
                obj_set[h64('VisualIndicators')] = G.visual_indicators(obj_vi, indicators)
            else:
                drop.add(h64('VisualIndicators'))
            # Skate 2's DisplayInHUD / FractionTotal (round 405: helper objectives listed as empty rows).
            hud_set, hud_add = P.hud_set_add(main, TEMPLATE + '_0', f.s2_objective_hud[i])
            obj_set.update(hud_set)
            bank.append(main.clone('challenge_objective', TEMPLATE + '_0', f'{n}_p{i}', h64(n),
                                   set_=obj_set, drop=drop, add=hud_add))
        local_set = {P.A_BOUNDARY: G.trigger(*f.boundary), h64('StartLocation'): G.v_str(f.start_location),
                     h64('IntroPresentationEvents'): G.intro_event(intro_template, f.intro)}
        if f.photographer is not None:
            local_set[P.A_PHOTOGRAPHER] = G.v_int(f.photographer)
        if pro_film:
            # Local data of Skate 3's pro films (film_dwtn_05/06) sets D6D1A0B57FBA7D27; the spot-film template
            # clears it. Log 395: Hit And Bounce as a pro film (global data) still never requested its route.
            local_set[A_FILM_PRO_LOCAL] = G.v_int(G.BOOL_TRUE)
        # The film's spot volumes (Skate 3: local data, film_dwtn_01's four; read by the challenge manager
        # sub_8256C550): Skate 2 films name none there but give each objective a scoring boundary
        # (FC7C6353408B885C), which become this film's spot volumes (round 386; before, the list was dropped
        # and every ported film had none: user, film scores never moved).
        drop_local = set()
        if getattr(f, 'spot_volumes', None):
            import skate2_race_goals as race
            local_set[A_SPOT_VOLUMES] = race.trigger_array(f.spot_volumes)
        else:
            drop_local.add(A_SPOT_VOLUMES)
        # Skate 2's unique-trick group (round 404: Duffy's 'three different grinds' never counted a grind).
        utg_set, utg_add = P.unique_trick_local(framework, local_template, TEMPLATE, f.unique_trick_group)
        local_set.update(utg_set)
        if f.unique_trick_group is not None:
            f.notes.append(f'Skate 2 unique-trick group {f.unique_trick_group[8:16].hex().upper()} carried (local '
                           'data): NumUniqueTrickDone counts its tricks')
        locals_[n] = local_template.clone('challenge_local_data', TEMPLATE, n, h64(GROUP),
                                          set_=local_set, drop=drop_local, add=utg_add)
    return bank, fw, locals_


A_SPAWN_ON_WAYPOINT = 0x0CBE4B5EE9580E8D  # Sk8::Challenge::tSpawnLivingWorldOnWaypointInfo (zone guards)
PRO_FILM_SOURCE = 'film_dwtn_05'      # Skate 3's pro film (Eric Koston skating his AI route)
A_FILM_TYPE = 0x284B07325D587CC4      # RefSpec to the film type record ('spotfilm' / 'pro')
A_FILM_PRO_LABEL = 0xFBEE0A4276F904BA  # Text array: 'Pro' on pro films
A_FILM_C1FC = 0xC1FC992A38DB8136      # Bool: set on spot films, clear on pro films
A_FILM_F9A9 = 0xF9A9A1DDED84A643      # Bool: the spot-film template's own, absent on pro films
A_FILM_PRO_LOCAL = 0xD6D1A0B57FBA7D27  # local data Bool: true on pro films (film_dwtn_05/06), false on spot films


def PRO_FILM_ATTRS(main):
    """{key: (type, flags, value) | None (drop)} that make a film a Skate 3 pro film, from film_dwtn_05."""
    def chained(key):
        coll, seen = h64(PRO_FILM_SOURCE), set()
        while coll and coll not in seen:
            seen.add(coll)
            r = main.records.get((G.GD, coll))
            if r is None:
                return None
            e = next((e for e in r.entries if e.key == key), None)
            if e is not None:
                return e.type, e.flags, main.entry_value(e)
            coll = r.parent
        return None
    out = {k: chained(k) for k in (A_FILM_TYPE, A_FILM_PRO_LABEL, A_FILM_C1FC)}
    if any(v is None for v in out.values()):
        raise ValueError(f'{PRO_FILM_SOURCE}: pro film attributes missing')
    out[A_FILM_F9A9] = chained(A_FILM_F9A9)    # None on pro films -> dropped
    return out


def spawn_type(main):
    for r in main.records.values():
        e = next((e for e in r.entries if e.key == P.A_SPAWN), None)
        if r.cls == G.GD and e is not None:
            return e.type, e.flags
    raise ValueError('no Skate 3 spawn attribute to copy the type from')
