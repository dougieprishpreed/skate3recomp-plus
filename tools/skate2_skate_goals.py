"""Skate 2 single-player S.K.A.T.E. games for the New San Van goals package (first attempt).

Skate 2's S.K.A.T.E. (skate2_single_player < skate) and Skate 3's (s_k_a_t_e) run the 'skate' state
graph, and every attribute of Skate 3's local data has a Skate 2 counterpart under the same key
(challenge boundary, intro, spot volumes, spawn and wait locators, start volume, indicators). Each
Skate 2 game clones Skate 3's skate_dwtn_02 family under nsv_goals_skate, with every local key taken
from the Skate 2 goal, Skate 2's title, description, locator and mission hull, and its opponent
(tCompetitorInfo, global data as Skate 3's 1-Ups name theirs) when Skate 3 has the character.
"""
from __future__ import annotations

import struct

import build_skate2_goals as G
import skate2_authored_skate_route as authored
import skate2_photo_goals as P
from vlt64 import h64

TEMPLATE = 'skate_dwtn_02'
S3_GROUP = 's_k_a_t_e'
GROUP = 'nsv_goals_skate'
PREFIX = 'nsv_skt_'
S2_PARENT = 'skate2_single_player'


def skate_name(source):
    """t_2b_01_skate_waterfront -> nsv_skt_2b01_waterfront."""
    parts = source.split('_')
    rest = [p for p in parts[3:] if p != 'skate']
    return (PREFIX + parts[1] + parts[2] + ''.join('_' + p for p in rest))[:G.HULL_NAME_MAX].rstrip('_')


class Skate(P.Photo):
    pass


# The AI's paths (round 393, log 482: Library S.K.A.T.E.'s pro stood idle). Skate 3's 'skate' state graph has a
# leading AI run FilterPaths(SkateChallengePaths) and Skate.StartSkatePath; Skate 3 sets SkateChallengePaths on
# none of its own games (the schema keeps it in challenge_local_data: type 9467F48A66D76556, 808 bytes, up to 16),
# Skate 2 on each S.K.A.T.E. game (one element: 200 path name slots, t_3b_01_skate_0 .. _8) with the paths in
# AIPATH_Challenge_<stem>.rx2. Skate 3 loads a challenge's route by its global data's route index, challenge type
# 4 (S.K.A.T.E.) -> route type 13 'skate' (tables 0x8302C9E0 / 0x830432B0): ch_skate_dwtn_<NN>.
A_SKATE_PATHS = h64('SkateChallengePaths')
ROUTE_KIND = 'skate'
FIRST_ROUTE = 10


def assign_routes(games, routes):
    """Skate 2's route file of each game, shipped as ch_skate_dwtn_NN (NN from 10): [(path, bytes)]."""
    files, index = [], FIRST_ROUTE
    for x in sorted(games, key=lambda g: g.name):
        names = [n for n in getattr(x, 'path_names', []) if n]
        if not names:
            continue
        # The route file a name belongs to: the longest prefix with an AIPATH_Challenge_<prefix>.rx2 (Alphabet's
        # t_1b_01_skate_w_0 carries the tag 'w', Library's t_1b_01_skate_0 none), as the contests'.
        import skate2_contest_goals as contest
        stems = {contest.path_stem(n, routes) for n in names}
        if len(stems) != 1 or None in stems:
            x.notes.append(f'AI paths {names} in no single Skate 2 route file ({sorted(map(str, stems))}); no AI route')
            continue
        stem = stems.pop()
        data = routes[f'{P.ROUTE_DIR}/AIPATH_Challenge_{stem}.rx2']
        x.route_index, x.route_stem = index, stem
        files.append((f'{P.ROUTE_DIR}/AIPATH_Challenge_ch_{ROUTE_KIND}_dwtn_{index:02d}.rx2',
                      P.skate3_route(data, ROUTE_KIND, index)))
        x.notes.append(f'Skate 2 AI route {stem} ({len(names)} paths) shipped as ch_{ROUTE_KIND}_dwtn_{index:02d}')
        index += 1
    return files


def renamed_skate_paths(x):
    """Skate 2's SkateChallengePaths blob with each <stem>_<n> renamed ch_skate_dwtn_NN_<n> (None: no route)."""
    if not getattr(x, 'route_index', 0):
        return None
    _, _, blob = x.skate_paths
    prefix = f'ch_{ROUTE_KIND}_dwtn_{x.route_index:02d}'
    return G.Blob(bytes(blob.raw), [(o, prefix + n[len(x.route_stem):] if n else '') for o, n in blob.ptrs])


def s2_skates(s2, missions, local_keys, roots=None, package='', boundary_polygons=None, donors=None):
    """(games, left out); each game carries {key: Skate 2 entry} for Skate 3's local keys.

    boundary_polygons: {source: [(x, z)]} from Skate 2's data/boundary/<source>.xml; donors: [(hull name,
    {mission path: bytes})] of unused online hulls with one box trigger volume (generated_boundary)."""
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

    def attr(coll, key):
        for cls in (G.CH, G.GD, G.LD):
            for r in chain(cls, coll):
                for e in r.entries:
                    if e.key == key:
                        return e
        return None

    root_keys = {h64(r) for r in (roots or [S2_PARENT])}
    children = {}
    for (cls, coll), r in s2.records.items():
        if cls == G.CH:
            children.setdefault(r.parent, []).append(coll)
    hulls_present = {n.split('/')[3] for n in missions}
    games, left_out = [], {}
    for (cls, coll), r in sorted(s2.records.items(), key=lambda kv: names.get(kv[0], '')):
        if cls != G.CH or children.get(coll) or not any(p.collection in root_keys for p in chain(G.CH, r.parent)):
            continue
        source = names[(cls, coll)]
        if source.endswith('_ol') or 'test' in source or ('dlc' in source and not package):
            left_out[source] = 'online, test or DLC game'
            continue
        boundary = attr(coll, P.A_BOUNDARY)
        intro = attr(coll, h64('IntroPresentationEvents'))
        location = attr(coll, h64('Location')) or attr(coll, h64('MapStartLocation'))
        missing = [k for k in local_keys if attr(coll, k) is None]
        # Round 392: Skate 2's School DLC game has no intro (IntroPresentationEvents) at all; it plays without
        # one (build_skate_records writes an empty list over the group's).
        intro_less = intro is None and missing == [A_INTRO]
        if boundary is None or (intro is None and not intro_less) or location is None or (missing and not intro_less):
            left_out[source] = f'{len(missing)} of Skate 3\'s local attributes missing, or no boundary/intro'
            continue
        hull_entry = attr(coll, G.A_HULLS)
        hulls = []
        if hull_entry:
            n = struct.unpack_from('>H', s2.bin, hull_entry.target)[0]
            hulls = [s2.string(s2.v.pointers[('bin', hull_entry.target + 8 + 4 * i)]) for i in range(n)
                     if ('bin', hull_entry.target + 8 + 4 * i) in s2.v.pointers]
        bid = struct.unpack_from('>Q', s2.bin, boundary.target + 8)[0]
        if not hulls:
            hulls = P.fallback_hull(source, bid, missions)
        def holds(hs):
            return any(bid in G.cell_contents(missions[f'data/content/missions/{h}/cSim_Global.xsf'])[1]
                       for h in hs if f'data/content/missions/{h}/cSim_Global.xsf' in missions)
        if hulls and all(h in hulls_present for h in hulls) and not holds(hulls):
            hulls = P.fallback_hull('', bid, missions)
        debug = s2.v.pointers.get(('bin', boundary.target))
        debug = s2.string(debug) if debug is not None else ''
        own_boundary = None
        if source in hulls_present and (hulls != [source] or not holds(hulls)):
            # Carroll/Koston, Classic, Snakes, Alphabet set no boundary of their own: they inherit
            # Library's (another district) or none, and Skate 2 kept them by their own hull and
            # data/boundary/<name>.xml. Use the volume of their own hull that covers the play area.
            own_boundary = own_area_volume(missions, source)
            generated = None
            if own_boundary is None and source in (boundary_polygons or {}) and donors:
                generated = generated_boundary(source, boundary_polygons[source], missions, donors.pop(0))
            if own_boundary is None and generated is None:
                left_out[source] = ('no boundary of its own and no hull volume covering its play area '
                                    '(needs a generated boundary volume)')
                continue
            if generated is not None:
                # Round 392: Skate 2 bounded Alphabet and Classic by data/boundary/<name>.xml alone; Skate 3's
                # S.K.A.T.E. needs a challenge boundary volume: an unused online hull's single box volume,
                # resized to that polygon, ships as the game's second hull.
                gen_hull, gen_files, own_boundary = generated
                missions = {**missions, **gen_files}
                hulls_present.add(gen_hull)
                hulls, bid = [source, gen_hull], own_boundary
                debug = f'{source}|boundary from data/boundary/{source}.xml|0x{bid:016x}'
            else:
                hulls, bid = [source], own_boundary
                debug = f'{source}|own hull area volume|0x{bid:016x}'
        if not hulls or any(h not in hulls_present for h in hulls) or not holds(hulls):
            left_out[source] = f'no mission hull holding its boundary ({hulls})'
            continue
        vis = attr(coll, h64('VisualIndicators'))
        vnames = []
        if vis:
            for i in range(struct.unpack_from('>H', s2.bin, vis.target)[0]):
                t = s2.v.pointers.get(('bin', vis.target + 8 + 80 * i + 24))
                if t is not None and s2.string(t):
                    vnames.append(s2.string(t))
        game = Skate(source=source, name=skate_name(source),
                     title_label=s2.string(attr(coll, h64('Title')).target),
                     desc_label=s2.string(attr(coll, h64('Description')).target),
                     location=s2.string(location.target), start_location=s2.string(location.target),
                     hull_sources=hulls, boundary=(bid, debug),
                     spawn=None, photographer=None,
                     intro=s2.string(s2.v.pointers[('bin', intro.target + 12)]) if intro is not None else '',
                     indicators=vnames, lua='', killed=0, missions=missions)
        game.dlc = 'skate'
        game.indicator_kinds = G.indicator_kinds(s2, vis)
        game.local = {k: (EMPTY_EVENTS if intro_less and k == A_INTRO else s2.entry_value(attr(coll, k)))
                      for k in local_keys}
        if intro_less:
            game.notes.append('Skate 2 gives it no intro: none (an empty intro list over the group\'s)')
        if own_boundary is not None:
            game.local[P.A_BOUNDARY] = G.trigger(bid, debug)
            if len(hulls) > 1:
                game.notes.append(f'Skate 2 bounds it by data/boundary/{source}.xml only: boundary volume '
                                  f'{bid:016X} generated from that polygon (online hull {hulls[1]}\'s box, '
                                  'resized)')
            else:
                game.notes.append('Skate 2 sets no boundary of its own (inherits another game\'s); '
                                  f'its own hull play-area volume {bid:016X} is the boundary')
        # Locator-valued local keys (spawn and wait locators) must be packaged like the indicators.
        game.locators = [v for k, (kind, v) in game.local.items() if kind == 'str']
        volumes = []
        for k, (kind, v) in game.local.items():
            if kind == 'blob' and len(v.raw) >= 16 and k not in (h64('IntroPresentationEvents'), h64('VisualIndicators')):
                if v.raw[:2] == b'\0\0':
                    volumes.append(struct.unpack_from('>Q', v.raw, 8)[0])
                else:                               # array of tTriggerVolumeInstanceID
                    n, _, stride = struct.unpack_from('>HHH', v.raw, 0)
                    volumes += [struct.unpack_from('>Q', v.raw, 8 + stride * i + 8)[0] for i in range(n)]
        game.volumes = [x for x in volumes if x != bid]
        if competitors := attr(coll, P.A_COMPETITORS):
            game.competitors = s2.entry_value(competitors)[1]
        if paths := attr(coll, A_SKATE_PATHS):
            value = s2.entry_value(paths)
            game.skate_paths = (paths.type, paths.flags, value[1])
            game.path_names = [n for _, n in value[1].ptrs if n]
        if not getattr(game, 'path_names', None) and source == authored.SOURCE and paths:
            # Round 414 (user: restore it; "a flat ground trick" at the marker on the bowl's floor): Elementary
            # S.K.A.T.E. (San Van Classic t_1x_02, Ryan Smith) keeps Skate 2's SkateChallengePaths element (200
            # empty name slots) and no package ships a t_1x_02 route, so Ryan stood still (rounds 403/404 left it
            # out). Its route is authored from Skate 2's own recorded flatground tricks
            # (skate2_authored_skate_route); its names fill the element's first slots.
            names = authored.path_names()
            _, _, blob = game.skate_paths
            game.skate_paths = (paths.type, paths.flags, G.Blob(bytes(blob.raw), [
                (o, names[i] if i < len(names) else n) for i, (o, n) in enumerate(blob.ptrs)]))
            game.path_names = names
            game.authored_route = True
            game.notes.append(f'Skate 2 names no AI paths and ships no route: {len(names)} paths authored from Skate 2 '
                              'recordings of flatground tricks (round 414)')
        if not getattr(game, 'path_names', None):
            # Round 404 (user: "remove the inactive goal"): the pro sets every letter by running one of these
            # paths; a game naming none, with no route shipped, leaves its pro standing still.
            left_out[source] = 'no AI paths (SkateChallengePaths empty, no route shipped): the pro cannot set ' \
                               'tricks; Skate 2 never activated it'
            continue
        game.package = package
        if package:
            fe = attr(coll, G.A_FE_LOCATION)
            key = struct.unpack_from('>Q', s2.bin, fe.target + 8)[0] if fe and fe.target is not None else None
            if key not in G.DLC_STREAMS:
                left_out[source] = 'unknown DLC map'
                continue
            game.stream = G.DLC_STREAMS[key]
        games.append(game)
    return games, left_out


OWN_AREA_MIN = 30.0                  # metres: smaller hull volumes are spot/indicator volumes


A_INTRO = h64('IntroPresentationEvents')
# An empty presentation event list (count 0, capacity 0, 16-byte events): no intro.
EMPTY_EVENTS = ('blob', G.Blob(struct.pack('>HHHH', 0, 0, 16, 0), []))
GENERATED_BELOW, GENERATED_ABOVE = 15.0, 40.0      # metres below / above the game's hull locators


def generated_boundary(source, polygon, missions, donor):
    """(hull source name, {mission path: bytes}, volume id): the donor hull (an unused Skate 2 online hull
    with one box trigger volume) with its volume resized to the polygon's x/z extent, from 15 m below the
    game's lowest hull locator to 40 m above its highest (skate2_teleports.move_trigger_hull)."""
    import skate2_teleports as teleports
    donor_name, donor_files = donor
    _, locators = P.hull_geometry(missions, [source])
    ys = [m[13] for _, _, _, m in locators]
    if not ys or len(polygon) < 3:
        return None
    xs, zs = [x for x, _ in polygon], [z for _, z in polygon]
    lo = (min(xs), min(ys) - GENERATED_BELOW, min(zs))
    hi = (max(xs), max(ys) + GENERATED_ABOVE, max(zs))
    prefix = f'data/content/missions/{donor_name}/'
    xsf, volume_id = teleports.move_trigger_hull(donor_files[prefix + 'cSim_Global.xsf'], lo, hi)
    files = {path: (xsf if path == prefix + 'cSim_Global.xsf' else data) for path, data in donor_files.items()}
    return donor_name, files, volume_id


def boundary_polygon(xml):
    """[(x, z)] of a Skate 2 data/boundary/<name>.xml."""
    import re
    return [(float(a), float(b)) for a, b in re.findall(rb'<Point>\s*(-?[\d.]+)\s*,\s*(-?[\d.]+)\s*</Point>', xml)]


def own_area_volume(missions, hull):
    """The largest volume of a Skate 2 hull if it spans a play area (both sides >= OWN_AREA_MIN), else None."""
    boxes, _ = P.hull_geometry(missions, [hull])
    sized = sorted(((hi[0] - lo[0]) * (hi[2] - lo[2]), k, lo, hi) for k, (lo, hi) in boxes.items())
    if not sized:
        return None
    _, k, lo, hi = sized[-1]
    return k if min(hi[0] - lo[0], hi[2] - lo[2]) >= OWN_AREA_MIN else None


def local_keys(local_template):
    return [e.key for e in local_template.record(G.LD, TEMPLATE).entries]


def build_skate_records(main, framework, local_template, games, ai_characters=frozenset()):
    root = h64(G.ROOT)
    # Global data under Skate 3's own group: its Challenge Map filter (map_filter <type>, attribute
    # 1926B6BCBBB2221A) lists only challenges whose global data descends from that group (log 384:
    # no S.K.A.T.E. category; Own the Spots, whose filter names no group, were listed).
    bank = [main.clone('challenges', S3_GROUP, GROUP, root, set_={
        h64('Name'): G.v_str(GROUP), G.A_GLOBAL_REF: G.refspec('challenge_global_data', GROUP),
        G.A_LOCAL_REF: G.vaulted('challenge_local_data', GROUP)}),
        main.clone('challenge_global_data', S3_GROUP, GROUP, h64(S3_GROUP))]
    if (G.OBJ, h64(S3_GROUP)) in main.records:
        bank.append(main.clone('challenge_objective', S3_GROUP, GROUP, root, set_={h64('Name'): G.v_str(GROUP)}))
    if (G.OG, h64(S3_GROUP)) in main.records:
        bank.append(main.clone('challenge_objectives_group', S3_GROUP, GROUP, root))
    fw = [framework.clone('challenge_local_data', S3_GROUP, GROUP, root)]         if (G.LD, h64(S3_GROUP)) in framework.records else []
    hull_type = next(e for e in main.record('challenge_global_data', 'ots_dwtn_01').entries if e.key == G.A_HULLS)
    competitor_type = next((e.type, e.flags) for r in main.records.values() if r.cls == G.GD
                           for e in r.entries if e.key == P.A_COMPETITORS)
    t_local = local_template.record(G.LD, TEMPLATE)
    vi_template = local_template.entry_value(next(e for e in t_local.entries if e.key == h64('VisualIndicators')))[1]
    intro_template = local_template.entry_value(
        next(e for e in t_local.entries if e.key == h64('IntroPresentationEvents')))[1]
    has_objective = (G.OBJ, h64(TEMPLATE)) in main.records
    locals_ = {}
    for x in games:
        n = x.name
        bank.append(main.clone('challenges', TEMPLATE, n, h64(GROUP), set_={
            h64('Name'): G.v_str(n), G.A_GLOBAL_REF: G.refspec('challenge_global_data', n),
            G.A_LOCAL_REF: G.vaulted('challenge_local_data', n)}))
        # RequiredChallengeHull REPLACES the template's (round 394, log 485: appended after skate_dwtn_02's own,
        # the game read the first and streamed Skate 3's skate_dwtn_02 hull; ours never loaded, so its spawn and
        # wait locators were never registered and both skaters went to the default location, the world origin).
        add = []
        if x.competitors is not None:
            pros = [p for _, p in x.competitors.ptrs if p]
            if pros and all(h64(p) in ai_characters for p in pros):
                add.append((P.A_COMPETITORS, *competitor_type, ('blob', x.competitors)))
                x.notes.append(f'Skate 2 opponent(s) carried over: {pros}')
            else:
                x.notes.append(f'Skate 2 opponent(s) left out (not all in Skate 3 ai_characters): {pros}')
        gd_set = {h64('Description'): G.v_str(x.desc), h64('Title'): G.v_str(x.title),
                  h64('Location'): G.v_str(x.location), h64('World'): G.world_ref(G.WORLD_KEY),
                  G.A_HULLS: G.hull_array(x.hulls)}
        add += P.route_attr(main, TEMPLATE, x, gd_set)       # the AI's route (assign_routes)
        bank.append(main.clone('challenge_global_data', TEMPLATE, n, h64(GROUP), set_=gd_set, add=add))
        if has_objective:
            bank.append(main.clone('challenge_objective', TEMPLATE, n, h64(GROUP), set_={h64('Name'): G.v_str(n)}))
        if (G.OG, h64(TEMPLATE)) in main.records:
            bank.append(main.clone('challenge_objectives_group', TEMPLATE, n, h64(GROUP)))
        local_set = {}
        for k, value in x.local.items():
            if k == h64('VisualIndicators'):
                local_set[k] = G.visual_indicators(vi_template, x.indicators, x.indicator_kinds)
            elif k == h64('IntroPresentationEvents'):
                local_set[k] = G.intro_event(intro_template, x.intro) if x.intro else EMPTY_EVENTS
            else:
                local_set[k] = value
        local_add = []
        if (paths := renamed_skate_paths(x)) is not None:
            ptype, pflags, _ = x.skate_paths
            local_add.append((A_SKATE_PATHS, ptype, pflags, ('blob', paths)))
        locals_[n] = local_template.clone('challenge_local_data', TEMPLATE, n, h64(GROUP), set_=local_set,
                                          add=local_add)
    return bank, fw, locals_
