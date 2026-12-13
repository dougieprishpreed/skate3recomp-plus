#!/usr/bin/env python3
"""Port Skate 2's single-player Own the Spot goals into a New San Van goals package.

Data pipeline for the goals (reports/log264_skate2_ots_port.md has the evidence).
Reads the user's original Skate 2 data and Skate 3's own data, both read only,
and installs a separate DLC-style content package next to the New San Van menu
package (tools/build_nsv_dlc.py), laid out like the retail Maloof Money Cup
DLC:

  data/db/dlc_nsvgoals.vaultlist.xml       lists the two vaults below
  data/db/dlc_nsvgoals_local_data_framework challenge_local_data group records
  data/db/challengebanks/dlc_nsvgoals       challenges, challenge_global_data,
                                            challenge_objective(s_group) records
  data/db/challenge_local_data/<goal>.vlt   per-goal local data (loaded on demand)
  data/content/missions/<goal>/             the goal's Skate 2 mission hull
                                            (cSim_Global.xsf + catalogs, renamed)
  data/stream/<goal>.xml, data/boundary/<goal>.xml
  data/content/global_locators/BAM/DIST_DownTown/*.rx2  Skate 2 locator arenas
  data/scene/scene_050.bin, ice_050.bin      Skate 3's newest scene table and ICE
                                            database (base or DLC, as the game picks
                                            them) plus each goal's Skate 2 intro
                                            cutscene, appended (skate2_goal_intros.py)
  data/scene/anim/OTS_*.abin                 Skate 2 animations two intros use
  data/audio/english/*.sns, nsvgoals_resident.big   the intros' lines (Reda and
                                            post-produced effects) and their headers,
                                            registered by aud_bigfiles/nsv_goals_audio
  data/fe/languages/<lang>/LANGUAGE_<Lang>_nsvgoals_skate3ng-dlc_nsvgoals.BIN

Record structure (retail DLC convention, see Maloof's challengebanks/dlc_mmcn):
a self-contained bank re-exports the three 'default' records, a group root
'nsv_goals' (DLC content id 0 = base game) and a type group
'nsv_goals_own_the_spots' cloned from Skate 3's own_the_spots (state graph
challenge_stategraph/ownthespot_shared_mlui). Each goal clones Skate 3's
ots_dwtn_01 family (challenges, challenge_global_data, objectives groups
<goal>, <goal>_0 = own it, <goal>_1 = killed it, challenge_objective <goal>,
<goal>_0, challenge_local_data <goal>) and substitutes the Skate 2 goal's
values. World is the Downtown template (world/dist_downtown). Each goal's
intro event names its Skate 2 intro cutscene, which plays with Reda's line and
its Skate 2 subtitle. Skate 2 Lua, the killed-it/outro cutscenes and
screenshot references are not carried over.

NAMING CONTRACT (src/ depends on it): every collection this package adds is
named nsv_*: nsv_goals, nsv_goals_own_the_spots and nsv_ots_<number>_<spot>
(+ _0/_1 for objectives), e.g. f_1a_01_ots_pj01_books_sp -> nsv_ots_01_pj01_books
(goal_name(); hull folder names must stay within 30 characters).

Staging (mods/skate2/goals-v1): manifest.json, goals.txt (collection keys for
the runtime), loose/ (the package files as loose data) and GOALS_COMPLETE_V2.

Usage (repository root):
  python tools/build_skate2_goals.py [--root out/build/relwithdebinfo]
         [--source "../Skate 2/data"] [--native-data <root>/game/data] [--uninstall]
"""
from __future__ import annotations

import argparse
import bisect
import hashlib
import json
import mmap
import shutil
import struct
import sys
from dataclasses import dataclass, field
import os
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import build_nsv_dlc as dlc                        # noqa: E402  verified vault/label/EB3 writers
import skate2_goal_intros as intros                # noqa: E402  ICE scenes, resident archives
import skate2_scene_anims as scene_anims           # noqa: E402  Skate 3 helper bones for Skate 2 skater anims
import skate2_teleports as teleports              # noqa: E402  teleport trigger hulls, locator moves
from attrib_vault import Vault as VaultReader     # noqa: E402
from inspect_sfil import assets, dictionary       # noqa: E402
from vlt64 import h64                             # noqa: E402
from world_archive import big_entries, decode_archive_payload, entries  # noqa: E402

REPO = HERE.parent
PACK = 'nsvgoals'
PACKAGE_ID = b'NSVMOD-GOALS-SK2-OTS'                  # 20 bytes -> 42-char folder like retail
PACKAGE_DIR = PACKAGE_ID.hex().upper() + '45'
DISPLAY_NAME = 'New San Van Goals (Skate 2)'
VERSION_FILE = b'692631:sk8build'
STAGE = 'goals-v1'
MARKER = 'GOALS_COMPLETE_V2'  # V2 (v0.8.1): photo / film / team film goal fixes since v0.8.0
ROOT = 'nsv_goals'
TYPE_GROUP = 'nsv_goals_own_the_spots'
PREFIX = 'nsv_ots_'
HULL_NAME_MAX = 30
BANK_VAULT = 'dlc_nsvgoals'                           # data/db/challengebanks/
FRAMEWORK_VAULT = 'dlc_nsvgoals_local_data_framework'
VAULTLIST = f'data/db/dlc_{PACK}.vaultlist.xml'
LOCATOR_DIR = 'data/content/global_locators/BAM/DIST_DownTown'
WORLD = 'dist_downtown'                               # NSV's Downtown template world
WORLD_KEY = 0x4773016A41B2E05E
DLC_CONTENT_ID = 0                                    # 1 << id is the content mask; 0 = base game
# Vers stamps of the retail Maloof vaults with the same role.
STAMP_BANK = 0xF28330A780B82E96
STAMP_FRAMEWORK = 0x3B58AE2DDE869217
# Round 440 (user: The Streets Are Calling's picnic table never appears; log 535 has it spawned, enabled, at its
# spot): New San Van's movable-object models. A world's DMO banks (world attribute DMOBanks, read only by the
# world's DMO bank loader sub_828A0AC8 and its loaded/unload checks) name the data/content/world/dmo stream sets
# whose models movable objects draw with. Skate 2's goal hulls carry no meshes for their props (their cPres holds
# one material); Skate 2 loads one set, data/content/world/dmo/DMO (worldmisc.big, 93 models). A Skate 2 map borrows
# its template district's banks, DMO_Global + DMO_<district>, which hold 49 of those (Global's other models are
# Skate 3's own, the Object Dropper's among them; no Skate 3 set shares a model with another), so 277 of the
# package's 557 hull props spawned without a model, and New San Van's own world props likewise (its 36 picnic
# tables). The package ships Skate 2's set unchanged with a world record whose DMOBanks lists DMO_Global and it; src/
# has a Skate 2 map's bank load read that record (goals.txt 'dmobanks'). The two sets share 53 texture GUIDs (none of
# them byte-identical); retail already loads mission hulls whose textures share GUIDs with DMO_Global while it is
# resident (missions.big: film_dwtn_08, street_dtwn_01 and 60 more).
DMO_SET = 'DMO'                                       # data/content/world/dmo/DMO/DMO_Pres.xsm ...
DMO_SET_PREFIX = f'data/content/world/dmo/{DMO_SET}/'
DMO_BANK = 'nsv_skate2_dmo'                           # dmo_banks record naming the set
DMO_WORLD = 'nsv_skate2_dmo_world'                    # world record whose DMOBanks lists only DMO_BANK
A_DMO_BANK_NAME = 0xBE88128A30BE926E                  # dmo_banks: the set's folder and stream name (Text)
A_DMO_BANKS = 0xD076621A896E5BFA                      # world: h64('DMOBanks'), RefSpec array of dmo_banks
S2_GROUP ='ownthespot_shared_mlui'                   # Skate 2 single-player OTS parent
S2_ONLINE_GROUP = 'spot_battle'
# Skate 2 DLC map goals (reports/log268_skate2_dlc_goals.md). Each package carries its own vault
# whose type groups are parented on base ChallengeCore groups; the goal records hold every value the
# port reads. Package archive: (vault, single-player OTS group, online twin group, language pack).
DLC_PACKS = {
    'skate1_classic_xbox2.big': ('dlc_skate1_classic', 'dlc_ots_skate1_classic',
                                 'dlc_spot_battle_ol_skate1_classic', 'SanVanClassic'),
    'rob_fantasy_plaza_xbox2.big': ('dlc_rob_fantasy_plaza', 'dlc_ots_rob_fantasy_plaza',
                                    'dlc_spot_battle_ol_rob_fantasy_plaza', 'DyrdekFantasy'),
    # Round 393: the Maloof Money Cup's two contests (Maloof Pro Street / Pro Vert); it has no Own the Spot
    # goals (no OTS or spot battle group: those names match nothing).
    'maloof_money_cup_xbox2.big': ('dlc_maloof_money_cup', 'dlc_ots_maloof_money_cup',
                                   'dlc_spot_battle_ol_maloof_money_cup', 'Maloof'),
}
# The last DLC's scene table and ICE database (scene_003 / ice_003) hold every base Skate 2 scene
# plus every DLC's goal scenes (verified: base names are a subset).
DLC_SCENE_PACK = ('maloof_money_cup_xbox2.big', 'data/scene/scene_003.bin', 'data/scene/ice_003.bin')
A_FE_LOCATION = 0x6C814DB59F16EBD2                    # global data: the goal's map (fe_locations key)
DLC_STREAMS = {0x320BD6ADBF316F59: 'DLC_Community_Center', 0x7FCE676E79B41E8E: 'DLC_Parkade',
               0x88CEBBEA5193286D: 'DLC_School', 0x639D37AC3AA13914: 'DLC_MaloofMoneyCup',
               0x9FA669CDDC8F5C6E: 'DLC_Rob_Fantasy_Plaza'}
# The DLC Own the Spots ship no description (Skate 2 showed none) and no Reda line. Short lines in
# the voice of Skate 3's own Own the Spot descriptions (ID_CHALLENGE_OTS_*_DESC), from each spot's
# Skate 2 title and its intro flythrough.
DLC_DESCRIPTIONS = {
    'f_1x_41_ots_comm': 'Session the deck by the pool and kill it before anyone tells you to get out.',
    'f_1x_42_ots_comm': 'Hubbas lining the walkway. Pick your line and own it.',
    'f_1x_43_ots_comm': 'Plenty to hit under the canopy. Make the locals take notice.',
    'f_1x_44_ots_comm': 'Rails everywhere you look. Hook up a line and own this spot.',
    'f_1x_45_ots_comm': 'Wedges to hit and ledges to grind. Mix them up to own this spot.',
    'f_1x_01_ots_parkaderoof_dlc': 'The top of the Parkade. Go claim the roof.',
    'f_1x_02_ots_highhubba_dlc': 'The Hubba Hideout. Lock in and throw down something big to own it.',
    'f_1x_03_ots_triplestair_dlc': 'The stairset on the way out. Huck it and own it.',
    'f_1x_04_ots_funkyledge_dlc': 'This ledge has a mind of its own. Lock in and own it.',
    'f_1x_05_ots_embcorner_dlc': 'The Clutch. Show this corner some love to own it.',
    'f_1x_21_ots_sch_front_dlc': 'Right out front of Oliver Elementary. Show the schoolyard how it is done.',
    'f_1x_22_ots_sch_fence_dlc': 'The schoolyard fence. Hit it with style to own this spot.',
    'f_1x_23_ots_sch_lotledge_dlc': 'The ledge out by the lot. Lock in a grind and own it.',
    'f_1x_24_ots_sch_halfpipe_dlc': "Nobody knows why there's a halfpipe at a school. Go big and own it anyway.",
    'f_1x_25_ots_sch_bank_dlc': 'Lunch is over. Hit the bank with some speed and stomp something worth remembering.',
    'f_2x_01_ots_rdfp': "Rob's plaza is wheelchair accessible, and so is your next banger. Own this spot.",
    'f_2x_02_ots_rdfp': 'Ride right up to the edge of this corner and own it.',
    'f_2x_03_ots_rdfp': 'Rails over the vents. Hit them with style to own this spot.',
    'f_2x_04_ots_rdfp': "Bobby D's own streetsnake. Carve it up and own it.",
    'f_2x_05_ots_rdfp': 'Go big and drop a load of tricks on this one to own it.',
}
DLC_DESCRIPTION_DEFAULT = 'Throw down your best and own this spot.'
# Intro cutscenes (skate2_goal_intros.py): merged scene table and ICE database numbered above
# every retail file (Play DLC = 006), Reda's lines registered like Maloof's (aud_bigfiles).
SCENE_NUMBER = 50
SCENE_FILE = f'data/scene/scene_{SCENE_NUMBER:03d}.bin'
ICE_FILE = f'data/scene/ice_{SCENE_NUMBER:03d}.bin'
AUDIO_DIR = 'data/audio/english'
AUDIO_FOLDER = AUDIO_DIR + '/'                         # aud_bigfiles folder, as Maloof's
RESIDENT = f'{PACK}_resident.big'                  # loose in AUDIO_DIR, like dlc_mmc_resident.big
AUDIO_COLLECTION = 'nsv_goals_audio'
# Retail DLC bank layout (Maloof, Danny Way): loose <NAME>.sns streams and a resident archive of their
# .snr headers in data/audio/english/, record flagged DLC so the boot loader (sub_824A47F8) skips it.
# A world's DLC bank loads through its aud_worlddata (sub_824A92D8): resident = folder + resident name
# through the package-aware loader, then sub_824A5A08(..., folder, 1). New San Van borrows Downtown's
# world record, so src/ loads this record the same way when New San Van loads. Log 348: a base-style
# bank (an archive inside this package) crashed: base banks are opened from the disc. Retail slots:
# nis 0, post 1, DLC 4 to 6; 3 is unused.
AUDIO_SLOT = 3
REDA = 40                                             # Skate 2 speaker id of Reda's cutscene lines
EFFECT_SPEAKER = 99                                   # post-produced cutscene lines (effects, pro conversations)
RENUMBER_FROM = 9000                                  # first number for a line renumbered off a Skate 3 one
RESERVED_LINE = 7257                                  # the cutscene speech object special-cases this number
A_AUD_FOLDER = 0x16CEC9E052A8B9BA                     # aud_bigfiles: English archive or DLC folder
A_AUD_FRENCH = 0x08CD09BE8454C028                     # French archive (base banks only)
A_AUD_GERMAN = 0x533AB8B141F52ECB                     # German archive (base banks only)
A_AUD_RESIDENT = 0x12DFB2BDD9356640                   # resident archive of .snr headers
A_AUD_RESIDENT_B = 0x1179AE4EB7022F99                 # resident name again (retail DLC sets all three)
A_AUD_RESIDENT_C = 0xCBDF09A8387553E2
A_AUD_DLC = 0xDAB4F65F7D523075                        # bool, set by every retail DLC record
A_AUD_RESIDENT_BANK = 0x83A22DD9978C45DC              # bool, set by nis/post/DLC (resident banks)
A_AUD_SLOT = 0x3C336B8972F26C0F                       # Int32 slot
# In-game teleport markers (skate2_teleports.py, reports/log268_nsv_teleports.md): Skate 3's base
# 'teleports' challenge group (ChallengeType 45), one child per marker. Each marker's trigger
# volume comes from a Skate 2 online-only hull with one trigger volume, moved to a 3 m box at
# the start; its start and exit locators are unused Skate 2 locator groups (no child records)
# in the packaged Waterfront arena, moved to the points below. Positions are Skate 2 / New San
# Van world coordinates (x, y, z); facing is an (x, z) direction.
TELEPORT_GROUP = 'nsv_teleports'
TELEPORT_ARENA = 'DIST_Waterfr_[0xe727c0a5617e429c].rx2'
# Goals whose start group is only in their own hull take the place of an unused test goal's global locator
# group (it must have child records, as every working goal start does). Skate 2 source -> donor group.
GUARDED_FILM_RADIUS = 60.0   # m from a no-skate zone patrol waypoint to a film's start: the film keeps its guards
LOCATOR_DONORS = {
    'm_6a_01_follow_spillway': 'corex_spotfilm01_challengelocator01',   # Old Town arena; corex films unused
}
A_TELEPORT_TRIGGER = 0xDA9330F647B19DF2               # TeleporterTrigger (tTriggerVolumeInstanceID)
A_TELEPORT_EXIT = 0xE7D448870EC1A6E9                  # TeleportExitLocation (tWorldLocationID array)
# Global data bool (name unknown; 'default' true, the 'teleports' and goal groups false). True makes
# the challenge manager skip a challenge when it registers it (sub_82BCF538: no listeners, no Global
# list) and drops it from challenge lists (sub_82562C78). Skate 3's own Downtown teleport
# (tele_dwtn_to_dwtnskpk: Location, hull, Title, World only) inherits false from 'teleports' and its
# hull loads with Downtown (log 348); markers here inherit the same (round 270 set it true: never
# registered). src/ keeps every package challenge off maps other than New San Van (goals.txt keys).
A_FREESKATE_ACTIVE = 0xFD40E4A31027C984
A_IGNORE_PREREQ = 0x136812614CD4BCC7                 # IgnorePrereqForGlobalStart (bool)
BOOL_TRUE = 0x01000000                                # inline EA::Reflection::Bool: first byte (default's FD40)
# No ship marker (user, log 345): the Poop Deck Pool goal already takes you onto the deck.
TELEPORTS = (
    dict(name='nsv_tp_lighthouse', source_hull='ol_fa_planb_04_accumulation_gr',
         title_english='Lighthouse Lookout', title_skate2=None,
         # The tower across from the lighthouse, NOT the lighthouse (it has stairs). User, log 347
         # Ctrl+Insert capture: skater at (1003.7, -56.5, 880.4) facing +z, "directly above where I am
         # standing, facing the same direction". Collision: ground -57.2, platform top -48.69
         # (underside -48.94) spanning x +-3 m and z -1.5..+4 m, steep roof from about -45.
         # Unused Skate 2 online Hall of Meat groups WITH child records (moved along), like Skate 3's
         # teleport_dwtn_01_toDwtnskpk_locator_01 (::spawn_01); the childless ones never streamed in.
         start_locator='ol_hom_02_wf03_spiresteps_challengelocator', start=(1003.7, -57.15, 880.4),
         start_facing=(0.0, 1.0),
         exit_locator='ol_hom_04_wf03_rockdrop_challengelocator', exit=(1003.7, -48.64, 881.2),
         exit_facing=(0.0, 1.0)),
)
TELEPORT_BOX = (1.5, 3.0)                             # trigger half width, height
# Skate 2's own teleports (round 393), all on the BAM stream: the stadium interior (Skate 2's 'BigEvent' area, z
# about -2000; the Locations menu's 'Stadium' spawns inside it) is part of New San Van's map. Each keeps Skate 2's
# trigger volume, start locator (Location) and exit locator(s) (TeleportExitLocation; the ramp elevators list four:
# Skate 3's own teleports all list one, so which one Skate 3 picks is for the game test). Enter Stadium's trigger
# (00068E1E) is in the world (BAM cell cSim_500_1300): the hull its record names does not exist in Skate 2's data.
# The Training Facility pair (m_08_01): Skate 2's interior is a separate world ('trainingfacility', the enter
# teleport's exit World) installed as its own stream (tools/build_skate2_training_facility.py): the enter
# teleport (trigger at the Old Town door) leads to that stream (to=), the exit teleport runs on it (stream=).
# Their records name the Location on the ARRIVAL side (the enter teleport's inside the facility, the exit's at
# the Old Town door); Skate 3 marks a teleport at its Location (AddLocationIndicator) and streams it in with
# that locator group, so each takes the locator inside its own trigger volume (location=; the build checks that
# every Location lies within TRIGGER_REACH of its trigger volume). Skate 2 names the enter record '_out' and
# the exit record '_in'.
TF_STREAM = 'DIST_TrainingFacility_Online'
S2_TELEPORTS = (
    ('nsv_tp_3b02_stadium_enter', 'c_3b_02_teleport_stadium_out', {}),
    ('nsv_tp_3b01_stadium_exit', 'c_3b_01_teleport_stadium_in', {}),
    ('nsv_tp_3b01_stadium_ramps', 'c_3b_01_teleport_stadium_ramps', {}),
    # Both records name one Skate 2 hull holding both volumes; it ships once (hull=): two copies shared catalog
    # cell 9C04E4AC796106AA, and after a Training Facility visit the stadium exit hull's global cell was asked
    # for as 'd:\ata\content\missions\...' over and over (round 395, log 486).
    ('nsv_tp_0801_tf_enter', 'm_08_01_teleport_trainingfacility_out',
     dict(to=TF_STREAM, location='m_08_01_teleport_trainingfacility_in_locator02', hull='nsv_tp_0801_trainingfacility')),
    # to='BAM': its exits are on New San Van's map; without it they would be read as on its own stream (round 394,
    # log 484: the exit teleport stayed inside the Training Facility stream and dropped the skater into the void).
    ('nsv_tp_0801_tf_exit', 'm_08_01_teleport_trainingfacility_in',
     dict(stream=TF_STREAM, to='BAM', location='m_08_01_teleport_trainingfacility_out_locator02',
          hull='nsv_tp_0801_trainingfacility')),
)
TRIGGER_REACH = 10.0                                  # m from a teleport's Location to its trigger volume
A_EXIT_TITLES = 0x5DD5216D8B5F5B69                   # TeleportExitTitles (challenge_local_data, EA::Reflection::Text[])
# The teleport state graph's popup for a teleport with several exits (wait_for_confirmation: Count > 1 ->
# FrontEnd.ShowGenericAttributePopup('ID_TELEPORT_STADIUM_RAMPS_DESC', TeleportExitTitles)). Skate 3 keeps the
# script but neither the text nor any record with TeleportExitTitles.
EXIT_POPUP_LABEL = 'ID_TELEPORT_STADIUM_RAMPS_DESC'
EXCLUDE = {
    'ots_test01': 'Skate 2 test goal (borrows test_spot_photo01 locators; no world data of its own)',
    'f_1a_25_ots_dlc01_load': 'Skate 2 DLC goal (Community Centre map); its locator and hull are not '
                              'in the base Skate 2 data',
}
# Online props hulls left out: Skate 2 online places them without the world's own movable objects,
# and these two would sit on top of one in New San Van (distances from the installed map's cells).
PROPS_SKIP = {
    'f_1a_09_ots_ur06_curves_props': 'its dumpster is 1.0 m from the world dumpster it stands in for',
    'f_1a_05_ots_pj05_fountain_prop': 'its rail is 1.5 m from a world bench',
}

# Classes
CH, GD, LD = h64('challenges'), h64('challenge_global_data'), h64('challenge_local_data')
OBJ, OG, SG = h64('challenge_objective'), h64('challenge_objectives_group'), h64('challenge_stategraph')
CLASS_NAMES = {CH: 'challenges', GD: 'challenge_global_data', LD: 'challenge_local_data',
               OBJ: 'challenge_objective', OG: 'challenge_objectives_group', SG: 'challenge_stategraph'}
assert GD == 0xA4F35B159D7432B5

# Attributes without a known name (hashes observed in retail records).
A_GLOBAL_REF = 0x24491BF00316AA45      # challenges -> challenge_global_data (RefSpec)
A_LOCAL_REF = 0xD7BB2B160CAF8ED6       # challenges -> challenge_local_data (tVaultedRefSpec)
A_CONTENT_ID = 0x8C5669E5A6864831      # challenges group root: DLC content id (UInt64)
A_REWARD = 0x2E4824C81FDAE87C          # global: reward amount (UInt32, = own-it reward)
A_OWN_REWARD = 0x67699C4B88712759      # global: own-it reward (tObservatoryProgressionReward)
A_KILL_REWARD = 0x047ED7FFBB024AB8     # global: killed-it reward (4x own-it in retail)
A_KILL_GROUP = 0x3677267F3AECF0C8      # global: killed-it objectives group (higher score)
A_OWN_GROUP = 0xBE84E2494E2FC3AA       # global: own-it objectives group
A_HULLS = 0x876BF0819AA58858           # global: required challenge hulls (mission collections)
A_SCORE_VOLUME = 0x39BFD2E87C39C3CE    # local: scoring volume (= OTSScoringBoundary in Skate 3)
A_FLOAT_8022 = 0x8022BA64CB8E431D      # Skate 2 challenges / Skate 3 global data float (10 by default)
A_LOCAL_9DDC = 0x9DDC567540219ACC      # local main bool; Maloof keeps it on its OTS type group
A_LOCAL_C961 = 0xC961A236FC566532      # local main text (team indication message)
A_LOCAL_5A37 = 0x5A3736171601C40C      # local main killed-it effect
A_ACTIVATION = 0xD7332063BE5CC0EB      # objective trigger activation mode
A_OBJ_DEF = 0xE13D9C326E4D98D5         # objective: tObjectiveDefinition (+0 Lua condition text)

# Fixed sizes of non-array data blobs (each checked against its retail span in Source.entry_value).
TYPE_SIZE = {
    'Attrib::RefSpec': 24, 'AttribSysUtils::tVaultedRefSpec': 32, 'EA::Reflection::UInt64': 8,
    'Sk8::Challenge::tTriggerVolumeInstanceID': 16, 'Observatory::tObservatoryProgressionReward': 16,
    'Observatory::tObservatoryProgressionRewardReturns': 24, 'Sk8::Challenge::tChallengeIconDefinition': 24,
    'Sk8::Challenge::tObjectiveDefinition': 20, 'Sk8::Challenge::tObjectiveTriggers': 20,
    'LuaState::tCompiledLua': 12, 'Sk8::Challenge::tHighlightDefinition': 144,
    'Sk8::tNISPlaybackDefinition': 64, 'Sk8::Challenge::tKilledItEffect': 16, 'Math::Vector3': 16,
    'Sk8::Challenge::tObjectiveFlow': 8, 'Sk8::Challenge::tSpeechInfo': 8,
}
CLASS_REFSPEC_TYPES = ('world', 'map_category', 'livingworld_categorygroups', 'progression_group',
                       'fe_map_icons', 'progression_stategraph', 'progression_state', 'progression_handler')
TYPE_LIST = list(TYPE_SIZE) + [f'Attrib::Gen::ClassRefSpec_{c}' for c in CLASS_REFSPEC_TYPES] + [
    'EA::Reflection::Text', 'EA::Reflection::Bool', 'EA::Reflection::Int32', 'EA::Reflection::UInt32',
    'EA::Reflection::Float', 'EA::Reflection::UInt8', 'EA::Reflection::Int16', 'Sk8::Audio::eSk8Characters',
    'Sk8::Challenge::tLocationID', 'Sk8::Challenge::tRequiredChallengeHull', 'Sk8::Challenge::tVisualEditorData',
    'Sk8::Challenge::tChallengePresentationEvent', 'Sk8::Challenge::tDMOResetInfo', 'Sk8::FE::tFEScreenShot',
    'Sk8::Challenge::tCompetitorInfo', 'Sk8::Challenge::tGlobalSpawnCharacterInfo',
    'Sk8::Challenge::eChallengeTypes', 'Sk8::HUD::eHUDComponent']
T = {name: h64(name) for name in TYPE_LIST}
TYPE_NAMES = {k: v for v, k in T.items()}
# Unnamed race course types (sizes the same in every Skate 3 race vault; skate2_race_goals.COURSE_DEFAULTS):
# challenge_race_heats AIPaths = 200 path-name pointers + mode word (1 = no filter) + word; gates RibbonInstance =
# two {class, collection, cache} references.
TYPE_SIZE.update({'#9467f48a66d76556': 808, '#4044cbb651821f93': 48})


def align(n, a):
    return (n + a - 1) & ~(a - 1)


# ---- archives ----------------------------------------------------------------------
def read_archive(path, want=lambda name: True):
    """Decoded payloads of a BIG4 or retail-family EB3 archive, by path."""
    with Path(path).open('rb') as f, mmap.mmap(f.fileno(), 0, access=mmap.ACCESS_READ) as raw:
        if raw[:4] == b'EB\0\3' and struct.unpack_from('>I', raw, 8)[0] == 0x00500600:
            return read_dlc_archive(bytes(raw), want)
        return {e.name: decode_archive_payload(bytes(raw[e.offset:e.offset + e.size]))
                for e in entries(raw) if want(e.name)}


def read_archive_raw(path, want):
    """Undecoded payloads of a BIG4 archive (for entries decode_archive_payload cannot read)."""
    with Path(path).open('rb') as f, mmap.mmap(f.fileno(), 0, access=mmap.ACCESS_READ) as raw:
        return {e.name: bytes(raw[e.offset:e.offset + e.size]) for e in entries(raw) if want(e.name)}


def read_dlc_archive(data, want=lambda name: True):
    """Strict reader for the DLC EB3 family 0x00500600 written by build_nsv_dlc.eb3_archive.

    Every entry's name and hash order are checked; only wanted payloads are decoded.
    """
    magic, count, family, names_at, names_size, meta, _, total, _ = struct.unpack_from('>4s8I', data, 0)
    if magic != b'EB\0\3' or family != 0x00500600 or total != len(data):
        raise ValueError('not a DLC EB3 archive')
    width, dwidth, ndirs = meta >> 24, (meta >> 16) & 255, meta & 0xFFFF
    dirs_at = align(names_at + count * width, 16)
    dirs = [data[dirs_at + i * dwidth:dirs_at + (i + 1) * dwidth].split(b'\0', 1)[0].decode('ascii')
            for i in range(ndirs)]
    out, previous = {}, -1
    for i in range(count):
        block, stored, size, hashed = struct.unpack_from('>4I', data, 48 + 16 * i)
        slot = data[names_at + i * width:names_at + (i + 1) * width]
        name = dirs[struct.unpack_from('>H', slot)[0]] + '/' + slot[2:].split(b'\0', 1)[0].decode('ascii')
        if hashed != dlc.path_hash(name) or hashed <= previous:
            raise ValueError(f'DLC archive hash mismatch: {name}')
        previous = hashed
        if want(name):
            payload = data[block << 6:(block << 6) + (stored or size)]
            out[name] = intros.decode_payload(payload) if stored else payload
    return out


# ---- RW4 locators and trigger volumes -------------------------------------------------
def _cstr(data, at):
    return data[at:data.index(b'\0', at)].decode('latin1')


def eb0009_locators(arena):
    """LOCATIONDESCDATA groups and records: [(kind, name, parent, 16 floats)]."""
    out = []
    for ent in dictionary(arena):
        if ent['kind'] != 0xEB0009:
            continue
        o = ent['pointer']
        groups, records = struct.unpack_from('>II', arena, o)
        g0 = o + 0x20
        r0 = g0 + groups * 0x80
        for i in range(groups):
            g = g0 + i * 0x80
            out.append(('G', _cstr(arena, o + struct.unpack_from('>I', arena, g + 0x68)[0]),
                        _cstr(arena, o + struct.unpack_from('>I', arena, g + 0x6C)[0]),
                        struct.unpack_from('>16f', arena, g)))
        for i in range(records):
            r = r0 + i * 0x70
            out.append(('R', _cstr(arena, o + struct.unpack_from('>I', arena, r + 0x60)[0]),
                        _cstr(arena, o + struct.unpack_from('>I', arena, r + 0x64)[0]),
                        struct.unpack_from('>16f', arena, r)))
    return out


def spawn_points(locs):
    """Where Skate 3's location teleport (sub_828646E0, matrix by name hash) puts the skater for each locator
    group of eb0009_locators: the group's first record ('<group>::<spawn>'), else the group itself. Log 490: the
    Challenge Map teleports landed on Alphabet S.K.A.T.E.'s spawnpoint01 (2.2 m from its group), Waterfront
    S.K.A.T.E.'s spawn_1 and Rob's rdfp_04 spawn01; Library S.K.A.T.E.'s group has no record and was used as is."""
    first = {}
    for k, n, _, m in locs:
        if k == 'R' and '::' in n:
            first.setdefault(n.split('::', 1)[0], [float(v) for v in m])
    out = {}
    for k, n, _, m in locs:
        if k == 'G':
            out.setdefault(n, first.get(n, [float(v) for v in m]))
    return out


def eb0019_volumes(arena):
    """Trigger volume instance ids (magic 0x46DB86E5, 0xF0-byte volumes from +0x10)."""
    out = []
    for ent in dictionary(arena):
        if ent['kind'] != 0xEB0019:
            continue
        o = ent['pointer']
        magic, _, count = struct.unpack_from('>III', arena, o)
        if magic != 0x46DB86E5:
            raise ValueError('unexpected trigger volume magic')
        out += [struct.unpack_from('>Q', arena, o + 0x10 + 0xF0 * i + 0xC8)[0] for i in range(count)]
    return out


def cell_contents(xsf):
    locators, volumes = [], []
    for _, _, (arena, _) in assets(xsf):
        locators += eb0009_locators(arena)
        volumes += eb0019_volumes(arena)
    return locators, volumes


def loc_xml(groups, empty_category):
    """XML LocationTable as retail DLC packages ship it next to their arenas (groups, sorted)."""
    category = '<Category />' if empty_category else '<Category></Category>'
    lines = ['<LocationTable>']
    for _, name, _, m in sorted(groups, key=lambda g: g[1]):
        lines += ['    <Location>', f'        <Name>{name}</Name>', f'        {category}',
                  '        <Transform>' + ', '.join(f'{x:f}' for x in m) + '</Transform>', '    </Location>']
    lines.append('</LocationTable>')
    return ('\r\n'.join(lines) + '\r\n').encode('ascii')


# ---- source vaults ------------------------------------------------------------------
@dataclass
class Blob:
    raw: bytes
    ptrs: list = field(default_factory=list)       # [(offset, string)]


@dataclass
class Rec:
    cls: str
    coll: str
    parent: int
    entries: list                                   # [(key, type key, flags, ('int'|'str'|'blob', value))]
    layout: Blob | None = None
    layout_types: list = field(default_factory=list)
    source: str = ''


class Source:
    def __init__(self, vlt, binf, label):
        self.v, self.bin, self.label = VaultReader(vlt, binf), binf, label
        self.stre = struct.unpack_from('>I', binf, 4)[0]
        self.records = {(r.cls, r.collection): r for r in self.v.records()}
        bounds = {len(binf)}
        for r in self.records.values():
            if r.layout is not None:
                bounds.add(r.layout)
            bounds.update(e.target for e in r.entries if e.target is not None)
        bounds.update(t for t in self.v.pointers.values() if t >= self.stre)
        self.bounds = sorted(bounds)
        self.bin_ptrs = sorted((o, t) for (space, o), t in self.v.pointers.items() if space == 'bin')
        self.ptr_offsets = [o for o, _ in self.bin_ptrs]

    def record(self, cls, coll):
        key = (cls if isinstance(cls, int) else h64(cls), coll if isinstance(coll, int) else h64(coll))
        if key not in self.records:
            raise KeyError(f'{self.label}: missing {cls}/{coll}')
        return self.records[key]

    def string(self, at):
        return _cstr(self.bin, at)

    def entry_string(self, e):
        return self.string(e.target)

    def span(self, at):
        return self.bounds[bisect.bisect_right(self.bounds, at)] - at

    def blob(self, at, size):
        raw = bytearray(self.bin[at:at + size])
        ptrs = []
        lo = bisect.bisect_left(self.ptr_offsets, at)
        hi = bisect.bisect_left(self.ptr_offsets, at + size)
        for off, target in self.bin_ptrs[lo:hi]:
            if target >= self.stre:
                raise ValueError(f'{self.label}: data pointer at {off:#x} needs an explicit schema')
            ptrs.append((off - at, self.string(target)))
            raw[off - at:off - at + 4] = bytes(4)
        return Blob(bytes(raw), ptrs)

    def entry_value(self, e):
        tname = TYPE_NAMES.get(e.type, f'#{e.type:016x}')
        if e.target is None:
            return ('int', e.value)
        if e.flags & 0x4000:                        # inline char*
            if e.target >= self.stre:
                raise ValueError(f'{self.label}: inline {tname} points at data')
            return ('str', self.string(e.target))
        if e.flags & 0x0200:                        # array: u16 count, capacity, element size
            n, cap, size = struct.unpack_from('>HHH', self.bin, e.target)
            length = 8 + max(n, cap) * size
        elif tname in TYPE_SIZE:
            length = TYPE_SIZE[tname]
        elif tname.startswith('Attrib::Gen::ClassRefSpec_'):
            length = 16
        else:
            raise ValueError(f'{self.label}: no size for data type {tname}')
        if length > self.span(e.target):
            raise ValueError(f'{self.label}: {tname} blob exceeds its retail span')
        return ('blob', self.blob(e.target, length))

    def clone(self, cls, coll, new_coll, parent, set_=None, drop=(), add=()):
        """Copy a record; set_ {key: value} replaces values, add [(key, type, flags, value)] appends."""
        r = self.record(cls, coll)
        set_ = dict(set_ or {})
        layout_types = []
        if r.layout is not None:
            # Only challenge_local_data has fixed fields here: one eSk8Characters (types[0]).
            if r.cls != LD or r.types[0] != T['Sk8::Audio::eSk8Characters']:
                raise ValueError(f'{self.label}: unexpected fixed layout on {cls}/{coll}')
            layout_types = [r.types[0]]
        out = []
        for e in r.entries:
            if e.key in drop:
                continue
            value = set_.pop(e.key) if e.key in set_ else self.entry_value(e)
            out.append((e.key, e.type, e.flags, value))
        if set_:
            raise KeyError(f'{self.label}: {cls}/{coll} lacks attributes {[hex(k) for k in set_]}')
        # An added attribute the record already has would be a second entry under the same key, read after the
        # first (round 394: the S.K.A.T.E. games' RequiredChallengeHull): set_ replaces, add only adds new keys.
        present = {key for key, *_ in out}
        if clash := [hex(a[0]) for a in add if a[0] in present]:
            raise KeyError(f'{self.label}: {cls}/{coll} already has added attributes {clash}; use set_')
        out += list(add)
        layout = None
        if r.layout is not None:
            layout = self.blob(r.layout, min(8, self.span(r.layout)))
        name = cls if isinstance(cls, str) else CLASS_NAMES[cls]
        return Rec(name, new_coll, parent, out, layout, layout_types, f'{self.label}:{name}/{coll}')


class VaultChain:
    """A Skate 2 DLC package's vault in front of the base ChallengeCore (round 393: the DLC contests). The DLC's
    groups inherit from base groups (dlc_contest_besttrick_skate1_classic <- contest_besttrick), so records
    resolve in the DLC first, then the base; an entry's value and strings come from the vault holding it."""

    def __init__(self, top, base):
        self.top, self.base, self.label = top, base, top.label
        self.records = {**base.records, **top.records}
        self._owner = {id(e): v for v in (base, top) for r in v.records.values() for e in r.entries}

    def owner(self, e):
        return self._owner[id(e)]

    def entry_value(self, e):
        return self.owner(e).entry_value(e)

    def entry_string(self, e):
        return self.owner(e).string(e.target)


def vault_pair(files, stem, label):
    return Source(files[f'{stem}.vlt'], files[f'{stem}.bin'], label)


# ---- value builders ---------------------------------------------------------------------
def v_str(text):
    return ('str', text)


def v_int(value):
    return ('int', value)


def v_float(bits):
    return ('int', bits)


def refspec(cls, coll):
    return ('blob', Blob(struct.pack('>QQQ', h64(cls), h64(coll), 0)))


def refspec_array(pairs):
    raw = struct.pack('>HHHH', len(pairs), len(pairs), 24, 0)
    raw += b''.join(struct.pack('>QQQ', h64(c), h64(n), 0) for c, n in pairs)
    return ('blob', Blob(raw))


def vaulted(cls, coll):
    path = f'{cls}\\{coll}.vlt'
    return ('blob', Blob(struct.pack('>QQQ', h64(cls), h64(coll), 0) + bytes(8), [(24, path)]))


def trigger(volume_id, debug):
    return ('blob', Blob(bytes(8) + struct.pack('>Q', volume_id), [(0, debug)]))


def reward(amount):
    return ('blob', Blob(struct.pack('>IIII', 0, amount, 0, 0)))


def hull_array(names):
    raw = struct.pack('>HHHH', len(names), len(names), 4, 0) + bytes(4 * len(names))
    return ('blob', Blob(raw, [(8 + 4 * i, n) for i, n in enumerate(names)]))


def world_ref(key):
    return ('blob', Blob(struct.pack('>QQ', key, 0)))


VI_KIND_AT = 32, 72   # element RefSpecs: type (class 3297556BECB605E2) at +32, colour (F0DB8767D611AF94) at +56
VI_TYPE_CLASS = bytes.fromhex('3297556BECB605E2')     # visual indicator type records ('arrow_small' ...)
VI_COLOUR_CLASS = bytes.fromhex('F0DB8767D611AF94')   # visual indicator colour records ('default', 'orange' ...)


def indicator_kinds(vault, entry):
    """{locator name: the element's type / colour RefSpecs (+32..+72)} of a Skate 2 VisualIndicators entry, where
    both are set. Round 440 (user, TEST 439: BLAOW's pool arrows clip through the surface and point nowhere
    clear; Hold the Line's orange arrows differ from Skate 3's blue ones; some goals show Skate 3 arrows): each
    marker keeps the type and colour of the Skate 2 record that names it (BLAOW's four pool markers: an orange
    ground marker type; Hold the Line's: orange arrow_small), where the parts, Own the Spot goals, photos and
    S.K.A.T.E. games took the Skate 3 template's arrow. Every type and colour Skate 2 uses is a skatercollections
    record in Skate 3. Per record: 41 locator names carry different kinds in different Skate 2 records."""
    lo, hi = VI_KIND_AT
    out = {}
    if entry is None or entry.target is None:
        return out
    for i in range(struct.unpack_from('>H', vault.bin, entry.target)[0]):
        at = entry.target + 8 + 80 * i
        name_at = vault.v.pointers.get(('bin', at + 24))
        name = vault.string(name_at) if name_at is not None else ''
        if not name:
            continue
        kind = bytearray(vault.bin[at + lo:at + hi])
        if not (kind[:8] == VI_TYPE_CLASS and any(kind[8:16])):
            kind[:24] = bytes(24)                # no type: the template's (visual_indicators keeps it)
        if not (kind[24:32] == VI_COLOUR_CLASS and any(kind[32:40])) or kind[32:40] == VI_SKATE2_DEFAULT:
            kind[24:40] = VI_COLOUR_CLASS + VI_SKATE3_FOR_DEFAULT
        out[name] = bytes(kind)
    return out


# Round 441 (user, TEST 440: BLAOW's markers orange as in Skate 2, but the film parts' main / scoring arrows and
# Still Flaring It's drop-ins are still Skate 3's blue arrow). Those are Skate 2 'arrow' elements in colour
# 'default' (Still Flaring It's three challenge markers; elements with no colour take 'default' too). The colour
# records share their names, not their looks: Skate 2's 'default' draws on visual_indicator_background (the one
# background every Skate 2 colour inherits), Skate 3's 'default' names visual_indicator_bg_blue, the blue marker,
# and each Skate 3 colour its own bg_<colour>. So Skate 2's default (and unset) colour becomes Skate 3's 'orange'
# (bg_orange), the record BLAOW's chevrons use; named colours keep their record.
VI_SKATE2_DEFAULT = struct.pack('>Q', h64('default'))
VI_SKATE3_FOR_DEFAULT = struct.pack('>Q', h64('orange'))


def skate2_marker_colours(raw):
    """A Skate 2 VisualIndicators array copied whole (race local data, contest rounds), with each typed element's
    'default' (or unset) colour as Skate 3's 'orange' (see VI_SKATE2_DEFAULT); elements with no type stay as they
    are. Same layout in both games: count, count, stride 0x50; per element +40 type, +56 / +64 colour RefSpec."""
    b = bytearray(raw)
    count, _, stride = struct.unpack_from('>HHH', b, 0)
    if count and stride != 0x50:
        raise ValueError(f'visual indicators stride {stride:#x}')
    for i in range(count):
        at = 8 + 80 * i
        colour = bytes(b[at + 64:at + 72])
        if any(b[at + 40:at + 48]) and (colour == VI_SKATE2_DEFAULT or not any(colour)):
            b[at + 56:at + 72] = VI_COLOUR_CLASS + VI_SKATE3_FOR_DEFAULT
    return bytes(b)


def visual_indicators(template, names, kinds=None):
    """Skate 3 indicator elements (the template's type and colour, or kinds[name]: the Skate 2 element's
    type / colour RefSpecs, bytes +32..+72; the same records in both games) at each Skate 2 locator."""
    head, elem = template.raw[:8], template.raw[8:88]
    elem_ptrs = [(o - 8, s) for o, s in template.ptrs if 8 <= o < 88]
    if struct.unpack_from('>HHH', head) [2] != 0x50 or [o for o, _ in elem_ptrs] != [8, 24]:
        raise ValueError('unexpected visual indicator template')
    lo, hi = VI_KIND_AT

    def kind(n):
        k = kinds[n] if kinds and n in kinds else bytes(24) + elem[lo + 24:hi]
        if k[32:40] == VI_SKATE2_DEFAULT:            # a Skate 2 marker in the template's default colour
            k = k[:24] + VI_COLOUR_CLASS + VI_SKATE3_FOR_DEFAULT
        return (k[:24] if any(k[:24]) else elem[lo:lo + 24]) + k[24:]

    raw = struct.pack('>HHHH', len(names), len(names), 0x50, 0) + b''.join(
        elem[:lo] + kind(n) + elem[hi:] for n in names)
    ptrs = []
    for i, name in enumerate(names):
        ptrs += [(8 + 80 * i + 8, elem_ptrs[0][1]), (8 + 80 * i + 24, name)]
    return ('blob', Blob(raw, ptrs))


def intro_event(template, scene):
    """Skate 3 ots_dwtn_01 intro event {5, 'ots_dwtn_01_intro', ''} naming another scene."""
    if template.raw != struct.pack('>HHHH4I', 1, 1, 16, 0, 5, 0, 0, 0) or \
            [o for o, _ in template.ptrs] != [12, 16] or template.ptrs[1][1] != '':
        raise ValueError('unexpected intro presentation event template')
    return ('blob', Blob(template.raw, [(12, scene), (16, '')]))


# Presentation events (IntroPresentationEvents and the other *PresentationEvents lists). Skate 2 stores each
# as 12 bytes {type, string, string}, Skate 3 as 16 {type, string, string, 0}; both games' presentation
# players add a list's events to one group in order and play them in turn (contest_shared: AddPresentationEvent
# per event, then StartPresentation). The types the port carries mean the same in both games (Skate 3's
# hom_indu_01 intro: {5 'HOM_indu_01_sp'}, {4 '5'}, {20 '', 'ID_CHALLENGE_HOM_INDU_01_TIP_01'}; Skate 2's
# m_2a_01: {5 '09_Shut_Down_of_SanVan'}, {4 '0.5'}, {5 'photo_in_m_2a_01_security_jerks'}).
EVENT_WAIT, EVENT_SCENE, EVENT_TIP = 4, 5, 20      # wait <seconds>; play scene <name>; show tip <icon>, <label>
# Type 21 takes no strings in either game (Skate 2: 105 events, first in m_1a_01_goto_slappys_ollie's {21}, {4 '1'},
# {19 '3.5' 'highlight_generic_left'}; Skate 3: 142, otl_indu_03_list_01). The two enums agree through 23: 19
# {'3', 'highlight_generic_front'}, 20 {'', tip label} and 23 {completion label} carry the same strings in both
# (Skate 3's goto_ind_01 shows Skate 2's 'ID_CHALLENGE_M_2C_05_GOTO_FIND_POOL_COMPLETE' with 23); they part
# from 31 on (Skate 2's 33 {'permission_pool_gate', 'Open'} is Skate 3's 31 {'unlock_ind_01', 'Unlocked'}).
# Round 393: the Maloof Pro Vert's second round starts with one.
EVENT_NO_ARGS_21 = 21
PORTED_EVENTS = (EVENT_WAIT, EVENT_SCENE, EVENT_TIP, EVENT_NO_ARGS_21)


def presentation_events(blob, what=''):
    """[(type, first string, second string)] of a Skate 2 presentation event list (None: no list). Raises on
    an event type the port does not carry, so no event is ever dropped unseen."""
    if blob is None:
        return None
    count, _, size = struct.unpack_from('>HHH', blob.raw)
    if count and size != 12:
        raise ValueError(f'{what}: Skate 2 presentation events of {size} bytes')
    ptrs = dict(blob.ptrs)
    out = []
    for i in range(count):
        at = 8 + 12 * i
        kind = struct.unpack_from('>I', blob.raw, at)[0]
        if kind not in PORTED_EVENTS:
            raise ValueError(f'{what}: presentation event type {kind} is not ported')
        out.append((kind, ptrs.get(at + 4, ''), ptrs.get(at + 8, '')))
    return out


def events_blob(events):
    """Skate 3's 16-byte presentation event list holding events [(type, string, string)]."""
    raw = struct.pack('>HHHH', len(events), len(events), 16, 0) + b''.join(
        struct.pack('>4I', kind, 0, 0, 0) for kind, _, _ in events)
    ptrs = []
    for i, (_, first, second) in enumerate(events):
        ptrs += [(8 + 16 * i + 4, first), (8 + 16 * i + 8, second)]
    return ('blob', Blob(raw, ptrs))


def event_scenes(events):
    """The scenes an event list plays, in order."""
    return [first for kind, first, _ in events or () if kind == EVENT_SCENE]


def audio_record(collections):
    """aud_bigfiles record for the package's cutscene lines, shaped like Maloof's DLC record.

    Cloned from Skate 3's own 'nis' bank (skatercollections) with Maloof's attributes: folder,
    the resident name three times, the DLC flag, the resident-bank flag and a free slot.
    """
    nis = collections.record('aud_bigfiles', 'nis')
    by_key = {e.key: e for e in nis.entries}
    if A_AUD_DLC in by_key or A_AUD_RESIDENT_BANK not in by_key or A_AUD_RESIDENT not in by_key:
        raise ValueError("Skate 3's nis bank record changed shape")
    name, flag = by_key[A_AUD_RESIDENT], by_key[A_AUD_RESIDENT_BANK]
    return collections.clone('aud_bigfiles', 'nis', AUDIO_COLLECTION, h64('default'), set_={
        A_AUD_FOLDER: v_str(AUDIO_FOLDER), A_AUD_RESIDENT: v_str(RESIDENT), A_AUD_SLOT: v_int(AUDIO_SLOT)},
        drop={A_AUD_FRENCH, A_AUD_GERMAN},
        add=[(A_AUD_RESIDENT_B, name.type, name.flags, v_str(RESIDENT)),
             (A_AUD_RESIDENT_C, name.type, name.flags, v_str(RESIDENT)),
             (A_AUD_DLC, flag.type, flag.flags, collections.entry_value(flag))])


def skate2_dmo_files(source):
    """Skate 2's movable-object set (worldmisc.big data/content/world/dmo/DMO), unchanged: [(path, bytes)]."""
    out = []
    with (Path(source) / 'content' / 'worldmisc.big').open('rb') as f, \
            mmap.mmap(f.fileno(), 0, access=mmap.ACCESS_READ) as data:
        for e in big_entries(data, skip_wildcards=True):
            name = e.name.replace('\\', '/')
            if name.startswith(DMO_SET_PREFIX):
                out.append((name, decode_archive_payload(bytes(data[e.offset:e.offset + e.size]))))
    need = {'cPres_Global.xsf'} | {f'{DMO_SET}_{s}.{x}' for s in ('Pres', 'Sim', 'Tex')
                                   for x in ('xmm', 'xsm', 'xss', 'xst')}
    if {n[len(DMO_SET_PREFIX):] for n, _ in out} != need:
        raise ValueError(f"worldmisc.big: Skate 2's {DMO_SET_PREFIX} set changed: {sorted(n for n, _ in out)}")
    return sorted(out)


def dmo_records(collections):
    """The dmo_banks record naming Skate 2's set and the world record whose DMOBanks lists DMO_Global (the
    template's own reference, copied from its record) and that set (both in the framework vault, like the audio
    record; the world record is read for its banks only, never loaded)."""
    bank = collections.clone('dmo_banks', 'downtown', DMO_BANK, h64('default_skate3'),
                             set_={A_DMO_BANK_NAME: v_str(DMO_SET)})
    keep = {h64('Name'), A_DMO_BANKS}
    kind, template = collections.entry_value(
        next(e for e in collections.record('world', WORLD).entries if e.key == A_DMO_BANKS))
    count, capacity, size, _ = struct.unpack_from('>HHHH', template.raw)
    refs = [template.raw[8 + i * 24:8 + (i + 1) * 24] for i in range(count)]
    names = {collections.entry_value(next(e for e in collections.record(h64('dmo_banks'), coll).entries
                                          if e.key == A_DMO_BANK_NAME))[1]: ref
             for ref in refs for cls, coll in [struct.unpack_from('>QQ', ref)] if cls == h64('dmo_banks')}
    if kind != 'blob' or template.ptrs or size != 24 or capacity != count or 'DMO_Global' not in names:
        raise ValueError(f"Skate 3's {WORLD} DMOBanks changed shape: {sorted(names)}")
    ours = struct.pack('>QQQ', h64('dmo_banks'), h64(DMO_BANK), 0)
    banks = struct.pack('>HHHH', 2, 2, 24, 0) + names['DMO_Global'] + ours
    world = collections.clone('world', WORLD, DMO_WORLD, h64('default_skate3'),
                              set_={h64('Name'): v_str(DMO_WORLD), A_DMO_BANKS: ('blob', Blob(banks, []))},
                              drop={e.key for e in collections.record('world', WORLD).entries} - keep)
    return [bank, world]


# ---- Skate 2 goals ----------------------------------------------------------------------
@dataclass
class Goal:
    source: str
    name: str
    hull_source: str
    title_label: str
    nis_number: int
    own: int
    kill: int
    float_8022: int | None
    location: str
    trigger: tuple
    scoring: tuple
    indicators: list
    spot_volumes: list
    stream_source: str = ''
    indicator_kinds: dict = field(default_factory=dict)  # {locator: Skate 2 type / colour} (indicator_kinds)
    twins: list = field(default_factory=list)
    locator_file: str = ''
    notes: list = field(default_factory=list)
    intro: str = ''                                 # Skate 2 intro scene (IntroPresentationEvents)
    props_sources: list = field(default_factory=list)   # Skate 2 props hulls of the online twin
    objective_lua: str = ''                         # Skate 2 objective _0 condition, IDs as strings
    objective_volumes: list = field(default_factory=list)  # volume IDs that condition names
    stream: str = 'BAM'                             # Skate 2 world stream the goal belongs to
    dlc: str = ''                                   # DLC package archive ('' = base Skate 2)
    missions: dict = field(default=None, repr=False)   # mission hull files of the goal's source

    @property
    def props(self):
        """Packaged props hull names (<= 30 characters): nsv_otsp_<number>[b...]."""
        number = self.name.split('_')[2]
        return [f'nsv_otsp_{number}' + ('' if i == 0 else chr(ord('a') + i)) for i in range(len(self.props_sources))]

    @property
    def title(self):
        return f'ID_CHALLENGE_{self.name.upper()}_TITLE'

    @property
    def desc(self):
        return f'ID_CHALLENGE_{self.name.upper()}_DESC'

    @property
    def rewards(self):
        own = 1875 if self.kill <= 1100 else 2500 if self.kill <= 1600 else 3125
        return own, own * 4


def goal_name(source):
    """nsv_ots_<number>_<spot>: f_1a_14_ots_sh05_claustrophobia -> nsv_ots_14_sh05_claustrophobia.

    The name is also the goal's mission hull folder. Hull names stay within 30 characters:
    Skate 2's own mission folders are cut at 30 (ol_fa_dtw_04_accumulation_peac) and Skate 3's
    longest is 29, so the full Skate 2 name (up to 39 characters with the prefix) is not used.
    """
    parts = source.split('_')
    if parts[0] == 'f' and parts[1] in ('1x', '2x') and parts[3] == 'ots':
        # DLC: f_1x_41_ots_comm -> nsv_ots_1x41_comm, f_1x_23_ots_sch_lotledge_dlc -> nsv_ots_1x23_sch_lotledge.
        tail = parts[4:-1] if parts[-1].lower() == 'dlc' else parts[4:]
        name = PREFIX + parts[1] + parts[2] + ''.join('_' + p for p in tail)
        if len(name) > HULL_NAME_MAX:
            raise ValueError(f'{name}: longer than {HULL_NAME_MAX} characters')
        return name
    if parts[:2] != ['f', '1a'] or parts[3] != 'ots':
        raise ValueError(f'unexpected Skate 2 Own the Spot name {source}')
    name = PREFIX + '_'.join(parts[2:3] + parts[4:-1 if parts[-1] == 'sp' else None])
    if len(name) > HULL_NAME_MAX:
        raise ValueError(f'{name}: longer than {HULL_NAME_MAX} characters')
    return name


def s2_goals(s2, missions, misc, group_name=S2_GROUP, online_group=S2_ONLINE_GROUP, dlc=''):
    """Every Skate 2 single-player Own the Spot goal and its world data, resolved.

    dlc: a DLC package (its vault s2, mission hulls, group names). Its Parkade and School goals have
    no hull (their volumes are in the DLC world stream) and no DLC goal ships stream/boundary XML:
    both are left empty here and supplied by build_package."""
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

    def attr(cls, coll, key, inherit=True):
        for r in chain(cls, coll):
            for e in r.entries:
                if e.key == key:
                    return e
            if not inherit:
                return None
        return None

    def volume(e):
        debug = s2.v.pointers.get(('bin', e.target))
        return (struct.unpack_from('>Q', s2.bin, e.target + 8)[0], s2.string(debug) if debug is not None else '')

    def string_array(e, stride, offset):
        n = struct.unpack_from('>H', s2.bin, e.target)[0]
        out = []
        for i in range(n):
            t = s2.v.pointers.get(('bin', e.target + 8 + stride * i + offset))
            out.append(s2.string(t) if t is not None else '')
        return out

    group = h64(group_name)
    online_by_volume = {}
    online_hulls = {}
    for (cls, coll), r in s2.records.items():
        if cls != CH or not any(p.collection == h64(online_group) for p in chain(CH, r.parent)):
            continue
        for key in (h64('OTSScoringBoundary'), h64('ScoringBoundary'), h64('OTSTriggerBoundary')):
            e = attr(CH, coll, key, inherit=False)
            if e is not None:
                online_by_volume.setdefault(volume(e)[0], []).append(names[(CH, coll)])
        e = attr(CH, coll, A_HULLS)
        online_hulls[names[(CH, coll)]] = string_array(e, 4, 0) if e else []
    hulls_present = {n.split('/')[3] for n in missions}
    goals, excluded = [], {}
    for (cls, coll), r in sorted(s2.records.items(), key=lambda kv: names.get(kv[0], '')):
        if cls != CH or r.parent != group:
            continue
        source = names[(cls, coll)]
        if source in EXCLUDE:
            excluded[source] = EXCLUDE[source]
            continue
        trig = volume(attr(CH, coll, h64('OTSTriggerBoundary')))
        score = volume(attr(CH, coll, h64('OTSScoringBoundary')))
        hull_entry = attr(CH, coll, A_HULLS)
        hulls = sorted(set(string_array(hull_entry, 4, 0))) if hull_entry else []
        # Hull-less Skate 2 goals use the mission collection named after the goal.
        candidates = hulls or [source[:-3] if source.endswith('_sp') else source]
        if dlc and not hulls and candidates[0] not in hulls_present:
            candidates = ['']                       # volumes live in the DLC world stream
        elif len(candidates) != 1 or candidates[0] not in hulls_present:
            raise ValueError(f'{source}: unresolved mission hull {candidates}')
        location = s2.string(attr(GD, coll, h64('Location')).target)
        vis = attr(CH, coll, h64('VisualIndicators'))
        spot = attr(LD, coll, 0x0A67561520C85C04, inherit=False)
        float_8022 = attr(CH, coll, A_FLOAT_8022, inherit=False)
        title = s2.string(attr(CH, coll, h64('Title')).target)
        number = int(source.split('_')[2])
        goal = Goal(source=source, name=goal_name(source),
                    hull_source=candidates[0], title_label=title, nis_number=number,
                    own=attr(CH, coll, h64('PointRequirement')).value,
                    kill=attr(CH, coll, h64('KilledItScore')).value,
                    float_8022=float_8022.value if float_8022 else None, location=location,
                    trigger=trig, scoring=score,
                    indicators=[n for n in (string_array(vis, 80, 24) if vis else []) if n],
                    spot_volumes=[struct.unpack_from('>Q', s2.bin, spot.target + 8 + 16 * i + 8)[0]
                                  for i in range(struct.unpack_from('>H', s2.bin, spot.target)[0])]
                    if spot else [])
        goal.indicator_kinds = indicator_kinds(s2, vis)
        # Stream tiles and boundary polygon: Skate 2 ships them for the online twin.
        # Prefer the online twin scoring in this goal's scoring volume, then the hull's own name.
        twins = sorted(set(online_by_volume.get(score[0], [])))
        goal.twins = twins
        goal.missions, goal.dlc = missions, dlc
        if dlc:
            fe = attr(GD, coll, A_FE_LOCATION, inherit=False)
            key = struct.unpack_from('>Q', s2.bin, fe.target + 8)[0] if fe and fe.target is not None else None
            if key not in DLC_STREAMS:
                raise ValueError(f'{source}: unknown DLC map {key}')
            goal.stream = DLC_STREAMS[key]
        for name in ([] if dlc else twins + [goal.hull_source, goal.hull_source + '_ol']):
            if f'data/stream/{name}.xml' in misc and f'data/boundary/{name}.xml' in misc:
                goal.stream_source = name
                break
        else:
            if not dlc:
                raise ValueError(f'{source}: no stream/boundary XML (twins {twins})')
        # Props: the online twin requires a second hull with the spot's movable objects (the
        # Poop Deck sun lounger, the Lilypads benches...). The single-player record leaves it out
        # (the boat pool's lists its main hull twice where the twin names the props), so the
        # Poop Deck gap could not be cleared (log 345). Load the twin's props with the goal.
        props = {h for t in twins for h in online_hulls.get(t, []) if h.endswith(('_props', '_prop'))}
        if props - hulls_present and dlc:
            # The DLC online twins name hulls no package ships (reports/log268_skate2_dlc_goals.md).
            goal.notes.append(f'online props hull(s) {sorted(props - hulls_present)} absent from the DLC package')
            props &= hulls_present
        if props - hulls_present:
            raise ValueError(f'{source}: props hull(s) {sorted(props - hulls_present)} missing')
        goal.props_sources = sorted(props - set(PROPS_SKIP))
        goal.notes += [f'props hull {h} left out: {PROPS_SKIP[h]}' for h in sorted(props & set(PROPS_SKIP))]
        # Intro cutscene: one presentation event {5, scene name, ''} (the Skate 3 shape too).
        intro = attr(CH, coll, h64('IntroPresentationEvents'), inherit=False)
        if intro is None or struct.unpack_from('>H', s2.bin, intro.target)[0] != 1 or \
                struct.unpack_from('>I', s2.bin, intro.target + 8)[0] != 5:
            raise ValueError(f'{source}: unexpected intro presentation events')
        goal.intro = s2.string(s2.v.pointers[('bin', intro.target + 12)])
        goal.objective_lua, goal.objective_volumes = objective_condition(s2, source)
        goals.append(goal)
    return goals, excluded


def objective_condition(s2, source):
    """The Skate 2 goal's own-it condition (objective <source>_0, tObjectiveDefinition +0), with every
    ObjectiveTrigger.EnteredVolume ID written as a string the way Skate 3's objectives write them
    (a Lua number cannot hold every 64-bit ID). The Skate 3 ots_dwtn_01_0 objective the records are cloned
    from names Downtown's ots_dwtn_01 spot volume; kept, no Skate 2 line ever counted (log 360: the
    h_<group>_Obj_0 condition never met)."""
    import re
    rec = s2.records.get((OBJ, h64(source + '_0')))
    entry = next((e for e in rec.entries if e.key == A_OBJ_DEF), None) if rec else None
    if entry is None:
        raise ValueError(f'{source}: Skate 2 objective {source}_0 has no condition')
    kind, blob = s2.entry_value(entry)
    text = dict(blob.ptrs).get(0, '') if kind == 'blob' else ''
    ids = [int(v) for v in re.findall(r'EnteredVolume\(\s*"?(\d+)"?\s*[,)]', text)]
    if not ids or 'ObjectiveTrigger.EnteredVolume' not in text:
        raise ValueError(f'{source}_0: unexpected condition {text!r}')

    # Each call becomes "entered the spot during the line, or is in it": after a line resets, Skate 3's
    # objective lists only the challenge boundaries again, so a spot volume the skater never leaves (Skate
    # 2's Lilypads box covers every pad) stopped counting; only the pad on its edge scored (user, log 361).
    # Some Skate 2 goals pass the ID alone; every Skate 3 objective passes a debug name too.
    def both(m):
        vid, name = m.group(1), m.group(2) or f'{source}|{int(m.group(1)):#018x}'
        args = f'"{vid}", "{name}"'
        return f'(ObjectiveTrigger.EnteredVolume({args}) or ObjectiveTrigger.IsInVolume({args}))'
    text = re.sub(r'ObjectiveTrigger\.EnteredVolume\(\s*"?(\d+)"?\s*(?:,\s*"([^"]*)"\s*)?\)', both, text)
    if re.search(r'Volume\(\s*\d', text) or text.count('IsInVolume') != len(ids):
        raise ValueError(f'{source}_0: unexpected condition after rewriting {text!r}')
    return text, ids


# ---- records ------------------------------------------------------------------------------
def build_records(main, framework, local_template, goals):
    """(bank records, framework records, {goal: local record}) following the Maloof layout."""
    TG = TYPE_GROUP
    bank = [main.clone('challenges', 'default', 'default', 0),
            main.clone('challenge_objective', 'default', 'default', 0),
            main.clone('challenge_global_data', 'default', 'default', 0)]
    # Group root (DLC convention: own root carrying the content id, parent 'default').
    bank.append(main.clone('challenges', 'main', ROOT, h64('default'), set_={
        h64('Name'): v_str(ROOT), A_GLOBAL_REF: refspec('challenge_global_data', ROOT),
        A_LOCAL_REF: vaulted('challenge_local_data', ROOT)}, drop={h64('StateGraph')},
        add=[(A_CONTENT_ID, T['EA::Reflection::UInt64'], 0x0000,
              ('blob', Blob(struct.pack('>Q', DLC_CONTENT_ID))))]))
    bank.append(main.clone('challenge_objective', 'main', ROOT, h64('default'),
                           set_={h64('Name'): v_str(ROOT)}))
    bank.append(Rec('challenge_global_data', ROOT, h64('default'), [], source='empty (Maloof dlc_mmcn)'))
    bank.append(main.clone('challenge_objectives_group', 'main', ROOT, h64('default')))
    # Own the Spot type group (Skate 3 own_the_spots, renamed under the root).
    bank.append(main.clone('challenges', 'own_the_spots', TG, h64(ROOT), set_={
        h64('Name'): v_str(TG), A_GLOBAL_REF: refspec('challenge_global_data', TG),
        A_LOCAL_REF: vaulted('challenge_local_data', TG)}))
    bank.append(main.clone('challenge_global_data', 'own_the_spots', TG, h64(ROOT)))
    bank.append(main.clone('challenge_objective', 'own_the_spots', TG, h64(ROOT),
                           set_={h64('Name'): v_str(TG)}))
    bank.append(main.clone('challenge_objectives_group', 'own_the_spots', TG, h64(ROOT)))

    keep_root = {A_LOCAL_C961, A_LOCAL_5A37}
    root_local = framework.record('challenge_local_data', 'main')
    fw = [framework.clone('challenge_local_data', 'main', ROOT, h64('default'),
                          drop={e.key for e in root_local.entries if e.key not in keep_root})]
    main_9ddc = next(e for e in root_local.entries if e.key == A_LOCAL_9DDC)
    fw.append(framework.clone('challenge_local_data', 'own_the_spots', TG, h64(ROOT),
                              add=[(A_LOCAL_9DDC, main_9ddc.type, main_9ddc.flags, v_int(main_9ddc.value))]))

    vi_entry = next(e for e in local_template.record(LD, 'ots_dwtn_01').entries
                    if e.key == h64('VisualIndicators'))
    vi_template = local_template.entry_value(vi_entry)[1]
    intro_entry = next(e for e in local_template.record(LD, 'ots_dwtn_01').entries
                       if e.key == h64('IntroPresentationEvents'))
    intro_template = local_template.entry_value(intro_entry)[1]
    locals_ = {}
    for g in goals:
        n = g.name
        own_reward, kill_reward = g.rewards
        bank.append(main.clone('challenges', 'ots_dwtn_01', n, h64(TG), set_={
            h64('Name'): v_str(n), A_GLOBAL_REF: refspec('challenge_global_data', n),
            A_LOCAL_REF: vaulted('challenge_local_data', n)}))
        add = []
        if g.float_8022 is not None:
            add.append((A_FLOAT_8022, T['EA::Reflection::Float'], 0x4000, v_float(g.float_8022)))
        bank.append(main.clone('challenge_global_data', 'ots_dwtn_01', n, h64(TG), set_={
            A_REWARD: v_int(own_reward),
            h64('Description'): v_str(g.desc),
            A_OWN_REWARD: reward(own_reward),
            h64('Location'): v_str(g.location),
            h64('MapStartLocation'): v_str(g.location),
            A_KILL_GROUP: refspec_array([('challenge_objectives_group', n + '_1')]),
            A_OWN_GROUP: refspec_array([('challenge_objectives_group', n + '_0')]),
            h64('OTSTriggerBoundary'): trigger(*g.trigger),
            A_KILL_REWARD: reward(kill_reward),
            A_HULLS: hull_array(([n] if g.hull_source else []) + g.props),
            h64('SetManualAndWalkAsConnector'): v_int(0),     # Skate 2 OTS: false
            h64('Title'): v_str(g.title),
            h64('World'): world_ref(WORLD_KEY)}, add=add))
        bank.append(main.clone('challenge_objectives_group', 'ots_dwtn_01', n, h64(TG)))
        for suffix, points in (('_0', g.own), ('_1', g.kill)):
            bank.append(main.clone('challenge_objectives_group', 'ots_dwtn_01' + suffix, n + suffix, h64(n), set_={
                h64('Objectives'): refspec_array([('challenge_objective', n + '_0')]),
                h64('PointRequirement'): v_int(points)}))
        bank.append(main.clone('challenge_objective', 'ots_dwtn_01', n, h64(TG), set_={h64('Name'): v_str(n)}))
        bank.append(main.clone('challenge_objective', 'ots_dwtn_01_0', n + '_0', h64(n),
                               set_={h64('Name'): v_str(n + '_0'),
                                     A_OBJ_DEF: objective_definition(main, g.objective_lua)}))
        set_local = {A_SCORE_VOLUME: trigger(*g.scoring), h64('OTSScoringBoundary'): trigger(*g.scoring),
                     h64('StartLocation'): v_str(g.location),
                     h64('IntroPresentationEvents'): intro_event(intro_template, g.intro)}
        drop = set()
        if g.indicators:
            set_local[h64('VisualIndicators')] = visual_indicators(vi_template, g.indicators, g.indicator_kinds)
        else:
            drop.add(h64('VisualIndicators'))
        locals_[n] = local_template.clone('challenge_local_data', 'ots_dwtn_01', n, h64(TG),
                                          set_=set_local, drop=drop)
    return bank, fw, locals_


A_DMO_RESET = 0x915C7BF8B06D5A58       # Sk8::Challenge::tDMOResetInfo: the boundaries whose movable objects reset


def port_dmo_reset(main, s2, bank, goals):
    """Skate 2's tDMOResetInfo onto each goal's global data (user, log 411: Projects Picnic's quarter pipe spun in
    place against a tent leg, two ramps inside each other at round start). Skate 2 keeps it on 33 challenges
    (every best trick and bowl contest, both demos, Navarrette's and Appleyard's challenges, Spillway, three
    pool/cover photos, the spot films, Carroll and Koston's S.K.A.T.E., Fabio's race, two Hall of Meat goals):
    one boundary volume per round whose movable objects (DMOs) the game resets. Skate 3 keeps the same type on
    its own goals' global data (street_dwtn_01: its challenge boundary); the builders dropped the template's
    (Downtown's boundary) and never carried Skate 2's, so no goal of the package reset its props. Same layout in
    both games: count, capacity, element size 0x18; elements (flag, volume instance id)."""
    names = {}
    for (cls, coll), r in s2.records.items():
        if cls != CH:
            continue
        e = next((e for e in r.entries if e.key == h64('Name') and e.target is not None), None)
        if e is not None:
            try:
                names[s2.entry_value(e)[1]] = coll
            except ValueError:
                pass
    template = next(e for e in main.record(GD, 'street_dwtn_01').entries if e.key == A_DMO_RESET)
    gd = {r.coll: r for r in bank if r.cls == 'challenge_global_data'}
    for g in goals:
        coll = names.get(getattr(g, 'source', None))
        rec = gd.get(g.name)
        if coll is None or rec is None:
            continue
        value, r = None, s2.records[(CH, coll)]
        while r is not None and value is None:
            e = next((e for e in r.entries if e.key == A_DMO_RESET), None)
            if e is not None and e.target is not None:
                value = s2.entry_value(e)
            r = s2.records.get((CH, r.parent)) if r.parent else None
        if value is None:
            continue
        # Mode per element (+0): 0 resets the boundary's movable objects (sub_8255EA68: [556] vt+24), 1 and 2
        # take them out (vt+36 = sub_82C51540(volume, 0); the end handler sub_8255EEB8 puts them back: 1 with
        # vt+36(volume, 1), 2 restores what the start saved), 3 (GvR) none of those. Skate 2's and Skate 3's
        # handlers are the same code (S2 824B0808/0970/0C30). The take-out disables EVERY movable object in the
        # volume, so with modes 1/2 ported in round 335 Projects Picnic's own props went too (log 412); the
        # goal's hull spawns its list with every object enabled (sub_82C4F228: ori 0x80), so Skate 2's own
        # order kept them. Round 402 (log 494, Can You Spell Girl's AIs ran off on foot every round: the
        # world's picnic table sat inside the mission's kicker, a world rail, couch, barriers and pallets in the
        # trick area Skate 2 clears): all three modes again, and src/ keeps the package hulls' own objects
        # (goals.txt dmo lines, mission_dmo_lines) through the take-out.
        raw, ptrs = bytes(value[1].raw), dict(value[1].ptrs)
        count, _, size = struct.unpack_from('>HHH', raw)
        modes = {i: struct.unpack_from('>I', raw, 8 + size * i)[0] for i in range(count)}
        keep = [i for i in range(count) if modes[i] in (0, 1, 2)]
        if not keep:
            continue
        out, out_ptrs = bytearray(struct.pack('>HHHH', len(keep), len(keep), size, 0)), []
        for j, i in enumerate(keep):
            out += raw[8 + size * i:8 + size * (i + 1)]
            out_ptrs += [(8 + size * j + (o - 8 - size * i), s) for o, s in ptrs.items()
                         if 8 + size * i <= o < 8 + size * (i + 1)]
        rec.entries = [x for x in rec.entries if x[0] != A_DMO_RESET] + [
            (A_DMO_RESET, template.type, template.flags, ('blob', Blob(bytes(out), out_ptrs)))]
        if isinstance(getattr(g, 'notes', None), list):
            g.notes.append("Skate 2 DMO reset boundaries (mode 0 resets, 1/2 take out): " + str(
                [(modes[i], [s for o, s in out_ptrs if s and 8 + size * j <= o < 8 + size * (j + 1)])
                 for j, i in enumerate(keep)]))


def mission_dmo_lines(files):
    """goals.txt 'dmo <key> <hull>' lines: every movable object (EB001D instance) of the package's mission hulls,
    by the key the DMO manager maps it under (record +96, the key sub_82C4F228 looks each one up by and the
    manager's map at +36 holds). A tDMOResetInfo take-out (modes 1/2, sub_82C51540) disables every object in its
    volume; src/ keeps these enabled through it, as Skate 2's challenge start leaves its hull's props in place."""
    from inspect_sfil import assets, dictionary
    keys = {}
    for path, data in files:
        parts = path.split('/')
        if not (path.startswith('data/content/missions/') and len(parts) == 5 and parts[4].startswith('cSim_')
                and parts[4].endswith('.xsf')):
            continue
        for _, _, (arena, _) in assets(data):
            for e in dictionary(arena):
                if e['kind'] != 0xEB001D:
                    continue
                blk = arena[e['pointer']:e['pointer'] + e['size']]
                count, first = struct.unpack_from('>I', blk, 4)[0], struct.unpack_from('>I', blk, 12)[0]
                for i in range(count):
                    keys.setdefault(struct.unpack_from('>Q', blk, first + i * 0x80 + 96)[0], parts[3])
    return ''.join(f'dmo {k:016X} {h}\n' for k, h in sorted(keys.items()))


def objective_definition(main, lua):
    """Skate 3's ots_dwtn_01_0 tObjectiveDefinition with its condition text (+0) replaced."""
    entry = next(e for e in main.record('challenge_objective', 'ots_dwtn_01_0').entries if e.key == A_OBJ_DEF)
    kind, blob = main.entry_value(entry)
    if kind != 'blob' or 0 not in dict(blob.ptrs):
        raise ValueError('ots_dwtn_01_0: unexpected objective definition')
    return ('blob', Blob(blob.raw, [(o, lua if o == 0 else s) for o, s in blob.ptrs]))


def write_vault(name, records, stamp):
    vault = dlc.Vault(name)
    for rec in records:
        types = list(rec.layout_types)
        for _, tkey, _, _ in rec.entries:
            if tkey not in types:
                types.append(tkey)
        rows = []
        for key, tkey, flags, (kind, value) in rec.entries:
            if kind == 'int':
                stored = value
            elif kind == 'str':
                stored = vault.string(value)
            else:
                stored = vault.blob(value.raw, [(o, vault.string(s)) for o, s in value.ptrs])
            rows.append((key, types.index(tkey), flags, stored))
        layout = None
        if rec.layout is not None:
            layout = vault.blob(rec.layout.raw, [(o, vault.string(s)) for o, s in rec.layout.ptrs])
        vault.record(rec.cls, rec.coll, rec.parent, types, rows, layout=layout)
    vlt, binf = vault.build()
    vlt = vlt[:8] + struct.pack('>Q', stamp) + vlt[16:]
    return vlt, binf


# ---- text ---------------------------------------------------------------------------------
def label_table(pairs, pack):
    """build_nsv_dlc.label_table with the package name as a parameter."""
    order = sorted(pairs)
    strings, offs = bytearray(), {}
    for name in order:
        offs[name] = len(strings)
        strings += pairs[name] + b'\0'
    table = b''.join(struct.pack('<II', dlc.label_id(n), offs[n]) for n in sorted(order, key=dlc.label_id))
    body = struct.pack('<III', len(order), 28, 28 + len(table)) + pack.encode().ljust(16, b'\0')
    body += table + strings
    body += bytes(-(len(body) + 8) % 4)
    return struct.pack('<II', 0x00039000, len(body)) + body


def histogram(strings):
    """Character histogram next to a label table: u16 slot c = c for every code >= 0x80 used.

    Reproduces all nine retail Maloof histograms; ASCII-only tables give build_nsv_dlc.EMPTY_HISTOGRAM.
    """
    used = {c for text in strings for c in text if c >= 0x80}
    return struct.pack('<III', 0x00039001, 6148, 256) + struct.pack('<3072H', *(c if c in used else 0
                                                                              for c in range(3072)))


def read_label_table(data):
    magic, _ = struct.unpack_from('<II', data, 0)
    if magic != 0x00039000:
        raise ValueError('not a label table')
    count, table, strings = struct.unpack_from('<III', data, 8)
    out = {}
    for i in range(count):
        lid, off = struct.unpack_from('<II', data, 8 + table + 8 * i)
        start = 8 + strings + off
        out[lid] = data[start:data.index(b'\0', start)]
    return out


EUROPEAN = ('English', 'French', 'German', 'Italian', 'Spanish', 'Dutch')


def description_cap(native_boot):
    """Longest challenge description Skate 3 ships in any European language (its UI shows these)."""
    labels = read_label_table(native_boot['data/fe/languages/labels/LANGUAGE_Labels_Global_skate3ng.BIN'])
    ids = [k for k, v in labels.items() if v.startswith(b'ID_CHALLENGE_') and v.endswith(b'_DESC')]
    cap = 0
    for lang in EUROPEAN:
        table = read_label_table(native_boot[f'data/fe/languages/{lang.lower()}/LANGUAGE_{lang}_Global_skate3ng.BIN'])
        cap = max([cap] + [len(table.get(k, b'')) for k in ids])
    return cap


def shorten(text, cap):
    """Whole sentences of the text up to cap bytes (the text itself if it fits or cannot be cut)."""
    if len(text) <= cap:
        return text
    cuts = [i + 1 for i in range(len(text)) if text[i:i + 1] in b'.!?' and
            (i + 1 == len(text) or text[i + 1:i + 2] == b' ') and i + 1 <= cap]
    return text[:cuts[-1]] if cuts else text


def goal_texts(goals, misc_boot, cap, dlc_packs=None):
    """{language: {label: text}}: Skate 2's own title and Reda's spot intro line(s) as description.

    European languages from Skate 2's Global tables (English where a line is missing), cut at a
    sentence end to fit the longest Skate 3 challenge description; Largest = the longest of those;
    Japanese empty like every retail Skate 3 Japanese string; Labels = the label names.
    """
    tables = {}
    for lang in EUROPEAN:
        path = f'data/fe/languages/{lang.lower()}/LANGUAGE_{lang}_Global_skate2ng.BIN'
        tables[lang] = read_label_table(misc_boot[path])
    texts = {lang: {} for lang in dlc.LANGUAGES}
    en = tables['English']
    dlc_tables = {}
    for archive, p in (dlc_packs or {}).items():
        pack = p['lang_pack']
        dlc_tables[archive] = {lang: read_label_table(p['languages'][
            f'data/fe/languages/{lang.lower()}/LANGUAGE_{lang}_{pack}_skate2ng-dlc_{pack}.BIN'])
            for lang in EUROPEAN}
    for g in goals:
        nis = [f'ID_NISSUBTITLE_F_1A_{g.nis_number:02d}_OTS_{k:02d}' for k in (1, 2)]
        for lang in EUROPEAN:
            t = dlc_tables[g.dlc][lang] if g.dlc else tables[lang]
            t_en = dlc_tables[g.dlc]['English'] if g.dlc else en

            def text(label):
                return t.get(dlc.label_id(label)) or t_en.get(dlc.label_id(label)) or b''
            title = text(g.title_label)
            if g.dlc:
                # No DLC goal has a description or a Reda line (DLC_DESCRIPTIONS, English everywhere).
                desc = DLC_DESCRIPTIONS.get(g.source, DLC_DESCRIPTION_DEFAULT).encode('latin1')
            else:
                desc = shorten(b' '.join(text(label) for label in nis if text(label)), cap)
            if not title or not desc:
                raise ValueError(f'{g.source}: missing {lang} text')
            if len(desc) > cap:
                g.notes.append(f'{lang} description {len(desc)} bytes (over {cap}, no sentence cut)')
            texts[lang][g.title], texts[lang][g.desc] = title, desc
        for label in (g.title, g.desc):
            texts['Largest'][label] = max((texts[lang][label] for lang in EUROPEAN), key=len)
            texts['Japanese'][label] = b''
            texts['Labels'][label] = label.encode()
    return texts


# ---- teleport markers ---------------------------------------------------------------------
def teleport_box(t):
    half, height = TELEPORT_BOX
    x, y, z = t['start']
    return (x - half, y - 0.3, z - half), (x + half, y - 0.3 + height, z + half)


def build_teleports(main, framework, s2_missions, arena_data, s2_boot):
    """(bank records, framework records, {name: local record}, files, moved arena, texts, manifest).

    Records follow Danny Way's DLC teleports, built on Skate 3's base 'teleports' group: group
    nsv_teleports under the package root; per marker challenges (Name, refs), global data
    (Location, RequiredChallengeHull, Title, World) and local data (TeleporterTrigger,
    TeleportExitLocation).
    """
    TG = TELEPORT_GROUP
    # The challenge manager starts a teleport (and streams its hull) only if
    # IgnorePrereqForGlobalStart is set or its prerequisite check (the career's
    # record of the challenge, [manager+0x127A8] vtable +4) passes; that check knows
    # Skate 3's teleports but not a package one (log 351: nsv_tp_lighthouse "filtered
    # out by the game" by the manager 82BD19B4 and the map 8254E034, never streamed).
    # Skate 3 sets the bool only on 'default' (false); the marker should always be live.
    prereq = next(e for e in main.record(GD, 'default').entries if e.key == A_IGNORE_PREREQ)
    bank = [main.clone('challenges', 'teleports', TG, h64(ROOT), set_={
        h64('Name'): v_str(TG), A_GLOBAL_REF: refspec('challenge_global_data', TG),
        A_LOCAL_REF: vaulted('challenge_local_data', TG)}),
        main.clone('challenge_global_data', 'teleports', TG, h64(ROOT),
                   add=[(A_IGNORE_PREREQ, prereq.type, prereq.flags, v_int(BOOL_TRUE))])]
    fw = [framework.clone('challenge_local_data', 'teleports', TG, h64(ROOT))]
    template_local = framework.record('challenge_local_data', 'teleports')
    exit_entry = next(e for e in template_local.entries if e.key == A_TELEPORT_EXIT)
    trigger_entry = next(e for e in template_local.entries if e.key == A_TELEPORT_TRIGGER)
    exit_template = framework.entry_value(exit_entry)[1]
    if len(exit_template.raw) != 40 or [o for o, _ in exit_template.ptrs] != [32]:
        raise ValueError('unexpected TeleportExitLocation template')
    gd = {e.key: e for e in main.record(GD, 'ots_dwtn_01').entries}
    group_gd = {e.key: e for e in main.record(GD, 'teleports').entries}
    if group_gd[A_FREESKATE_ACTIVE].value != 0:
        raise ValueError("Skate 3's teleports group changed shape")
    native = {e.key for e in main.record(GD, 'tele_dwtn_to_dwtnskpk').entries}
    if native != {h64('Location'), A_HULLS, h64('Title'), h64('World')}:
        raise ValueError("Skate 3's Downtown teleport changed shape")
    moves, files, locals_, labels, report = {}, [], {}, {}, []
    english = read_label_table(s2_boot['data/fe/languages/english/LANGUAGE_English_Global_skate2ng.BIN'])
    tables = {lang: read_label_table(s2_boot[f'data/fe/languages/{lang.lower()}/LANGUAGE_{lang}_Global_skate2ng.BIN'])
              for lang in EUROPEAN}
    for t in TELEPORTS:
        n = t['name']
        if not n.startswith('nsv_') or len(n) > HULL_NAME_MAX:
            raise ValueError(f'{n}: teleport names follow the hull naming contract')
        lo, hi = teleport_box(t)
        prefix = f'data/content/missions/{t["source_hull"]}/'
        xsf, volume_id = teleports.move_trigger_hull(s2_missions[prefix + 'cSim_Global.xsf'], lo, hi)
        for path in sorted(p for p in s2_missions if p.startswith(prefix)):
            leaf = path[len(prefix):]
            if leaf.startswith(t['source_hull'] + '_'):
                leaf = n + leaf[len(t['source_hull']):]
            files.append((f'data/content/missions/{n}/{leaf}', xsf if leaf == 'cSim_Global.xsf' else s2_missions[path]))
        moves[t['start_locator']] = teleports.facing_matrix(t['start'], t['start_facing'])
        moves[t['exit_locator']] = teleports.facing_matrix(t['exit'], t['exit_facing'])
        title = f'ID_CHALLENGE_{n.upper()}_TITLE'
        bank.append(main.clone('challenges', 'teleports', n, h64(TG), set_={
            h64('Name'): v_str(n), A_GLOBAL_REF: refspec('challenge_global_data', n),
            A_LOCAL_REF: vaulted('challenge_local_data', n)}, drop={h64('StateGraph')}))
        # The same four attributes as tele_dwtn_to_dwtnskpk; the rest come from the group.
        bank.append(Rec('challenge_global_data', n, h64(TG), [
            (h64('Location'), gd[h64('Location')].type, gd[h64('Location')].flags, v_str(t['start_locator'])),
            (A_HULLS, gd[A_HULLS].type, gd[A_HULLS].flags, hull_array([n])),
            (h64('Title'), gd[h64('Title')].type, gd[h64('Title')].flags, v_str(title)),
            (h64('World'), gd[h64('World')].type, gd[h64('World')].flags, world_ref(WORLD_KEY))],
            source='teleport (tele_dwtn_to_dwtnskpk shape)'))
        raw = bytearray(exit_template.raw)
        struct.pack_into('>Q', raw, 16, WORLD_KEY)
        debug = f'BAM|{n}_volume|0x{volume_id:016x}'
        locals_[n] = Rec('challenge_local_data', n, h64(TG), [
            (A_TELEPORT_TRIGGER, trigger_entry.type, trigger_entry.flags, trigger(volume_id, debug)),
            (A_TELEPORT_EXIT, exit_entry.type, exit_entry.flags, ('blob', Blob(bytes(raw), [(32, t['exit_locator'])])))],
            source='teleport (Danny Way DLC shape)')
        for lang in dlc.LANGUAGES:
            labels.setdefault(lang, {})
        for lang in EUROPEAN:
            text = None
            if t['title_skate2']:
                text = tables[lang].get(dlc.label_id(t['title_skate2'])) or english.get(dlc.label_id(t['title_skate2']))
            labels[lang][title] = text or t['title_english'].encode('latin1')
        labels['Largest'][title] = max((labels[lang][title] for lang in EUROPEAN), key=len)
        labels['Japanese'][title] = b''
        labels['Labels'][title] = title.encode()
        report.append(dict(name=n, collection_key=f'{h64(n):016X}', title_label=title,
                           title=labels['English'][title].decode('latin1'), hull=n, source_hull=t['source_hull'],
                           volume_id=f'{volume_id:016X}', trigger_box=[list(lo), list(hi)],
                           start_locator=t['start_locator'], start=list(t['start']),
                           exit_locator=t['exit_locator'], exit=list(t['exit']),
                           exit_matrix=[float(v) for v in moves[t['exit_locator']]], world=f'{WORLD_KEY:016X}'))
    moved = teleports.move_locator_groups(arena_data, moves)
    return bank, fw, locals_, files, moved, labels, report


def trigger_volume_box(xsf, volume_id):
    """(lo, hi) of trigger volume volume_id in a hull's cSim_Global (the 0xF0-byte volume: id at +0xC8,
    bounds at +0x50 / +0x60)."""
    for _, _, (arena, _) in assets(xsf):
        at = bytes(arena).find(struct.pack('>Q', volume_id))
        if at >= 0xC8:
            v = at - 0xC8
            return (struct.unpack_from('>3f', arena, v + 0x50), struct.unpack_from('>3f', arena, v + 0x60))
    raise ValueError(f'trigger volume {volume_id:016X} not in the hull')


def box_distance(p, lo, hi):
    return sum(max(lo[a] - p[a], 0.0, p[a] - hi[a]) ** 2 for a in range(3)) ** 0.5


def build_s2_teleports(main, framework, s2, s2_missions, arenas, s2_boot):
    """(bank, framework, {name: local}, files, texts, report, arena names) for S2_TELEPORTS: the shape of
    build_teleports' markers (tele_dwtn_to_dwtnskpk), with Skate 2's own trigger, hull, locators and title."""
    template_local = framework.record('challenge_local_data', 'teleports')
    exit_entry = next(e for e in template_local.entries if e.key == A_TELEPORT_EXIT)
    trigger_entry = next(e for e in template_local.entries if e.key == A_TELEPORT_TRIGGER)
    exit_template = framework.entry_value(exit_entry)[1]
    gd = {e.key: e for e in main.record(GD, 'ots_dwtn_01').entries}
    english = read_label_table(s2_boot['data/fe/languages/english/LANGUAGE_English_Global_skate2ng.BIN'])
    tables = {lang: read_label_table(s2_boot[f'data/fe/languages/{lang.lower()}/LANGUAGE_{lang}_Global_skate2ng.BIN'])
              for lang in EUROPEAN}
    homes, matrices = {}, {}
    for a_name, (_, locs) in arenas.items():
        for k, n, _, m in locs:
            if k == 'G':
                homes.setdefault(n, set()).add(a_name)
                matrices[n] = [float(x) for x in m]

    def text_of(label, source):
        out = {}
        for lang in EUROPEAN:
            text = tables[lang].get(dlc.label_id(label)) or english.get(dlc.label_id(label))
            if not text:
                raise ValueError(f'{source}: {label} has no {lang} text')
            out[lang] = text
        return out

    def add_text(label, by_lang):
        for lang in EUROPEAN:
            labels[lang][label] = by_lang[lang]
        labels['Largest'][label] = max((by_lang[lang] for lang in EUROPEAN), key=len)
        labels['Japanese'][label] = b''
        labels['Labels'][label] = label.encode()
    bank, fw_out, locals_, files, labels, report, needed = [], [], {}, [], {lang: {} for lang in dlc.LANGUAGES}, [], set()
    shipped_hulls = set()
    for n, source, opts in S2_TELEPORTS:
        if not n.startswith('nsv_') or len(n) > HULL_NAME_MAX:
            raise ValueError(f'{n}: teleport names follow the hull naming contract')
        coll = h64(source)
        ch = s2.records[(CH, coll)]
        own = {e.key: e for e in ch.entries}
        volume_id = struct.unpack_from('>Q', s2.bin, own[A_TELEPORT_TRIGGER].target + 8)[0]
        ex = own[A_TELEPORT_EXIT]
        count, _, stride = struct.unpack_from('>HHH', s2.bin, ex.target)
        exits = []
        for i in range(count):
            at = ex.target + 8 + stride * i
            names = [s2.string(s2.v.pointers[('bin', at + o)]) for o in range(0, stride, 4)
                     if ('bin', at + o) in s2.v.pointers]
            exits.append(next(x for x in names if x))
        skate2_start = s2.string(next(e for e in s2.records[(GD, coll)].entries if e.key == h64('Location')).target)
        start = opts.get('location', skate2_start)
        hull, box = None, None
        if A_HULLS in own:
            # Skate 2's mission folders stop at 30 characters (m_08_01_teleport_trainingfacility ->
            # .../m_08_01_teleport_trainingfacil/).
            named = s2.string(s2.v.pointers[('bin', own[A_HULLS].target + 8)])[:30]
            xsf = s2_missions.get(f'data/content/missions/{named}/cSim_Global.xsf')
            if xsf is not None and volume_id in cell_contents(xsf)[1]:
                hull = named
                box = trigger_volume_box(xsf, volume_id)
        for loc in [start] + exits:
            if len(homes.get(loc, ())) != 1:
                raise ValueError(f'{source}: locator {loc} in arenas {sorted(homes.get(loc, ()))}')
            needed |= homes[loc]
        if box is not None:
            reach = box_distance(matrices[start][12:15], *box)
            if reach > TRIGGER_REACH:
                raise ValueError(f'{source}: Location {start} is {reach:.1f} m from its trigger volume '
                                 f'{volume_id:016X} (set location= to the locator at the trigger)')
        # The packaged hull: one per Skate 2 hull (hull= names one several records share), else the teleport's.
        package_hull = opts.get('hull', n) if hull is not None else None
        if package_hull is not None and (not package_hull.startswith('nsv_') or len(package_hull) > HULL_NAME_MAX):
            raise ValueError(f'{package_hull}: hull names follow the hull naming contract')
        if package_hull is not None and package_hull not in shipped_hulls:
            shipped_hulls.add(package_hull)
            prefix = f'data/content/missions/{hull}/'
            for path in sorted(p for p in s2_missions if p.startswith(prefix)):
                leaf = path[len(prefix):]
                if leaf.lower().startswith(hull.lower() + '_'):
                    leaf = package_hull + leaf[len(hull):]
                files.append((f'data/content/missions/{package_hull}/{leaf}', s2_missions[path]))
        title = f'ID_CHALLENGE_{n.upper()}_TITLE'
        s2_title = s2.string(own[h64('Title')].target)
        bank.append(main.clone('challenges', 'teleports', n, h64(TELEPORT_GROUP), set_={
            h64('Name'): v_str(n), A_GLOBAL_REF: refspec('challenge_global_data', n),
            A_LOCAL_REF: vaulted('challenge_local_data', n)}, drop={h64('StateGraph')}))
        entries = [(h64('Location'), gd[h64('Location')].type, gd[h64('Location')].flags, v_str(start))]
        if hull is not None:
            entries.append((A_HULLS, gd[A_HULLS].type, gd[A_HULLS].flags, hull_array([package_hull])))
        entries += [(h64('Title'), gd[h64('Title')].type, gd[h64('Title')].flags, v_str(title)),
                    (h64('World'), gd[h64('World')].type, gd[h64('World')].flags, world_ref(WORLD_KEY))]
        bank.append(Rec('challenge_global_data', n, h64(TELEPORT_GROUP), entries,
                        source=f'Skate 2 teleport {source} (tele_dwtn_to_dwtnskpk shape)'))
        # TeleportExitLocation: the template's 8-byte array header and 32-byte element (world key at +8, the
        # locator name at +24) once per Skate 2 exit. The World stays New San Van's template key for every exit:
        # an exit on another stream (to=) is a world change src/ makes (goals.txt to=/place=).
        head, element = bytearray(exit_template.raw[:8]), exit_template.raw[8:40]
        struct.pack_into('>HH', head, 0, len(exits), len(exits))
        raw, ptrs = bytearray(head), []
        for i, x in enumerate(exits):
            e = bytearray(element)
            struct.pack_into('>Q', e, 8, WORLD_KEY)
            raw += e
            ptrs.append((8 + 32 * i + 24, x))
        debug = f'{opts.get("stream", "BAM")}|{source}_trigger|0x{volume_id:016x}'
        local_entries = [
            (A_TELEPORT_TRIGGER, trigger_entry.type, trigger_entry.flags, trigger(volume_id, debug)),
            (A_TELEPORT_EXIT, exit_entry.type, exit_entry.flags, ('blob', Blob(bytes(raw), ptrs)))]
        # The exits' names in the several-exit popup (Skate 2's TeleportExitTitles, an EA::Reflection::Text
        # array on the record; Skate 3's schema has it in challenge_local_data, next to TeleportExitLocation).
        exit_titles = []
        if A_EXIT_TITLES in own:
            et = own[A_EXIT_TITLES]
            count, cap, stride = struct.unpack_from('>HHH', s2.bin, et.target)
            if count != len(exits) or stride != 4:
                raise ValueError(f'{source}: {count} exit titles of {stride} bytes for {len(exits)} exits')
            exit_titles = [s2.string(s2.v.pointers[('bin', et.target + 8 + 4 * i)]) for i in range(count)]
            head = bytearray(s2.bin[et.target:et.target + 8])
            struct.pack_into('>HH', head, 0, count, count)
            local_entries.append((A_EXIT_TITLES, et.type, et.flags, ('blob', Blob(
                bytes(head) + bytes(4 * count), [(8 + 4 * i, x) for i, x in enumerate(exit_titles)]))))
            for x in exit_titles + [EXIT_POPUP_LABEL]:
                add_text(x, text_of(x, source))
        elif len(exits) > 1:
            raise ValueError(f'{source}: {len(exits)} exits and no TeleportExitTitles for the popup')
        locals_[n] = Rec('challenge_local_data', n, h64(TELEPORT_GROUP), local_entries,
                         source=f'Skate 2 teleport {source} (Danny Way DLC shape)')
        add_text(title, text_of(s2_title, source))
        notes = [] if hull else ['trigger volume in the world (BAM cells), no hull']
        if start != skate2_start:
            notes.append(f'Location {start}: the locator in its trigger volume (Skate 2 names {skate2_start}, '
                         'the arrival side)')
        report.append(dict(name=n, source=source, collection_key=f'{h64(n):016X}', title_label=title,
                           title=labels['English'][title].decode('latin1'), hull=package_hull,
                           source_hull=hull, volume_id=f'{volume_id:016X}',
                           trigger_box=[list(box[0]), list(box[1])] if box else None,
                           start_locator=start, skate2_location=skate2_start, exits=exits,
                           exit_matrices={x: matrices[x] for x in exits}, exit_titles=exit_titles,
                           stream=opts.get('stream', 'BAM'), to=opts.get('to'),
                           world=f'{WORLD_KEY:016X}', notes=notes))
    return bank, fw_out, locals_, files, labels, report, needed


# ---- intro cutscenes ----------------------------------------------------------------------
SCENE_PATTERN = r'data/scene/(scene|ice)_(\d{3})\.bin'


def newest_scene_files(native, root):
    """Skate 3's scene table and ICE database the game would load: the largest number among the
    base files and every installed content package except this one (retail DLC ship supersets)."""
    import re
    pattern = re.compile(SCENE_PATTERN)
    best = {}

    def offer(kind, number, origin, data):
        if kind not in best or number > best[kind][0]:
            best[kind] = (number, origin, data)
    offer('scene', 0, 'big/miscboot.big', read_archive(
        native / 'big/miscboot.big', lambda n: n == 'data/scene/scene_000.bin')['data/scene/scene_000.bin'])
    offer('ice', 0, 'big/scene.big', intros.decode_payload(read_archive_raw(
        native / 'big/scene.big', lambda n: n == 'data/scene/ice_000.bin')['data/scene/ice_000.bin']))
    packages = root / '0000000000000000' / f'{dlc.TITLE_ID:08X}' / '00000002'
    for big in sorted(packages.glob('*/*.big')) if packages.is_dir() else []:
        if big.parent.name == PACKAGE_DIR:
            continue
        raw = big.read_bytes()
        if raw[:4] != b'EB\0\3' or struct.unpack_from('>I', raw, 8)[0] != 0x00500600:
            continue
        for name, data in read_dlc_archive(raw, lambda n: pattern.fullmatch(n) is not None).items():
            kind, number = pattern.fullmatch(name).groups()
            offer(kind, int(number), f'{big.parent.name}/{big.name}', data)
    if max(best['scene'][0], best['ice'][0]) >= SCENE_NUMBER:
        raise ValueError(f'an installed scene file is numbered {SCENE_NUMBER} or higher')
    return best['scene'], best['ice']


def native_cutscene_lines(native):
    """{(speaker, line)} of Skate 3's own cutscene and effect lines (nis.big, post.big resident headers)."""
    out = set()
    for archive in ('audio/english/nis.big', 'audio/post.big'):
        if not (native / archive).is_file():
            continue
        for inner in read_archive(native / archive, lambda n: n.endswith('resident.big')).values():
            with mmap.mmap(-1, len(inner)) as m:
                m.write(inner)
                for e in entries(m):
                    parts = e.name.rsplit('/', 1)[-1].split('_')
                    if len(parts) > 2 and parts[0].isdigit() and parts[1].isdigit():
                        out.add((int(parts[0]), int(parts[1])))
    return frozenset(out)


def native_recipes(native):
    """{'<kind>/<name>'} (lower case) of every actor recipe Skate 3 ships (data/content/recipe/...)."""
    found = set()

    def take(n):
        if n.startswith('data/content/recipe/') and n.endswith('.recipe'):
            found.add(n[len('data/content/recipe/'):-len('.recipe')].lower())
        return False
    for big in ('livingworld.big', 'marquee.big', 'createacharacter.big', 'parkassets.big'):
        if (native / 'content' / big).is_file():
            read_archive(native / 'content' / big, take)
    return frozenset(found)


def build_intros(source, goals, newest, s2_boot, dlc_scene=None, dlc_packs=None, recipes=None,
                 native_lines=frozenset(), native=None):
    """(files, {language: {label: text}}, manifest) for the goals' Skate 2 intro cutscenes.

    The merged scene table and ICE database keep every Skate 3 record and object byte for byte
    and append each goal's Skate 2 intro scene (skate2_goal_intros.merge). The lines those scenes
    reference (Reda's speech, speaker 40, and post-produced effects, speaker 99) come from
    Skate 2's English nis.big and post.big as loose .sns streams plus one resident archive of
    their .snr headers; file names are upper case so the subtitle label Skate 3 derives from
    them (SPEECH_SCRIPTED_<NAME>) matches the labels written here (Skate 2's NIS subtitle text).
    """
    import re
    (scene_n, scene_origin, scene_data), (ice_n, ice_origin, ice_data) = newest
    if dlc_scene is not None:
        # The last DLC's tables: every base Skate 2 scene plus the DLC goals' (DLC_SCENE_PACK).
        s2_scene, s2_ice = dlc_scene
    else:
        s2_scene = read_archive(source / 'big/miscboot.big',
                                lambda n: n == 'data/scene/scene_000.bin')['data/scene/scene_000.bin']
        s2_ice = read_archive(source / 'big/scene.big',
                              lambda n: n == 'data/scene/ice_000.bin')['data/scene/ice_000.bin']
    # Skate 3 still ships some Skate 2 scenes under the same name and id (the No Mugshots Please
    # photo tutorial), with their animations stripped to 64-byte stubs: playing Skate 3's copy
    # crashed (log 366). Such a scene is appended again as nsv_<name> (Skate 3's own record and
    # object, a new id) whose animations are Skate 2's, shipped under nsv_ file names.
    native_records, _ = intros.read_scene_table(scene_data)
    native_by_name = {intros.scene_name(r): r for r in native_records}
    # Photo reel scenes (skate2_photo_goals.ReelScene, log 516): Skate 2's per-goal replay cameras, camera only
    # (no assets, no lines), appended under their own names. One Skate 3 still ships (photo_out_m_1a_06_photo_puzzle)
    # is Skate 3's copy, used as it is; one in no Skate 2 scene table is left to the photo builder (available False).
    reels = [g for g in goals if g.dlc == 'reel']
    goals = [g for g in goals if g.dlc != 'reel']
    s2_scene_names = {intros.scene_name(r) for r in intros.read_scene_table(s2_scene)[0]}
    for r in reels:
        r.available = r.intro in native_by_name or r.intro in s2_scene_names
    reel_scenes = sorted({r.intro for r in reels if r.available and r.intro not in native_by_name})
    renamed = {g.intro: intros.RENAMED_PREFIX + g.intro for g in goals
               if g.dlc in ('photo', 'film', 'skate', 'race', 'ftl') and g.intro in native_by_name}
    # Round 436 (user's call): Skate 2's sequence-shot reels (Security Jerks 2a01 / 2a03, Haslam's Thrasher, Pool
    # Thrasher 4, the Park 04 spot photo) play their flashes as single shots (skate2_goal_intros.single_shots). A
    # reel Skate 3 ships with sequence shots (No Mugshots Please's photo_out_ / photo_killed_m_1a_05_photo_rail,
    # Skate 3's copies of Skate 2's) is appended again as nsv_<name>, Skate 3's own record and object with single
    # shots, and the photo names that copy.
    native_objects = {intros.object_id(o): o for _, objs in intros.read_ice(ice_data) for o in objs}
    reel_singles = {r.intro: intros.RENAMED_PREFIX + r.intro for r in reels if r.available and r.intro in native_by_name
                    and intros.FREEZE_SEQUENCE_SHOT in intros.freeze_commands(
                        native_objects[intros.scene_id(native_by_name[r.intro])])}
    scene, ice, report = intros.merge(scene_data, ice_data, s2_scene, s2_ice,
                                      [g.intro for g in goals] + reel_scenes + sorted(reel_singles),
                                      renamed | reel_singles, recipes, single=set(reel_scenes) | set(reel_singles))
    for name in reel_scenes + sorted(reel_singles.values()):
        if report[name]['lines'] or report[name]['assets']:
            raise ValueError(f'photo reel scene {name} carries assets or lines')
    for r in reels:
        r.intro = reel_singles.get(r.intro, r.intro)
    for g in goals:
        g.intro = renamed.get(g.intro, g.intro)
    files = [(SCENE_FILE, scene), (ICE_FILE, ice)]

    # Every appended scene's animations ship under nsv_ names (skate2_goal_intros.port_asset), read
    # from Skate 2 by their original paths; src/ routes the game's loose-file open of each to the
    # package's loose copy (log 367: Skate 3 searches only its own scene.big for cutscene animations,
    # so files inside a DLC archive were never found and the film intro's cast stood in bind pose).
    sources, actors = {}, {}
    for r in report.values():
        sources.update(r.get('anim_sources', {}))
        actors.update(r.get('anim_actors', {}))
    anims = sorted(sources)
    wanted = {sources[a] for a in anims}
    got = read_archive(source / 'big/scene.big', lambda n: n[5:] in wanted) if anims else {}
    for p in (dlc_packs or {}).values():
        got.update({n: d for n, d in p['anims'].items() if n[5:] in wanted and n not in got})
    # Animations a scene names outside scene/anim/ stay as Skate 2 ships them only while Skate 2 has no
    # such file (11a_ProChallenge_Navarette's Reda); one it does have must be shipped like the others.
    odd = {p for r in report.values() for p in r.get('odd_anims', [])}
    shipped = read_archive_raw(source / 'big/scene.big', lambda n: n[5:] in odd) if odd else {}
    if shipped:
        raise ValueError(f'Skate 2 ships the cutscene animation(s) {sorted(shipped)} outside scene/anim/')
    # Skater animations get Skate 3's helper bones appended (skate2_scene_anims: logs 370/371, the
    # helper bone solver wrote past the pose buffer of Skate 2's helper-less skeleton and the scene's
    # end crashed; the models' helper bones found no bone: pinched waists).
    skeletons = scene_anims.templates({n.rsplit('/', 1)[-1]: intros.decode_payload(p) for n, p in read_archive_raw(
        native / 'big/scene.big', lambda n: n.startswith('data/scene/anim/')).items()}) if anims else []
    anim_notes = {}
    for a in anims:
        anim = got.get('data/' + sources.get(a, a))
        if anim is None:
            raise ValueError(f'Skate 2 cutscene animation {sources.get(a, a)} not found')
        if len(anim) <= 64:
            raise ValueError(f'Skate 2 cutscene animation {sources.get(a, a)} is an empty stub')
        character, role = actors.get(a, (None, None))
        anim, note = scene_anims.port(anim, skeletons, role, character)
        if note:
            anim_notes[a] = note
        files.append(('data/' + a, anim))
    for r in report.values():
        r['anim_skeletons'] = {a: anim_notes[a] for a in r.get('anim_sources', {}) if a in anim_notes}

    def resident(archive, name):
        inner = read_archive(source / archive, lambda n: n == name)[name]
        with mmap.mmap(-1, len(inner)) as m:
            m.write(inner)
            return {e.name: bytes(m[e.offset:e.offset + e.size]) for e in entries(m)}
    banks = (('audio/english/nis.big', resident('audio/english/nis.big', 'nisresident.big')),
             ('audio/post.big', resident('audio/post.big', 'postresident.big')))
    tables = {lang: read_label_table(s2_boot[f'data/fe/languages/{lang.lower()}/LANGUAGE_{lang}_Global_skate2ng.BIN'])
              for lang in EUROPEAN}
    texts = {lang: {} for lang in dlc.LANGUAGES}
    streams, headers, goal_lines = {}, [], {}
    # A line's (speaker, number) must not name one of Skate 3's own cutscene lines: the lookup finds
    # Skate 3's file (audit, round 297: Poop Deck Pool's effect 99/5089 is Skate 3's
    # 99_5089_TUT-JORD-NIS_1). Such a line ships under a free number from RENUMBER_FROM (still the
    # NIS branch, lines >= 5000) and the cutscene is handed that number.
    taken = set(native_lines) | {(int(n.split('_')[0]), int(n.split('_')[1])) for _, bank in banks for n in bank
                                 if re.fullmatch(r'\d+_\d+_.*\.snr', n)}
    renumbered = {}
    for g in goals:
        lines = []
        for line, speaker in report[g.intro]['lines']:
            # Speech: <speaker>_<line>_*.snr in nis.big. Effects (no speaker word): 99_<line>_* in post.big
            # or nis.big (the pro film intros' conversations: nis.big 99_5024_TK_GH2, log 367).
            if speaker is not None:
                hits = [(banks[0][0], n) for n in banks[0][1] if re.fullmatch(rf'{speaker}_{line}_.*\.snr', n)]
            else:
                hits = [(a, n) for a, bank in banks for n in bank if re.fullmatch(rf'99_{line}_.*\.snr', n)]
            if len(hits) != 1 and speaker is not None and g.dlc in ('photo', 'film', 'skate', 'race', 'ftl', 'contest'):
                # Pro challenge intros leave the speaker channel empty: any speaker's line of that number.
                hits = [(banks[0][0], n) for n in banks[0][1] if re.fullmatch(rf'\d+_{line}_.*\.snr', n)]
                if len(hits) != 1:
                    g.notes.append(f'intro line {line} not found in Skate 2 nis.big/post.big; left out')
                    continue
            if len(hits) != 1:
                raise ValueError(f'{g.intro}: line {line} (speaker {speaker}) matches {hits}')
            archive, snr = hits[0]
            speaker = int(snr.split('_', 1)[0])
            number = line
            if (speaker, line) in native_lines:
                if (archive, snr) not in renumbered:
                    free = RENUMBER_FROM
                    while (speaker, free) in taken or free == RESERVED_LINE:
                        free += 1
                    taken.add((speaker, free))
                    renumbered[(archive, snr)] = free
                number = renumbered[(archive, snr)]
            upper = f"{speaker}_{number}_{snr.split('_', 2)[2][:-4]}".upper()
            if upper not in streams:
                streams[upper] = (archive, snr[:-4] + '.sns')
                headers.append((f'./{upper}.snr', dict(banks)[archive][snr]))
            seconds = round(intros.snr_seconds(dict(banks)[archive][snr]), 3)
            lines.append(dict(line=number, speaker=speaker, file=f'{AUDIO_DIR}/{upper}.sns', seconds=seconds,
                              source=f'{archive}:{snr[:-4]}.sns', **({'source_line': line} if number != line else {})))
            if speaker == REDA and not g.dlc:
                label = intros.subtitle_label(upper)
                nis = [f'ID_NISSUBTITLE_F_1A_{g.nis_number:02d}_OTS_{k:02d}' for k in (1, 2)]
                for lang in EUROPEAN:
                    t, en = tables[lang], tables['English']
                    parts = [t.get(dlc.label_id(x)) or en.get(dlc.label_id(x)) for x in nis]
                    texts[lang][label] = b' '.join(p for p in parts if p)
                    if not texts[lang][label]:
                        raise ValueError(f'{g.intro}: no {lang} subtitle text')
                texts['Largest'][label] = max((texts[lang][label] for lang in EUROPEAN), key=len)
                texts['Japanese'][label] = b''
                texts['Labels'][label] = label.encode()
                lines[-1]['subtitle_label'] = label
        if not g.dlc and not any(x['speaker'] == REDA for x in lines):
            raise ValueError(f'{g.intro}: no line by Reda')
        goal_lines[g.name] = lines
    # An intro shorter than its handed-over line ends mid-line and the goal starts over it (user, logs
    # 374/378: Rock the Gap's 7.0 s fly-by against Reda's 11.7 s line; 'hold the last frame while the line
    # finishes'). Such a scene is made as long as its line + 0.3 s; every track holds its last key past
    # its own end (src/ sub_828EE8E8, sub_82C88198), so the camera rests on the fly-by's last frame.
    scene_bytes, ice_bytes = files[0][1], files[1][1]
    lengths = {}
    for g in goals:
        longest = max((x['seconds'] for x in goal_lines[g.name]), default=0.0)
        sid = int(report[g.intro]['id'], 16)
        length = intros.scene_length(scene_bytes, sid)
        if longest > length + 0.25:      # effect lines match their scene to a frame; leave those
            lengths[sid] = round(longest + 0.3, 3)
            report[g.intro]['length'] = dict(scene=round(length, 3), line=longest, now=lengths[sid])
    if lengths:
        scene_bytes, ice_bytes = intros.set_scene_lengths(scene_bytes, ice_bytes, lengths)
        files[0], files[1] = (SCENE_FILE, scene_bytes), (ICE_FILE, ice_bytes)
    bank_streams = []
    for archive in sorted({a for a, _ in streams.values()}):
        want = {n for a, n in streams.values() if a == archive}
        got = read_archive(source / archive, lambda n: n in want)
        for upper, (a, n) in streams.items():
            if a == archive:
                bank_streams.append((f'{AUDIO_DIR}/{upper}.sns', got[n]))
    headers.sort()
    bank_streams.sort()
    # Maloof's layout: the resident archive of headers and the streams, loose.
    files.append((f'{AUDIO_DIR}/{RESIDENT}', intros.resident_archive(headers)))
    files += bank_streams
    manifest = dict(
        scene_file=SCENE_FILE, ice_file=ICE_FILE,
        native_scene=dict(number=scene_n, origin=scene_origin, bytes=len(scene_data)),
        native_ice=dict(number=ice_n, origin=ice_origin, bytes=len(ice_data)),
        audio=dict(collection=AUDIO_COLLECTION, slot=AUDIO_SLOT, folder=AUDIO_FOLDER, resident=RESIDENT,
                   streams=len(streams)),
        animations=['data/' + a for a in anims],
        goals={g.name: dict(scene=g.intro, **report[g.intro], audio=goal_lines[g.name]) for g in goals},
        reels={n: dict(source='skate2', id=report[n]['id'], bytes=report[n]['object_bytes'],
                       single_shots=report[n]['single_shots']) for n in reel_scenes} |
        {n: dict(source='skate3_single_shots', id=report[n]['id'], renamed_from=old,
                 single_shots=report[n]['single_shots']) for old, n in reel_singles.items()} |
        {r.intro: dict(source='skate3') for r in reels if r.intro in native_by_name},
        reels_missing=sorted({r.intro for r in reels if not r.available}))
    return files, texts, manifest


# ---- package ------------------------------------------------------------------------------
def gather(source, native):
    s2db = read_archive(source / 'db/db.big', lambda n: n.startswith('data/db/ChallengeCore.'))
    s2 = vault_pair(s2db, 'data/db/ChallengeCore', 'skate2:ChallengeCore')
    teleport_hulls = tuple(f'/missions/{t["source_hull"]}/' for t in TELEPORTS)
    s2_missions = read_archive(source / 'content/missions.big',
                               lambda n: '/missions/f_1a_' in n or '/missions/m_' in n or
                               '/missions/d_' in n or '/missions/w_' in n or '/missions/t_' in n or
                               '/missions/r_' in n or '_props/' in n.lower() or
                               # contests (skate2_contest_goals): c_*, the online ones, the best trick test
                               # hull c_1a_05 plays in
                               '/missions/c_' in n or '/missions/ol_bt_' in n.lower() or
                               '/missions/ol_jam_' in n.lower() or '/missions/besttrick_' in n.lower() or
                               any(h in n for h in teleport_hulls))
    s2_misc = read_archive(source / 'big/miscload.big',
                           lambda n: n.startswith(('data/stream/f_1a_', 'data/boundary/f_1a_')))
    s2_locators = read_archive(source / 'big/globallocators.big')
    s2_boot = read_archive(source / 'big/miscboot.big', lambda n: n.startswith('data/fe/languages/')
                           and '_Global_' in n)
    s3db = read_archive(native / 'big/db.big', lambda n: n.endswith(('.vlt', '.bin')))
    s3_boot = read_archive(native / 'big/miscboot.big', lambda n: n.startswith('data/fe/languages/')
                           and '_Global_' in n)
    return s2, s2_missions, s2_misc, s2_locators, s2_boot, s3db, s3_boot


def find_dlc_package(dlc_source, name):
    hits = sorted(Path(dlc_source).rglob(name))
    if len(hits) != 1:
        raise ValueError(f'expected exactly one {name} under {dlc_source}, found {len(hits)}')
    return hits[0]


def gather_dlc(dlc_source):
    """Per DLC package: its vault, mission hulls, goal arenas, language tables and the world streams'
    global cells (the Parkade and School goals' volumes and locators), read only."""
    packs = {}
    for archive, (vault, group, online, lang_pack) in DLC_PACKS.items():
        files = read_archive(find_dlc_package(dlc_source, archive), lambda n: n.startswith((
            f'data/db/{vault}.', 'data/content/missions/', 'data/content/global_locators/',
            'data/fe/languages/', 'data/scene/anim/', 'data/content/aipaths/')) or (
                n.startswith('data/content/world/stream/') and n.endswith('/cSim_Global.xsf')))
        packs[archive] = dict(
            vault=vault_pair(files, f'data/db/{vault}', f'dlc:{vault}'), group=group, online=online,
            lang_pack=lang_pack,
            missions={n: d for n, d in files.items() if n.startswith('data/content/missions/')
                      and '/compressed/' not in n},
            locators={n: d for n, d in files.items() if n.startswith('data/content/global_locators/')
                      and n.endswith('.rx2')},
            languages={n: d for n, d in files.items() if n.startswith('data/fe/languages/')},
            anims={n: d for n, d in files.items() if n.startswith('data/scene/anim/')},
            # The DLC contests' AI routes (AIPATH_Challenge_c_1x_02_besttrick ...; every package also ships
            # the base routes, byte for byte).
            routes={n: d for n, d in files.items() if n.startswith('data/content/aipaths/')},
            streams={n.split('/')[4]: d for n, d in files.items() if n.endswith('/cSim_Global.xsf')
                     and n.startswith('data/content/world/stream/')})
    scene_archive, scene_name, ice_name = DLC_SCENE_PACK
    scenes = read_archive(find_dlc_package(dlc_source, scene_archive), lambda n: n in (scene_name, ice_name))
    return packs, scenes[scene_name], scenes[ice_name]


def eb0019_boxes(arena):
    """{trigger volume id: (min xyz, max xyz)} (AABB at +80 / +96 of each 0xF0 volume)."""
    out = {}
    for ent in dictionary(arena):
        if ent['kind'] != 0xEB0019:
            continue
        o = ent['pointer']
        _, _, count = struct.unpack_from('>III', arena, o)
        for i in range(count):
            v = o + 0x10 + 0xF0 * i
            out[struct.unpack_from('>Q', arena, v + 0xC8)[0]] = (
                struct.unpack_from('>3f', arena, v + 80), struct.unpack_from('>3f', arena, v + 96))
    return out


def eb0019_boxes_of(xsf):
    out = {}
    for _, _, (arena, _) in assets(xsf):
        out.update(eb0019_boxes(arena))
    return out


def generated_stream_xml(points):
    """Skate 2 goal stream tiles (200 m grid on odd hundreds, as its BAM goals ship them) around the
    goal's challenge locator and volumes: a centre tile and its eight neighbours."""
    xs, zs = [p[0] for p in points], [p[1] for p in points]
    cx = 200 * round((sum(xs) / len(xs) - 100) / 200) + 100
    cz = 200 * round((sum(zs) / len(zs) - 100) / 200) + 100
    lines = ['<?xml version="1.0" encoding="us-ascii"?>', '<StreamTiles Count="1">', '  <StreamTile>',
             f'    <Center>{cx}, {cz}</Center>']
    lines += [f'    <Tile>{cx + dx}, {cz + dz}</Tile>' for dz in (-200, 0, 200) for dx in (-200, 0, 200)
              if dx or dz]
    lines += ['  </StreamTile>', '</StreamTiles>']
    return ('\r\n'.join(lines) + '\r\n').encode('ascii')


def generated_boundary_xml(points, margin=60.0):
    """Challenge boundary: the box around the goal's locator and volumes, widened by margin."""
    x0, x1 = min(p[0] for p in points) - margin, max(p[0] for p in points) + margin
    z0, z1 = min(p[1] for p in points) - margin, max(p[1] for p in points) + margin
    lines = ['<?xml version="1.0" encoding="us-ascii"?>', '<Boundary>']
    lines += [f'  <Point>{x:.3f}, {z:.3f}</Point>' for x, z in ((x0, z0), (x1, z0), (x1, z1), (x0, z1))]
    lines.append('</Boundary>')
    return ('\r\n'.join(lines) + '\r\n').encode('ascii')


def build_package(source, native, root=None, dlc_source=None, inputs=None):
    """inputs: where prepared data is read from (default: root, else the installation holding native):
    content (the folder holding 0000000000000000: installed content packages), city (mods/skate2/
    world-support-gvr-v1) and livingworld (mods/skate2/livingworld-v1). The installer's stage holds only
    what it rebuilds, so it passes the installed copies of the rest."""
    base = root or native.parent.parent
    inputs = dict(dict(content=base, city=base, livingworld=base), **(inputs or {}))
    s2, s2_missions, s2_misc, s2_locators, s2_boot, s3db, s3_boot = gather(source, native)
    main = vault_pair(s3db, 'data/db/challengebanks/main', 'skate3:challengebanks/main')
    framework = vault_pair(s3db, 'data/db/challenge_local_data_framework', 'skate3:challenge_local_data_framework')
    local_template = vault_pair(s3db, 'data/db/challenge_local_data/ots_dwtn_01', 'skate3:ots_dwtn_01')
    collections = vault_pair(s3db, 'data/db/skatercollections', 'skate3:skatercollections')
    goals, excluded = s2_goals(s2, s2_missions, s2_misc)
    dlc_packs, dlc_scene = {}, None
    if dlc_source is not None:
        dlc_packs, scene, ice = gather_dlc(dlc_source)
        dlc_scene = (scene, ice)
        for archive, p in dlc_packs.items():
            more, skipped = s2_goals(p['vault'], p['missions'], {}, p['group'], p['online'], dlc=archive)
            goals += more
            excluded.update(skipped)
    import skate2_photo_goals as photo
    import skate2_film_goals as film
    photos, photos_left_out = photo.s2_photos(s2, s2_missions)
    films, films_left_out = film.s2_films(s2, s2_missions)
    # Skate 2's anywhere team films (type 39; Skate 3's team film parts film_anyw_*): no hull, no locator.
    import skate2_anywhere_films as anyw
    afilms, afilms_left_out = anyw.s2_anywhere_films(s2)
    # An anywhere film objective whose Skate 2 text label has no text (m_6p_13's objectives 2-5 name
    # 'm_6p_13_film_pool_team_13_obj1', in no table) showed none in Skate 2: no text here either.
    s2_english = read_label_table(s2_boot['data/fe/languages/english/LANGUAGE_English_Global_skate2ng.BIN'])
    for x in afilms:
        for i, label in enumerate(x.s2_objective_labels):
            if label and dlc.label_id(label) not in s2_english:
                x.s2_objective_labels[i] = ''
                x.notes.append(f'objective {i} text label {label} has no Skate 2 text: no text')
    import skate2_skate_goals as skate
    skate_local = vault_pair(s3db, f'data/db/challenge_local_data/{skate.TEMPLATE}', f'skate3:{skate.TEMPLATE}')
    # S.K.A.T.E. games Skate 2 bounds by data/boundary/<name>.xml alone (Alphabet, Classic) get a boundary
    # volume from that polygon in an unused online hull with one box volume (round 392).
    s2_boundaries = {n.split('/')[-1][:-4]: skate.boundary_polygon(d) for n, d in read_archive(
        source / 'big/miscload.big', lambda n: n.startswith('data/boundary/t_') and n.endswith('.xml')).items()}
    online = read_archive(source / 'content/missions.big', lambda n: '/missions/ol_' in n.lower())
    donors = []
    for hull in sorted({p.split('/')[3] for p in online if p.endswith('/cSim_Global.xsf')}):
        if hull in {t['source_hull'] for t in TELEPORTS}:
            continue
        prefix = f'data/content/missions/{hull}/'
        try:
            if len(cell_contents(online[prefix + 'cSim_Global.xsf'])[1]) != 1:
                continue
            teleports.move_trigger_hull(online[prefix + 'cSim_Global.xsf'], (0, 0, 0), (1, 1, 1))
        except Exception:
            continue
        donors.append((hull, {p: d for p, d in online.items() if p.startswith(prefix)}))
    games, games_left_out = skate.s2_skates(s2, s2_missions, skate.local_keys(skate_local),
                                            boundary_polygons=s2_boundaries, donors=donors)
    import skate2_race_goals as race
    races, races_left_out = race.s2_races(s2, s2_missions, 'race')
    ftls, ftls_left_out = race.s2_races(s2, s2_missions, 'ftl')
    # Skate 2's contests (best trick, bowl series and jams, demos), online-only ones included (user, 22 Nov:
    # try the online content too).
    import skate2_contest_goals as contest
    contests, contests_left_out = [], {}
    for kind in contest.KINDS:
        kept, out = contest.s2_contests(s2, s2_missions, kind, online=True)
        contests += kept
        contests_left_out.update(out)
    # Skate 3 inherited some Skate 2 mission hulls: a photo or film whose hull shares asset GUIDs or
    # trigger volumes with Skate 3's own missions stays out (the collision check below refuses it).
    s3m = read_archive(native / 'content/missions.big', lambda n: n.endswith('.xsf'))
    s3_ids, s3_guid_hulls = set(), {}
    for path, data in s3m.items():
        for guid, _, (arena, _) in assets(data):
            s3_ids.add(guid)
            s3_guid_hulls.setdefault(guid, set()).add(path.split('/')[3])
            s3_ids.update(eb0019_volumes(arena))

    # Only a trigger volume ID shared with a Skate 3 mission keeps a goal out (its trigger messages are keyed
    # by that ID). A shared asset GUID does not: Skate 3 reuses such GUIDs across its own missions with
    # different content (310: 4D96CEE44CDCD6AA in street_indu_01_props_r2, street_univ_02_round_03_props and
    # street_indu_02_props_r3), so GUIDs are hull-scoped; skatepark series 2/3 and Barbee's film only shared
    # GUIDs and are noted instead.
    s3_volumes = set()
    for data in s3m.values():
        for _, _, (arena, _) in assets(data):
            s3_volumes.update(eb0019_volumes(arena))

    # A presentation asset (cPres_Global: a props model, a banner) shared with one Skate 3 mission is the same
    # model in both games, not a collision (22 Nov: the 2a best tricks, the branded jams and both demos shared
    # only prop models with Skate 3's demo_indu_01 / vert_dwtn_01 / street_indu_03 props hulls).
    def clashes(x):
        shared = set()
        for hull in x.hull_sources:
            for path, data in x.missions.items():
                if path.startswith(f'data/content/missions/{hull}/') and path.endswith('.xsf'):
                    presentation = path.endswith('/cPres_Global.xsf')
                    for guid, _, (arena, _) in assets(data):
                        if s3_volumes & set(eb0019_volumes(arena)):
                            return True
                        if len(s3_guid_hulls.get(guid, ())) == 1 and not presentation:
                            return True         # tied to one Skate 3 mission: a real collision
                        if guid in s3_guid_hulls:
                            shared.add(guid)
        if shared:
            x.notes.append(f'{len(shared)} asset GUID(s) also used by Skate 3 missions (hull-scoped, kept): '
                           f'{sorted(f"{g:016X}" for g in shared)}')
        return False
    homes_index = {}
    for path, data in s2_locators.items():
        for k, n, _, _ in eb0009_locators(data):
            if k == 'G':
                homes_index.setdefault(n, set()).add(path)
    # DLC map photos and films (their packages' own groups), each on its own stream.
    DLC_PHOTO_ROOTS = ('dlc_spot_photo_skate1_classic',)
    DLC_FILM_ROOTS = ('dlc_spot_film_skate1_classic', 'dlc_community_center_spotfilms', 'dlc_school_spotfilm',
                      'dlc_spot_film_rob_fantasy_plaza', 'dlc_spot_films_rob_is_cameraman')
    for archive, pk in dlc_packs.items():
        # Objective attributes resolve through the base ChallengeCore too (round 421: spot_film's PointsValid).
        inherit = VaultChain(pk['vault'], s2)
        more, why = photo.s2_photos(pk['vault'], pk['missions'], DLC_PHOTO_ROOTS, archive, inherit=inherit)
        photos += more
        photos_left_out.update(why)
        more, why = film.s2_films(pk['vault'], pk['missions'], DLC_FILM_ROOTS, archive, inherit=inherit)
        # Superseded duplicates of m_1x_24 / m_1x_21 (same titles, locators and hulls; the School
        # unlock checks only m_1x_21..24): reports/log268_skate2_dlc_goals.md.
        for dup in ('m_1x_03_spotfilm_triplethreat_dlc', 'm_1x_04_spotfilm_techline_dlc'):
            if any(x.source == dup for x in more):
                why[dup] = 'superseded duplicate of a DLC film with the same title and locators'
        more = [x for x in more if x.source not in why]
        films += more
        films_left_out.update(why)
        more, why = skate.s2_skates(pk['vault'], pk['missions'], skate.local_keys(skate_local),
                                    ('dlc_skate_single_player_skate1_classic',), archive)
        games += more
        games_left_out.update(why)
        # The DLC maps' contests (round 393): their groups inherit from base Skate 2's contest groups.
        chain = VaultChain(pk['vault'], s2)
        for kind in contest.KINDS:
            more, why = contest.s2_contests(chain, pk['missions'], kind, package=archive,
                                            roots=contest.DLC_ROOTS[kind])
            contests += more
            contests_left_out.update(why)
        for path, data in pk['locators'].items():
            for k, n, _, _ in eb0009_locators(data):
                if k == 'G':
                    homes_index.setdefault(n, set()).add(path)
    # An objective text label with no text in the tables Skate 2 reads for the goal (its DLC package's, else the
    # Global ones) showed none in Skate 2: none here either (as the anywhere films above; round 393: Hell On
    # Wheels m_2x_02 names 'ID_DLC_CHALLENGE_M_2X_02_SPOTFILM_RDFP_02_OBJ1A', in no table).
    pack_english = {archive: read_label_table(pk['languages'][
        f"data/fe/languages/english/LANGUAGE_English_{pk['lang_pack']}_skate2ng-dlc_{pk['lang_pack']}.BIN"])
        for archive, pk in dlc_packs.items()}
    for x in photos + films:
        english = pack_english[x.package] if x.package else s2_english
        for i, label in enumerate(x.s2_objective_labels):
            if label and dlc.label_id(label) not in english:
                x.s2_objective_labels[i] = ''
                x.notes.append(f'objective {i} text label {label} has no Skate 2 text: no text')
    for kept, out in ((photos, photos_left_out), (films, films_left_out), (games, games_left_out),
                      (races, races_left_out), (ftls, ftls_left_out), (contests, contests_left_out)):
        for x in [x for x in kept if clashes(x)]:
            kept.remove(x)
            out[x.source] = 'its hull shares asset or volume IDs with a Skate 3 mission'
        for x in list(kept):
            homes = len(homes_index.get(x.location, ()))
            if homes == 1:
                continue
            if homes > 1:
                x.multi_home = True             # resolved once the arenas load: the copy nearest its hull
                continue
            donor = LOCATOR_DONORS.get(x.source)
            if donor and len(homes_index.get(donor, ())) == 1:
                x.donor = (x.location, donor)   # its hull's start group moves onto the donor (below)
                x.location = donor
                continue
            kept.remove(x)
            out[x.source] = f'challenge locator {x.location} in {homes} arenas'
        for x in list(kept):
            hull_names = {n for h in x.hull_sources for _, n, _, _ in cell_contents(
                x.missions[f'data/content/missions/{h}/cSim_Global.xsf'])[0]}
            lost = [n for n in getattr(x, 'locators', []) if n not in hull_names and n not in homes_index]
            if lost:
                kept.remove(x)
                out[x.source] = f'locator(s) {lost} in no hull or arena'
    newest = newest_scene_files(native, inputs['content'])
    # Race and follow-the-leader intros (the FTL pro challenge intros) merge like the film intros.
    # Contest rounds' cutscenes (besttrick_<contest>_<n>) merge the same way, one entry per round.
    contest_scenes = contest.round_intros(contests)
    # A photo intro list's other scenes (m_2a_01's story cutscene before its photo intro) merge the same way.
    photo_extras = [e for p in photos for e in p.extra_intros]
    # Photo reel scenes (log 516) merge the same way (build_intros keeps them apart from the intros).
    photo_reels = [r for p in photos for r in p.reels.values()]
    intro_files, intro_texts, intro_manifest = build_intros(source, goals + photos + photo_extras + films + [x for x in games if x.intro] + [
        x for x in races + ftls if x.intro] + contest_scenes + photo_reels, newest, s2_boot, dlc_scene,
                                                            dlc_packs, native_recipes(native),
                                                            native_cutscene_lines(native), native)

    # Locators: each goal's challenge locator lives in one Skate 2 global arena.
    arenas = {}
    for path, data in s2_locators.items():
        arenas[path.rsplit('/', 1)[1]] = (data, eb0009_locators(data))
    for p in dlc_packs.values():
        for path, data in p['locators'].items():
            name = path.rsplit('/', 1)[1]
            if name in arenas:
                raise ValueError(f'DLC arena {name} shares a base arena name')
            arenas[name] = (data, eb0009_locators(data))
    # Challenge locators Skate 2 keeps in two arenas at different places (photo m_2d_01 Burnette signup:
    # Urban Res / Waterfront 15 m apart; film m_4g_01 Johnson: Old Town / Waterfront 640 m apart): the copy
    # nearest the goal's own hull locators is the goal's; every other copy moves onto it, so whichever
    # arena the game finds first agrees. A start locator only in the goal's hull (FTL Spillway) moves an
    # unused test goal's locator group (LOCATOR_DONORS) onto the hull's start group.
    arena_moves, aligned = {}, set()
    for x in photos + films + games + races + ftls + contests:
        hull_locs = cell_contents(x.missions[f'data/content/missions/{x.hull_sources[0]}/cSim_Global.xsf'])[0]
        if getattr(x, 'donor', None):
            group, donor = x.donor
            start = next((m for k, n, _, m in hull_locs if k == 'G' and n == group), None)
            if start is None:
                raise ValueError(f'{x.source}: start group {group} not in its hull')
            a_name = next(iter(homes_index[donor])).rsplit('/', 1)[1]
            arena_moves.setdefault(a_name, {})[donor] = start
            x.notes.append(f'challenge locator {group} is only in its hull: unused locator {donor} ({a_name}) '
                           'moved onto it')
        elif getattr(x, 'multi_home', False):
            copies = [(a, m) for a, (_, locs) in sorted(arenas.items())
                      for k, n, _, m in locs if k == 'G' and n == x.location]
            cx = sum(m[12] for *_, m in hull_locs) / len(hull_locs)
            cz = sum(m[14] for *_, m in hull_locs) / len(hull_locs)
            best = min(copies, key=lambda c: (c[1][12] - cx) ** 2 + (c[1][14] - cz) ** 2)
            x.location_arena = best[0]
            for a_name, m in copies:
                if a_name != best[0]:
                    arena_moves.setdefault(a_name, {})[x.location] = best[1]
                    aligned.add(x.location)
            x.notes.append(f'challenge locator {x.location} in {len(copies)} arenas: {best[0]} (nearest its hull) '
                           'kept; the other copies moved onto it')
    for a_name, moves in sorted(arena_moves.items()):
        data = teleports.move_locator_groups(arenas[a_name][0], moves, childless_ok=aligned)
        arenas[a_name] = (data, eb0009_locators(data))
    files, manifest_goals = [], []
    used_arenas = set()
    hull_cells = {}
    for g in goals:
        homes = [a for a, (_, locs) in arenas.items() if any(k == 'G' and n == g.location for k, n, _, _ in locs)]
        if len(homes) != 1:
            raise ValueError(f'{g.source}: challenge locator {g.location} in {homes}')
        g.locator_file = homes[0]
        used_arenas.add(homes[0])
        missions = g.missions
        if g.hull_source:
            prefix = f'data/content/missions/{g.hull_source}/'
            cell = missions[prefix + 'cSim_Global.xsf']
            hull_cells[g.name] = cell_contents(cell)
            boxes = eb0019_boxes_of(cell)
            for path in sorted(p for p in missions if p.startswith(prefix)):
                leaf = path[len(prefix):]
                if leaf.lower().startswith(g.hull_source.lower() + '_'):
                    leaf = g.name + leaf[len(g.hull_source):]
                if leaf == f'{g.name}_Sim.loc':
                    continue                    # DLC hulls ship one; the table below is written for all
                files.append((f'data/content/missions/{g.name}/{leaf}', missions[path]))
            groups = [x for x in hull_cells[g.name][0] if x[0] == 'G']
            files.append((f'data/content/missions/{g.name}/{g.name}_Sim.loc', loc_xml(groups, True)))
        else:
            # Parkade / School: the goal's volumes and indicator locators are in the DLC world stream.
            cell = dlc_packs[g.dlc]['streams'][g.stream]
            hull_cells[g.name] = cell_contents(cell)
            boxes = eb0019_boxes_of(cell)
        if g.stream_source:
            files.append((f'data/stream/{g.name}.xml', s2_misc[f'data/stream/{g.stream_source}.xml']))
            files.append((f'data/boundary/{g.name}.xml', s2_misc[f'data/boundary/{g.stream_source}.xml']))
        else:
            # No DLC goal ships stream/boundary XML: tiles and a box around its locator and volumes.
            loc = next(m for k, n, _, m in arenas[homes[0]][1] if k == 'G' and n == g.location)
            points = [(loc[12], loc[14])]
            for vid in [g.trigger[0], g.scoring[0]] + g.objective_volumes:
                if vid in boxes:
                    lo, hi = boxes[vid]
                    points += [(lo[0], lo[2]), (hi[0], hi[2])]
            files.append((f'data/stream/{g.name}.xml', generated_stream_xml(points)))
            files.append((f'data/boundary/{g.name}.xml', generated_boundary_xml(points)))
            g.notes.append('stream tiles and boundary generated (no Skate 2 XML for DLC goals)')
        for props, source_hull in zip(g.props, g.props_sources):
            props_prefix = f'data/content/missions/{source_hull}/'
            for path in sorted(p for p in missions if p.startswith(props_prefix)):
                leaf = path[len(props_prefix):]
                if leaf.lower().startswith(source_hull.lower() + '_'):
                    leaf = props + leaf[len(source_hull):]
                files.append((f'data/content/missions/{props}/{leaf}', missions[path]))
            # No stream/boundary XML: both games key those by challenge, not by props hull.
        # Skate 2 spot volumes stay out of the records (Skate 3 OTS never sets them).
        missing = [v for v in g.spot_volumes if v not in hull_cells[g.name][1]]
        if missing:
            g.notes.append('Skate 2 spot volume(s) ' + ', '.join(f'{v:016X}' for v in missing) +
                           ' are not in the goal hull (Skate 2 data quirk)')
    # Teleport markers: trigger hulls plus start/exit locators moved within the Waterfront arena.
    if TELEPORT_ARENA not in used_arenas:
        raise ValueError(f'teleport locators need {TELEPORT_ARENA} in the package')
    tp_bank, tp_fw, tp_locals, tp_files, moved_arena, tp_texts, tp_manifest = build_teleports(
        main, framework, s2_missions, arenas[TELEPORT_ARENA][0], s2_boot)
    arenas[TELEPORT_ARENA] = (moved_arena, eb0009_locators(moved_arena))
    files += tp_files
    # Skate 2's own stadium teleports: their start/exit locators' arenas ship with the package.
    s2tp_bank, s2tp_fw, s2tp_locals, s2tp_files, s2tp_texts, s2tp_report, s2tp_arenas = build_s2_teleports(
        main, framework, s2, s2_missions, arenas, s2_boot)
    files += s2tp_files
    used_arenas |= s2tp_arenas
    for name in sorted(used_arenas):
        data, locs = arenas[name]
        files.append((f'{LOCATOR_DIR}/{name}', data))
        files.append((f'{LOCATOR_DIR}/{name[:-4]}.loc', loc_xml([x for x in locs if x[0] == 'G'], False)))

    bank, fw, locals_ = build_records(main, framework, local_template, goals)
    # Skate 2's AI skater routes for the photos' and films' pros (Hit And Bounce's pros stood still:
    # every film asked for the missing ch_film_dwtn_01, the photos for Downtown's ch_photo_dwtn_01).
    s2_routes = read_archive(source / 'big/aipaths.big', lambda n: n.startswith(photo.ROUTE_DIR + '/'))
    for archive, pk in dlc_packs.items():
        for n, d in pk['routes'].items():
            if s2_routes.setdefault(n, d) != d:
                raise ValueError(f'{archive}: {n} differs from the base game route')
    photo.assign_routes(photos + films, s2_routes)
    files += [(photo.route_path(x), photo.skate3_route(x.route, photo.route_kind(x), x.route_index))
              for x in photos + films if x.route_index]
    files += race.assign_routes(races, s2_routes, 'race') + race.assign_routes(ftls, s2_routes, 'ftl')
    for kind in contest.KINDS:
        files += contest.assign_routes([x for x in contests if x.kind == kind], s2_routes, kind)
    # Round 414: Elementary S.K.A.T.E.'s route, authored from Skate 2's recorded flatground tricks (none shipped).
    for x in games:
        if getattr(x, 'authored_route', False):
            name = f'{photo.ROUTE_DIR}/AIPATH_Challenge_{skate.authored.STEM}.rx2'
            if name in s2_routes:
                raise ValueError(f'{name}: Skate 2 ships it; nothing to author')
            s2_routes[name] = skate.authored.route_for_game(x, s2_routes, dlc_source)
    files += skate.assign_routes(games, s2_routes)      # S.K.A.T.E. AI paths (round 393)
    photo_local =vault_pair(s3db, f'data/db/challenge_local_data/{photo.TEMPLATE}', f'skate3:{photo.TEMPLATE}')
    ph_files, photo_cells, ph_arenas = photo.photo_files(photos + films + games + races + ftls + contests, arenas)
    # Skate 2 matched condition volume ids as single floats; the quoted ids Skate 3 reads match exactly (round
    # 418: Boot Camp's launch gap names a volume id its hull has only under Skate 2's float compare).
    for x in photos + films:
        for old, new in photo.resolve_float_volume_ids(x, photo_cells[x.name][1]):
            x.notes.append(f'condition volume {old:016X} -> {new:016X}: the hull volume Skate 2 matched it to '
                           '(its single-float compare)')
    ai_characters = {k for c, k in collections.records if c == h64('ai_characters')}
    known = s3_collections(s3db)
    # The goal givers the New San Van package adds (build_nsv_dlc.GIVER_CHARACTERS, when this install has their
    # model): their goals keep Skate 2's spawn lists. Rebuild the NSV package with the same root.
    known |= dlc.giver_character_keys(base, native, inputs['content'])
    # Each goal's challenge/start locator (and its spawn children) from the global arenas, for its fixed
    # camera (photo.fixed_camera; races, follow-the-leader and contests since round 372).
    arena_named = {}
    for _, (_, locs) in arenas.items():
        for loc in locs:
            arena_named.setdefault(loc[1], loc)
    for x in photos + films + races + ftls + contests:
        x.arena_locators = [v for n, v in arena_named.items() if n.split('::')[0] in (x.location, x.start_location)]
    ph_bank, ph_fw, ph_locals = photo.build_photo_records(main, framework, photo_local, photos, ai_characters, known)
    files += ph_files
    for name in sorted(ph_arenas - used_arenas):
        data, locs = arenas[name]
        files.append((f'{LOCATOR_DIR}/{name}', data))
        files.append((f'{LOCATOR_DIR}/{name[:-4]}.loc', loc_xml([x for x in locs if x[0] == 'G'], False)))
    used_arenas |= ph_arenas
    film_local = vault_pair(s3db, f'data/db/challenge_local_data/{film.TEMPLATE}', f'skate3:{film.TEMPLATE}')
    # Films inside a guarded no-skate zone bring that zone's guards: a film's living-world management (63,
    # inherited) clears the area at its start, zone guards included (log 393: Hit And Bounce, 'Don't get
    # Busted!', had no guard; the dt_2 zone patrols 36 m from its start), while Skate 2 played it among the
    # zone's guards and without other peds (user, 395: keeping every ped with management 0 was wrong). The
    # film spawns the zone's own guards on the zone's patrol waypoints (its own spawns survive its cleanup).
    import skate2_security_zones as zones_mod
    zone_patrols = []
    for z_name, z_blob, z_type, z_flags in zones_mod.s2_zones(s2):
        elems = zones_mod.spawn_elements(z_blob)
        pos = zones_mod.waypoint_positions(inputs['city'], [w for _, w, _, _ in elems])
        zone_patrols.append((z_name, z_blob, z_type, z_flags, list(pos.values())))
    for f in films:
        loc = arena_named.get(f.location)
        if loc is None:
            continue
        x, z = loc[3][12], loc[3][14]
        best = min(((min(((p[0] - x) ** 2 + (p[2] - z) ** 2) ** 0.5 for p in pts), name, blob, t, fl)
                    for name, blob, t, fl, pts in zone_patrols if pts), default=None)
        if best and best[0] <= GUARDED_FILM_RADIUS:
            near, z_name, z_blob, z_type, z_flags = best
            f.zone_guards = (z_type, z_flags, zones_mod.renamed_spawn(z_blob))
            f.notes.append(f'inside no-skate zone {z_name} (patrol {near:.0f} m from its start): spawns its guards')
    # New San Van's no-skate / high-alert paint (Skate 2 WorldPainter layer 6) at 1 m for src/: Skate 3's zone
    # guard code (sub_826B8038) asks for it at each zone guard's position (skate3_world_loading.cpp).
    no_skate_raster, raster_order, raster_in, raster_n = zones_mod.no_skate_raster(
        inputs['city'], [p for *_, pts in zone_patrols for p in pts])
    fm_bank, fm_fw, fm_locals = film.build_film_records(main, framework, film_local, films, ai_characters, known)
    afm_local = vault_pair(s3db, f'data/db/challenge_local_data/{anyw.TEMPLATE}', f'skate3:{anyw.TEMPLATE}')
    af_bank, af_fw, af_locals = anyw.build_anywhere_film_records(main, framework, afm_local, afilms)
    sk_bank, sk_fw, sk_locals = skate.build_skate_records(main, framework, skate_local, games, ai_characters)
    # Skate 2's single-player Hall of Meat (anywhere bail goals on Skate 2's hall_of_meat_sp graph): LEFT OUT
    # since round 390 (user). Skate 2 runs these 60 goals in the background (global data Global 2, like its
    # go-to steps and teleports: no marker, no sign-up; completed by any qualifying bail); Skate 3 has no
    # background Hall of Meat, and rounds 304-307 made them sign-up goals at markers Skate 2 never had.
    # skate2_hom_goals stays for a later background port; Skate 3's own Hall of Meat is untouched.
    import skate2_hom_goals as hom
    s2_homs, homs_left_out = hom.s2_homs(s2)
    homs_left_out.update({x.source: 'Skate 2 runs it in the background (Global 2: no marker, no sign-up); '
                          'left out (round 390)' for x in s2_homs})
    homs = []
    # Skate 2's races and follow-the-leader goals (course records in each goal's local vault).
    course_templates = []   # their records are copied (race course defaults): validate() step 4
    for kind, kept in (('race', races), ('ftl', ftls)):
        t = race.KINDS[kind]['template']
        rc_local = vault_pair(s3db, f'data/db/challenge_local_data/{t}', f'skate3:{t}')
        course_templates.append(rc_local)
        rc_bank, rc_fw, rc_locals = race.build_race_records(
            main, framework, rc_local, kept, kind, ai_characters, known,
            scene_names={intros.scene_name(r) for r in intros.read_scene_table(dict(intro_files)[SCENE_FILE])[0]})
        bank += rc_bank
        fw += rc_fw
        locals_.update(rc_locals)
    # Skate 2's contests (rounds in each goal's local vault, with the template's round class chain).
    renamed_scenes = {s.intro: s.intro for s in contest_scenes}
    contest_groups = set()
    for kind in contest.KINDS:
        kept = [x for x in contests if x.kind == kind]
        if not kept:
            continue
        t = contest.KINDS[kind]['template']
        ct_local = vault_pair(s3db, f'data/db/challenge_local_data/{t}', f'skate3:{t}')
        course_templates.append(ct_local)
        ct_bank, ct_fw, ct_locals = contest.build_contest_records(
            main, framework, ct_local, kept, kind, ai_characters, known,
            scene_names={intros.scene_name(r) for r in intros.read_scene_table(dict(intro_files)[SCENE_FILE])[0]},
            renamed_scenes=renamed_scenes, emitted=contest_groups)
        bank += ct_bank
        fw += ct_fw
        locals_.update(ct_locals)
    locals_.update(sk_locals)
    bank += ph_bank + fm_bank + sk_bank + af_bank
    fw += ph_fw + fm_fw + sk_fw + af_fw
    locals_.update(ph_locals)
    locals_.update(fm_locals)
    locals_.update(af_locals)
    bank += tp_bank + s2tp_bank
    fw += tp_fw + s2tp_fw
    locals_.update(tp_locals)
    locals_.update(s2tp_locals)
    # Skate 2's no-skate zones: the guards of New San Van's guarded spots (Hit And Bounce's security).
    import skate2_security_zones as zones
    # Goals without a spot of their own (zones, Hall of Meat) take a Skate 2 named-place marker (F_/Z_
    # global locators) as their Location; the arenas holding them ship with the package.
    markers = {}
    for a_name, (_, locs) in sorted(arenas.items()):
        for k, n, _, m in locs:
            if k == 'G' and (n.startswith('F_') or n.startswith('Z_')):
                markers.setdefault(n, (a_name, m))
    zone_locations = zones.zone_markers(s2, inputs['city'], {n: m for n, (_, m) in markers.items()})
    for marker in sorted(set(zone_locations.values()) | {x.marker for x in homs}):
        a_name = markers[marker][0]
        if a_name not in used_arenas:
            data, locs = arenas[a_name]
            files.append((f'{LOCATOR_DIR}/{a_name}', data))
            files.append((f'{LOCATOR_DIR}/{a_name[:-4]}.loc', loc_xml([x for x in locs if x[0] == 'G'], False)))
            used_arenas.add(a_name)
    zone_bank, zone_fw, zone_locals, zone_rows = zones.build_zone_records(main, framework, s2, zone_locations)
    # Zone guards and the goal givers both ship in the NSV records package (build_nsv_dlc).
    lw_records = zones.prepared_guards(inputs['livingworld']) | \
        dlc.giver_character_keys(base, native, inputs['content'])
    bank += zone_bank
    fw += zone_fw
    locals_.update(zone_locals)
    fw.append(audio_record(collections))
    fw += dmo_records(collections)
    everything =goals + photos + films + games + races + ftls + contests + homs
    port_dmo_reset(main, s2, bank, everything)
    # The DLC maps' goals read theirs through their package's vault (round 393: the DLC contests).
    for archive, pk in dlc_packs.items():
        port_dmo_reset(main, VaultChain(pk['vault'], s2), bank,
                       [x for x in everything if (getattr(x, 'package', '') or getattr(x, 'dlc', '')) == archive])
    bank_vlt, bank_bin = write_vault(BANK_VAULT, bank, STAMP_BANK)
    fw_vlt, fw_bin = write_vault(FRAMEWORK_VAULT, fw, STAMP_FRAMEWORK)
    endc = b'EndC' + struct.pack('>I', 16) + bytes(8)
    db = [(f'data/db/{FRAMEWORK_VAULT}.vlt', fw_vlt), (f'data/db/{FRAMEWORK_VAULT}.bin', fw_bin),
          (f'data/db/{FRAMEWORK_VAULT}.opt', endc),
          (f'data/db/challengebanks/{BANK_VAULT}.vlt', bank_vlt),
          (f'data/db/challengebanks/{BANK_VAULT}.bin', bank_bin),
          (f'data/db/challengebanks/{BANK_VAULT}.opt', endc)]
    for name, rec in locals_.items():
        vlt, binf = write_vault(name, rec if isinstance(rec, list) else [rec], STAMP_BANK)
        db += [(f'data/db/challenge_local_data/{name}.vlt', vlt), (f'data/db/challenge_local_data/{name}.bin', binf)]
    vaultlist = ('<?xml version="1.0" encoding="utf-8"?>\r\n<VaultList>\r\n'
                 f'  <VaultFile>{FRAMEWORK_VAULT}.vlt</VaultFile>\r\n'
                 f'  <VaultFile>challengebanks\\{BANK_VAULT}.vlt</VaultFile>\r\n</VaultList>').encode()
    texts = goal_texts(goals, s2_boot, description_cap(s3_boot), dlc_packs)
    for lang, labels in intro_texts.items():
        texts[lang].update(labels)
    for lang, labels in s2tp_texts.items():
        texts[lang].update(labels)
    for lang, labels in tp_texts.items():
        texts[lang].update(labels)
    for lang, labels in photo.photo_texts(photos + films + games + races + ftls + contests + afilms, s2_boot,
                                          dlc_packs).items():
        texts[lang].update(labels)
    for lang, labels in hom.hom_texts(homs, s2_boot).items():
        texts[lang].update(labels)
    lang_files = []
    for lang in dlc.LANGUAGES:
        folder = f'data/fe/languages/{lang.lower()}'
        lang_files.append((f'{folder}/LANGUAGE_{lang}_{PACK}_skate3ng-dlc_{PACK}.BIN', label_table(texts[lang], PACK)))
        lang_files.append((f'{folder}/LANGUAGE_{lang}_HISTOGRAM_skate3ng-dlc_{PACK}.BIN',
                           histogram(texts[lang].values())))
    dmo_files = skate2_dmo_files(source)
    files = ([(f'./{PACK}.ver', VERSION_FILE), (VAULTLIST, vaultlist)] + db + files + intro_files + lang_files +
             dmo_files)

    for g in goals:
        cell_locs, volumes = hull_cells[g.name]
        _, gl = arenas[g.locator_file]
        loc = next(m for k, n, _, m in gl if k == 'G' and n == g.location)
        spawns = [dict(name=n, position=[round(x, 4) for x in m[12:15]]) for k, n, p, m in gl
                  if k == 'R' and n.startswith(g.location + '::')]
        manifest_goals.append(dict(
            source=g.source, name=g.name, collection_key=f'{h64(g.name):016X}',
            title_label=g.title, title=texts['English'][g.title].decode('latin1'),
            description_label=g.desc, description=texts['English'][g.desc].decode('latin1'),
            skate2_title_label=g.title_label, skate2_hull=g.hull_source, stream=g.stream,
            skate2_dlc_package=g.dlc or None,
            props_hulls=[dict(name=p, skate2_hull=s) for p, s in zip(g.props, g.props_sources)],
            skate2_stream_boundary_xml=g.stream_source, skate2_online_twins=g.twins,
            own_it_points=g.own, killed_it_points=g.kill, rewards=list(g.rewards),
            float_8022=struct.unpack('>f', struct.pack('>I', g.float_8022))[0] if g.float_8022 else None,
            location=dict(name=g.location, arena=g.locator_file, position=[round(x, 4) for x in loc[12:15]],
                          spawns=spawns),
            start_location=g.location, map_start_location=g.location,
            # (Skate 2 DLC quirk: one Rob goal's indicator is its arena challenge locator.)
            visual_indicators=[dict(name=n, position=[round(x, 4) for x in next(
                m for k, nn, _, m in list(cell_locs) + list(gl) if nn == n)[12:15]]) for n in g.indicators],
            trigger_boundary=dict(id=f'{g.trigger[0]:016X}', debug=g.trigger[1]),
            scoring_boundary=dict(id=f'{g.scoring[0]:016X}', debug=g.scoring[1]),
            skate2_spot_volumes=[f'{v:016X}' for v in g.spot_volumes],
            hull_volumes=[f'{v:016X}' for v in volumes],
            hull_locators=sorted({n for _, n, _, _ in cell_locs}),
            files=sorted(p for p, _ in files if f'/{g.name}/' in p or p.endswith(f'/{g.name}.xml')
                         or p.endswith(f'/{g.name}.vlt') or p.endswith(f'/{g.name}.bin')),
            notes=g.notes))
    # Where Skate 3's location teleport puts the skater at each packaged locator group (round 396: the Challenge
    # Map lists every map's goals; starting one on another Skate 2 map reloads into that map there, goals.txt
    # place=; round 398: the group's spawn point, not the group, where the giver stands).
    placements = {}
    for path, data in files:
        if path.startswith(LOCATOR_DIR + '/') and path.endswith('.rx2'):
            for nm, m in spawn_points(eb0009_locators(data)).items():
                placements.setdefault(nm, m)
    manifest = dict(
        format='NSV_GOALS_MANIFEST_V1', package=dict(
            id=PACKAGE_ID.decode(), directory=PACKAGE_DIR, archive=f'{PACK}_00000000.big',
            display_name=DISPLAY_NAME, title_id=f'{dlc.TITLE_ID:08X}', vaultlist=VAULTLIST,
            vaults=[f'data/db/{FRAMEWORK_VAULT}.vlt', f'data/db/challengebanks/{BANK_VAULT}.vlt'],
            dlc_content_id=DLC_CONTENT_ID),
        naming_contract='every added collection name starts with nsv_',
        world=dict(name=WORLD, key=f'{WORLD_KEY:016X}'),
        dmo=dict(world=DMO_WORLD, world_key=f'{h64(DMO_WORLD):016X}', bank=DMO_BANK, set=DMO_SET,
                 files=len(dmo_files), bytes=sum(len(d) for _, d in dmo_files)),
        groups=dict(root=ROOT, root_key=f'{h64(ROOT):016X}', own_the_spots=TYPE_GROUP,
                    own_the_spots_key=f'{h64(TYPE_GROUP):016X}',
                    state_graph='challenge_stategraph/ownthespot_shared_mlui'),
        global_locator_arenas=[f'{LOCATOR_DIR}/{n}' for n in sorted(used_arenas)],
        locator_placements=placements,
        excluded=excluded, goals=manifest_goals, intros=intro_manifest,
        photos=dict(group=photo.GROUP, group_key=f'{h64(photo.GROUP):016X}', template=photo.TEMPLATE,
                    goals=[dict(source=x.source, name=x.name, collection_key=f'{h64(x.name):016X}',
                                title=texts['English'][x.title].decode('latin1'),
                                description=texts['English'][x.desc].decode('latin1'),
                                hulls=[dict(name=h, skate2_hull=s) for h, s in zip(x.hulls, x.hull_sources)],
                                location=x.location, start_location=x.start_location, intro=x.intro,
                                intro_events=[list(e) for e in x.intro_events],
                                intro_extras={e.name: e.intro for e in x.extra_intros},
                                killed_it_points=x.killed, skate2_killed_it_points=x.s2_killed or x.killed,
                                rewards=list(x.rewards), stream=x.stream,
                                skate2_dlc_package=x.package or None,
                                boundary=f'{x.boundary[0]:016X}', indicators=x.indicators, camera=x.camera,
                                ai_route=photo.route_name(x), sequence=len(x.sequence), notes=x.notes,
                                activation=[m for m, _ in x.s2_activation],
                                scoring_boundaries=[f'{struct.unpack_from(">Q", bytes(sb.raw), 8)[0]:016X}'
                                                    if m in photo.BOUNDARY_MODES else None
                                                    for m, sb in x.s2_activation],
                                own_it_points=x.own_points, marker_resets=x.marker_resets)
                           for x in photos],
                    left_out=photos_left_out),
        films=dict(group=film.GROUP, group_key=f'{h64(film.GROUP):016X}', template=film.TEMPLATE,
                   goals=[dict(source=x.source, name=x.name, collection_key=f'{h64(x.name):016X}',
                               title=texts['English'][x.title].decode('latin1'),
                               description=texts['English'][x.desc].decode('latin1'),
                               hulls=[dict(name=h, skate2_hull=s) for h, s in zip(x.hulls, x.hull_sources)],
                               location=x.location, start_location=x.start_location, intro=x.intro,
                               parts=len(x.parts), killed_it_points=film.kill_target(x),
                               skate2_killed_it_points=x.killed, rewards=list(x.rewards),
                               stream=x.stream, skate2_dlc_package=x.package or None,
                               boundary=f'{x.boundary[0]:016X}', camera=x.camera, ai_route=photo.route_name(x),
                               notes=x.notes, activation=[m for m, _ in x.part_activation],
                               skate2_activation=[m for m, _ in x.s2_activation],
                               scoring_boundaries=[f'{struct.unpack_from(">Q", bytes(sb.raw), 8)[0]:016X}'
                                                   if m in photo.BOUNDARY_MODES else None
                                                   for m, sb in x.part_activation]) for x in films],
                   left_out=films_left_out),
        anywhere_films=dict(group=anyw.GROUP, group_key=f'{h64(anyw.GROUP):016X}', template=anyw.TEMPLATE,
                            goals=[dict(source=x.source, name=x.name, collection_key=f'{h64(x.name):016X}',
                                        title=texts['English'][x.title].decode('latin1'),
                                        description=texts['English'][x.desc].decode('latin1'),
                                        parts=len(x.parts), killed_it_points=film.kill_target(x),
                                        skate2_killed_it_points=x.killed,
                                        objectives=[dict(text=x.s2_objective_labels[i], value=x.objective_param(i),
                                                         lua=lua) for i, (lua, _) in enumerate(x.parts)],
                                        notes=x.notes, activation=[m for m, _ in x.part_activation],
                                        skate2_activation=[m for m, _ in x.s2_activation],
                                        scoring_boundaries=[f'{struct.unpack_from(">Q", bytes(sb.raw), 8)[0]:016X}'
                                                            if m in photo.BOUNDARY_MODES else None
                                                            for m, sb in x.part_activation]) for x in afilms],
                            left_out=afilms_left_out),
        skate=dict(group=skate.GROUP, group_key=f'{h64(skate.GROUP):016X}', template=skate.TEMPLATE,
                   goals=[dict(source=x.source, name=x.name, collection_key=f'{h64(x.name):016X}',
                               title=texts['English'][x.title].decode('latin1'),
                               description=texts['English'][x.desc].decode('latin1'),
                               hulls=[dict(name=h, skate2_hull=s) for h, s in zip(x.hulls, x.hull_sources)],
                               location=x.location, intro=x.intro, boundary=f'{x.boundary[0]:016X}',
                               stream=x.stream, skate2_dlc_package=x.package or None,
                               ai_route=f'ch_{skate.ROUTE_KIND}_dwtn_{x.route_index:02d}' if x.route_index else None,
                               ai_paths=len(getattr(x, 'path_names', [])),
                               notes=x.notes) for x in games],
                   left_out=games_left_out),
        teleports=dict(group=TELEPORT_GROUP, group_key=f'{h64(TELEPORT_GROUP):016X}', arena=TELEPORT_ARENA,
                       markers=tp_manifest, skate2=s2tp_report),
        races=dict(group=race.KINDS['race']['group'], group_key=f"{h64(race.KINDS['race']['group']):016X}",
                   template=race.KINDS['race']['template'], goals=[race_row(x, texts) for x in races],
                   left_out=races_left_out),
        ftl=dict(group=race.KINDS['ftl']['group'], group_key=f"{h64(race.KINDS['ftl']['group']):016X}",
                 template=race.KINDS['ftl']['template'], goals=[race_row(x, texts) for x in ftls],
                 left_out=ftls_left_out),
        contests=dict(parent_groups=[dict(group=ours, group_key=f'{h64(ours):016X}', skate3=s3)
                                     for s3, ours in dict.fromkeys(
                                         pg for k, v in contest.KINDS.items() if any(x.kind == k for x in contests)
                                         for pg in contest.parent_groups(main, v['s3_group']))],
                      groups=[dict(kind=k, group=v['group'], group_key=f"{h64(v['group']):016X}",
                                   template=v['template']) for k, v in contest.KINDS.items()
                              if any(x.kind == k for x in contests)],
                      goals=[contest.contest_row(x, texts) for x in contests], left_out=contests_left_out),
        hom=dict(group=hom.GROUP, group_key=f'{h64(hom.GROUP):016X}', template=hom.TEMPLATE,
                 goals=[dict(source=x.source, name=x.name, collection_key=f'{h64(x.name):016X}', path=x.path,
                             title=texts['English'][x.title].decode('latin1'),
                             objectives=[dict(skate2=o[0], value=dict(o[1].ptrs).get(16, ''),
                                              lua=dict(o[1].ptrs).get(0, '')) for o in x.objectives],
                             locations=x.locations, notes=x.notes) for x in homs],
                 left_out=homs_left_out),
        security_zones=dict(group=zones.GROUP, group_key=f'{h64(zones.GROUP):016X}', zones=zone_rows,
                            no_skate_raster=dict(file='no_skate_areas.bin', bytes=len(no_skate_raster),
                                                 child_order=raster_order,
                                                 patrol_points_inside=f'{raster_in} of {raster_n}')),
        files=[dict(path=p, bytes=len(d), sha256=hashlib.sha256(d).hexdigest()) for p, d in files])
    context = dict(main=main, framework=framework, s3db=s3db, goals=goals, hull_cells=hull_cells,
                   external_records=lw_records, course_templates=course_templates,
                   photos=photos + films + games + races + ftls + contests, photo_cells=photo_cells, all_arenas=arenas,
                   arenas={n: arenas[n] for n in used_arenas}, texts=texts, bank=bank, fw=fw, locals=locals_,
                   newest=newest, intros=intro_manifest, teleports=tp_manifest, no_skate_raster=no_skate_raster)
    return files, manifest, context


# ---- validation -----------------------------------------------------------------------------
def s3_collections(s3db, on_demand=True):
    """{(class, collection)} over every Skate 3 vault in db.big (on_demand=False: without the per-goal
    challenge_local_data/* vaults, which the game loads only with their own goal)."""
    known = set()
    for path in s3db:
        if not on_demand and path.startswith('data/db/challenge_local_data/'):
            continue
        if path.endswith('.vlt') and path[:-4] + '.bin' in s3db:
            try:
                v = VaultReader(s3db[path], s3db[path[:-4] + '.bin'])
            except ValueError:
                continue
            known.update((r.cls, r.collection) for r in v.records())
    return known


def blob_refs(raw, classes):
    """(class, collection) pairs in a data blob, at 4-byte steps (RefSpec layout)."""
    out = set()
    for i in range(0, len(raw) - 15, 4):
        c, n = struct.unpack_from('>QQ', raw, i)
        if c in classes and n:
            out.add((c, n))
    return out


CLASS_REF = 'Attrib::Gen::ClassRefSpec_'
KNOWN_NAMES = {h64(n): n for n in list(CLASS_NAMES.values()) + list(CLASS_REFSPEC_TYPES) + [
    'bam', 'dynamicobjects', 'default', 'arrow', 'ribbon_indicator', 'fe_locations']}


def entry_refs(binf, e, length, classes):
    """References held by a data entry: RefSpec-shaped pairs plus ClassRefSpec_<class> collections."""
    tname = TYPE_NAMES.get(e.type, '')
    raw = binf[e.target:e.target + max(16, length)]
    refs = blob_refs(raw, classes)
    if tname.startswith(CLASS_REF):
        coll = struct.unpack_from('>Q', raw)[0]
        if coll:
            refs.add((h64(tname[len(CLASS_REF):]), coll))
    return refs


def ref_name(ref):
    return '/'.join(KNOWN_NAMES.get(k, f'{k:016X}') for k in ref)


def validate(files, manifest, context):
    """Offline checks; returns a list of findings (raises on any hard failure)."""
    paths = [p for p, _ in files]
    data = dict(files)
    if len(set(paths)) != len(paths):
        import collections
        raise ValueError('duplicate package paths: ' + ', '.join(
            p for p, n in collections.Counter(paths).items() if n > 1))
    findings = []
    # 1. Vaults read back, record for record.
    vaults = {}
    for stem, recs in [(f'data/db/challengebanks/{BANK_VAULT}', context['bank']),
                       (f'data/db/{FRAMEWORK_VAULT}', context['fw'])] + \
            [(f'data/db/challenge_local_data/{n}', r if isinstance(r, list) else [r]) for n, r in context['locals'].items()]:
        v = VaultReader(data[stem + '.vlt'], data[stem + '.bin'])
        got = {(r.cls, r.collection): r for r in v.records()}
        if len(got) != len(recs):
            raise ValueError(f'{stem}: {len(got)} records read back, {len(recs)} written')
        for rec in recs:
            r = got[(h64(rec.cls), h64(rec.coll))]
            if r.parent != rec.parent or len(r.entries) != len(rec.entries):
                raise ValueError(f'{stem}: {rec.cls}/{rec.coll} did not read back')
            for e in r.entries:
                if e.flags & 0x4000 and e.target is not None and v.string(e.target) is None and \
                        v.bin[e.target:e.target + 1] != b'\0':
                    raise ValueError(f'{stem}: unreadable string in {rec.cls}/{rec.coll}')
        vaults[stem] = (v, recs)
    findings.append(f'{len(vaults)} vaults read back ({sum(len(r) for _, r in vaults.values())} records)')

    # 2. Naming contract and key collisions with Skate 3's own collections.
    s3 = s3_collections(context['s3db'])
    new = set()
    # Race course class chains: every Skate 3 race vault carries its own copy under these names
    # (skate2_race_goals.COURSE_DEFAULTS), so ours share their keys by design.
    course_chain = {('challenge_race_heats', 'races'), ('challenge_race_legs', 'races'),
                    ('challenge_race_gates', 'races'), ('challenge_race_gates', 'default')}
    # Contest round class chains, likewise in every Skate 3 contest vault (skate2_contest_goals).
    course_chain |= {('challenge_contest_round', c) for c in ('main', 'contests', 'street', 'vert', 'demos')}
    for stem, (_, recs) in vaults.items():
        for rec in recs:
            key = (h64(rec.cls), h64(rec.coll))
            if (rec.cls, rec.coll) in course_chain and stem.startswith('data/db/challenge_local_data/'):
                new.add(key)
                continue
            if rec.coll != 'default':
                if not rec.coll.startswith('nsv_'):
                    raise ValueError(f'naming contract: {rec.cls}/{rec.coll}')
                if key in s3:
                    raise ValueError(f'collection collides with Skate 3: {rec.cls}/{rec.coll}')
            new.add(key)
    findings.append(f'{len(new)} collections, all added ones named nsv_*, no key collides with Skate 3')

    # 3. Parents resolve at construction: the always-loaded vaults (Skate 3's base vaults, then ours in
    # vaultlist order), then each on-demand local vault on its own - another goal's local vault (Skate 3's
    # race_dwtn_01 included) is not loaded with it (log 401: our race heats parented to 'races', a
    # collection only Skate 3's race vaults define, so every inherited heat field read nil).
    loaded = set(s3_collections(context['s3db'], on_demand=False))
    for stem in [f'data/db/{FRAMEWORK_VAULT}', f'data/db/challengebanks/{BANK_VAULT}']:
        v, _ = vaults[stem]
        for r in v.records():
            if r.parent and (r.cls, r.parent) not in loaded:
                raise ValueError(f'{stem}: parent {r.parent:016X} of {r.collection:016X} is not loaded first')
            loaded.add((r.cls, r.collection))
    for stem in [f'data/db/challenge_local_data/{n}' for n in context['locals']]:
        v, _ = vaults[stem]
        local_loaded = set(loaded)
        for r in v.records():
            if r.parent and (r.cls, r.parent) not in local_loaded:
                raise ValueError(f'{stem}: parent {r.parent:016X} of {r.collection:016X} is not loaded first')
            local_loaded.add((r.cls, r.collection))

    # 3b. Each challenges record cloned from a Skate 3 one resolves what Skate 3's inherits from the groups
    # above it (log 409: the street and vert contest groups, put straight under the root, lost the StateGraph
    # challenge_stategraph/contest_shared of Skate 3's 'contests' group, and none of them became a challenge).
    m = context['main']
    ours = {h64(r.coll): r for r in context['bank'] if r.cls == 'challenges'}
    own_keys = {h64('Name'), A_GLOBAL_REF, A_LOCAL_REF, A_CONTENT_ID}
    label = f'{m.label}:challenges/'

    def resolve(rec, key):
        while rec is not None:
            if isinstance(rec, Rec):
                hit = next((v for k, _, _, v in rec.entries if k == key), None)
            else:
                hit = next((m.entry_value(e) for e in rec.entries if e.key == key), None)
            if hit is not None or not rec.parent:
                return hit
            rec = ours.get(rec.parent) or m.records.get((CH, rec.parent))
        return None

    inherited = 0
    for r in ours.values():
        if not r.source.startswith(label):
            continue
        src = m.record(CH, r.source[len(label):])
        set_here = {e.key for e in src.entries} | own_keys
        p = m.records.get((CH, src.parent))
        while p is not None:
            for e in p.entries:
                if e.key not in set_here:
                    set_here.add(e.key)
                    if resolve(r, e.key) != resolve(src, e.key):
                        raise ValueError(f'challenges/{r.coll} does not inherit {e.key:016X} as Skate 3\'s '
                                         f'{r.source[len(label):]} does (a Skate 3 group above it is missing)')
                    inherited += 1
            p = m.records.get((CH, p.parent)) if p.parent else None
    findings.append(f'{len(ours)} challenges records inherit what their Skate 3 sources do ({inherited} '
                    'inherited values compared, StateGraph included)')

    # 4. Every RefSpec in the new records resolves (or is inherited unchanged from its retail template).
    classes = {c for c, _ in s3 | new}
    template_refs = set()
    for src in (context['main'], context['framework'], *context.get('course_templates', [])):
        for r in src.records.values():
            for e in r.entries:
                if e.target is not None and e.target >= src.stre:
                    template_refs |= entry_refs(src.bin, e, src.span(e.target), classes)
    unresolved, retail_unresolved = set(), set()
    preloaded = {(h64(r.cls), h64(r.coll)) for r in context['fw'] + context['bank']}
    for stem, (v, recs) in vaults.items():
        stre = struct.unpack_from('>I', v.bin, 4)[0]
        for r in v.records():
            for e in r.entries:
                if e.target is None or e.target < stre:
                    continue
                tname = TYPE_NAMES.get(e.type, '')
                raw = v.bin[e.target:e.target + 64]
                if e.key == A_TELEPORT_EXIT:
                    continue          # (fe_locations class, world key, locator name): checked in step 8
                refs = entry_refs(v.bin, e, _blob_len(v, e), classes)
                for ref in refs:
                    if ref in s3 or ref in new or ref in context['external_records']:
                        continue
                    (retail_unresolved if ref in template_refs else unresolved).add(ref)
                if tname == 'AttribSysUtils::tVaultedRefSpec':
                    # The vault file is only read when the collection is not loaded yet
                    # (retail DLC roots name vaults that do not exist, like Maloof's).
                    cls, coll = struct.unpack_from('>QQ', raw)
                    path = v.string(v.pointers[('bin', e.target + 24)])
                    want = f'{CLASS_NAMES.get(cls, "?")}\\'
                    if not path.startswith(want) or h64(path[len(want):-4]) != coll:
                        raise ValueError(f'{stem}: vaulted path {path} does not name its collection')
                    db_path = 'data/db/' + path.replace('\\', '/')
                    if db_path not in data and db_path not in context['s3db'] and (cls, coll) not in preloaded | s3:
                        raise ValueError(f'{stem}: {path} is neither packaged, in Skate 3 nor preloaded')
    if unresolved:
        raise ValueError('unresolved references: ' + ', '.join(ref_name(r) for r in sorted(unresolved)))
    findings.append('every RefSpec resolves to the package or Skate 3 db.big' +
                    (f' except {len(retail_unresolved)} copied unchanged from the retail templates '
                     '(equally unresolved there): ' + ', '.join(ref_name(r) for r in sorted(retail_unresolved))
                     if retail_unresolved else ''))

    # 5. Locators and trigger volumes referenced by each goal exist in the packaged files.
    gl_groups = {}
    for name, (_, locs) in context['arenas'].items():
        for k, n, _, _ in locs:
            if k == 'G':
                gl_groups.setdefault(n, name)
    for g in context['goals']:
        cell_locs, volumes = context['hull_cells'][g.name]
        if g.location not in gl_groups:
            raise ValueError(f'{g.name}: locator {g.location} not packaged')
        names = {n for _, n, _, _ in cell_locs} | {n for _, n, _, _ in context['arenas'][g.locator_file][1]}
        for n in g.indicators:
            if n not in names:
                raise ValueError(f'{g.name}: indicator locator {n} not in its hull or arena')
        for vid, _ in (g.trigger, g.scoring):
            if vid not in volumes:
                raise ValueError(f'{g.name}: volume {vid:016X} not in its hull')
        for vid in g.objective_volumes:
            if vid not in volumes:
                raise ValueError(f'{g.name}: objective condition volume {vid:016X} not in its hull')
        if g.hull_source and f'data/content/missions/{g.name}/cSim_Global.xsf' not in data:
            raise ValueError(f'{g.name}: hull not packaged')
        for props in g.props:
            if len(props) > HULL_NAME_MAX or f'data/content/missions/{props}/cSim_Global.xsf' not in data:
                raise ValueError(f'{g.name}: props hull {props} not packaged')
    n_props = sum(len(g.props) for g in context['goals'])
    findings.append(f'{len(context["goals"])} goals: challenge locators in {len(gl_groups)} packaged groups, '
                    f'indicator locators, trigger/scoring volumes and own-it condition volumes in each goal '
                    f'hull, {n_props} props hulls')

    # 5b. Geometry: each challenge locator lies inside the goal's boundary polygon and stream tiles.
    for g in context['goals']:
        _, locs = context['arenas'][g.locator_file]
        m = next(m for k, n, _, m in locs if k == 'G' and n == g.location)
        x, z = m[12], m[14]
        polygon = xml_points(data[f'data/boundary/{g.name}.xml'], 'Point')
        stream = data[f'data/stream/{g.name}.xml']
        tiles = xml_points(stream, 'Center') + xml_points(stream, 'Tile')
        if not point_in_polygon(x, z, polygon):
            raise ValueError(f'{g.name}: challenge locator ({x:.1f}, {z:.1f}) outside its boundary')
        if not (min(t[0] for t in tiles) - 200 <= x <= max(t[0] for t in tiles) + 200 and
                min(t[1] for t in tiles) - 200 <= z <= max(t[1] for t in tiles) + 200):
            raise ValueError(f'{g.name}: challenge locator outside its stream tiles')
    findings.append('every challenge locator lies inside its boundary polygon and stream tiles')

    # 6. Labels present in every language table.
    for p, d in files:
        if '/fe/languages/' in p and '_HISTOGRAM_' not in p:
            table = read_label_table(d)
            lang = p.split('/')[3]
            for g in context['goals']:
                for label in (g.title, g.desc):
                    text = table.get(dlc.label_id(label))
                    if text is None or (not text and lang != 'japanese'):
                        raise ValueError(f'{p}: label {label} missing')
    findings.append('title/description labels present in all 9 language tables (Japanese empty, as retail)')

    # 7. Intro cutscenes: superset files, scenes, records, audio and subtitles.
    (_, _, native_scene), (_, _, native_ice) = context['newest']
    scene, ice = data[SCENE_FILE], data[ICE_FILE]
    added = len({x['scene'] for x in context['intros']['goals'].values()})
    # Photo reel scenes (log 516) are appended after the intros; Skate 3's own copies are not, its single-shot
    # copies (round 436) are.
    added += sum(r['source'] in ('skate2', 'skate3_single_shots') for r in context['intros']['reels'].values())
    intros.verify_superset(native_scene, native_ice, scene, ice, added)
    records, _ = intros.read_scene_table(scene)
    by_name = {intros.scene_name(r): r for r in records}
    ids = {intros.object_id(o) for _, objs in intros.read_ice(ice) for o in objs}
    resident = intros.read_resident(data[f'{AUDIO_DIR}/{RESIDENT}'])
    tables = {p.split('/')[3]: read_label_table(d) for p, d in files
              if '/fe/languages/' in p and '_HISTOGRAM_' not in p}
    for g in context['goals']:
        r = by_name.get(g.intro)
        if r is None or intros.scene_type(r) != intros.SPOT_INTRO or intros.scene_id(r) not in ids:
            raise ValueError(f'{g.name}: intro scene {g.intro} missing or not a spot intro')
        v, _ = vaults[f'data/db/challenge_local_data/{g.name}']
        e = next(e for r2 in v.records() for e in r2.entries if e.key == h64('IntroPresentationEvents'))
        if v.string(v.pointers[('bin', e.target + 12)]) != g.intro:
            raise ValueError(f'{g.name}: intro event does not name {g.intro}')
        for line in context['intros']['goals'][g.name]['audio']:
            stream = line['file']
            name = './' + stream.rsplit('/', 1)[1][:-4] + '.snr'
            if stream not in data or len(resident.get(name, b'')) != intros.SNR_SIZE:
                raise ValueError(f'{g.name}: line {line["file"]} not packaged with its header')
            label = line.get('subtitle_label')
            for lang, table in (tables.items() if label else ()):
                text = table.get(dlc.label_id(label))
                if text is None or (not text and lang != 'japanese'):
                    raise ValueError(f'{g.name}: subtitle {label} missing in {lang}')
    audio_files = {p for p in paths if p.startswith(AUDIO_DIR + '/')}
    streams = sorted(p for p in audio_files if p.endswith('.sns'))
    if len(resident) != len(streams) or audio_files != set(streams) | {f'{AUDIO_DIR}/{RESIDENT}'} or \
            {'./' + p.rsplit('/', 1)[1][:-4] + '.snr' for p in streams} != set(resident):
        raise ValueError('resident headers and streams differ')
    for a in context['intros']['animations']:
        if a not in data:
            raise ValueError(f'animation {a} not packaged')
    fw_v, _ = vaults[f'data/db/{FRAMEWORK_VAULT}']
    audio = next(r for r in fw_v.records() if r.cls == h64('aud_bigfiles'))
    values = {e.key: (fw_v.string(e.target) if e.target is not None else e.value) for e in audio.entries}
    if values.get(A_AUD_FOLDER) != AUDIO_FOLDER or values.get(A_AUD_SLOT) != AUDIO_SLOT or \
            {values.get(k) for k in (A_AUD_RESIDENT, A_AUD_RESIDENT_B, A_AUD_RESIDENT_C)} != {RESIDENT} or \
            A_AUD_FRENCH in values or A_AUD_GERMAN in values or not values.get(A_AUD_DLC):
        raise ValueError('audio bank record did not read back')
    # 8. Teleport markers: hull volume = trigger, locators moved in the packaged arena, records.
    arena = data[f'{LOCATOR_DIR}/{TELEPORT_ARENA}']
    groups = {n: m for k, n, _, m in eb0009_locators(arena) if k == 'G'}
    goal_locators = {g.location for g in context['goals']}
    world_known = (h64('world'), WORLD_KEY) in s3
    for t, rep in zip(TELEPORTS, context['teleports']):
        n = t['name']
        xsf = data.get(f'data/content/missions/{n}/cSim_Global.xsf')
        if xsf is None:
            raise ValueError(f'{n}: trigger hull not packaged')
        volumes = cell_contents(xsf)[1]
        if volumes != [int(rep['volume_id'], 16)]:
            raise ValueError(f'{n}: hull volumes {volumes} differ from the trigger')
        for locator, pos in ((t['start_locator'], t['start']), (t['exit_locator'], t['exit'])):
            m = groups.get(locator)
            if m is None or max(abs(a - b) for a, b in zip(m[12:15], pos)) > 1e-3:
                raise ValueError(f'{n}: locator {locator} not at {pos}')
            if locator in goal_locators:
                raise ValueError(f'{n}: locator {locator} is a goal start')
        v, _ = vaults[f'data/db/challenge_local_data/{n}']
        (lr,) = list(v.records())
        by_key = {e.key: e for e in lr.entries}
        trig, ext = by_key[A_TELEPORT_TRIGGER], by_key[A_TELEPORT_EXIT]
        if struct.unpack_from('>Q', v.bin, trig.target + 8)[0] != int(rep['volume_id'], 16):
            raise ValueError(f'{n}: TeleporterTrigger does not name the hull volume')
        if struct.unpack_from('>QQ', v.bin, ext.target + 8) != (teleports.FE_LOCATIONS_CLASS, WORLD_KEY) or \
                v.string(v.pointers[('bin', ext.target + 32)]) != t['exit_locator']:
            raise ValueError(f'{n}: TeleportExitLocation does not name the exit locator')
    if not world_known:
        raise ValueError('world/dist_downtown missing from Skate 3 db.big')
    findings.append(f'{len(TELEPORTS)} teleport markers: trigger volumes in their hulls, start/exit locators moved '
                    f'in {TELEPORT_ARENA}, records name them; world dist_downtown resolves')

    if context.get('photos'):
        import skate2_photo_goals as photo
        findings.append(photo.validate_photos(data, context['photos'], context['photo_cells'], context['all_arenas']))
    n = context['intros']
    findings.append(f'{added} intro scenes appended to {n["native_scene"]["origin"]} scene_'
                    f'{n["native_scene"]["number"]:03d} / ice_{n["native_ice"]["number"]:03d} with every native '
                    f'record and object unchanged; {len(streams)} lines (slot {AUDIO_SLOT}), '
                    f'{len(n["animations"])} animations, subtitles in every language table')
    return findings


def xml_points(raw, tag):
    import re
    return [tuple(float(c) for c in m.split(b',')) for m in re.findall(rf'<{tag}>([^<]*)</{tag}>'.encode(), raw)]


def point_in_polygon(x, z, polygon):
    inside = False
    for (x1, z1), (x2, z2) in zip(polygon, polygon[1:] + polygon[:1]):
        if (z1 > z) != (z2 > z) and x < x1 + (z - z1) * (x2 - x1) / (z2 - z1):
            inside = not inside
    return inside


def _blob_len(v, e):
    if e.flags & 0x0200:
        n, cap, size = struct.unpack_from('>HHH', v.bin, e.target)
        return 8 + max(n, cap) * size
    return TYPE_SIZE.get(TYPE_NAMES.get(e.type, ''), 16)


def catalog_ids(path, data):
    """Cell ids of a CMAP catalog (.xsm rows of 104 bytes after a 32-byte header)."""
    if not path.endswith('.xsm') or data[:4] != b'CMAP':
        return set()
    count = struct.unpack_from('>I', data, 16)[0]
    return {struct.unpack_from('>Q', data, 32 + 104 * i)[0] for i in range(count)}


def collision_report(native, files):
    """Goal trigger volume ids, SFIL asset GUIDs and cell ids against Skate 3's own missions."""
    s3m = read_archive(native / 'content/missions.big', lambda n: n.endswith(('.xsf', '.xsm')))
    s3_volumes, s3_cells = set(), set()
    s3_guid_hulls = {}
    for path, data in s3m.items():
        s3_cells |= catalog_ids(path, data)
        if path.endswith('.xsf'):
            for guid, _, (arena, _) in assets(data):
                s3_guid_hulls.setdefault(guid, set()).add(path.split('/')[3])
                s3_volumes.update(eb0019_volumes(arena))
    volumes, guids, cells, presentation = set(), set(), set(), set()
    for path, data in files:
        cells |= catalog_ids(path, data)
        if path.endswith('.xsf'):
            for guid, _, (arena, _) in assets(data):
                (presentation if path.endswith('/cPres_Global.xsf') else guids).add(guid)
                volumes.update(eb0019_volumes(arena))
    # A GUID Skate 3 itself reuses across two or more of its missions is hull-scoped (see clashes() in
    # build_package); only one tied to a single Skate 3 mission counts as a collision, and only in simulation
    # data: a presentation asset (cPres_Global: a props model) is the same model in both games.
    shared = guids & set(s3_guid_hulls)
    pres_shared = (presentation - guids) & set(s3_guid_hulls)
    return dict(volumes=sorted(volumes & s3_volumes),
                guids=sorted(g for g in shared if len(s3_guid_hulls[g]) < 2),
                hull_scoped=sorted(g for g in shared if len(s3_guid_hulls[g]) >= 2),
                presentation=sorted(pres_shared),
                cells=sorted((cells & s3_cells) - {0}),
                counts=(len(volumes), len(s3_volumes), len(guids), len(s3_guid_hulls), len(cells), len(s3_cells)))


# ---- install --------------------------------------------------------------------------------
def install(root, files, manifest):
    content = root / '0000000000000000' / f'{dlc.TITLE_ID:08X}'
    package = content / '00000002' / PACKAGE_DIR
    header = content / 'Headers' / '00000002' / f'{PACKAGE_DIR}.header'
    stage = root / 'mods' / 'skate2' / STAGE
    (stage / MARKER).unlink(missing_ok=True)
    archive = dlc.eb3_archive(files)
    if read_dlc_archive(archive) != {p: d for p, d in files}:
        raise ValueError('archive does not read back')
    package.mkdir(parents=True, exist_ok=True)
    (package / f'{PACK}_00000000.big').write_bytes(archive)
    data = bytearray(332)                      # XCONTENT_AGGREGATE_DATA + native-endian license mask
    struct.pack_into('>II', data, 0, 1, 2)     # HDD, marketplace content
    struct.pack_into('>I', data, 0x140, dlc.TITLE_ID)
    struct.pack_into('<I', data, 0x148, 0xFFFFFFFF)
    data[8:0x108] = DISPLAY_NAME.encode('utf-16-be').ljust(0x100, b'\0')
    data[0x108:0x134] = PACKAGE_DIR.encode('ascii').ljust(0x2C, b'\0')
    header.parent.mkdir(parents=True, exist_ok=True)
    header.write_bytes(bytes(data))
    if (stage / 'loose').exists():
        shutil.rmtree(stage / 'loose')
    for path, payload in files:
        target = stage / 'loose' / path.lstrip('./')
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(payload)
    manifest = dict(manifest, archive_bytes=len(archive),
                    archive_sha256=hashlib.sha256(archive).hexdigest())
    (stage / 'manifest.json').write_text(json.dumps(manifest, indent=2) + '\n', encoding='ascii')
    (stage / 'goals.txt').write_text(goals_txt(manifest) + mission_dmo_lines(files), encoding='ascii')
    (stage / 'volumes.txt').write_text(volumes_txt(files, manifest), encoding='ascii')
    (stage / MARKER).write_bytes(b'NSV Skate 2 Own the Spot goals package\n')
    return package, header, stage, archive


def volumes_txt(files, manifest):
    """volumes.txt for src/ (diagnostics, skate3_skate2_goals_log): every trigger volume of each goal's
    packaged hulls, "<id> <goal> <role> min xyz max xyz" (AABB at +80/+96 of the 0xF0 volume)."""
    import skate2_photo_goals as photo
    hulls = {}
    for g in manifest['goals']:
        roles = {g['trigger_boundary']['id']: 'boundary', g['scoring_boundary']['id']: 'scoring',
                 **{v: 'spot' for v in g['skate2_spot_volumes']}}
        hulls[g['name']] = (g['name'], roles)
    for section in ('photos', 'films', 'skate'):
        for g in manifest.get(section, {}).get('goals', []):
            for h in g['hulls']:
                hulls[h['name']] = (g['name'], {g['boundary']: 'boundary'})
    boxes, owner = {}, {}
    data = {p: d for p, d in files if p.endswith('/cSim_Global.xsf') and p.startswith('data/content/missions/')}
    for hull, (goal, roles) in hulls.items():
        found, _ = photo.hull_geometry({p: d for p, d in data.items() if p.split('/')[3] == hull}, {hull})
        for vid, box in found.items():
            boxes[vid] = box
            owner[vid] = (goal, roles.get(f'{vid:016X}', 'volume'))
    lines = [f'{vid:016X} {owner[vid][0]} {owner[vid][1]} ' + ' '.join(f'{c:.2f}' for c in (*lo, *hi))
             for vid, (lo, hi) in sorted(boxes.items())]
    return '\n'.join(lines) + '\n'


def race_row(x, texts):
    """Manifest row of a Skate 2 race or follow-the-leader goal."""
    import skate2_race_goals as race
    return dict(source=x.source, name=x.name, collection_key=f'{h64(x.name):016X}',
                title=texts['English'][x.title].decode('latin1'),
                description=texts['English'][x.desc].decode('latin1'),
                hulls=[dict(name=h, skate2_hull=s) for h, s in zip(x.hulls, x.hull_sources)],
                location=x.location, start_location=x.start_location, stream=x.stream,
                heats=[dict(time_limit=h['time'], start=h['start'], gates=[len(l) for l in h['legs']],
                            split_triggers=[len(s) for s in h.get('splits', [])], include321=h.get('include321', False),
                            follow_limit=h.get('follow_limit'),     # FTL: Skate 2's FollowMeLimit (round 432)
                            cutscenes={race.NIS_LABELS[k]: dict(b.ptrs).get(0, '') for k, b in h.get('nis', {}).items()})
                       for h in x.heats],
                intro=x.intro,
                finish=f'{x.boundary[0]:016X}', competitors=x.s2_competitors, skate2_route=x.s2_route,
                ai_route=f"ch_{x.kind}_dwtn_{x.route_index:02d}" if x.route_index else None, camera=x.camera,
                notes=x.notes)


def goal_locators(x):
    """The goal's own locators (Location, StartLocation, MapStartLocation), in that order."""
    loc = x.get('location')
    names = [loc['name'] if isinstance(loc, dict) else loc, x.get('start_location'), x.get('map_start_location')]
    return list(dict.fromkeys(n for n in names if n))


def goals_txt(manifest):
    """goals.txt for src/: every challenge collection of the package (src/ keeps them off other maps)."""
    lines = ['NSV_GOALS_V1', str(len(manifest['goals'])),
             f'root {h64(ROOT):016X} {ROOT}', f'group {h64(TYPE_GROUP):016X} {TYPE_GROUP}']

    def playable(kind, x):
        # stream=: the Skate 2 world stream the goal runs in (src/ keeps it off every other map; BAM
        # default). locators=: the goal's own locators. The pause menu's Challenge Map starts a goal by
        # teleporting to one of them; their World is Downtown's (NSV's template), so src/ tells this
        # in-city hop from a Skate 3 pick in Downtown (which must reload) by name, like exit= below.
        # place=<locator>@<16 floats>: where the location teleport puts the skater at each of those locators (its
        # first spawn record, spawn_points; round 396: a Challenge Map start of a goal on another Skate 2 map
        # reloads into that map there).
        places = manifest.get('locator_placements', {})
        return (f"{kind} {x['collection_key']} {x['name']} {x['source']}" +
                (f" stream={x['stream']}" if x['stream'] != 'BAM' else '') +
                f" locators={','.join(goal_locators(x))}" +
                ''.join(f" place={n}@" + ','.join(f'{v:.9g}' for v in places[n])
                        for n in goal_locators(x) if n in places))
    lines += [playable('goal', g) for g in manifest['goals']]
    lines.append(f'group {h64(TELEPORT_GROUP):016X} {TELEPORT_GROUP}')
    for section, kind in (('photos', 'photo'), ('films', 'film'), ('skate', 'skate'), ('races', 'race'), ('ftl', 'ftl')):
        part = manifest.get(section, {})
        if part.get('goals'):
            lines.append(f"group {part['group_key']} {part['group']}")
            lines += [playable(kind, x) for x in part['goals']]
    # Anywhere team films: no locators (filmed where the player is), listed like the other films.
    part = manifest.get('anywhere_films', {})
    if part.get('goals'):
        lines.append(f"group {part['group_key']} {part['group']}")
        lines += [f"film {x['collection_key']} {x['name']} {x['source']}" for x in part['goals']]
    # contest: Skate 2's best trick, bowl series / jam and demo contests (one group per Skate 3 contest type).
    part = manifest.get('contests', {})
    for grp in part.get('parent_groups', []):          # nsv_goals_contests (Skate 3's 'contests')
        lines.append(f"group {grp['group_key']} {grp['group']}")
    for grp in part.get('groups', []):
        lines.append(f"group {grp['group_key']} {grp['group']}")
        lines += [playable('contest', x) for x in part['goals'] if x['kind'] == grp['kind']]
    # exit=: the teleport's destination locator. Its World is Downtown's (NSV's template), so src/
    # tells this in-city hop from a Skate 3 Locations pick in Downtown (which must reload) by name.
    # place=<exit>@<16 floats>: where the exit puts the skater (round 393; src/ uses it for an exit on another
    # stream, and where the game's own locator lookup lands elsewhere). stream=: the stream the teleport runs on
    # (default BAM); to=: the stream its exits are on, when another (the Training Facility pair).
    def place(locator, m):
        return f'place={locator}@' + ','.join(f'{v:.9g}' for v in m)  # float32 exact
    lines += [f"teleport {h64(t['name']):016X} {t['name']} exit={t['exit_locator']} "
              + place(t['exit_locator'], t['exit_matrix']) for t in manifest['teleports']['markers']]
    # Skate 2's own teleports (round 393): every exit (the ramp elevators have four).
    lines += [f"teleport {x['collection_key']} {x['name']} " + ' '.join(f'exit={e}' for e in x['exits']) + ' '
              + ' '.join(place(e, x['exit_matrices'][e]) for e in x['exits'])
              + (f" stream={x['stream']}" if x['stream'] != 'BAM' else '') + (f" to={x['to']}" if x['to'] else '')
              for x in manifest.get('teleports', {}).get('skate2', [])]
    # hom: Skate 2's anywhere Hall of Meat goals (no locators: they start where the player is).
    part = manifest.get('hom', {})
    if part.get('goals'):
        lines.append(f"group {part['group_key']} {part['group']}")
        lines += [f"hom {x['collection_key']} {x['name']} {x['source']}" for x in part['goals']]
    # zone: Skate 2's no-skate zones (security guards on patrol waypoints); not listed as goals.
    zones = manifest.get('security_zones', {})
    if zones.get('zones'):
        lines.append(f"group {zones['group_key']} {zones['group']}")
        lines += [f"zone {z['collection_key']} {z['name']} {z['source']}" for z in zones['zones']]
    # intro <scene id> <goal> [speaker= line=] [effect=]: the lines of each Skate 2 intro. Skate 3's
    # cutscene player reads a scene's speech from ICE channels 138-140 and its post-produced effect
    # (speaker 99) from 141-142 at scene start (sub_82826C98); the Skate 2 intro objects leave both
    # empty (logs 356, 367: 141=0 for every Skate 2 scene), so src/ hands it these lines instead. The
    # pro film intros' conversations are effect lines (nis.big 99_5024_TK_GH2).
    base_goals = {g['name'] for g in manifest['goals'] if not g.get('skate2_dlc_package')}
    for name, intro in sorted(manifest['intros']['goals'].items()):
        speech = [a for a in intro['audio'] if a['speaker'] != EFFECT_SPEAKER]
        effect = [a for a in intro['audio'] if a['speaker'] == EFFECT_SPEAKER]
        if name in base_goals and [a['speaker'] for a in speech] != [REDA]:
            raise ValueError(f'{name}: expected one Reda line in its intro, got {speech}')
        if len(speech) > 1 or len(effect) > 1:
            raise ValueError(f'{name}: the cutscene player starts one speech and one effect line, got {intro["audio"]}')
        if not speech and not effect:
            continue
        options = [f"speaker={speech[0]['speaker']} line={speech[0]['line']}"] if speech else []
        options += [f"effect={effect[0]['line']}"] if effect else []
        lines.append(f"intro {intro['id']} {name} {' '.join(options)}")
    # s2scene <scene id> <scene>: every scene the package appends from Skate 2 (Skate 3 plays them with its own
    # ICE code; src/ bridges the units that differ, e.g. a cutscene camera field of view in radians where
    # Skate 3 reads degrees: log 406, Appleyard's intro).
    scenes = {intro['id']: intro['scene'] for intro in manifest['intros']['goals'].values()}
    lines += [f's2scene {sid} {scene}' for sid, scene in sorted(scenes.items())]
    # dmobanks <world key> <world> <set>: the world record whose DMOBanks src/ loads in New San Van in place of
    # the template district's (Skate 2's movable-object models, round 440).
    lines.append(f'dmobanks {h64(DMO_WORLD):016X} {DMO_WORLD} {DMO_SET}')
    return '\n'.join(lines) + '\n'


def uninstall(root):
    content = root / '0000000000000000' / f'{dlc.TITLE_ID:08X}'
    package = content / '00000002' / PACKAGE_DIR
    header = content / 'Headers' / '00000002' / f'{PACKAGE_DIR}.header'
    stage = root / 'mods' / 'skate2' / STAGE
    shutil.rmtree(package, ignore_errors=True)
    header.unlink(missing_ok=True)
    shutil.rmtree(stage, ignore_errors=True)
    print(f'removed {package}, {header.name}, {stage}')


def main():
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    ap.add_argument('--root', type=Path, default=Path(os.environ.get('SKATE3_DEV_ROOT') or REPO / 'out' / 'build' / 'relwithdebinfo'))
    ap.add_argument('--source', type=Path, default=REPO.parent / 'Skate 2' / 'data')
    ap.add_argument('--native-data', type=Path, help='Skate 3 data directory (default: <root>/game/data)')
    ap.add_argument('--dlc-source', type=Path, help='folder holding the Skate 2 DLC packages (searched '
                    'recursively): adds the DLC map Own the Spots')
    # Prepared inputs read from elsewhere than --root (the installer's stage holds only what it rebuilds):
    # the folder holding the installed content packages (0000000000000000), and the installations holding
    # mods/skate2/world-support-gvr-v1 and mods/skate2/livingworld-v1.
    ap.add_argument('--content-root', type=Path)
    ap.add_argument('--city-root', type=Path)
    ap.add_argument('--livingworld-root', type=Path)
    ap.add_argument('--uninstall', action='store_true')
    ap.add_argument('--dry-run', action='store_true', help='build and validate without installing')
    args = ap.parse_args()
    if args.uninstall:
        uninstall(args.root)
        return
    native = args.native_data or args.root / 'game' / 'data'
    if not (args.source / 'db/db.big').is_file() or not (native / 'big/db.big').is_file():
        ap.error('original Skate 2 data and Skate 3 game data are required')
    inputs = {k: v for k, v in (('content', args.content_root), ('city', args.city_root),
                                 ('livingworld', args.livingworld_root)) if v is not None}
    files, manifest, context = build_package(args.source, native, args.root, args.dlc_source, inputs)
    findings = validate(files, manifest, context)
    clash = collision_report(native, files)
    for kind in ('volumes', 'guids', 'cells'):
        if clash[kind]:
            raise ValueError(f'{kind} shared with Skate 3 missions: ' + ', '.join(f'{v:016X}' for v in clash[kind]))
    n = clash['counts']
    findings.append(f'no collision with Skate 3 missions: trigger volumes {n[0]} vs {n[1]}, '
                    f'SFIL asset GUIDs {n[2]} vs {n[3]}, catalog cell ids {n[4]} vs {n[5]}')
    if clash['hull_scoped']:
        findings.append(f"{len(clash['hull_scoped'])} asset GUID(s) also in several Skate 3 missions (hull-scoped): "
                        + ', '.join(f'{v:016X}' for v in clash['hull_scoped']))
    if clash['presentation']:
        findings.append(f"{len(clash['presentation'])} presentation asset GUID(s) (props models) shared with Skate 3 "
                        "missions: " + ', '.join(f'{v:016X}' for v in clash['presentation']))
    manifest['validation'] = findings
    for line in findings:
        print('check:', line)
    if args.dry_run:
        print(f'dry run: {len(files)} files, {len(manifest["goals"])} goals')
        return
    package, header, stage, archive = install(args.root, files, manifest)
    (stage / 'no_skate_areas.bin').write_bytes(context['no_skate_raster'])
    print(f'installed {package.name}/{PACK}_00000000.big ({len(archive)} bytes, {len(files)} files, '
          f'{len(manifest["goals"])} goals); header {header.name}; staging {stage}')


if __name__ == '__main__':
    main()
