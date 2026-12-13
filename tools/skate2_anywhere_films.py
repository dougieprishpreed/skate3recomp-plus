"""Skate 2's anywhere team films (Reda's team film part) for the New San Van goals package.

Skate 2's ChallengeType 39 films (anywhere_film < film_skate2: 'Grindy McGrindage', 'Head Hunter', 'Dumpster
Hucker', ... and Team Ender's two parts) are filmed anywhere: no hull, no marker; their Location is a placeholder
locator (fp_u1_ownspot12_challengelocator) that neither game has. Skate 3 ships the same kind: its team film
parts film_anyw_* (type 39, 'Team Film Part 01'-'10', the same placeholder Location), which the Challenge Map
lists under its single-player Team filter (sp_team: AnywhereFilm and AnywherePhoto). Each Skate 2 film clones
film_anyw_01 under nsv_goals_anywhere_films (a clone of anywhere_films):

  objectives group <goal>_0 (own it):    Skate 2's objectives, each a clone of film_anyw_01_0 with Skate 2's
                                          condition, text label and value
  objectives group <goal>_1 (killed it): the same, PointRequirement = Skate 2's KilledItScore (Skate 3's
                                          anywhere films have only an own-it group; Skate 2's carry a killed-it
                                          score, kept the way the spot films keep theirs)

Round 391: every Lua function the 30 conditions call was compared with Skate 2's code (the same wrappers and
callees in both games); the ObjectiveContextual enums are read by name (EEntityType values differ: Dumpster is
18 in Skate 2 and 25 in Skate 3, Table 30 and 37), so each game's own value is used.
"""
from __future__ import annotations

import struct

import build_skate2_goals as G
import skate2_film_goals as F
import skate2_photo_goals as P
from vlt64 import h64

TEMPLATE = 'film_anyw_01'
S3_GROUP = 'anywhere_films'
GROUP = 'nsv_goals_anywhere_films'
PREFIX = 'nsv_afm_'
S2_PARENT = 'anywhere_film'


def afm_name(source):
    """m_6p_06_film_pool_team_6 -> nsv_afm_6p06_pool_team_6."""
    parts = source.split('_')
    rest = [p for p in parts[3:] if p != 'film']
    return (PREFIX + parts[1] + parts[2] + ''.join('_' + p for p in rest))[:G.HULL_NAME_MAX].rstrip('_')


def s2_anywhere_films(s2):
    """(films, {left-out source: reason}) from Skate 2's ChallengeCore (single-player type 39)."""
    names = {}
    for (cls, coll), r in s2.records.items():
        for e in r.entries:
            if e.key == h64('Name') and e.target is not None:
                names[(cls, coll)] = s2.string(e.target)
    children = {r.parent for (cls, coll), r in s2.records.items() if cls == G.CH}

    def attr(coll, key):
        while coll:
            r = s2.records.get((G.CH, coll))
            if r is None:
                return None
            e = next((e for e in r.entries if e.key == key), None)
            if e is not None:
                return e
            coll = r.parent
        return None

    def chain_names(coll):
        out = []
        while coll:
            r = s2.records.get((G.CH, coll))
            if r is None:
                break
            out.append(names.get((G.CH, coll), ''))
            coll = r.parent
        return out

    films, left_out = [], {}
    for (cls, coll), r in sorted(s2.records.items(), key=lambda kv: names.get(kv[0], '')):
        source = names.get((cls, coll), '')
        if cls != G.CH or coll in children or S2_PARENT not in chain_names(coll)[1:]:
            continue
        if 'test' in source or source.endswith('_ol'):
            left_out[source] = 'test or online film'
            continue
        objectives = attr(coll, h64('Objectives'))
        title, desc = attr(coll, h64('Title')), attr(coll, h64('Description'))
        count = struct.unpack_from('>H', s2.bin, objectives.target)[0] if objectives else 0
        if not count or title is None or desc is None:
            left_out[source] = 'no objectives, title or description'
            continue
        parts, labels, params, huds, triggers, activations = [], [], [], [], [], []
        for i in range(count):
            ocls, ocoll = struct.unpack_from('>QQ', s2.bin, objectives.target + 8 + 24 * i)
            d = P.objective_definition_entry(s2, ocls, ocoll)
            if d is None:
                break
            huds.append(P.objective_hud(s2, ocls, ocoll))
            triggers.append(P.objective_triggers(s2, ocls, ocoll))
            activations.append(P.objective_activation(s2, ocls, ocoll))
            ptrs = dict(s2.entry_value(d)[1].ptrs)
            parts.append((P.quote_volume_ids(ptrs.get(0, ''), source), []))
            labels.append(ptrs.get(P.OBJ_TEXT_AT, ''))
            params.append(ptrs.get(P.OBJ_PARAM_AT, ''))
        if len(parts) != count:
            left_out[source] = 'an objective without a condition (none inherited either)'
            continue
        parts, staggered = F.stagger_unique_parts(parts)  # round 430 (none among the team films found yet)
        killed = attr(coll, h64('KilledItScore'))
        films.append(F.Film(source=source, name=afm_name(source), title_label=s2.string(title.target),
                            desc_label=s2.string(desc.target), location='', start_location='', hull_sources=[],
                            boundary=(0, ''), spawn=None, photographer=None, intro='', indicators=[], lua='',
                            killed=killed.value if killed else 0, parts=parts, s2_objective_labels=labels,
                            s2_objective_params=params, unique_trick_group=P.unique_trick_group(s2, coll),
                            s2_objective_hud=huds, s2_triggers=triggers, unique_staggered=staggered,
                            s2_activation=activations))
    return films, left_out


def build_anywhere_film_records(main, framework, local_template, films):
    """(bank records, framework records, {goal: local record})."""
    root = h64(G.ROOT)
    bank = [main.clone('challenges', S3_GROUP, GROUP, root, set_={
        h64('Name'): G.v_str(GROUP), G.A_GLOBAL_REF: G.refspec('challenge_global_data', GROUP),
        G.A_LOCAL_REF: G.vaulted('challenge_local_data', GROUP)}),
        main.clone('challenge_global_data', S3_GROUP, GROUP, root),
        main.clone('challenge_objective', S3_GROUP, GROUP, root, set_={h64('Name'): G.v_str(GROUP)}),
        main.clone('challenge_objectives_group', S3_GROUP, GROUP, root)]
    fw = [framework.clone('challenge_local_data', S3_GROUP, GROUP, root)] \
        if (G.LD, h64(S3_GROUP)) in framework.records else \
        [G.Rec('challenge_local_data', GROUP, root, [], source='Skate 3 anywhere_films (empty)')]
    # Attribute types the anywhere template does not carry itself: the killed-it group and World (as the spot
    # film template film_dwtn_01 has them), PointRequirement (as ots_dwtn_01_0).
    spot_gd = {e.key: e for e in main.record(G.GD, F.TEMPLATE).entries}
    point_type = next(e for e in main.record('challenge_objectives_group', 'ots_dwtn_01_0').entries
                      if e.key == h64('PointRequirement'))
    template_gd = {e.key for e in main.record(G.GD, TEMPLATE).entries}
    # The template's part events (every frame), plus Skate 2's event 4 per part (round 430, F.part_triggers).
    base_triggers = main.entry_value(next(e for e in main.record('challenge_objective', TEMPLATE + '_0').entries
                                          if e.key == P.A_TRIGGERS))[1].raw
    locals_ = {}
    for f in films:
        n = f.name
        bank.append(main.clone('challenges', TEMPLATE, n, h64(GROUP), set_={
            h64('Name'): G.v_str(n), G.A_GLOBAL_REF: G.refspec('challenge_global_data', n),
            G.A_LOCAL_REF: G.vaulted('challenge_local_data', n)}))
        gd_set = {h64('Description'): G.v_str(f.desc), h64('Title'): G.v_str(f.title),
                  G.A_OWN_GROUP: G.refspec_array([('challenge_objectives_group', n + '_0')])}
        add = []
        # Rewards as the spot films set theirs (P.Photo.rewards from Skate 2's KilledItScore): the template's own
        # killed-it reward points at reward data the cloner cannot copy, and it has no own-it reward.
        own_reward, kill_reward = f.rewards
        for key, value in ((G.A_KILL_GROUP, G.refspec_array([('challenge_objectives_group', n + '_1')])),
                           (h64('World'), G.world_ref(G.WORLD_KEY)),
                           (G.A_REWARD, G.v_int(own_reward)), (G.A_OWN_REWARD, G.reward(own_reward)),
                           (G.A_KILL_REWARD, G.reward(kill_reward))):
            if key in template_gd:
                gd_set[key] = value
            else:
                add.append((key, spot_gd[key].type, spot_gd[key].flags, value))
        bank.append(main.clone('challenge_global_data', TEMPLATE, n, h64(GROUP), set_=gd_set, add=add))
        bank.append(main.clone('challenge_objectives_group', TEMPLATE, n, h64(GROUP)))
        bank.append(main.clone('challenge_objective', TEMPLATE, n, h64(GROUP), set_={h64('Name'): G.v_str(n)}))
        part_keys = [(G.OBJ, h64(f'{n}_p{i}')) for i in range(len(f.parts))]
        bank.append(main.clone('challenge_objectives_group', TEMPLATE + '_0', n + '_0', h64(n), set_={
            h64('Objectives'): F.refspec_keys(part_keys)}))
        if f.killed <= 0:
            raise ValueError(f'{f.source}: KilledItScore 0 (Skate 2: no Kill It); give it an empty Kill It list as '
                             'skate2_film_goals does')
        target = F.kill_target(f)     # round 439: capped a scoring part as the spot films
        kill_rec = main.record('challenge_objectives_group', TEMPLATE + '_1')
        has_points = any(e.key == h64('PointRequirement') for e in kill_rec.entries)
        # The 'Killed it: <points> pts' line (round 420, P.kill_target_objective), then the parts (round 421: the
        # sign-up lists 4 objectives, at P.KILL_TARGET_LABEL).
        bank.append(main.clone('challenge_objectives_group', TEMPLATE + '_1', n + '_1', h64(n), set_={
            h64('Objectives'): F.refspec_keys([(G.OBJ, h64(P.kill_target_name(n)))] + part_keys),
            **({h64('PointRequirement'): G.v_int(target)} if has_points else {})},
            add=[] if has_points else [(h64('PointRequirement'), point_type.type, point_type.flags,
                                        G.v_int(target))]))
        bank.append(P.kill_target_objective(main, n, target))
        f.part_activation, kept_zero = [], []
        for i, (lua, _) in enumerate(f.parts):
            # Skate 2's own events where it did not evaluate the part every frame (round 432, F.part_triggers).
            triggers = F.part_triggers(base_triggers, f.s2_triggers[i], lua, f'{n}_p{i}')
            every_frame = not F.own_events(f.s2_triggers[i], lua)
            activation, kept = P.film_part_activation(f.s2_activation[i], lua, every_frame)
            f.part_activation.append(activation)
            if kept:
                kept_zero.append(i)
            # One line per objective (round 423, P.one_line_points).
            lua, part_hud = P.one_line_points(lua, f.s2_objective_hud[i], f'{n}_p{i}', every_frame=every_frame)
            # Skate 2's DisplayInHUD / FractionTotal (round 405); without them each part took anywhere_films'
            # DisplayInHUD true.
            hud_set, hud_add = P.hud_set_add(main, TEMPLATE + '_0', part_hud)
            # Skate 2's activation (round 457, as the films' parts: F.build_film_records).
            act_set, act_add = P.activation_set_add(main, TEMPLATE + '_0', activation)
            bank.append(main.clone('challenge_objective', TEMPLATE + '_0', f'{n}_p{i}', h64(n), set_={
                h64('Name'): G.v_str(f'{n}_p{i}'),
                G.A_OBJ_DEF: P.objective_definition(main, TEMPLATE + '_0', lua, f.objective_label(i),
                                                    f.objective_param(i)),
                P.A_TRIGGERS: ('blob', G.Blob(triggers)), **hud_set, **act_set},
                add=hud_add + act_add))
        if kept_zero:
            f.notes.append(f'parts {kept_zero} keep activation 0 (Skate 2: during a line): the one-line rule '
                           'evaluates them past a line end (manual hold / completed-part count)')
        if f.unique_staggered:
            f.notes.append('Skate 2 parts read as meant (identical NumUniqueTrickDone checks all met by one new '
                           f'trick; part k needs k different tricks): {f.unique_staggered}')
        own = [i for i, (lua, _) in enumerate(f.parts) if F.own_events(f.s2_triggers[i], lua)]
        if own:
            f.notes.append(f"parts {own} evaluated on Skate 2's own events (line lands / air completed), not every "
                           'frame (round 432)')
        if any(t[F.EVENT_OBJECTIVE_COMPLETED] for t in f.s2_triggers):
            f.notes.append('Skate 2 objective-completed pass (event 4) kept on parts '
                           f'{[i for i, t in enumerate(f.s2_triggers) if t[F.EVENT_OBJECTIVE_COMPLETED]]}')
        # Skate 2's unique-trick group (Inversion Conversion 6p_13, Grab Blaster 6p_14; round 404).
        utg_set, utg_add = P.unique_trick_local(framework, local_template, TEMPLATE, f.unique_trick_group)
        if f.unique_trick_group is not None:
            f.notes.append(f'Skate 2 unique-trick group {f.unique_trick_group[8:16].hex().upper()} carried (local '
                           'data): NumUniqueTrickDone counts its tricks')
        locals_[n] = local_template.clone('challenge_local_data', TEMPLATE, n, h64(GROUP), set_=utg_set,
                                          add=utg_add)
    return bank, fw, locals_
