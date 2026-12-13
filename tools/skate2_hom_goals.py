"""Skate 2's single-player Hall of Meat goals for the New San Van goals package.

Skate 2's career Hall of Meat (hall_of_meat_sp) is four paths of anywhere bail goals: score_path,
damage_path, style_path and grabbag_path, 15 or 16 each (f_<N>a_<NN>_hom). Each goal is one or two Lua
objectives on ObjectiveHOM (GetScore, GetBoneState, GetWipeoutSpeed, GetNumPedestriansHit, ... - every
function is still in Skate 3), some of them only inside a named Skate 2 location
(ObjectiveLocation.IsInLocation("DuelingSnakes")). Its title is a label with the objective's value
({0:points} pts at Dueling Snakes).

Skate 3 still carries one such goal: hom_ind_01 (Skate 2's f_2a_01_hom title) on Skate 2's own
challenge_stategraph/hall_of_meat_sp, a Global type 3 'anywhere' goal like Skate 3's anywhere photos.
Each Skate 2 goal clones that family under nsv_goals_hom (Skate 3's hall_of_meats group renamed under
the package root): its objectives take Skate 2's tObjectiveDefinition (Lua, our text label, the value
the text formats), triggers and activation mode; the title is Skate 2's text with the value filled in.
"""
from __future__ import annotations

import re
import struct
from dataclasses import dataclass, field

import build_skate2_goals as G
from vlt64 import h64

TEMPLATE = 'hom_ind_01'
TEMPLATE_OBJECTIVE = 'hom_ind_01_0'
S3_GROUP = 'hall_of_meats'
GROUP = 'nsv_goals_hom'
PREFIX = 'nsv_hom_'
S2_ROOT = 'hall_of_meat_sp'
S2_PATHS = ('score_path', 'damage_path', 'style_path', 'grabbag_path')
A_OBJECTIVES = h64('Objectives')
A_DISABLED = 0xFD40E4A31027C984           # global data bool: true on default and hom_ind_01, false on live groups
A_TRIGGERS = 0xD4965ED3BD43EC44
# Thousands separators of the European tables (English, French, German, Italian, Spanish).
# Log 385: Skate 3 creates only challenges with a Location (no Hall of Meat goal was ever offered, queried
# or listed); Skate 2's are anywhere goals. Each gets the Skate 2 named-place marker (F_/Z_ global
# locators, as the Locations menu's Z_OT01_CityHall) of the place its Lua requires, else Old Town.
PLACE_MARKERS = {'School': 'Z_PJ01_School', 'HighRises': 'F_DT_Downtown', 'LombardWall': 'F_UR_SunsetHeights',
                 'Minimega': 'F_UR_MiniMega', 'DuelingSnakes': 'F_PJ_DuelingSnakes', 'Pure': 'F_WF_Lighthouse',
                 'Classic': 'F_SH_Boneyard', 'Megapark': 'F_SVM_MegaCompound', 'Bridge': 'F_SVM_Dam',
                 'Dam': 'F_SVM_Dam'}
ANYWHERE_MARKER = 'F_OT_Oldtown'
SEPARATOR = {'English': ',', 'French': ' ', 'German': '.', 'Italian': '.', 'Spanish': '.'}


@dataclass
class Hom:
    source: str
    name: str
    path: str
    title_label: str
    objectives: list                                # [(Skate 2 objective name, Blob, triggers or None, activation)]
    locations: list = field(default_factory=list)   # Skate 2 named locations its Lua requires
    marker: str = ''                                # Location: a Skate 2 named-place marker
    notes: list = field(default_factory=list)

    @property
    def title(self):
        return f'ID_CHALLENGE_{self.name.upper()}_TITLE'

    def objective_label(self, i):
        return f'ID_CHALLENGE_{self.name.upper()}_OBJ_{i}'

    def objective_name(self, i):
        return f'{self.name}_{i}'

    @property
    def value(self):
        """The value Skate 2's title formats (its first objective's text parameter)."""
        for _, blob, _, _ in self.objectives:
            v = dict(blob.ptrs).get(16, '')
            if v:
                return v
        return ''


def hom_name(source):
    """f_1a_05_hom -> nsv_hom_1a05."""
    parts = source.split('_')
    return PREFIX + parts[1] + parts[2]


def s2_homs(s2):
    """(goals, {left-out source: reason}) from Skate 2's ChallengeCore."""
    names = {}
    for (cls, coll), r in s2.records.items():
        for e in r.entries:
            if e.key == h64('Name') and e.target is not None:
                names[coll] = s2.string(e.target)
    paths = {h64(p): p for p in S2_PATHS}
    goals, left_out = [], {}
    for (cls, coll), r in sorted(s2.records.items(), key=lambda kv: names.get(kv[0][1], '')):
        if cls != G.CH or r.parent not in paths:
            continue
        source = names[coll]
        e = next((e for e in r.entries if e.key == A_OBJECTIVES), None)
        title = next((s2.string(e.target) for e in r.entries if e.key == h64('Title') and e.target is not None), '')
        if e is None or not title:
            left_out[source] = 'no objectives or title'
            continue
        n = struct.unpack_from('>H', s2.bin, e.target)[0]
        objectives = []
        for i in range(n):
            ocls, okey = struct.unpack_from('>QQ', s2.bin, e.target + 8 + 24 * i)
            orec = s2.records.get((G.OBJ, okey))
            if orec is None:
                break
            entries = {x.key: x for x in orec.entries}
            if G.A_OBJ_DEF not in entries:
                break
            blob = s2.entry_value(entries[G.A_OBJ_DEF])[1]
            triggers = s2.entry_value(entries[A_TRIGGERS])[1] if A_TRIGGERS in entries else None
            activation = entries[G.A_ACTIVATION].value if G.A_ACTIVATION in entries else None
            objectives.append((names.get(okey, f'{okey:016X}'), blob, triggers, activation))
        if len(objectives) != n or not objectives:
            left_out[source] = f'objective records missing ({len(objectives)} of {n})'
            continue
        g = Hom(source=source, name=hom_name(source), path=paths[r.parent], title_label=title,
                objectives=objectives)
        for _, blob, _, _ in objectives:
            g.locations += re.findall(r'IsInLocation\("([^"]+)"', dict(blob.ptrs).get(0, ''))
        if g.locations:
            g.notes.append(f'needs Skate 2 location(s) {g.locations} (ObjectiveLocation.IsInLocation)')
        g.marker = PLACE_MARKERS.get(g.locations[0], ANYWHERE_MARKER) if g.locations else ANYWHERE_MARKER
        goals.append(g)
    return goals, left_out


def objective_blob(g, i, blob):
    """Skate 2's objective definition with our text label at +12 (Lua +0 and value +16 unchanged)."""
    ptrs = dict(blob.ptrs)
    if ptrs.get(12):
        ptrs[12] = g.objective_label(i)
    return G.Blob(bytes(blob.raw), sorted(ptrs.items()))


def build_hom_records(main, framework, homs):
    """(bank records, framework records, {goal: local record})."""
    root = h64(G.ROOT)
    # Global data under Skate 3's own group: its Challenge Map filter (map_filter <type>, attribute
    # 1926B6BCBBB2221A) lists only challenges whose global data descends from that group (log 384:
    # no S.K.A.T.E. category; Own the Spots, whose filter names no group, were listed).
    bank = [main.clone('challenges', S3_GROUP, GROUP, root, set_={
        h64('Name'): G.v_str(GROUP), G.A_GLOBAL_REF: G.refspec('challenge_global_data', GROUP),
        G.A_LOCAL_REF: G.vaulted('challenge_local_data', GROUP)}),
        main.clone('challenge_global_data', S3_GROUP, GROUP, h64(S3_GROUP)),
        main.clone('challenge_objective', S3_GROUP, GROUP, root, set_={h64('Name'): G.v_str(GROUP)})]
    if (G.OG, h64(S3_GROUP)) in main.records:
        bank.append(main.clone('challenge_objectives_group', S3_GROUP, GROUP, root))
    fw = [framework.clone('challenge_local_data', S3_GROUP, GROUP, root)] \
        if (G.LD, h64(S3_GROUP)) in framework.records else \
        [G.Rec('challenge_local_data', GROUP, root, [], source='Skate 3 hall_of_meats (empty)')]
    template_gd = {e.key for e in main.record(G.GD, TEMPLATE).entries}
    loc_e = next(e for e in main.record(G.GD, 'ots_dwtn_01').entries if e.key == h64('Location'))
    # The group's Global 3 (anywhere), as Skate 3's anywhere goals; and FD40E4A31027C984 cleared: Skate 3's
    # default sets it, every live group clears it, and the leftover hom_ind_01 sets it again - log 386: no
    # Hall of Meat goal (nor zone) was ever created, while every goal created had it false.
    drop_gd = {h64('Global'), A_DISABLED} & template_gd
    locals_ = {}
    for g in homs:
        n = g.name
        bank.append(main.clone('challenges', TEMPLATE, n, h64(GROUP), set_={
            h64('Name'): G.v_str(n), G.A_GLOBAL_REF: G.refspec('challenge_global_data', n),
            G.A_LOCAL_REF: G.vaulted('challenge_local_data', n)}))
        bank.append(main.clone('challenge_global_data', TEMPLATE, n, h64(GROUP), set_={
            A_OBJECTIVES: G.refspec_array([('challenge_objective', g.objective_name(i))
                                           for i in range(len(g.objectives))]),
            h64('Title'): G.v_str(g.title), h64('World'): G.world_ref(G.WORLD_KEY)}, drop=drop_gd,
            add=[(h64('Location'), loc_e.type, loc_e.flags, G.v_str(g.marker)),
                 (h64('MapStartLocation'), loc_e.type, loc_e.flags, G.v_str(g.marker))]))
        bank.append(main.clone('challenge_objective', TEMPLATE, n, h64(GROUP), set_={h64('Name'): G.v_str(n)}))
        t_obj = {e.key for e in main.record(G.OBJ, TEMPLATE_OBJECTIVE).entries}
        for i, (_, blob, triggers, activation) in enumerate(g.objectives):
            set_ = {h64('Name'): G.v_str(g.objective_name(i)), G.A_OBJ_DEF: ('blob', objective_blob(g, i, blob))}
            if triggers is not None and A_TRIGGERS in t_obj:
                set_[A_TRIGGERS] = ('blob', G.Blob(bytes(triggers.raw)))
            if activation is not None and G.A_ACTIVATION in t_obj:
                # Skate 2's activation in Skate 3's numbering (round 456, skate2_photo_goals.S2_ACTIVATION_TO_S3:
                # Skate 3 inserted a mode at 1, so Skate 2's wipeout mode 3 is Skate 3's 4).
                import skate2_photo_goals as P
                set_[G.A_ACTIVATION] = G.v_int(P.S2_ACTIVATION_TO_S3[activation])
            bank.append(main.clone('challenge_objective', TEMPLATE_OBJECTIVE, g.objective_name(i), h64(n), set_=set_))
        locals_[n] = G.Rec('challenge_local_data', n, h64(GROUP), [], source=f'Skate 3 {TEMPLATE} (empty)')
    return bank, fw, locals_


def format_value(kind, value, lang):
    """One title value as the game shows it: points with thousands separators, speed (m/s in the data)
    and distance (m) in mph/feet for English (as Skate 3's English text) and km/h/m otherwise, time in s."""
    v = float(value)
    english = lang == 'English'
    if kind == 'speed':
        n, unit = (v * 2.23694, 'mph') if english else (v * 3.6, 'km/h')
        return f'{int(n + 0.5)} {unit}'
    if kind == 'distance':
        n, unit = (v * 3.28084, 'ft') if english else (v, 'm')
        return f'{int(n + 0.5)} {unit}'
    if kind == 'time':
        number = f'{v:g}' if english else f'{v:g}'.replace('.', ',')
        return f'{number} sec' if english else f'{number} s'
    return f'{int(round(v)):,}'.replace(',', SEPARATOR.get(lang, ','))


def formatted(text, value, lang):
    """Fill Skate 2's {N:kind} placeholders with the objective's comma-separated values."""
    values = value.split(',') if value else []

    def fill(m):
        i, kind = int(m.group(1)), m.group(2) or 'points'
        if i >= len(values):
            raise ValueError(f'title placeholder {m.group(0)} has no value in {value!r}')
        return format_value(kind, values[i], lang)
    return re.sub(r'\{(\d)(?::([a-z]+))?\}', fill, text)


def hom_texts(homs, misc_boot):
    """{language: {label: text}}: titles with Skate 2's value filled in; objective texts as Skate 2's."""
    import build_nsv_dlc as dlc
    tables = {lang: G.read_label_table(misc_boot[f'data/fe/languages/{lang.lower()}/LANGUAGE_{lang}_Global_skate2ng.BIN'])
              for lang in G.EUROPEAN}
    texts = {lang: {} for lang in dlc.LANGUAGES}
    for g in homs:
        labels = [g.title]
        for lang in G.EUROPEAN:
            t, en = tables[lang], tables['English']
            raw = t.get(dlc.label_id(g.title_label)) or en.get(dlc.label_id(g.title_label)) or b''
            if not raw:
                raise ValueError(f'{g.source}: missing {lang} title')
            texts[lang][g.title] = formatted(raw.decode('latin1'), g.value, lang).encode('latin1')
            for i, (_, blob, _, _) in enumerate(g.objectives):
                s2_label = dict(blob.ptrs).get(12, '')
                if not s2_label:
                    continue
                text = t.get(dlc.label_id(s2_label)) or en.get(dlc.label_id(s2_label)) or b''
                if not text:
                    raise ValueError(f'{g.source}: objective text {s2_label} missing ({lang})')
                texts[lang][g.objective_label(i)] = text
                if g.objective_label(i) not in labels:
                    labels.append(g.objective_label(i))
        for label in labels:
            texts['Largest'][label] = max((texts[lang][label] for lang in G.EUROPEAN), key=len)
            texts['Japanese'][label] = b''
            texts['Labels'][label] = label.encode()
    return texts
