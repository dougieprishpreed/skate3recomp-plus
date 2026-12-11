#!/usr/bin/env python3
"""Build and install the New San Van Locations-menu package.

Adds "New San Vanelona" to the pause-menu Locations list, after the retail
districts, with one entry per spawn in tools/nsv_spawns.json. The data is a
DLC-style content package, laid out exactly like the retail map DLCs
(reports/log099_nsv_locations_menu.md has the evidence):

  map_category/dist_newsanvan  district name (ID_COMMON_NEW_SAN_VANELONA)
  world/dist_newsanvan         minimal world under default_skate3 (no streams)
  map_filter/newsanvan         Lua: IsLocationInWorld(item, "dist_newsanvan")
  map_listing/...              the filter under the Locations group
  fe_locations/nsv_*           one per spawn, parent skate3, Unlocked
  aud_wp_ambiences/nsv_*,      New San Van's painted ambience bed areas and
  aud_wp_emitters/nsv_*        sound zones, when tools/build_skate2_audio.py
                               has run (its vault_records.json; run it first)
  characters_marquee/<model>   Skate 3's marquee characters with no playable
                               record (Marc Johnson, Jake Brown, ...), under
                               the character select's Other group ('ip')
  livingworld_entities/<name>, the goal givers Skate 3 has no living-world
  livingworld_models/<name>    character for (Jake Brown, Marc Johnson, Alex
                               Chalmers; Slappy when the creator DLC is installed)
  recipe/marquee/ped_<name>,   Skate 3's people peds as playable skaters (their
  marquee/model/ped_<name>/,   livingworld.big recipes, models and textures as
  marquee/texture/...          marquee characters, group 'nsv_peds': the character
                               select's Pedestrians section, src/skate3_select_peds.cpp;
                               bones renamed to the skater rig's, an ambient
                               skater's board); mods/skate2/extra_skaters.txt
                               lists every playable character the package adds
  recipe/marquee/mike.recipe,  Mike without his held prop, built from
  marquee/model/mike/...       marquee.big's mike_prop (as the creator DLC
                               ships Slappy: recipe + model folder)

Each fe_locations entry borrows a distinct retail locator; the game resolves it
normally and then calls the teleport routine sub_828646E0 with the entry's
world key. src/skate3_nsv_menu.cpp intercepts New San Van's world key there
and loads New San Van at the spawn stored for that locator in
<root>/mods/skate2/nsv_spawns.txt (written here). An entry's optional
"stream" picks the Skate 2 world stream to load (default BAM; the DLC maps
installed by tools/build_skate2_dlc_maps.py).

Formats (all checked against retail files): EB3 archive family 0x00500600
with its directory tree (rebuilds four retail DLC archives byte for byte);
label tables keyed by the game's label hash (h = 0xFFFFFFFF; h = h*33 + c;
36/36 retail DLC tables rebuild byte for byte); Attrib vault with export ids
h64("<class>/<collection>").

Usage (repository root):
  python tools/build_nsv_dlc.py [--root out/build/relwithdebinfo] [--uninstall]
"""
from __future__ import annotations

import argparse
import json
import math
import shutil
import struct
import sys
import os
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from vlt64 import h64  # noqa: E402

REPO = HERE.parent
PACK = 'newsanvan'
PACKAGE_DIR = b'NSVMOD-NEWSANVAN-SK2'.hex().upper() + '45'  # 42 chars, like retail
DISPLAY_NAME = 'New San Van (Skate 2)'
TITLE_ID = 0x454108E6
VAULT_STAMP = 0x22356EA43D6CA167      # Vers stamp of the retail DLC vaults
EXPORT_TYPE = 0xAD303B8F42B3307E      # Attrib CollectionLoadData export type
WORLD = 'dist_newsanvan'
FILTER = 'newsanvan'
LISTING = 'map_listing_newsanvan'
# Sort keys of the Locations list (Int16, ascending): retail districts 0..6, DLC maps 9+.
# -1 puts New San Vanelona first (user, 16 Nov 2026); it was 50 (last) through v0.2e.
LISTING_ORDER = -1
CATEGORY_ORDER = 9000                 # retail districts 10000..14000; below them, first
DISTRICT_LABEL = 'ID_COMMON_NEW_SAN_VANELONA'   # retail: "New San Vanelona"
IMAGE = 'fe\\source\\images\\locations\\any_location'

# Retail district locators (skatercollections fe_locations). The borrowed
# locator only has to resolve; the runtime identifies the entry by it.
PLACEHOLDERS = [
    'Z_DT_Aletown', 'Z_DT_CanalPlaza', 'Z_DT_CarLot', 'Z_DT_CorePlaza', 'Z_DT_CubeTower',
    'Z_DT_HotelPlaza', 'Z_DT_Mall', 'Z_DT_Memorial', 'Z_DT_MidTownpromenade',
    'Z_DT_parkadeStart', 'Z_DT_resPlaza', 'Z_DT_SkatePark', 'Z_DT_SpillwayStart',
    'Z_DT_Tresoutta', 'Z_Ind_2nd_N_Navy', 'Z_Ind_dryDocks', 'Z_Ind_GhettoSpot',
    'Z_Ind_NewFactory', 'Z_Ind_NewFactoryRoof', 'Z_Ind_OldFactory', 'Z_Ind_Quarry',
    'Z_Ind_ReclaimedHastings', 'Z_Ind_Loading_Docks', 'Z_Ind_Spillway',
    'Z_Ind_Spillway_Bottom', 'Z_Ind_TankerShip', 'Z_UN_CampusEntrance', 'Z_UN_CampusStart',
    'Z_UN_ClockTower', 'Z_UN_CommunitySkatePark', 'Z_UN_TrainingExterior', 'Z_UN_ResRoads',
    'Z_UN_observatory', 'Z_UN_LowerCampus', 'Z_UniversityMegaPark', 'Z_UN_StadiumCampus',
    # Round 391: Skate 2's teleport locations (Danny Way drops, landmarks, pools) took the list past 36.
    # Three of the four retail fe_locations locators left (Z_Waterfront kept spare).
    'Z_SP_DT_Start', 'Z_SP_Ind_SP_Start', 'Z_SP_SkateParkStart2',
    # Round 393: the Training Facility (location 40) takes the spare.
    'Z_Waterfront',
]

# Keys not derivable from known names (hashes observed in retail records).
T_TEXT = 0x4657A686D9F1A95E
T_INT16 = 0x67EA4FB28BCCDD3B
T_INT32 = 0x20E3372771C4CC16
T_BOOL = 0x15C52CB4069556A3
T_REFSPEC = 0x97C5113DE9BD1AD6
T_LOCATIONID = 0x718619ED487050FC
T_ZONEREF = 0x05B4C0D186BF61DD
T_WORLDREF = 0x81E57FCE1C22AF7B
T_LUAFILTER = 0xEDC552351E2EA918
A_HALID_CATEGORY = 0x465698DD3CC73CA2
A_ORDER_CATEGORY = 0x1349BB6EC1D1E751
A_HALID_WORLD = 0x095E1D9778F0C6F4
A_HELPER = 0x5FBB2C3F59FC6F1A
A_ORDER_LISTING = 0x982BD1EAE2334504
A_ZONE = 0x50D9293B818507EC
PARENT_PORTCARVERTON = 0x1563E80F38121D85   # map_category of the retail districts
PARENT_LOCATIONS_GROUP = 0xC1A9DBAA19B10CA7  # map_listing: the Locations list
# Challenge Map S.K.A.T.E. (single player): filter under map_filter 'challengetypes', one listing per tab.
SKATE_FILTER = 'nsv_skate'
NSV_SKATE_PREFIX = 'nsv_skt_'                  # tools/skate2_skate_goals.PREFIX
PARENT_CHALLENGE_TYPES = 0x389282220060CEC4    # map_filter challengetypes (parent of 'skate', 'ots')
A_FILTER_GROUP = 0x1926B6BCBBB2221A            # map_filter: the challenge group its challenges descend from
SKATE_LISTING_PARENTS = {'progression_active': 0xBD223BC46EF762C9, 'progression_all': 0xB4BE8E0E5B3EDED8,
                         'progression_completed': 0x7DCC8D11D52D566F}
SKATE_LISTING_ORDER = 2350                     # skateschool 2300 < S.K.A.T.E. < street 2400

# Playable extras (user, round 374: "add all of the extra characters as playable skaters in the 'other'
# section ... along with Cuz, Reda and the other extras"). The character select lists characters_marquee
# records (skatercollections; layout: Text model recipe, Text name label, Bool, Bool, eSk8Characters, Bool);
# the 'ip' group holds Cuz, Reda, Shingo, Seb, Steak, Isaac, Dem Bones and Dr Pepper. These are the marquee
# characters with a full skater recipe (marquee.big data/content/recipe/marquee/<model>.recipe, "Skate
# Character Recipe v6.0", board included) and a name label in LANGUAGE_*_Global but no characters_marquee
# record. Each gets Cuz's shape: first Bool set, the CABC... Bool set (Cuz, Seb), no speech character (0, as
# Isaac/Shingo/Dem Bones). src/skate3_nsv_menu.cpp (kExtraSkaters) keeps the same keys for the unlock filter.
# Columns: collection (the key), model recipe, name label.
T_SK8CHARACTER = 0x171FD6E20ABC7F33            # Sk8::Audio::eSk8Characters
A_CHARACTER_LISTED = 0xCABC362B1B05CA19        # characters_marquee Bool: Cuz, Seb, the pro_skaters group
PARENT_OTHER_SKATERS = 0xFD7539B2CF7C536A      # characters_marquee 'ip'
PARENT_PRO_SKATERS = 0x36B84B9FDF61DE42        # characters_marquee 'pro_skaters'
# User (round 376): Jake Brown, Alex Chalmers and Marc Johnson under Pro Skaters, the rest stay in Other. A pro's
# layout copies Deerman's (the pro with no speech character): second Bool set too.
EXTRA_PROS = ('marc_johnson', 'jake_brown', 'alex_chalmers')


def skater_parent(collection):
    if collection.startswith(PED_PREFIX):
        return h64(PED_GROUP)
    return PARENT_PRO_SKATERS if collection in EXTRA_PROS else PARENT_OTHER_SKATERS


EXTRA_SKATERS = [('marc_johnson', 'nsv_marc_johnson', 'ID_COMMON_MARC_JOHNSON'),
                 ('jake_brown', 'nsv_jake_brown', 'ID_COMMON_JAKE_BROWN'),
                 ('alex_chalmers', 'alex_chalmers', 'ID_COMMON_ALEX_CHALMERS'),
                 ('big_black', 'nsv_big_black', 'ID_COMMON_BIG_BLACK'),
                 ('sammy', 'nsv_sammy', 'ID_COMMON_SAMMI'),
                 # Key kept from round 374 (a save may hold it); the recipe is the derived 'mike' below.
                 ('mike_prop', 'mike', 'ID_COMMON_MIKE')]
# Recipes the package derives from marquee.big: name -> (source recipe, comps left out). User (round 375): Mike
# had "some type of object floating between his legs". Skate 3 has Mike only as mike_prop, whose extra comp
# over the plain variants (sammy vs sammy_prop) is Equipment: the held prop, on a bone skating leaves alone.
# Like the creator DLC's Slappy, the package carries the recipe and its model folder (marquee/model/<name>/
# <comp>/0x<arena id>.rx2); textures stay in marquee.big (Slappy uses base textures the same way).
# Round 384 (user: Jake Brown's "strange shiny looking arms"): his and Marc Johnson's Arm normal maps are plain
# RGB tangent maps (DXT5, alpha ~255) where character.default_skin reads X from alpha (tools/rx2_texture.py), so
# the package carries copies of both recipes whose Arm normal map is re-encoded the way the skin shader reads it
# (SKIN_NORMAL_FIX). Every derived recipe's model files and the re-encoded texture get fresh ids (PED_IDS: copies
# must not share ids with their source; 'mike' shared mike_prop's before 384), and a derived name with no face
# files in miscload.big gets its source's pair renamed (rename_abin).
# Round 384b (user: "fix the other three"): Sammy, Big Black and Mike have the same fault in DXT1 maps (no alpha:
# tools/rx2_texture.dxt1_rgb_to_skin_normal routes alpha to red in the fetch swizzle instead); Mike's held-prop
# Accessory comp shares his arm map, so the fix covers every comp drawn with the skin material. Ray Barbee is left
# as retail (user: he looks normal; his Arm also lists the shared skin map).
DERIVED_MARQUEE = {'mike': ('mike_prop', ('Equipment',)),
                   'nsv_jake_brown': ('jake_brown', ()),
                   'nsv_marc_johnson': ('marc_johnson', ()),
                   'nsv_sammy': ('sammy', ()),
                   'nsv_big_black': ('big_black', ())}
SKIN_NORMAL_FIX = ('nsv_jake_brown', 'nsv_marc_johnson', 'nsv_sammy', 'nsv_big_black', 'mike')
SKIN_MATERIAL = 'character.default_skin'

# Goal givers (user, round 379; HANDOFF 'givers'). Four Skate 2 goals name sign-up characters Skate 3 has no
# living-world record for (livingworld_entities keys = h64 of the name): Jake Brown (film 4f01), Marc Johnson
# (film 4g01), Alex Chalmers (film 4n01, Lucas Puig's second giver) and Slappy (FTL 1a07); the goals builder
# dropped those spawn lists (spawn_known), Lucas Puig's with them. Each gets Busenitz's pair: livingworld_entities
# (32-byte layout: RefSpec livingworld_models/<name>, display name at +24; Text model name, RefSpec A to
# 53E332F67B8124B2/1639CBC9A68E92FE as every pro, RefSpec group: 'pro' 77B72D6A2E04105E, or Cuz's 13C62AAEF214349D
# for Slappy) and livingworld_models (8-byte layout: Text marquee recipe, speech character 0 as Isaac). A giver is
# added only when its marquee recipe exists: marquee.big for the three pros, a retail DLC package for Slappy (the
# creator DLC's 'slappy'); build_skate2_goals keeps exactly these spawns (giver_character_keys).
LW_ENTITIES = 0x60D703C77CAB1631             # h64('livingworld_entities')
LW_MODELS = 0x4E740A6670F241A7               # h64('livingworld_models')
LW_PARENT = 0x66F08967879F825C               # both classes' parent of Busenitz, Dyrdek, Cuz, Freeway
A_LW_MODEL_NAME = 0x942AB8AEE4B414ED
A_LW_REF = 0x00367B8F33E79C43
A_LW_GROUP = 0xE356ED00ABF1D7F0
LW_REF_TARGET = (0x53E332F67B8124B2, 0x1639CBC9A68E92FE)
LW_GROUP_CLASS = 0xF4C9F7FF78B8F653
LW_GROUP_PRO, LW_GROUP_CUZ = 0x77B72D6A2E04105E, 0x13C62AAEF214349D
GIVER_CHARACTERS = [('jake_brown', 'Jake Brown', 'nsv_jake_brown', LW_GROUP_PRO),
                    ('marc_johnson', 'Marc Johnson', 'nsv_marc_johnson', LW_GROUP_PRO),
                    ('alex_chalmers', 'Alex Chalmers', 'alex_chalmers', LW_GROUP_PRO),
                    ('slappy', 'Slappy', 'slappy', LW_GROUP_CUZ)]
CONTENT_DIR = Path('0000000000000000') / f'{TITLE_ID:08X}' / '00000002'

# Peds as playable skaters (user, round 380: "add the peds as skaters too"; later in a section of their own).
# livingworld.big's people recipes (data/content/recipe/livingworld/male_*/female_*: a whole-body Rostral comp and
# Hair, the same recipe format as marquee.big) become marquee characters 'ped_<name>': the recipe under the new
# name, the model files at marquee/model/ped_<name>/<comp>/, and every texture they name that marquee.big lacks at
# marquee/texture/ (the marquee loader reads textures only there). Pilot (round 380) under Other Skaters; since
# round 383 a section of their own (PED_GROUP below).
PED_PREFIX = 'ped_'
# Ped models name their bones after the pedestrian rig; drawn with the marquee skater rig, bones it lacks get no
# pose and stretch (round 382: faces and hands in ribbons). Every ped model's own bone table names exactly these
# six extra bones (all shared bones carry the same inverse bind matrices in both rigs), remapped by
# tools/rx2_bones.remap: the face bones fold into Head; Jaw too, because the marquee jaw sits 4.4 cm in front of
# the ped jaw (the face rig would push the ped's chin out), so ped mouths stay shut; the thumbs (oriented like the
# hand in the ped rig) become the marquee thumbs with the marquee rig's inverse binds (joints 2.4 cm apart), so
# they bend with the skater's grabs.
PED_BONE_TARGETS = {'eyelids': 'Head', 'headend': 'Head', 'eyebrow': 'Head', 'mouth': 'Head', 'jaw': 'Head',
                    'lefthandthumb': 'LeftHandThumb1', 'righthandthumb': 'RightHandThumb1'}
# A model whose name table has no room for the longer thumb names (male_securityguard_3's second Rostral: one
# spare byte, and no face bones to fold) folds its thumbs into the hands instead.
PED_THUMBS_TO_HANDS = {'lefthandthumb': 'LeftHand', 'righthandthumb': 'RightHand'}
RIG_SOURCE = 'cuz'  # marquee character whose model files give the marquee rig's inverse bind matrices
# Shoe soles (round 385; user: peds "look like their shoes are not quite touching the board"). The foot bones bind
# exactly like the pros', but the ped shoe meshes sit at their own heights: bind-pose sole level
# (rx2_bones.sole_level) -13.3 to +9.4 mm over the 98 Skate 3 and Skate 2 ped bodies (Skater Dude 2/3 +7.5/+8.7,
# Businessman 1 +7.0; Businessman 3, Worker 6 -13.3 into the deck), the pros' Feet files median +1.1 mm (most
# 0-3). Each ped body file whose soles are off by more than PED_SOLE_TOLERANCE gets its foot and toe bones' inverse
# binds moved (rx2_bones.lower_bones) so its soles sit at the pros' median; the mesh is untouched, the ankle
# blend takes the few millimetres. tools/test_extra_skaters.py re-measures the pros' median and every packaged body.
PED_SOLE_TARGET = 0.0011
PED_SOLE_TOLERANCE = 0.0015
PED_FOOT_BONES = frozenset({'leftfoot', 'lefttoebase', 'rightfoot', 'righttoebase'})
# Peds carry no board: each gets an ambient skater's SkateBoard comp (recipe bytes + model files), in turn.
PED_BOARDS = tuple(f'ai_skater_{i:02d}' for i in range(1, 10))
# Hall of Meat hands (round 428; user, playing a ped: broken bones "sometimes glitch", orange shards stretched).
# The HoM bones (character.default_hom, dem_bones_hom) take the skater's pose rows by bone name (the HoM entity:
# sub_82782178 -> sub_827A53A0 looks each name up in the marquee rig, sub_827A52C8 copies the rows). The pros'
# Arm models name all 40 hand and forearm bones the Bones_Hand / Bones_Forearm pieces use; a ped's whole-body
# Rostral lacks 12 a side (Index3, Middle1-3, Ring3, Pinky1-3, Thumb2-3, InHandRing, InHandPinky), and a bone no
# part of the character names gives the HoM a row that is not its pose: a broken hand stretched 2.2-2.7 m (log 518,
# vetoed only on the 19-bone hand piece; the 6-bone forearm pieces are below the veto's 12). Each ped gets an
# ambient skater's Arm comp as a carrier of those bones, as the pros have one: the same inverse binds as the HoM
# pieces and the rig source, its indices zeroed (rx2_bones.zero_indices) so it draws nothing.
PED_ARM_DONOR = 'ai_skater_01'
# PED_IDS (round 383c): every packaged ped model file is a copy (of a living-world ped's or a donor board's), and
# two loaded files exporting the same ids share the game's records (the select screen crashed on Teen 1 straight
# after Skater Girl 3: same donor board). Like retail's *_prop copies, each copy gets fresh ids: file name (arena
# id), the file's arena/export/name ids (tools/rx2_ids.py) and the recipe's model and LOD ids, all from fresh_id.


def fresh_id(salt, kind, old, bits):
    """A stable new id for old under salt (h64 of the three), never 0 and never all ones."""
    value = h64(f'{salt}:{kind}:{old:016x}') & ((1 << bits) - 1)
    return value if value not in (0, (1 << bits) - 1) else value ^ 1
# Their own section (user, round 382: "give them their own section"; round 383): the peds' records sit under a
# characters_marquee group of their own, a sibling of 'pro_skaters' and 'ip' under the root 'default' with the
# groups' shape (no attributes, zero layout); src/skate3_select_peds.cpp lists that group as the character
# select's last section, headed by PED_SECTION_LABEL.
PED_GROUP = 'nsv_peds'
# Skate 2's peds (user, round 384: "add the Skate 2 peds now too, of all types"): its own people models (other
# ids and meshes than Skate 3's same-named peds), as tools/build_skate2_livingworld.py prepared them for New San
# Van (mods/skate2/livingworld-v1/loose: recipe/nsv_s2_livingworld/nsv_s2_<name>.recipe, models and textures
# under nsv_s2_livingworld/), packaged like Skate 3's as 'ped_s2_<name>' ('<display> (Skate 2)').
PED_S2 = 's2_'
PED_SECTION_LABEL = 'ID_NSV_PEDS'
PED_SECTION_TEXT = 'Pedestrians:'       # as the retail headers: 'Pro Skaters:', 'Other Skaters:'
SKATER_ROOT = 0xD7EDBD362D7D2152        # characters_marquee 'default', the groups' parent
PED_KINDS = {'adult': ('Man', 'Woman'), 'business': ('Businessman', 'Businesswoman'), 'granny': ('Granny', 'Granny'),
             'bum': ('Bum', 'Bum'), 'jock': ('Jock', 'Jock'), 'securityguard': ('Security Guard', 'Security Guard'),
             'skater': ('Skater Dude', 'Skater Girl'), 'teenager': ('Teen', 'Teen Girl'),
             'tourist': ('Tourist', 'Tourist Lady'), 'worker': ('Worker', 'Worker'),
             'ambassadors': ('Ambassador', 'Ambassador')}


def ped_display(name):
    """'male_business_2' -> 'Businessman 2'; 'male_ambassadors_big' -> 'Ambassador (Big)'; Skate 2's peds
    ('s2_male_skater_1') -> 'Skater Dude 1 (Skate 2)'."""
    if name.startswith(PED_S2):
        return ped_display(name[len(PED_S2):]) + ' (Skate 2)'
    gender, kind, *rest = name.split('_')
    base = PED_KINDS.get(kind, (kind.title(), kind.title()))[gender == 'female']
    tail = ' '.join(rest)
    return f'{base} {tail}' if tail.isdigit() else f'{base} ({tail.title()})' if tail else base


def ped_label(name):
    return 'ID_NSV_PED_' + name.upper()


def ped_marquee_files(game_data, lw_root=None):
    """{ped name: [(path, bytes)]} for livingworld.big's people peds as marquee characters, and the shared textures
    as ('textures', [(path, bytes)]). Empty without the archives. lw_root: the installation holding
    mods/skate2/livingworld-v1 (Skate 2's peds; default: the one holding game_data)."""
    import marquee_recipe
    import world_archive
    lw_path = Path(game_data) / 'content' / 'livingworld.big'
    mq_path = Path(game_data) / 'content' / 'marquee.big'
    if not lw_path.is_file() or not mq_path.is_file():
        return {}
    lw = lw_path.read_bytes()
    stored = {e.name: e for e in world_archive.entries(lw)}
    marquee_textures = {e.name.rsplit('/', 1)[1] for e in world_archive.entries(mq_path.read_bytes())
                        if e.name.startswith('data/content/marquee/texture/')}

    def payload(entry):
        # Either chunkref layout (livingworld.big has stored-block chunks the world_archive reader rejects).
        import skate2_goal_intros
        return skate2_goal_intros.decode_payload(lw[entry.offset:entry.offset + entry.size])

    # Face rig files: a marquee character needs data/anim/facebinds/<name>.abin and data/anim/faces/<name>.abin
    # (miscload.big has them for every marquee character, the retail DLCs ship their own; round 380's peds had
    # none and the select screen fell back to a default skater). Peds have no face rig, so each gets the
    # create-a-character pair of its gender (CAC_male / CAC_female).
    misc_path = Path(game_data) / 'big' / 'miscload.big'
    if not misc_path.is_file():
        return {}
    misc = misc_path.read_bytes()
    misc_stored = {e.name: e for e in world_archive.entries(misc)}

    def misc_payload(name):
        import skate2_goal_intros
        e = misc_stored[name]
        return skate2_goal_intros.decode_payload(misc[e.offset:e.offset + e.size])

    face_files = {g: {kind: misc_payload(f'data/anim/{kind}/CAC_{g}.abin') for kind in ('facebinds', 'faces')}
                  for g in ('male', 'female')}

    import rx2_bones
    import rx2_ids
    import skate2_scene_anims as anims
    skeleton = anims.Skeleton(anims.Abin(misc_payload('data/anim/MarqueeSkeletonPres.abin')).chunk(anims.SKELETON))
    rig_bones = {n.lower() for n in skeleton.names}
    mq = mq_path.read_bytes()
    mq_stored = {e.name: e for e in world_archive.entries(mq)}

    def mq_payload(name):
        e = mq_stored[name]
        return world_archive.decode_archive_payload(mq[e.offset:e.offset + e.size])

    rig = {}
    wanted = {t.lower() for t in PED_BONE_TARGETS.values()}
    for path in sorted(mq_stored):
        if path.startswith(f'data/content/marquee/model/{RIG_SOURCE}/'):
            for bone, matrix in rx2_bones.bones(mq_payload(path)):
                first = rig.setdefault(bone.lower(), matrix)
                if bone.lower() in wanted and max(abs(a - b) for a, b in zip(
                        struct.unpack('>16f', first), struct.unpack('>16f', matrix))) > 1e-4:
                    raise ValueError(f'{RIG_SOURCE}: {bone} has two inverse bind matrices')
    if not wanted <= set(rig):
        raise ValueError(f'{RIG_SOURCE}: no inverse bind matrix for {sorted(wanted - set(rig))}')

    def ped_model(name, data):
        try:
            data = rx2_bones.remap(data, PED_BONE_TARGETS, rig)
        except rx2_bones.NoRoom:
            data = rx2_bones.remap(data, PED_BONE_TARGETS | PED_THUMBS_TO_HANDS, rig)
        stray = [b for b, _ in rx2_bones.bones(data) if b.lower() not in rig_bones]
        if stray:
            raise ValueError(f'{name}: bones {stray} not in the marquee rig')
        if PED_FOOT_BONES <= {b.lower() for b, _ in rx2_bones.bones(data)}:
            sole = rx2_bones.sole_level(data)
            if sole is not None and abs(sole - PED_SOLE_TARGET) > PED_SOLE_TOLERANCE:
                data = rx2_bones.lower_bones(data, PED_FOOT_BONES, sole - PED_SOLE_TARGET)
        return data

    boards = []
    for donor in PED_BOARDS:
        comp = [c for c in marquee_recipe.parse(mq_payload(f'data/content/recipe/marquee/{donor}.recipe')).comps
                if c.name == 'SkateBoard']
        if len(comp) != 1:
            raise ValueError(f'{donor}: {len(comp)} SkateBoard comps')
        boards.append((comp[0], [(a, mq_payload(f'data/content/marquee/model/{donor}/SkateBoard/0x{a:016x}.rx2'))
                                 for a in comp[0].arenas]))

    # The hidden Arm carrier (PED_ARM_DONOR): every bone a dem_bones_hom piece's palette uses must be named by some
    # part of each ped (checked per ped below), with the HoM pieces' own inverse binds.
    hom_binds = {}
    for path in sorted(mq_stored):
        if path.startswith('data/content/marquee/model/dem_bones_hom/') and path.endswith('.rx2'):
            hom = rx2_bones.bones(mq_payload(path))
            for slots in rx2_bones.palettes(mq_payload(path)):
                for slot in slots:
                    hom_binds.setdefault(hom[slot][0].lower(), hom[slot][1])
    if not hom_binds:
        raise ValueError('marquee.big: no dem_bones_hom models')
    arm = [c for c in marquee_recipe.parse(mq_payload(f'data/content/recipe/marquee/{PED_ARM_DONOR}.recipe')).comps
           if c.name == 'Arm']
    if len(arm) != 1:
        raise ValueError(f'{PED_ARM_DONOR}: {len(arm)} Arm comps')
    arm = arm[0]
    arm_files = []
    for a in arm.arenas:
        data = rx2_bones.zero_indices(mq_payload(f'data/content/marquee/model/{PED_ARM_DONOR}/Arm/0x{a:016x}.rx2'))
        named = {b.lower(): m for b, m in rx2_bones.bones(data)}
        wrong = [b for b, m in named.items() if b in hom_binds and max(abs(x - y) for x, y in zip(
            struct.unpack('>16f', m), struct.unpack('>16f', hom_binds[b]))) > 1e-4]
        if wrong:
            raise ValueError(f'{PED_ARM_DONOR} Arm 0x{a:016x}: inverse binds of {wrong} differ from the HoM pieces')
        arm_files.append((a, data))

    # Sources: (key prefix, {name: recipe bytes}, model file lookup, texture file lookup).
    sources = []
    prefix = 'data/content/recipe/livingworld/'
    s3_recipes = {path[len(prefix):-7]: path for path in stored
                  if path.startswith(prefix) and path.endswith('.recipe')}
    sources.append(('', {n: (lambda p=p: payload(stored[p])) for n, p in s3_recipes.items()},
                    lambda n, comp, a: (lambda e: payload(e) if e else None)(
                        stored.get(f'data/content/livingworld/model/{n}/{comp}/0x{a:016x}.rx2')),
                    lambda f: (lambda e: payload(e) if e else None)(stored.get(f'data/content/livingworld/texture/{f}'))))
    loose = Path(lw_root or Path(game_data).parent.parent) / 'mods' / 'skate2' / 'livingworld-v1'
    if (loose / 'LIVINGWORLD_COMPLETE_V2').is_file():
        base = loose / 'loose' / 'data' / 'content'
        s2_recipes = {p.name[len('nsv_s2_'):-7]: p for p in (base / 'recipe' / 'nsv_s2_livingworld').glob('nsv_s2_*.recipe')}

        def s2_file(path):
            return path.read_bytes() if path.is_file() else None
        sources.append((PED_S2, {n: (lambda p=p: p.read_bytes()) for n, p in s2_recipes.items()},
                        lambda n, comp, a: s2_file(base / 'nsv_s2_livingworld' / 'model' / f'nsv_s2_{n}' / comp /
                                                   f'0x{a:016x}.rx2'),
                        lambda f: s2_file(base / 'nsv_s2_livingworld' / 'texture' / f)))

    out, textures = {}, {}
    for key_prefix, recipes, model_file, texture_file in sources:
      for source_name in sorted(recipes):
        if not source_name.startswith(('male_', 'female_')):
            continue
        name = key_prefix + source_name
        recipe = marquee_recipe.derive(recipes[source_name](), PED_PREFIX + name, (), strict=not key_prefix)
        if any(c.name in ('SkateBoard', 'Arm') for c in recipe.comps):
            raise ValueError(f'{name}: the ped recipe has a SkateBoard or Arm comp already')
        board, board_files = boards[len(out) % len(boards)]
        recipe.comps.append(board)
        recipe.comps.append(arm)
        models = []
        for i, comp in enumerate(recipe.comps):
            if comp is board:
                sources = dict(board_files)
            elif comp is arm:
                sources = dict(arm_files)
            else:
                sources = {}
                for arena in comp.arenas:
                    part = model_file(source_name, comp.name, arena)
                    if part is None:
                        raise ValueError(f'{name}: no model file for {comp.name} 0x{arena:016x}')
                    sources[arena] = ped_model(f'{name}/{comp.name}/0x{arena:016x}', part)
            # Fresh ids for every model file and the comp naming them (PED_IDS).
            salt = f'{PED_PREFIX}{name}/{comp.name}'
            arena_ids = {a: fresh_id(salt, 'arena', a, 64) for a in sources}
            lod_map = {}
            for arena, data in sources.items():
                data, ids = rx2_ids.reid(data, arena, arena_ids[arena], lambda old, bits: fresh_id(salt, 'id', old, bits))
                lod_map.update({old: new for old, new in ids.items()})
                models.append((f'data/content/marquee/model/{PED_PREFIX}{name}/{comp.name}/0x{arena_ids[arena]:016x}.rx2',
                               data))
            recipe.comps[i] = marquee_recipe.reid_comp(comp, lambda old: fresh_id(salt, 'model', old, 64), lod_map,
                                                       arena_ids)
            for lod, arena in marquee_recipe.lod_ids(recipe.comps[i]):
                lods = [i2 for i2, t in rx2_ids.exports(dict(models)[
                    f'data/content/marquee/model/{PED_PREFIX}{name}/{comp.name}/0x{arena:016x}.rx2']) if t == rx2_ids.LOD]
                if lods != [lod]:
                    raise ValueError(f'{salt}: recipe LOD id {lod:016x} does not match its file ({lods})')
        ped_named = {b.lower() for path, data in models for b, _ in rx2_bones.bones(data)}
        if not set(hom_binds) <= ped_named:
            raise ValueError(f'{name}: no part names the HoM bones {sorted(set(hom_binds) - ped_named)}')
        files = [(f'data/content/recipe/marquee/{PED_PREFIX}{name}.recipe', marquee_recipe.build(recipe))] + models
        for comp in recipe.comps:
            if comp.name in ('SkateBoard', 'Arm'):   # the donors' textures are marquee.big's
                continue
            for texture in comp.textures:
                file = f'0x{texture:016x}.rx2'
                if file in marquee_textures or file in textures:
                    continue
                source = texture_file(file)
                if source is not None:
                    textures[file] = source
        # The create-a-character pair under the ped's own name (round 384: as retail names every character's face
        # files and chunks after it; 30 copies all named cac_male shared the player's face assets).
        gender = 'female' if source_name.startswith('female_') else 'male'
        files += [(f'data/anim/{kind}/{PED_PREFIX}{name}.abin', rename_abin(data, f'cac_{gender}', PED_PREFIX + name))
                  for kind, data in face_files[gender].items()]
        out[name] = files
    if out:
        out['textures'] = [(f'data/content/marquee/texture/{f}', d) for f, d in sorted(textures.items())]
    return out


# Clothing tints (round 383c; user: "the pedestrians have all-black clothing"). Ped bodies use
# character.livingworld_pedestrians_stamp: the diffuse texture's red and blue channels mask two tints
# (i_colorize_red / i_colorize_blue; alpha keeps the texture's own colour). The living-world spawner
# (sub_827B4170) picks one random index into the ped's livingworld_models palettes Colors1 (red mask) and Colors2
# (blue mask), 10 Vector4 each; a marquee character gets no tint, so the masks render black. The package lists
# each ped's diffuse texture with one palette index (fixed per ped, h64 of its key; the spawner too uses one index
# for both palettes) in mods/skate2/ped_tints.txt; the native renderer uses them when a stamp draw arrives with
# both tints zero (src/skate3_native_scene.cpp). Peds without palettes (the security guards, Tourist Lady 3) get
# the spawner's zero vector in the world as well, so they are left out.
A_COLORS1 = 0xDF76D7D773857EDB  # h64('Colors1'), Attrib::Types::Vector4 array
A_COLORS2 = 0x12026E2EED18CC8D  # h64('Colors2')


def ped_palettes(game_data, lw_root=None):
    """{living-world recipe name: (Colors1, Colors2)} from db.big's livingworld_models records (empty without)."""
    import build_skate2_goals as goals
    db_big = Path(game_data) / 'big' / 'db.big'
    if not db_big.is_file():
        return {}
    db = goals.read_archive(db_big, lambda n: n.startswith('data/db/skatercollections.'))
    src = goals.vault_pair(db, 'data/db/skatercollections', 's3:skatercollections')
    ptrs = dict(src.bin_ptrs)
    out = {}
    for (cls, _), r in src.records.items():
        if cls != h64('livingworld_models') or r.layout is None or r.layout not in ptrs:
            continue
        lists = {}
        for e in r.entries:
            if e.key in (A_COLORS1, A_COLORS2) and e.target is not None and e.flags & 0x0200:
                n, _, size = struct.unpack_from('>HHH', src.bin, e.target)
                if size != 16:
                    raise ValueError(f'{src.string(ptrs[r.layout])}: palette element size {size}')
                lists[e.key] = [struct.unpack_from('>4f', src.bin, e.target + 16 + 16 * i) for i in range(n)]
        if A_COLORS1 in lists and A_COLORS2 in lists:
            out[src.string(ptrs[r.layout])] = (lists[A_COLORS1], lists[A_COLORS2])
    # Skate 2's peds: the prepared livingworld_models records (layout recipe 'nsv_s2_<name>').
    for r in livingworld_records(Path(lw_root or Path(game_data).parent.parent)):
        if r['class'] != 'livingworld_models' or not r['layout'] or not r['layout']['pointers']:
            continue
        recipe = r['layout']['pointers'][0]['string']
        lists = {}
        for e in r['entries']:
            key = int(e['key'], 16)
            if key in (A_COLORS1, A_COLORS2) and e['flags'] & 0x0200:
                raw = bytes.fromhex(e['data'])
                n, _, size = struct.unpack_from('>HHH', raw, 0)
                if size != 16:
                    raise ValueError(f'{recipe}: palette element size {size}')
                lists[key] = [struct.unpack_from('>4f', raw, 16 + 16 * i) for i in range(n)]
        if recipe.startswith('nsv_s2_') and A_COLORS1 in lists and A_COLORS2 in lists:
            out[PED_S2 + recipe[len('nsv_s2_'):]] = (lists[A_COLORS1], lists[A_COLORS2])
    return out


def ped_tint_lines(peds, palettes):
    """mods/skate2/ped_tints.txt: '<diffuse texture id> r g b a r g b a  # ped' per ped body/hair diffuse."""
    import marquee_recipe
    lines, seen = [], set()
    for name in sorted(peds):
        if name == 'textures' or name not in palettes:
            continue
        red, blue = (p[h64(PED_PREFIX + name) % len(p)] for p in palettes[name])
        files = dict(peds[name])
        recipe = marquee_recipe.parse(files[f'data/content/recipe/marquee/{PED_PREFIX}{name}.recipe'])
        for comp in recipe.comps:
            if comp.name in ('SkateBoard', 'Arm'):   # the donors' comps (the Arm draws nothing)
                continue
            for channel, texture in marquee_recipe.channels(comp):
                if channel == 'diffuse' and texture not in seen:
                    seen.add(texture)
                    lines.append(f'{texture:016X} ' + ' '.join(f'{v:.6f}' for v in (*red, *blue)) + f'  # {name}')
    return lines


def rename_abin(data, old, new):
    """An abin with its header name (+0x10) and every chunk named old renamed to new (names are packed: see
    skate2_scene_anims.pack_name; up to 30 characters)."""
    import skate2_scene_anims as anims
    a = anims.Abin(data)
    if anims.unpack_name(struct.unpack_from('>5I', a.header, 0x10)) != old:
        raise ValueError(f'abin header is not named {old}')
    header = bytearray(a.header)
    struct.pack_into('>5I', header, 0x10, *anims.pack_name(new))
    a.header = bytes(header)
    for c in a.chunks:
        if anims.chunk_name(c[1]) == old:
            c[1] = anims.renamed(c[1], new)
    return a.build()


def ped_skaters(peds):
    """(collection, recipe, label) rows for the peds ped_marquee_files built."""
    return [(PED_PREFIX + n, PED_PREFIX + n, ped_label(n)) for n in sorted(peds) if n != 'textures']


def extra_skater_lines(skaters):
    """mods/skate2/extra_skaters.txt: the characters_marquee keys the unlock filter passes (src/skate3_nsv_menu.cpp)."""
    return [f'{h64(c):016X} {c}' for c, _, _ in skaters]


def dlc_archive_names(path):
    """Entry names of a DLC-family EB3 archive (0x00500600), from its header and name tables only."""
    with Path(path).open('rb') as f:
        head = f.read(48)
        if len(head) < 48 or head[:4] != b'EB\0\3':
            return []
        _, count, family, names_at, names_size, meta = struct.unpack_from('>4s5I', head, 0)
        if family != 0x00500600:
            return []
        f.seek(0)
        data = f.read(names_at + names_size)
    width, dwidth, ndirs = meta >> 24, (meta >> 16) & 255, meta & 0xFFFF
    dirs_at = align(names_at + count * width, 16)
    dirs = [data[dirs_at + i * dwidth:dirs_at + (i + 1) * dwidth].split(b'\0', 1)[0].decode('ascii')
            for i in range(ndirs)]
    out = []
    for i in range(count):
        slot = data[names_at + i * width:names_at + (i + 1) * width]
        out.append(dirs[struct.unpack_from('>H', slot)[0]] + '/' + slot[2:].split(b'\0', 1)[0].decode('ascii'))
    return out


def marquee_recipe_names(root, native=None, content_root=None):
    """Marquee recipe names available to the game: marquee.big plus installed DLC packages (not ours).
    native: Skate 3's data folder (default <root>/game/data); content_root: the folder holding
    0000000000000000 (default root)."""
    import world_archive
    names = set()
    marquee = Path(native or Path(root) / 'game' / 'data') / 'content' / 'marquee.big'
    prefix = 'data/content/recipe/marquee/'
    if marquee.is_file():
        names |= {e.name[len(prefix):-7] for e in world_archive.entries(marquee.read_bytes())
                  if e.name.startswith(prefix) and e.name.endswith('.recipe')}
    content = Path(content_root or root) / CONTENT_DIR
    for archive in sorted(content.glob('*/*.big')) if content.is_dir() else []:
        if archive.parent.name == PACKAGE_DIR:
            continue
        names |= {n[len(prefix):-7] for n in dlc_archive_names(archive)
                  if n.startswith(prefix) and n.endswith('.recipe')}
    return names


def giver_characters(root, native=None, content_root=None):
    """GIVER_CHARACTERS whose marquee recipe this install has."""
    if root is None:
        return []
    names = marquee_recipe_names(root, native, content_root)
    return [g for g in GIVER_CHARACTERS if DERIVED_MARQUEE.get(g[2], (g[2],))[0] in names]


def giver_character_keys(root, native=None, content_root=None):
    """(class, collection) of the living-world characters the package adds, for the goals builder's spawn check."""
    return {(LW_ENTITIES, h64(g[0])) for g in giver_characters(root, native, content_root)}


def align(n, a):
    return (n + a - 1) & ~(a - 1)


# ---- Attrib vault -------------------------------------------------------------
def best_shift(keys):
    """Table shift with the smallest probe length (any shift is valid: the
    game hashes (u32)rotl64(key, shift) % n with linear probing)."""
    n = len(keys)
    if n < 2:
        return 0
    mask = (1 << 64) - 1

    def probe(shift):
        slots, worst = [None] * n, 0
        for key in keys:
            rot = ((key << shift) | (key >> (64 - shift))) & mask if shift else key
            home, d = (rot & 0xFFFFFFFF) % n, 0
            while slots[(home + d) % n] is not None:
                d += 1
            slots[(home + d) % n] = key
            worst = max(worst, d)
        return worst
    return min(range(8), key=lambda s: (probe(s), s))


class Vault:
    def __init__(self, name):
        self.name = name
        self.strings = bytearray()
        self.string_at = {}
        self.data = bytearray()
        self.bin_ptrs = []       # (data offset holding a pointer, target ref)
        self.records = []

    def string(self, text):
        if text not in self.string_at:
            self.string_at[text] = len(self.strings)
            self.strings += text.encode('latin1') + b'\0'
        return ('str', self.string_at[text])

    def blob(self, raw, ptrs=()):
        while len(self.data) % 16:
            self.data.append(0)
        at = len(self.data)
        self.data += raw
        self.bin_ptrs += [(at + off, ref) for off, ref in ptrs]
        return ('dat', at)

    def record(self, cls, coll, parent, types, entries, layout=None):
        """entries: (attribute key, type index, flags, int value or ref)."""
        self.records.append((cls, coll, parent, types, entries, layout))

    def load_order(self):
        """The native collection constructor links a parent only once.

        Export parents before children, even if callers add them out of order.
        External parents already exist in the base vault; references to other
        collections are lazy RefSpecs and do not impose this ordering.
        """
        by_key = {(h64(r[0]), h64(r[1])): r for r in self.records}
        if len(by_key) != len(self.records):
            raise ValueError('duplicate vault collection')
        visiting, loaded, ordered = set(), set(), []

        def visit(key):
            if key in loaded:
                return
            if key in visiting:
                raise ValueError('cycle in vault collection inheritance')
            visiting.add(key)
            r = by_key[key]
            parent = (key[0], r[2])
            if r[2] and parent in by_key:
                visit(parent)
            visiting.remove(key)
            loaded.add(key)
            ordered.append(r)

        for r in self.records:
            visit((h64(r[0]), h64(r[1])))
        return ordered

    def build(self):
        stre_size = align(8 + len(self.strings), 16)
        data_base = stre_size + 16

        def where(ref):
            kind, off = ref
            return 8 + off if kind == 'str' else data_base + off

        binf = bytearray(b'StrE' + struct.pack('>I', stre_size) + self.strings)
        binf += bytes(stre_size - len(binf))
        binf += b'EndC' + struct.pack('>I', 16) + bytes(8) + self.data

        vlt = bytearray(b'Vers' + struct.pack('>IQ', 16, VAULT_STAMP))
        vlt += b'StrN' + struct.pack('>I', 16) + bytes(8)
        names = [self.name + '.vlt', self.name + '.bin']
        dep = struct.pack('>II', 0, 2) + b''.join(struct.pack('>Q', h64(n)) for n in names)
        dep += struct.pack('>II', 0, len(names[0]) + 1) + b''.join(n.encode() + b'\0' for n in names)
        dep_size = align(8 + len(dep), 16)
        vlt += b'DepN' + struct.pack('>I', dep_size) + dep + bytes(dep_size - 8 - len(dep))

        dat_at, recs, exports, vlt_ptrs = len(vlt), bytearray(), [], []
        for cls, coll, parent, types, entries, layout in self.load_order():
            at = dat_at + 8 + len(recs)
            n, slots = len(entries), align(len(types), 2)
            body = bytearray(struct.pack('>QQQIIIHHII', h64(coll), h64(cls), parent, n,
                                         best_shift([e[0] for e in entries]), n,
                                         len(types), slots, 0, 0))
            if layout is not None:
                vlt_ptrs.append((at + 40, where(layout)))
            for t in list(types) + [0] * (slots - len(types)):
                body += struct.pack('>Q', t)
            for key, tindex, flags, value in entries:
                if isinstance(value, tuple):
                    vlt_ptrs.append((at + len(body) + 8, where(value)))
                    value = 0
                body += struct.pack('>QIHH', key, value, tindex, flags)
            recs += body
            exports.append((h64(f'{cls}/{coll}'), len(body), at))
        dat_size = align(8 + len(recs), 16)
        vlt += b'DatN' + struct.pack('>I', dat_size) + recs + bytes(dat_size - 8 - len(recs))

        exp = struct.pack('>II', 0, len(exports)) + b''.join(
            struct.pack('>QQII', eid, EXPORT_TYPE, size, at) for eid, size, at in exports)
        exp_size = align(8 + len(exp), 16)
        vlt += b'ExpN' + struct.pack('>I', exp_size) + exp + bytes(exp_size - 8 - len(exp))

        ptr = struct.pack('>IHHII', 0, 2, 1, 0, 0)
        for off, ref in sorted(self.bin_ptrs):
            ptr += struct.pack('>IHHII', data_base + off, 3, 1, 0, where(ref))
        ptr += struct.pack('>IHHII', 0, 2, 0, 0, 0)
        for off, dest in sorted(vlt_ptrs):
            ptr += struct.pack('>IHHII', off, 3, 1, 0, dest)
        ptr += bytes(16)
        ptr_size = align(8 + len(ptr), 16)
        vlt += b'PtrN' + struct.pack('>I', ptr_size) + ptr + bytes(ptr_size - 8 - len(ptr))
        vlt += b'EndC' + struct.pack('>I', 16) + bytes(8)
        return bytes(vlt), bytes(binf)


def cloth_path(lod_id):
    """A LOD's cloth simulation file as the game asks for it ('0x%llx', no zero padding)."""
    return f'data/ropa2/0x{lod_id:x}.r2b'


def derived_marquee_files(game_data):
    """{recipe name: [(path, bytes)]} for DERIVED_MARQUEE, from <game data>/content/marquee.big (decoded)."""
    import marquee_recipe
    import world_archive
    archive = Path(game_data) / 'content' / 'marquee.big'
    if not archive.is_file():
        return {}
    data = archive.read_bytes()
    stored = {e.name: e for e in world_archive.entries(data)}
    import rx2_ids
    import rx2_texture
    import skate2_goal_intros

    def payload(path):
        # Either chunkref layout (texture entries have stored-block chunks the world_archive reader rejects).
        e = stored[path]
        return skate2_goal_intros.decode_payload(data[e.offset:e.offset + e.size])

    misc_path = Path(game_data) / 'big' / 'miscload.big'
    misc = misc_path.read_bytes() if misc_path.is_file() else b''
    misc_stored = {e.name: e for e in world_archive.entries(misc)} if misc else {}
    out = {}
    for name, (source, drop) in DERIVED_MARQUEE.items():
        if f'data/content/recipe/marquee/{source}.recipe' not in stored:
            continue
        recipe = marquee_recipe.derive(payload(f'data/content/recipe/marquee/{source}.recipe'), name, drop)
        files, models, fixed = [], [], {}
        for i, comp in enumerate(recipe.comps):
            salt = f'{name}/{comp.name}'
            sources = {}
            for arena in comp.arenas:
                path = f'data/content/marquee/model/{source}/{comp.name}/0x{arena:016x}.rx2'
                if path not in stored:
                    raise ValueError(f'{source}: no model file for {comp.name} 0x{arena:016x}')
                sources[arena] = payload(path)
            arena_ids = {a: fresh_id(salt, 'arena', a, 64) for a in sources}
            lod_map = {}
            for arena, model in sources.items():
                model, ids = rx2_ids.reid(model, arena, arena_ids[arena], lambda old, bits: fresh_id(salt, 'id', old, bits))
                lod_map.update(ids)
                models.append((f'data/content/marquee/model/{name}/{comp.name}/0x{arena_ids[arena]:016x}.rx2', model))
            source_comp = comp
            comp = marquee_recipe.reid_comp(comp, lambda old: fresh_id(salt, 'model', old, 64), lod_map, arena_ids)
            # Cloth: Skate 3 reads a garment's cloth simulation from data/ropa2/0x<LOD id>.r2b (miscload.big; the
            # file names no id inside), in play only - the select screen draws without it. A fresh LOD id needs its
            # own copy, as retail's _prop copies and the creator DLC's skaters ship theirs (round 388, user: Marc
            # Johnson showed on the select screen but played as the generic skater; Jake Brown's and Mike's Torso
            # and Sammy's Hair the same). The game names the file '0x%llx' (log 478 asked for
            # 'ropa2\0x3c4d92beddd7265.r2b'), unlike model files ('0x%016llx'): no zero padding.
            for (old_lod, _), (new_lod, _) in zip(marquee_recipe.lod_ids(source_comp), marquee_recipe.lod_ids(comp)):
                cloth = cloth_path(old_lod)
                if cloth in misc_stored:
                    e = misc_stored[cloth]
                    files.append((cloth_path(new_lod),
                                  skate2_goal_intros.decode_payload(misc[e.offset:e.offset + e.size])))
            if name in SKIN_NORMAL_FIX and SKIN_MATERIAL.encode() in next(iter(sources.values()), b''):
                for old in sorted({t for ch, t in marquee_recipe.channels(comp) if ch == 'normal'}):
                    if old not in fixed:
                        texture = payload(f'data/content/marquee/texture/0x{old:016x}.rx2')
                        if not rx2_texture.rgb_skin_normal(texture):
                            continue  # already X-in-alpha (the shared skin maps)
                        if rx2_texture.texture_format(texture)[0] == rx2_texture.DXT5:
                            texture = rx2_texture.dxt5_rgb_to_skin_normal(texture)
                        else:
                            texture = rx2_texture.dxt1_rgb_to_skin_normal(texture)
                        new = (fresh_id(name, 'texture', old, 32) << 32) | (old & 0xFFFFFFFF)
                        files.append((f'data/content/marquee/texture/0x{new:016x}.rx2', rx2_ids.reid_texture(
                            texture, new, lambda o, bits: fresh_id(name, 'texture-arena', o, bits))))
                        fixed[old] = new
                    comp = marquee_recipe.retexture_comp(comp, {old: fixed[old]})
            recipe.comps[i] = comp
        files.insert(0, (f'data/content/recipe/marquee/{name}.recipe', marquee_recipe.build(recipe)))
        files += models
        for kind in ('facebinds', 'faces'):
            if misc_stored and f'data/anim/{kind}/{name}.abin' not in misc_stored:
                e = misc_stored[f'data/anim/{kind}/{source}.abin']
                face = skate2_goal_intros.decode_payload(misc[e.offset:e.offset + e.size])
                files.append((f'data/anim/{kind}/{name}.abin', rename_abin(face, source, name)))
        out[name] = files
    return out


def playable_skaters(derived):
    """EXTRA_SKATERS whose recipe is in marquee.big or derived here (a record naming a missing recipe is left out)."""
    return [s for s in EXTRA_SKATERS if s[1] not in DERIVED_MARQUEE or s[1] in derived]


def build_vault(spawns, extra=(), skaters=EXTRA_SKATERS, givers=()):
    v = Vault('dlc_' + PACK)
    world_key = h64(WORLD)

    v.record('map_category', WORLD, PARENT_PORTCARVERTON, [T_TEXT, T_INT32], [
        (h64('Name'), 0, 0x4000, v.string(WORLD)),
        (A_HALID_CATEGORY, 0, 0x4000, v.string(DISTRICT_LABEL)),
        (A_ORDER_CATEGORY, 1, 0x4000, CATEGORY_ORDER)])

    # No stream/big fields: inherits default_skate3 -> default (IsSkatePark
    # false). The runtime never lets the game load this world natively.
    v.record('world', WORLD, h64('default_skate3'), [T_TEXT], [
        (h64('Name'), 0, 0x4000, v.string(WORLD)),
        (A_HALID_WORLD, 0, 0x4000, v.string(DISTRICT_LABEL))])

    lua = ('do\n\tif( item.ClassKey == Attrib.ClassName.fe_locations )then\n'
           '\t\t--\tprint( string.format( "Running filter %s on %s", self.Name, item.Name ) );\n'
           f'\t\tif( LocationFilterHelpers.IsLocationInWorld( item, "{WORLD}" ) ) then\n'
           '\t\t\treturn true;\n\t\tend\n\tend\n\t\n\treturn false;\nend;')
    filt = v.blob(bytes(12), [(0, v.string(lua)), (8, v.string(''))])
    v.record('map_filter', FILTER, h64('location'), [T_TEXT, T_LUAFILTER], [
        (h64('Name'), 0, 0x4000, v.string(FILTER)),
        (A_HELPER, 0, 0x4000, v.string('ID_NSV_MAP_HELPER')),
        (h64('Filter'), 1, 0x0000, filt),
        (h64('HalID'), 0, 0x4000, v.string(DISTRICT_LABEL))])

    ref = v.blob(struct.pack('>QQQ', h64('map_filter'), h64(FILTER), 0))
    v.record('map_listing', LISTING, PARENT_LOCATIONS_GROUP, [T_REFSPEC, T_INT16], [
        (h64('Listing'), 0, 0x0800, ref),
        (A_ORDER_LISTING, 1, 0x4000, (LISTING_ORDER & 0xFFFF) << 16)])

    # S.K.A.T.E. in the Challenge Map (user, logs 385-387): Skate 3 lists S.K.A.T.E. only online
    # (map_listing online_competitive_skate); its single-player tabs (progression_active/all/completed_<type>)
    # have none, so New San Van's Skate 2 S.K.A.T.E. games never showed. A filter of our own (Skate 3's
    # 'skate' one with a name check, so Skate 3's own S.K.A.T.E. games stay unlisted on Skate 3 maps as in
    # retail) and the three listings, ordered between Skate School (2300) and Street (2400).
    skate_lua = ('do\n\tif( item.ClassKey == Attrib.ClassName.challenges )then\n'
                 '\t\tif( item.GlobalData.ChallengeType == Challenge.eChallengeTypes.SKATE and\n'
                 f'\t\t\tstring.sub( item.Name, 1, {len(NSV_SKATE_PREFIX)} ) == "{NSV_SKATE_PREFIX}" )then\n'
                 '\t\t\treturn true;\n\t\tend\n'
                 '\telseif( item.ClassKey == Attrib.ClassName.map_commands ) then\n'
                 '\t\treturn true;\n\tend\n\t\n\treturn false;\nend;')
    v.record('map_filter', SKATE_FILTER, PARENT_CHALLENGE_TYPES, [T_TEXT, T_REFSPEC, T_LUAFILTER], [
        (h64('Name'), 0, 0x4000, v.string(SKATE_FILTER)),
        (A_FILTER_GROUP, 1, 0x0800, v.blob(struct.pack('>QQQ', h64('challenge_global_data'), h64('s_k_a_t_e'), 0))),
        (A_HELPER, 0, 0x4000, v.string('ID_MAP_HELPER_OL_COMP_SKATE')),
        (h64('Filter'), 2, 0x0000, v.blob(bytes(12), [(0, v.string(skate_lua)), (8, v.string(''))])),
        (h64('HalID'), 0, 0x4000, v.string('ID_MAP_FILTER_CHALLENGETYPES_SKATE'))])
    skate_ref = v.blob(struct.pack('>QQQ', h64('map_filter'), h64(SKATE_FILTER), 0))
    for tab, parent in SKATE_LISTING_PARENTS.items():
        v.record('map_listing', f'{tab}_{SKATE_FILTER}', parent, [T_REFSPEC, T_INT16], [
            (h64('Listing'), 0, 0x0800, skate_ref),
            (A_ORDER_LISTING, 1, 0x4000, SKATE_LISTING_ORDER << 16)])

    for name, display, recipe, group in givers:
        layout =v.blob(struct.pack('>QQQII', LW_MODELS, h64(name), 0, 0, 0), [(24, v.string(display))])
        v.record('livingworld_entities', name, LW_PARENT, [T_REFSPEC, T_TEXT, T_BOOL], [
            (A_LW_MODEL_NAME, 1, 0x4000, v.string(name)),
            (A_LW_REF, 0, 0x0800, v.blob(struct.pack('>QQQ', *LW_REF_TARGET, 0))),
            (A_LW_GROUP, 0, 0x0800, v.blob(struct.pack('>QQQ', LW_GROUP_CLASS, group, 0)))], layout=layout)
        v.record('livingworld_models', name, LW_PARENT, [T_TEXT, T_SK8CHARACTER], [],
                 layout=v.blob(struct.pack('>II', 0, 0), [(0, v.string(recipe))]))

    if any(c.startswith(PED_PREFIX) for c, _, _ in skaters):
        v.record('characters_marquee', PED_GROUP, SKATER_ROOT, [T_TEXT, T_BOOL, T_SK8CHARACTER], [],
                 layout=v.blob(bytes(20)))
    for collection, model, label in skaters:
        second = 1 if collection in EXTRA_PROS else 0
        layout = v.blob(struct.pack('>IIBBHII', 0, 0, 1, second, 0, 0, 0),
                        [(0, v.string(model)), (4, v.string(label))])
        v.record('characters_marquee', collection, skater_parent(collection), [T_TEXT, T_BOOL, T_SK8CHARACTER],
                 [(A_CHARACTER_LISTED, 1, 0x4000, 0x01000000)], layout=layout)

    image = v.string(IMAGE)
    for s in spawns:
        layout = v.blob(struct.pack('>IIIIQQQQ', 0, 0, 0, 0, world_key, 0, world_key, 0),
                        [(0, v.string(s['name'])), (4, v.string(s['placeholder'])),
                         (8, v.string(s['label']))])
        v.record('fe_locations', s['name'], h64('skate3'),
                 [T_TEXT, T_LOCATIONID, T_ZONEREF, T_BOOL, T_WORLDREF], [
                     (h64('Description'), 0, 0x4000, v.string(s['desc_label'])),
                     (h64('Image'), 0, 0x4000, image),
                     (A_ZONE, 2, 0x0800, ('dat', layout[1] + 16)),
                     (h64('Unlocked'), 3, 0x4000, 0x01000000),
                     (h64('World'), 4, 0x0800, ('dat', layout[1] + 32))],
                 layout=layout)

    # Isolated audio/actor records can carry strings inside fixed layouts.
    # Emit real PtrN relocations; embedding source vault addresses corrupts
    # recipe names after the DLC vault is loaded at a different address.
    def extra_blob(value):
        if isinstance(value, str):
            return v.blob(bytes.fromhex(value))
        raw = bytes.fromhex(value['data'])
        pointers = []
        for p in value.get('pointers', []):
            if not 0 <= p['offset'] <= len(raw) - 4:
                raise ValueError('extra vault pointer outside its blob')
            pointers.append((p['offset'], v.string(p['string'])))
        return v.blob(raw, pointers)

    for r in extra:
        layout = extra_blob(r['layout']) if r['layout'] else None
        entries = [(int(e['key'], 16), e['type'], e['flags'],
                    v.string(e['string']) if 'string' in e else
                    extra_blob(e) if 'data' in e else e['value'])
                   for e in r['entries']]
        v.record(r['class'], r['collection'], int(r['parent'], 16),
                 [int(t, 16) for t in r['types']], entries, layout=layout)
    return v.build()


def audio_records(root):
    """Records written by tools/build_skate2_audio.py, when its install is complete."""
    folder = root / 'mods' / 'skate2' / 'audio-v1'
    if not (folder / 'AUDIO_COMPLETE_V2').is_file():
        return []
    return json.loads((folder / 'vault_records.json').read_text(encoding='ascii'))['records']


def livingworld_records(root):
    folder = root / 'mods' / 'skate2' / 'livingworld-v1'
    if not (folder / 'LIVINGWORLD_COMPLETE_V2').is_file():
        return []
    records = json.loads((folder / 'vault_records.json').read_text(encoding='ascii'))['records']
    if any(not r['collection'].startswith('nsv_s2_') for r in records):
        raise ValueError('living-world records must use the isolated New San Van namespace')
    return records


# ---- label tables ---------------------------------------------------------------
def label_id(name):
    h = 0xFFFFFFFF
    for c in name.encode('latin1'):
        h = (h * 33 + c) & 0xFFFFFFFF
    return h


def label_table(pairs):
    """pairs: {label: text bytes}. Strings in label order, index by id."""
    order = sorted(pairs)
    strings, offs = bytearray(), {}
    for name in order:
        offs[name] = len(strings)
        strings += pairs[name] + b'\0'
    table = b''.join(struct.pack('<II', label_id(n), offs[n])
                     for n in sorted(order, key=label_id))
    body = struct.pack('<III', len(order), 28, 28 + len(table)) + PACK.encode().ljust(16, b'\0')
    body += table + strings
    body += bytes(-(len(body) + 8) % 4)
    return struct.pack('<II', 0x00039000, len(body)) + body


EMPTY_HISTOGRAM = struct.pack('<III', 0x00039001, 6148, 256) + bytes(6144)
LANGUAGES = ['Spanish', 'Largest', 'Labels', 'Japanese', 'Italian', 'German', 'French',
             'English', 'Dutch']


# ---- EB3 archive ------------------------------------------------------------------
def path_hash(path):
    value = 5381
    for byte in path[2:] if path.startswith('./') else path:
        value = (value * 33 + ord(byte)) & 0xFFFFFFFF
    return value


def eb3_archive(files):
    """files: [(path, bytes)] in data order; './name' for root files."""
    nodes = [['', 0, 0, [], None]]           # name, type, parent, children, file index
    dir_node, dir_order = {'.': 0}, []
    for index, (path, _) in enumerate(files):
        folder, name = path.rsplit('/', 1)
        if folder not in dir_order:
            dir_order.append(folder)
        current, walked = 0, ''
        for part in ([] if folder == '.' else folder.split('/')):
            walked = f'{walked}/{part}' if walked else part
            if walked not in dir_node:
                nodes.append([part, 0, current, [], None])
                dir_node[walked] = len(nodes) - 1
                nodes[current][3].append(len(nodes) - 1)
            current = dir_node[walked]
        nodes.append([name, 1, current, [], index])
        nodes[current][3].append(len(nodes) - 1)
    strings, name_at = bytearray(), [0]
    for node in nodes[1:]:
        name_at.append(len(strings))
        strings += node[0].encode('ascii') + b'\0'
    kids, first = [], {}
    for i, node in enumerate(nodes):
        if node[1] == 0:
            first[i] = len(kids)
            kids += reversed(node[3])
    tree = bytearray(struct.pack('>I', 20 * len(nodes)))
    for i, (_, kind, parent, children, index) in enumerate(nodes):
        tree += struct.pack('>5i', name_at[i], kind, parent,
                            len(children) if kind == 0 else index, first[i] if kind == 0 else -1)
    tree += struct.pack('>I', 4 * len(kids)) + struct.pack(f'>{len(kids)}I', *kids)
    tree += struct.pack('>I', len(strings)) + strings
    tree += bytes(align(len(tree), 16) - len(tree))

    count = len(files)
    width = max(len(p.rsplit('/', 1)[1]) for p, _ in files) + 3
    dwidth = max(len(d) for d in dir_order) + 1
    names_at = align(48 + 17 * count, 16)
    dirs_at = align(names_at + count * width, 16)
    names_end = align(dirs_at + len(dir_order) * dwidth, 16)
    offsets, cursor = [], align(names_end + len(tree), 64)
    for _, data in files:
        offsets.append(cursor)
        cursor = align(cursor + len(data), 64)
    out = bytearray(cursor)
    struct.pack_into('>4s8I', out, 0, b'EB\0\3', count, 0x00500600, names_at,
                     names_end - names_at, (width << 24) | (dwidth << 16) | len(dir_order),
                     0, cursor, len(tree))
    for slot, i in enumerate(sorted(range(count), key=lambda i: path_hash(files[i][0]))):
        path, data = files[i]
        struct.pack_into('>4I', out, 48 + 16 * slot, offsets[i] >> 6, 0, len(data), path_hash(path))
        folder, name = path.rsplit('/', 1)
        entry = struct.pack('>H', dir_order.index(folder)) + name.encode('ascii') + b'\0'
        out[names_at + slot * width:names_at + slot * width + len(entry)] = entry
    for i, folder in enumerate(dir_order):
        entry = folder.encode('ascii') + b'\0'
        out[dirs_at + i * dwidth:dirs_at + i * dwidth + len(entry)] = entry
    out[names_end:names_end + len(tree)] = tree
    for (_, data), offset in zip(files, offsets):
        out[offset:offset + len(data)] = data
    return bytes(out)


# ---- spawns -------------------------------------------------------------------------
def load_spawns():
    config = json.loads((HERE / 'nsv_spawns.json').read_text(encoding='utf-8'))
    locators = json.loads((HERE / 'nsv_locators.json').read_text(encoding='utf-8'))
    spawns, used = [], set()
    if len(config['spawns']) > len(PLACEHOLDERS):
        raise SystemExit(f'at most {len(PLACEHOLDERS)} spawns (add placeholders)')
    for placeholder, item in zip(PLACEHOLDERS, config['spawns']):
        title = item['title']
        slug = ''.join(c if c.isalnum() else '_' for c in title.lower()).strip('_')
        while '__' in slug:
            slug = slug.replace('__', '_')
        name = 'nsv_' + slug
        if name in used:
            raise SystemExit(f'duplicate spawn title {title!r}')
        used.add(name)
        if 'transform' in item:
            m, source = [float(x) for x in item['transform']], 'transform'
        elif 'position' in item:
            h = math.radians(float(item.get('heading_degrees', 0)))
            x, y, z = (float(c) for c in item['position'])
            m = [math.cos(h), 0, -math.sin(h), 0, 0, 1, 0, 0, math.sin(h), 0, math.cos(h), 0,
                 x, y, z, 1]
            source = 'position'
        else:
            source = item['skate2_locator']
            if source not in locators:
                raise SystemExit(f'unknown Skate 2 locator {source!r}')
            m = locators[source]
        if len(m) != 16:
            raise SystemExit(f'{title}: transform needs 16 floats')
        description = item.get('description', '').strip()
        # The Skate 2 world stream to load (default BAM); DLC map streams come
        # from tools/build_skate2_dlc_maps.py.
        stream = item.get('stream', 'BAM')
        if not stream or not all(c.isalnum() or c == '_' for c in stream) or len(stream) > 63:
            raise SystemExit(f'{title}: invalid stream {stream!r}')
        spawns.append(dict(name=name, title=title, label='ID_' + name.upper(),
                           desc_label=('ID_' + name.upper() + '_DESC') if description
                           else 'ID_NSV_LOC_DESC',
                           description=description, stream=stream,
                           placeholder=placeholder, matrix=m, source=source))
    return spawns


def main():
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    ap.add_argument('--root', default=str(Path(os.environ.get('SKATE3_DEV_ROOT') or REPO / 'out' / 'build' / 'relwithdebinfo')))
    ap.add_argument('--uninstall', action='store_true')
    # Where the audio and living-world records are read from (default --root): a
    # component update reads the installed copy of a component it does not rebuild.
    ap.add_argument('--audio-root')
    ap.add_argument('--livingworld-root')
    # Skate 3's data folder (marquee.big, livingworld.big, miscload.big, db.big: extra skaters, peds,
    # givers) and the folder holding the installed retail DLC packages (Slappy's recipe: the creator
    # DLC). Defaults: <root>/game/data and --root; the installer passes both, its stage has neither.
    ap.add_argument('--native-data')
    ap.add_argument('--content-root')
    args = ap.parse_args()
    root = Path(args.root)
    native = Path(args.native_data) if args.native_data else root / 'game' / 'data'
    lw_root = Path(args.livingworld_root or root)
    content = root / '0000000000000000' / f'{TITLE_ID:08X}'
    package = content / '00000002' / PACKAGE_DIR
    header = content / 'Headers' / '00000002' / f'{PACKAGE_DIR}.header'
    table = root / 'mods' / 'skate2' / 'nsv_spawns.txt'
    if args.uninstall:
        shutil.rmtree(package, ignore_errors=True)
        for path in (header, table, table.parent / 'extra_skaters.txt', table.parent / 'ped_tints.txt'):
            path.unlink(missing_ok=True)
        print(f'removed {package}, {header.name}, {table}')
        return

    spawns = load_spawns()
    extra = (audio_records(Path(args.audio_root or root)) +
             livingworld_records(Path(args.livingworld_root or root)))
    derived = derived_marquee_files(native)
    for name in DERIVED_MARQUEE:
        if name not in derived:
            print(f'warning: no marquee.big under {native}; {name} left out')
    givers = giver_characters(root, native, args.content_root)
    missing = [g[0] for g in GIVER_CHARACTERS if g not in givers]
    if missing:
        print(f'note: no marquee recipe for goal givers {missing} (Slappy needs the creator DLC); left out')
    peds = ped_marquee_files(native, lw_root)
    if not peds:
        print(f'warning: no livingworld.big/marquee.big under {native}; peds left out')
    skaters = playable_skaters(derived) + ped_skaters(peds)
    vlt, binf = build_vault(spawns, extra, skaters, givers)
    texts = {'ID_NSV_MAP_HELPER': 'The city that made you famous and put you in a cast. Twice.',
             'ID_NSV_LOC_DESC': 'Same city, same security guards, same stairs you slammed on.'}
    texts.update({s['label']: s['title'] for s in spawns})
    texts.update({s['desc_label']: s['description'] for s in spawns if s['description']})
    texts.update({ped_label(n): ped_display(n) for n in peds if n != 'textures'})
    if peds:
        texts[PED_SECTION_LABEL] = PED_SECTION_TEXT
    files = [('./newsanvn.ver', b'692631:sk8build'),
             (f'data/db/dlc_{PACK}.bin', binf),
             (f'data/db/dlc_{PACK}.opt', b'EndC' + struct.pack('>I', 16) + bytes(8)),
             (f'data/db/dlc_{PACK}.vaultlist.xml',
              ('<?xml version="1.0" encoding="utf-8"?>\r\n<VaultList>\r\n'
               f'  <VaultFile>dlc_{PACK}.vlt</VaultFile>\r\n</VaultList>').encode()),
             (f'data/db/dlc_{PACK}.vlt', vlt)]
    for name in sorted(derived):
        files += derived[name]
    for name in sorted(peds):
        files += peds[name]
    for lang in LANGUAGES:
        folder = f'data/fe/languages/{lang.lower()}'
        pairs = {k: (k if lang == 'Labels' else v).encode('latin1') for k, v in texts.items()}
        files.append((f'{folder}/LANGUAGE_{lang}_{PACK}_skate3ng-dlc_{PACK}.BIN',
                      label_table(pairs)))
        files.append((f'{folder}/LANGUAGE_{lang}_HISTOGRAM_skate3ng-dlc_{PACK}.BIN',
                      EMPTY_HISTOGRAM))
    archive = eb3_archive(files)

    # Additive install: a new content folder and header; retail files untouched.
    # A synthetic local content header must not depend on optional retail DLC.
    package.mkdir(parents=True, exist_ok=True)
    (package / f'{PACK}_00000000.big').write_bytes(archive)
    data = bytearray(332)  # XCONTENT_AGGREGATE_DATA + native-endian license mask
    struct.pack_into('>II', data, 0, 1, 2)  # HDD, marketplace content
    struct.pack_into('>I', data, 0x140, TITLE_ID)
    struct.pack_into('<I', data, 0x148, 0xFFFFFFFF)
    data[8:0x108] = DISPLAY_NAME.encode('utf-16-be').ljust(0x100, b'\0')
    data[0x108:0x134] = PACKAGE_DIR.encode('ascii').ljust(0x2C, b'\0')
    header.parent.mkdir(parents=True, exist_ok=True)
    header.write_bytes(bytes(data))

    lines = ['# New San Van Locations-menu spawns, written by tools/build_nsv_dlc.py from',
             '# tools/nsv_spawns.json. <borrowed menu locator> <16 floats, rows>',
             '# [stream=<Skate 2 world stream>, default BAM] # title']
    for s in spawns:
        values = ' '.join(f'{x:.6f}' for x in s['matrix'])
        stream = f" stream={s['stream']}" if s['stream'] != 'BAM' else ''
        lines.append(f"{s['placeholder']} {values}{stream} # {s['title']} ({s['source']})")
    table.parent.mkdir(parents=True, exist_ok=True)
    table.write_text('\n'.join(lines) + '\n', encoding='utf-8')
    (table.parent / 'extra_skaters.txt').write_text(
        '# Playable characters tools/build_nsv_dlc.py adds (characters_marquee key, collection)\n'
        + '\n'.join(extra_skater_lines(skaters)) + '\n', encoding='utf-8')
    (table.parent / 'ped_tints.txt').write_text(
        '# Ped clothing tints tools/build_nsv_dlc.py lists (diffuse texture id, red-mask rgba, blue-mask rgba)\n'
        + '\n'.join(ped_tint_lines(peds, ped_palettes(native, lw_root))) + '\n', encoding='utf-8')
    print(f'installed {package.name}/{PACK}_00000000.big ({len(archive)} bytes, {len(files)} files, '
          f'{len(spawns)} spawns, {len(extra)} extra records); header {header.name}; '
          f'spawn table {table}')


if __name__ == '__main__':
    main()
