#include "generated/skate3_init.h"
#include "native/skate3_native_guest_read.h"
#include "skate3_world_loading.h"
#include "native/skate3_native_world_policy.h"
#include "skate3_cheats.h"
#include "skate3_pedestrian_speech.h"
#include "skate3_native_scene.h"
#include "skate3_menu_probe.h"
#include "skate3_perf_recorder.h"
#include "skate3_freeze_capture.h"
#include "skate3_release_budget.h"
#include "skate3_stream_pump.h"
#include "skate3_sim_extent.h"
#include "skate3_stream_heap.h"
#include "skate3_texture_identity.h"
#include "skate3_texture_lookup.h"
#include "skate3_write_watch.h"

#include <algorithm>
#include <array>
#include <atomic>
#include <bit>
#include <chrono>
#include <cmath>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <fstream>
#include <iterator>
#include <map>
#include <memory>
#include <mutex>
#include <sstream>
#include <string>
#include <string_view>
#include <cctype>
#include <unordered_map>
#include <unordered_set>
#include <vector>

#include <rex/cvar.h>
#include <rex/system/kernel_state.h>
#include <rex/logging.h>
#include <rex/filesystem/devices/host_path_device.h>
#include <rex/filesystem/vfs.h>
#include <rex/string/utf8.h>

REXCVAR_DEFINE_BOOL(skate3_world_load_probe, false, "Skate 3",
                    "Log world loader configuration, state transitions and asset requests, "
                    "plus New San Van world streaming: game state and event transitions "
                    "(world-transition), streamed cell activation (world-cell-activation), "
                    "allocation and BAM read samples, proxy collection state and the "
                    "per-world audio paint/ambience detail");
REXCVAR_DEFINE_BOOL(skate3_skate2_enabled, true, "Skate 3",
                    "Enable New San Van map loading; restart required");

REXCVAR_DEFINE_BOOL(skate3_skate2_render_gate_test, true, "Skate 3",
                    "Allow New San Van camera residency to render during gameplay");
REXCVAR_DEFINE_BOOL(skate3_skate2_release_budget, true, "Skate 3",
                    "Bounded extra deferred-release processing when New San Van collision loading is fenced");
REXCVAR_DEFINE_BOOL(skate3_skate2_sim_priority, true, "Skate 3",
                    "Service pending New San Van collision changes before presentation unloads");
REXCVAR_DEFINE_BOOL(skate3_skate2_stream_pump, true, "Skate 3",
                    "Advance ready streaming handoffs within a bounded update while New San Van collision waits");
REXCVAR_DEFINE_BOOL(skate3_skate2_early_gather, true, "Skate 3",
                    "Gather current New San Van residency requests before the gameplay scheduler selects work");
REXCVAR_DEFINE_BOOL(skate3_skate2_release_background, true, "Skate 3",
                    "Drain eligible New San Van cleanup within the existing budget before collision needs it");
REXCVAR_DEFINE_BOOL(skate3_skate2_asset_budget, true, "Skate 3",
                    "Advance ready New San Van asset submissions within a bounded time budget");
REXCVAR_DEFINE_BOOL(skate3_skate2_sim_grid_extent, true, "Skate 3",
                    "Match collision neighbor query extent to New San Van's 200-unit grid; reload map required");
REXCVAR_DEFINE_BOOL(skate3_skate2_stream_heap_test, true, "Skate 3",
                    "64 MiB streaming heap for New San Van residency; restart required");
REXCVAR_DEFINE_BOOL(skate3_skate2_audio_heap, true, "Skate 3",
                    "34 MiB audio heap for New San Van's added sound banks and voices; restart required");
REXCVAR_DEFINE_BOOL(skate3_skate2_system_heap, true, "Skate 3",
                    "16 MiB system heap for New San Van's goal data (Skate 2's larger AI routes); restart "
                    "required");
REXCVAR_DEFINE_BOOL(skate3_skate2_lw_heap, true, "Skate 3",
                    "8 MiB living-world heap for New San Van's pedestrians, traffic and goal givers (Skate 3: 5); "
                    "restart required");
REXCVAR_DEFINE_BOOL(skate3_skate2_giver_presentations, true, "Skate 3",
                    "Room for 8 face-animated characters at once (Skate 3 presents 3), so every goal giver "
                    "standing together in New San Van shows; restart required");
REXCVAR_DEFINE_BOOL(skate3_skate2_texture_identity, true, "Skate 3",
                    "Translate New San Van low-detail texture binding identities; restart required");
REXCVAR_DEFINE_BOOL(skate3_skate2_world_support, true, "Skate 3",
                    "Load the complete prepared New San Van map; restart required");
REXCVAR_DEFINE_BOOL(skate3_skate2_original_proxy, true, "Skate 3",
                    "Load prepared original Skate 2 distant proxies with guest visibility switching; restart required");
REXCVAR_DEFINE_BOOL(skate3_skate2_original_sky_water, true, "Skate 3",
                    "Load Skate 2's original skydome and bay/open ocean models in New San Van; restart required");
REXCVAR_DEFINE_BOOL(skate3_skate2_ped_anims, true, "Skate 3",
                    "Pedestrians use Skate 2's pedestrian animation bank (PedestrianSkeletonPres.abin: its "
                    "bench sitting clips, which Skate 3's bank dropped). The game loads one bank at boot for "
                    "every map; restart required. Needs mods/skate2/ped-anims-v1 (prepared by the New San "
                    "Van install since v0.8.0; tools/build_skate2_ped_anims.py); without it Skate 3's bank "
                    "loads");
REXCVAR_DEFINE_BOOL(skate3_skate2_guard_patrols, true, "Skate 3",
                    "New San Van's security guards patrol their no-skate zones as in Skate 2: the pedestrian AI "
                    "graph gains Skate 2's Patrol, zone boundary and return-to-zone states (only patrolling "
                    "guards enter them). Loaded at boot with Skate 2's pedestrian animation bank (needs "
                    "skate3_skate2_ped_anims); restart required. Needs mods/skate2/guard-patrols-v1 "
                    "(tools/build_skate2_guard_patrols.py)");
REXCVAR_DEFINE_BOOL(skate3_skate2_no_skate_areas, false, "Skate 3",
                    "New San Van: Skate 2's painted no-skate and high-alert areas count as such (WorldPainter "
                    "layer 6, Skate 3's livingworld_security_guard_areas), so security guards react to the "
                    "player skating inside them as in Skate 2. OFF by default (logs 391-392: with it on, City "
                    "Hall had no peds and no guards at all; the layer also steers ped spawning). Restart "
                    "required");
REXCVAR_DEFINE_BOOL(skate3_skate2_sky, true, "Skate 3",
                    "New San Vanelona sky: true uses Skate 2's original skybox and clouds, false draws "
                    "Skate 3's default skybox and clouds on the same dome (native renderer). Skate 2's "
                    "distant backdrop and bay stay in both; restart required");
REXCVAR_DEFINE_BOOL(skate3_skate2_night, false, "Skate 3",
                    "New San Vanelona at night: the Sanitarium's night sky and moon on the same dome, "
                    "and the world's baked light dimmed to the Sanitarium's night levels (native "
                    "renderer). Takes priority over skate3_skate2_sky; needs the Sanitarium download "
                    "content; restart required");
REXCVAR_DEFINE_BOOL(skate3_skate2_world_audio, true, "Skate 3",
                    "Give New San Van and the Skate 2 DLC maps Skate 2's own ambient sound emitters "
                    "(tools/build_skate2_audio.py); restart required");
REXCVAR_DEFINE_BOOL(skate3_skate2_painted_audio, true, "Skate 3",
                    "Translate New San Van's painted audio (ambience beds, sound zones, reverb) "
                    "so Skate 3's audio plays it (tools/build_skate2_audio.py); restart required");
REXCVAR_DEFINE_BOOL(skate3_skate2_reverb, true, "Skate 3",
                    "New San Van: apply Skate 2's reverb (its painted reverb zones, translated to "
                    "Skate 3's reverb presets, and its reverb map). false = no Skate 2 reverb, for "
                    "comparing how horns and other sounds echo; restart required");

REXCVAR_DEFINE_BOOL(skate3_skate2_livingworld_probe, false, "Skate 3",
                    "Log New San Van census, road activation, actor creation and navigation");
REXCVAR_DEFINE_BOOL(skate3_skate2_original_pedestrians, true, "Skate 3",
                    "Enable original New San Van pedestrians when prepared navigation is installed");
REXCVAR_DEFINE_BOOL(skate3_skate2_original_vehicles, true, "Skate 3",
                    "Load the original vehicle roster on New San Van roads; restart required");
REXCVAR_DEFINE_STRING(skate3_skate2_horn_replace, "", "Skate 3",
                      "New San Van car horns to replace, as bad=good pairs of horn numbers "
                      "(1-27, Traffic_Horn.abk sample order; e.g. \"1=10,4=10\"). Each listed horn "
                      "plays the other horn's sound instead; applied when the traffic horn bank "
                      "loads (restart or map change). Empty = every original horn.");
REXCVAR_DEFINE_BOOL(skate3_skate2_goals, true, "Skate 3",
                    "New San Van: offer Skate 2's goals when their package is installed "
                    "(tools/build_skate2_goals.py; development). Their start markers load at "
                    "startup; restart required");
REXCVAR_DEFINE_BOOL(skate3_skate2_goal_intros, true, "Skate 3",
                    "Skate 2 goals: play Skate 2's spot intro cutscenes (camera fly-by with Reda) "
                    "when a goal starts. The goals package adds them the way Skate 3's DLC adds "
                    "cutscenes, in one newer cutscene file that holds every Skate 3 cutscene "
                    "unchanged; false = the game loads its own newest cutscene file. Restart "
                    "required");
REXCVAR_DEFINE_BOOL(skate3_skate2_intro_hold_for_line, true, "Skate 3",
                    "Skate 2 goal intros: when the camera fly-by ends before the intro's voice line, "
                    "stay on its last frame until the line has finished (the line was cut off when "
                    "the goal began; Skate 2 let it finish). At most 30 s after the intro starts")
    .lifecycle(rex::cvar::Lifecycle::kHotReload);
REXCVAR_DEFINE_BOOL(skate3_nsv_career_saves, true, "Skate 3",
                    "New San Van: the career saves there as anywhere else (goal progress, found spots), "
                    "and a career last saved in New San Van or a Skate 2 DLC map starts there again on "
                    "the next launch. False = the old hold (skate3_nsv_autosave_hold)")
    .lifecycle(rex::cvar::Lifecycle::kHotReload);
REXCVAR_DEFINE_BOOL(skate3_nsv_autosave_hold, true, "Skate 3",
                    "New San Van: hold career autosave off while New San Van is loaded, so a save "
                    "never stores New San Van coordinates (the next start would load into a void "
                    "in Skate 3's Downtown). False = autosave as usual (test only: return to a "
                    "Skate 3 map and let it autosave before quitting)")
    .lifecycle(rex::cvar::Lifecycle::kHotReload);
REXCVAR_DEFINE_BOOL(skate3_skate2_goal_arrows, true, "Skate 3",
                    "New San Van: count the Skate 2 goals as unlocked for Skate 3's career prerequisite "
                    "check. Log 357: with this on every goal passed the goal-arrow query on arrival, yet "
                    "arrows still appeared only on 'spot found' (Skate 3's per-spot discovery, kept as "
                    "intended). On by default since v0.8.0; found spots need New San Van saves to persist")
    .lifecycle(rex::cvar::Lifecycle::kHotReload);
REXCVAR_DEFINE_BOOL(skate3_skate2_goals_challenge_map, true, "Skate 3",
                    "New San Van: the pause menu's Challenge Map lists the Skate 2 goals (Own the "
                    "Spots, photos, films, S.K.A.T.E.) in its Active tab instead of Skate 3's "
                    "challenges, so Start Challenge takes you to the goal and starts it. Each goal is "
                    "listed only in the Skate 2 map it belongs to; Skate 3's challenges are listed "
                    "on Skate 3's maps as usual. False = the Challenge Map lists Skate 3's "
                    "challenges everywhere and none of the Skate 2 goals")
    .lifecycle(rex::cvar::Lifecycle::kHotReload);
REXCVAR_DEFINE_BOOL(skate3_skate2_goals_log, false, "Skate 3",
                    "Diagnostics: log each mission hull (goal, props, teleport) the game asks to "
                    "load in New San Van, once per name. Off by default.")
    .lifecycle(rex::cvar::Lifecycle::kHotReload);
REXCVAR_DEFINE_BOOL(skate3_skate2_gesture_hold, true, "Skate 3",
                    "New San Van goals: a d-pad gesture held for 0.5 s (the gesture tracker's tuning value, 30 "
                    "frames) counts as performed, so Gesture.DidAGesture() and GetNumUniqueGesturesDone() see it "
                    "(round 442: Skate 3's physics never raises the byte Skate 2's gesture count waits for, so "
                    "Still Flaring It's gesture drop-ins never counted)")
    .lifecycle(rex::cvar::Lifecycle::kHotReload);
REXCVAR_DEFINE_BOOL(skate3_skate2_teleport_resets_lines, true, "Skate 3",
                    "New San Van goals: for 0.5 s after the player is teleported (a film's respawn at its start "
                    "after a bail, a goal start), objectives read ObjectiveSessionMarker.JustUsedSessionMarker() "
                    "as true, so Skate 2 film conditions drop the volumes they tracked before the jump (round "
                    "432: Alien Manual Shop completed on a flat manual after a respawn)")
    .lifecycle(rex::cvar::Lifecycle::kHotReload);
REXCVAR_DEFINE_BOOL(skate3_skate2_goal_start_black, true, "Skate 3",
                    "New San Van goals: show black instead of the skater while a goal starts: from the goal "
                    "start until its sign-up screen is up, and from signing up until the intro's first frame "
                    "(menus and other 2D still draw). Off = the world shows through, as before round 371.")
    .lifecycle(rex::cvar::Lifecycle::kHotReload);
REXCVAR_DEFINE_BOOL(skate3_skate2_original_horns, false, "Skate 3",
                    "New San Van car horns: true = Skate 2's original horn sounds; false = Skate 3's own "
                    "horns (the other Skate 2 traffic sounds stay). Skate 3's by default from v0.8.1 "
                    "(user: they sound better and the odd doubled horn comes up less often); restart or "
                    "map change");
REXCVAR_DEFINE_BOOL(skate3_skate2_horn_oneshot, true, "Skate 3",
                    "New San Van car horns: play Skate 2's nine held (looped) horns once, as "
                    "Skate 3's own horns in those slots play. Skate 3's traffic never stops a "
                    "horn, so a looped one kept sounding and repeated honks stacked into a "
                    "flanged sound. Applied when the traffic horn bank loads (restart or map "
                    "change).");

namespace {
// Populated during Install before guest execution; immutable thereafter.
std::unordered_set<uint64_t> bam_lighting_ids;
std::atomic<bool> skate2_ready{false};
std::atomic<bool> load_requested{false};
std::atomic<bool> skate2_loading{false};
std::atomic<bool> bam_gameplay{false};
// Skate 2 goals package (tools/build_skate2_goals.py, mods/skate2/goals-v1):
// its start-marker files (Skate 2 district locator arenas) sit in Skate 3's
// global_locators\BAM\DIST_DownTown, the Downtown template New San Van runs
// under, so a goal is only discoverable where its start marker is loaded.
// Lowercase file names of those arenas; the locator scan skips them unless
// New San Van is loading (sub_8298FE90 / sub_8298FFF8 hooks below).
std::unordered_set<std::string> nsv_goal_locator_files;
std::atomic<uint64_t> render_world_identity{0};
std::atomic<uint64_t> indoor_world_identity{0};
// Debug-only snapshots; never retain or dereference a guest resource unguarded.
std::atomic<uint8_t*> freeze_base{nullptr};
std::atomic<uint32_t> freeze_gameplay{0}, freeze_stream_manager{0}, freeze_pause_result{~0u};
std::atomic<uint64_t> template_world{0};
// Steady-clock ticks after which an armed template_world whose world load
// never started is dropped, so a later retail load of it stays retail.
std::atomic<int64_t> template_deadline{0};
// Raw +40/+48 before a Locations-menu load, restored if it never starts.
std::atomic<uint64_t> menu_previous_loaded{0}, menu_previous_world{0};
std::atomic<uint64_t> bam_proxy_target_world{0};
bool bam_navigation_ready = false;  // Required for imported pedestrian census.
std::vector<bool> skate2_navigation_ready, skate2_actor_streams;  // Immutable after Install.
bool bam_proxy_ready = false;  // Installed before guest execution.
std::atomic<uint32_t> bam_proxy_manager{0};
std::atomic<uint64_t> bam_model_target_world{0};
// The template world whose next DMO bank load reads nsv_dmo_world's banks (sub_828A0AC8).
std::atomic<uint64_t> dmo_target_world{0};
bool bam_models_ready = false;  // Installed before guest execution.
// skate3_skate2_sky=false / skate3_skate2_night, latched at startup: the
// native renderer draws the Skate 2 sky dome with Skate 3's or the
// Sanitarium's night sky textures (PrepareSky).
bool bam_skate3_sky = false;  // Installed before guest execution.
bool bam_night_sky = false;   // Installed before guest execution.
std::array<std::atomic<uint64_t>, 3> view_stage_calls{};
// Skate 2 world streams New San Van can run: index 0 is BAM, then the DLC
// maps from tools/build_skate2_dlc_maps.py. Filled during Install before
// guest execution; immutable thereafter.
std::vector<std::string> skate2_streams;
// The stream the armed template load turns into, and the one running now.
std::atomic<int> requested_stream{0};
std::atomic<int> loaded_stream{-1};
// Challenge collections the goals package adds (mods/skate2/goals-v1/goals.txt:
// goals, groups, teleports; never the re-exported 'default'). Filled during
// Install before guest execution; immutable thereafter.
std::unordered_set<uint64_t> nsv_challenge_keys;
// Same keys -> "<kind> <name>" from goals.txt, for the goals log.
std::unordered_map<uint64_t, std::string> nsv_challenge_names;
// goals.txt stream=: the Skate 2 world stream a challenge runs in (absent = BAM).
std::unordered_map<uint64_t, std::string> nsv_challenge_streams;
// The package teleports' destination locators ("exit=" in goals.txt). Their
// World is Downtown's, NSV's template district, so a teleport to one of these
// is an in-city hop and must not take the leave-New San Van reload (log 352:
// the reload showed a loading screen and dropped the skater into the void).
std::unordered_set<std::string> nsv_teleport_exits;
// Where each package teleport exit puts the skater ("place=<locator>@<16 floats>" in goals.txt, the exit
// locator's own matrix from the package's arenas), and the stream a teleport leads to when it is not its own
// ("to=<stream>": the Training Facility pair, round 393). A teleport to another stream is a world change (the
// Locations menu's stream reload, ArmMenuSpawn) placed at its exit's matrix; within a stream the game's own
// locator lookup places the skater and the package matrix only stands in when that lookup lands elsewhere.
struct TeleportPlacement {
  std::string teleport;  // nsv_<name>
  std::string stream;    // the stream the exit is on
  std::array<float, 16> matrix{};
};
std::unordered_map<std::string, TeleportPlacement> nsv_teleport_places;
// The playable goals' locators the same way (round 396, user: list every Skate 2 map's goals in the Challenge Map
// and start them on their own map): a Challenge Map start of a goal on another Skate 2 stream reloads into that
// stream at the locator (ArmMenuSpawn), as a teleport to another stream does.
std::unordered_map<std::string, TeleportPlacement> nsv_goal_places;
std::unordered_set<uint64_t> nsv_goals_placed;  // goals with at least one placed locator
std::unordered_map<uint64_t, std::string> nsv_challenge_destinations;  // teleport key -> to= stream
// The playable goals (goals.txt goal/photo/film/skate lines; not the root,
// groups or teleports) and their own locators ("locators=": Location,
// StartLocation, MapStartLocation). The Challenge Map lists the goals as active
// in New San Van, and its Start Challenge teleports to one of these locators,
// whose World is Downtown's: an in-city hop like nsv_teleport_exits.
std::unordered_set<uint64_t> nsv_listed_goals;
std::unordered_set<std::string> nsv_goal_locators;
std::unordered_map<std::string, uint64_t> nsv_goal_locator_keys;  // challenge locator -> goal key
// The goal a Challenge Map start is taking the skater to, and until when (steady ms).
std::atomic<uint64_t> map_start_goal{0};
std::atomic<int64_t> map_start_until{0};
// The lines of each Skate 2 intro scene ("intro <scene id> <goal> [speaker=
// line=] [effect=]" in goals.txt): its speech and its post-produced effect
// (speaker 99; the pro films' conversations). See sub_82826C98.
struct IntroLines {
  uint32_t speaker = 0, line = 0, effect = 0;
};
std::unordered_map<uint32_t, IntroLines> nsv_intro_lines;
// Every scene the goals package appends from Skate 2 ("s2scene <id> <name>" in goals.txt): Skate 3's ICE
// code plays them, and where the two games' data differ in units src/ bridges them (sub_827A0E90).
std::unordered_set<uint32_t> nsv_skate2_scenes;
// The package mission hulls' movable objects (goals.txt "dmo <key> <hull>"): kept
// through a tDMOResetInfo take-out (sub_82C51540). Filled during Install before
// guest execution; immutable thereafter.
std::unordered_map<uint64_t, std::string> nsv_mission_dmos;
// Round 440 (user, TEST 439: The Streets Are Calling's picnic table never appears; log 535 has it spawned,
// enabled, at its spot): a world's movable-object models come from the DMO banks its world record lists
// (DMOBanks, read by the bank loader sub_828A0AC8, which keeps the world key at +8 for its loaded/unload
// checks sub_828A0BE0/0CF8/0E80). A Skate 2 map borrows a Skate 3 district's record, whose DMO_Global +
// DMO_<district> lack 277 of the package hulls' 557 props and New San Van's own world props (its 36 picnic
// tables). The goals package carries Skate 2's set (data/content/world/dmo/DMO) and a world record listing
// DMO_Global (Skate 3's own movables, the Object Dropper's) and that set (goals.txt "dmobanks <key> <world>
// <set>"); a Skate 2 map's bank load reads it in place of the template's. Retail loads mission hulls whose
// textures share GUIDs with DMO_Global's while it is resident, as the two sets' 53 shared textures do.
// Filled during Install before guest execution; immutable thereafter.
uint64_t nsv_dmo_world = 0;
std::string nsv_dmo_world_name;
// Every trigger volume of the package's goal hulls (goals-v1/volumes.txt:
// "<id> <goal> <role> minx miny minz maxx maxy maxz"), read only with
// skate3_skate2_goals_log on: the 5 s objectives line says which of them hold
// the camera (log 367: Rock the Gap never saw a trigger enter after its intro).
struct PackageVolume {
  std::string label;
  float lo[3], hi[3];
};
std::vector<PackageVolume> package_volumes;
// The Skate 2 intro scene playing now (sub_82826C98) and when it started, for
// the last-frame hold (sub_82827248).
std::atomic<uint32_t> intro_scene_playing{0};
std::atomic<int64_t> intro_scene_started_ms{0};
// Package challenges left out since the last world load (one log line per map).
std::atomic<uint64_t> nsv_challenges_hidden{0};
// The package's challenges belong to Skate 2 maps only. They borrow
// Downtown's world record, so without this Skate 3's Downtown would stream and
// run them too (log 348). True off every Skate 2 stream.
bool NsvChallengesHidden() {
  return !nsv_challenge_keys.empty() && !(skate2_loading.load() && loaded_stream.load() >= 0);
}
// One package challenge: hidden off its own stream (goals.txt stream=, BAM by
// default), so BAM's goals stay off the DLC maps and each DLC map's goals off
// BAM and the other DLC maps (Parkade and School coordinates overlap BAM's).
int StreamIndex(const std::string& name);
bool NsvChallengeHidden(uint64_t key) {
  if (!nsv_challenge_keys.contains(key)) return false;
  if (NsvChallengesHidden()) return true;
  const int stream = loaded_stream.load();
  if (stream < 0 || stream >= int(skate2_streams.size())) return true;
  // A teleport to a stream that is not installed would lead nowhere.
  if (const auto to = nsv_challenge_destinations.find(key);
      to != nsv_challenge_destinations.end() && StreamIndex(to->second) < 0)
    return true;
  const auto it = nsv_challenge_streams.find(key);
  return skate2_streams[stream] != (it == nsv_challenge_streams.end() ? std::string("BAM") : it->second);
}
bool LivingWorldStream(int stream) {
  return stream >= 0 && stream < int(skate2_actor_streams.size()) && skate2_actor_streams[stream];
}
bool StreamNavigationReady(int stream) {
  return stream >= 0 && stream < int(skate2_navigation_ready.size()) && skate2_navigation_ready[stream];
}
// City plus the three prepared Classic DLC maps; excludes retail/other DLC.
bool LivingWorldProbe() {
  return REXCVAR_GET(skate3_skate2_livingworld_probe) && skate2_loading.load() &&
         LivingWorldStream(loaded_stream.load());
}
std::array<std::atomic<uint64_t>, 2> lw_samples{}, lw_selections{}, lw_selected{};
std::array<std::atomic<uint64_t>, 2> lw_factories{}, lw_created{};
// Ped spawning per window (PedSpawnWindowForLog: the 15 s 'ped rays' line; user, 26 Nov: no ped anywhere after
// quitting a contest while the population gates read FF): census samples and their ped target, weighted entity
// selections, ped factory calls. Always counted (relaxed increments); reset when read.
std::atomic<uint32_t> ped_window_samples{0}, ped_window_target_sum{0}, ped_window_zero_targets{0},
    ped_window_selections{0}, ped_window_accepted{0}, ped_window_factory{0}, ped_window_created{0};
// The ped spawner's own gates (sub_826B9940: it spawns only when the population's [+0x4C]+0x79 byte is set, the
// global byte 0x83082929 is clear and the world's vt+0 check answers true; log 421: after a quit the census wants
// 20 peds and 400+ selections are accepted per 15 s, yet the factory creates 0-2).
std::atomic<uint32_t> ped_window_spawner{0}, ped_window_spawner_gated{0}, ped_window_gate_79{0},
    ped_window_gate_global{0};
// The spawn request the spawner makes through population vt+4 (sub_826B8038, r3 population, r4 request: entity
// key +0, position +64; returns the ped + 176 or 0). Log 426: on the mountain road after Mountain Mayhem the
// spawner ran 225 times per 15 s with selections accepted but the ped factory saw 0 calls. Its refusals, in
// order: population +0xA8 bit 0x80 clear; (zone guard keys only) no layer-6 area; no living-world record for the
// key (sub_8254ED30); no census slot (sub_8269A6E8); the type check (population +0x10000-2832 vt+8); the count
// (population +156 against +152, 12 or 30, then the world's reserve [[world+32]+16]); the pool create (world+40
// vt+20). Reasons: [population off, guard area/early, no record, no census slot, type/count, create refused].
enum PedRefusal { kPedOff, kPedEarly, kPedNoRecord, kPedNoCensus, kPedTypeOrCount, kPedCreate, kPedRefusals };
std::atomic<uint32_t> ped_request_calls{0}, ped_request_spawned{0};
std::array<std::atomic<uint32_t>, kPedRefusals> ped_request_refused{};
std::atomic<uint32_t> ped_refused_count{0}, ped_refused_limit{0}, ped_refused_reserve{0}, ped_refused_flags{0};
std::atomic<uint64_t> ped_refused_key{0};
std::atomic<uint32_t> ped_refused_x{0}, ped_refused_z{0};
struct PedRequestTrace {
  bool active = false;
  int8_t record = -1, census = -1;  // -1 not asked, 0 none, 1 found (first lookup of each)
  bool factory = false;
};
thread_local PedRequestTrace t_ped_request;
bool lw_assets_ready = false;  // Immutable after Install.
std::atomic<bool> lw_load_group_pending{false}, lw_load_group_loaded{false};
std::atomic<uint64_t> lw_template_group_key{0};
std::unordered_map<uint32_t, uint64_t> lw_paint_values;
std::unordered_set<uint32_t> lw_ped_paint_values;
bool lw_ped_assets_ready = false;
std::unordered_set<uint64_t> lw_texture_ids;
std::unordered_set<std::string> lw_traffic_banks;
std::atomic<bool> lw_original_audio{false};
// Traffic banks are global, not reloaded by the audio-world setter. Only
// transitions into/out of the original traffic world request a replacement.
std::atomic<uint64_t> lw_audio_generation{0};
struct VehicleFactoryTrace {
  const char* stage = "closest-road";
  uint32_t lane_queries = 0, available_lanes = 0, attrib_cache = 0;
  uint32_t closest = 0, superroad = 0;
  float route_distance = -1.f, route_length = -1.f, road_normal_y = 0.f;
  uint32_t lookup_count = 0, lookup_pointer = 0;
};
thread_local VehicleFactoryTrace* lw_factory_trace = nullptr;
constexpr uint64_t kOriginalVehiclesGroup = 0xB1560C92E651080D;
bool OriginalVehicles() {
  return lw_assets_ready && REXCVAR_GET(skate3_skate2_original_vehicles) &&
         skate2_loading.load() && LivingWorldStream(loaded_stream.load());
}
bool PreparedPedestriansFor(int stream) {
  return lw_assets_ready && lw_ped_assets_ready && StreamNavigationReady(stream) &&
         LivingWorldStream(stream) && REXCVAR_GET(skate3_skate2_original_pedestrians);
}
bool PreparedPedestrians() {
  const int stream = loaded_stream.load();
  return PreparedPedestriansFor(stream < 0 ? 0 : stream);
}
bool OriginalPedestrians() {
  return skate2_loading.load() && PreparedPedestriansFor(loaded_stream.load());
}
uint64_t OriginalActorGroup() {
  if (PreparedPedestriansFor(requested_stream.load()))
    return REXCVAR_GET(skate3_skate2_original_vehicles) ? 0x8D5FB7F6957AA24D : 0x9757A109BBCB975F;
  return kOriginalVehiclesGroup;
}
std::atomic<uint64_t> lw_road_fixups{0}, lw_road_requests{0}, lw_nav_queries{0}, lw_nav_invalid{0};
bool LivingWorldLogSample(uint64_t n) { return n <= 16 || (n & (n - 1)) == 0; }

// Presentation templates are process-wide metadata. Imported records remain
// isolated; only their native vehicle bind-pose cache is prepared alongside
// the native templates. Actor/census/audio enablement still requires BAM.
std::atomic<uint32_t> lw_pose_manager{0}, lw_pose_prepared_manager{0};
thread_local bool lw_pose_query = false;
thread_local uint32_t lw_pose_models = 0, lw_pose_matches = 0, lw_pose_misses = 0;
thread_local std::string lw_pose_recipe;

bool TrafficPresentationProbe() {
  // A retail control sample after visiting BAM is logging only.
  return lw_assets_ready && REXCVAR_GET(skate3_skate2_livingworld_probe) &&
         (LivingWorldProbe() || (!skate2_loading.load() && lw_audio_generation.load() != 0));
}

int StreamIndex(const std::string& name) {
  for (size_t i = 0; i < skate2_streams.size(); ++i) {
    if (skate2_streams[i] == name) return int(i);
  }
  return -1;
}
// Skate 2 emitter maps per stream (tools/build_skate2_audio.py worlds.txt),
// by the role prefix of the template district's map names. Filled during
// Install; immutable thereafter.
constexpr std::array<std::string_view, 5> kAudioRoles = {"sfx", "music", "reverb", "crowds",
                                                         "speakers"};
std::unordered_map<std::string, std::array<std::string, 5>> skate2_audio_maps;
// The stream whose maps the audio world currently loading takes, or -1.
std::atomic<int> audio_stream{-1};
uint64_t dlc_ambience_key = 0, dlc_downtown_ambience_key = 0;  // prepared audio metadata
// Skate 2 WorldPainter translation (worldpainter.txt from
// tools/build_skate2_audio.py; formats in tools/skate2_worldpainter.py):
// Skate 2 eLayerID -> Skate 3 layer key, Skate 2 paint value -> Skate 3
// record key, and the record names for the log. Filled during Install;
// immutable thereafter. The guest key table is created once, on the first
// translated dictionary.
std::unordered_map<uint32_t, uint64_t> paint_layers;
std::unordered_map<uint32_t, uint64_t> paint_values;
std::unordered_map<uint64_t, std::string> paint_names;
std::unordered_map<uint32_t, uint32_t> paint_slots;  // paint value -> guest key
uint32_t paint_zero_slot = 0;                         // the zero key (no value)
std::once_flag paint_table_once;
std::atomic<uint32_t> paint_layer_count{0}, paint_dictionary_count{0};
constexpr uint32_t kWorldState = 0x830B7AE8;
constexpr uint64_t kNewSanVanWorld = 0xF715A377BE05BD01;  // h64("dist_newsanvan")
constexpr uint64_t kDowntownWorld = 0x4773016A41B2E05E;   // h64("dist_downtown")

// The BAM template hook needs the base stream layout; the three city
// districts have it, and Downtown is the template used since log012.
bool IsCityDistrict(uint64_t world) {
  return world == kDowntownWorld || world == 0xA8B1F47090679026ull ||  // dist_industrial
         world == 0xCB473E68A2EAFABAull;                              // dist_university
}
constexpr std::array<const char*, 4> kSkyWaterFiles = {
    "S2_DIST_skybox.rx2", "S2_DIST_skybox_Textures.rx2",
    "S2_DIST_Water.rx2", "S2_DIST_Water_Textures.rx2"};

std::string GuestString(uint8_t* base, uint32_t address) {
  std::string result;
  for (uint32_t i = 0; i < 256 && address >= 0x10000 && address <= 0xffffff00; ++i) {
    char value = 0;
    if (!skate3::native_scene::GuestTryCopy(&value, base + address + i, 1)) {
      return "<unreadable>";
    }
    if (!value) return result;
    result.push_back(value >= 32 && value < 127 ? value : '?');
  }
  return "<invalid or unterminated>";
}

bool GuestU32(uint8_t* base, uint32_t address, uint32_t& value) {
  if (address < 0x10000 || address > 0xfffffffb ||
      !skate3::native_scene::GuestTryCopy(&value, base + address, sizeof(value))) return false;
  value = __builtin_bswap32(value);
  return true;
}

uint64_t WorldField(uint8_t* base, uint32_t offset) {
  uint64_t value;
  std::memcpy(&value, base + kWorldState + offset, 8);
  return __builtin_bswap64(value);
}

bool GuestU64(uint8_t* base, uint32_t address, uint64_t& value) {
  uint32_t high = 0, low = 0;
  if (!GuestU32(base, address, high) || !GuestU32(base, address + 4, low)) return false;
  value = (uint64_t(high) << 32) | low;
  return true;
}

void StoreGuestU32(uint8_t* base, uint32_t address, uint32_t value) {
  value = __builtin_bswap32(value);
  std::memcpy(base + address, &value, 4);
}

// Career autosave while New San Van is loaded. Every career autosave trigger
// tests the game object's autosave switch ([0x83084690]+35) before it queues a
// career save (request kind 0): the cMsgInitAutosave handler 825DE0B8 (posted
// by the ICE TriggerAutoSave action and career events) and the event triggers
// 82544828, 8260BCF8, 8260D158, 82656198, 826E4FC0 and 8272F0F8. With the
// switch clear each completes without a save, as after "continue without
// saving". A profile load sets it (8251A940, 82710570); sign-out and profile
// resets clear it together with +34 and +48. A career saved in New San Van
// keeps New San Van's coordinates, and the next session starts there inside
// Skate 3's Downtown, the template district: a void. The switch is held clear
// while New San Van or a Skate 2 DLC map is loaded or armed and handed back
// once gameplay runs in a Skate 3 world. Photo, replay and park saves (kinds
// 1, 3, 4) do not test it and still save.
constexpr uint32_t kGameObject = 0x83084690;
std::mutex autosave_mutex;
struct AutosaveHold {
  bool active = false;
  uint8_t enabled = 0;  // the game's own value, handed back on return
  uint8_t profile = 0;  // +34 as last seen
};
AutosaveHold autosave_hold;  // guarded by autosave_mutex

bool CareerAutosaveHeld() {
  std::lock_guard lock(autosave_mutex);
  return autosave_hold.active;
}

void HoldCareerAutosave(uint8_t* base, bool may_release) {
  // With New San Van career saves on (the default) nothing is held: a career
  // saved there resumes there (see ResumeCareerWhereSaved).
  const bool hold = !REXCVAR_GET(skate3_nsv_career_saves) && REXCVAR_GET(skate3_nsv_autosave_hold) &&
                    (skate2_loading.load() || template_world.load() != 0);
  std::lock_guard lock(autosave_mutex);
  if (!hold && !autosave_hold.active) return;
  uint32_t game = 0;
  if (!GuestU32(base, kGameObject, game) || game < 0x10000 || game > 0xFFFFFF00) return;
  uint8_t* flags = base + game;
  if (autosave_hold.active) {
    // The game's own changes while held: a profile reset clears +34 with +35;
    // a profile load or the boot flow sets +35.
    if (autosave_hold.profile && !flags[34]) autosave_hold.enabled = 0;
    if (flags[35]) autosave_hold.enabled = flags[35];
    autosave_hold.profile = flags[34];
  }
  if (hold) {
    if (!autosave_hold.active) {
      autosave_hold = {true, flags[35], flags[34]};
      REXLOG_INFO("nsv-autosave: career autosave held off while New San Van is loaded (was {})",
                  flags[35] ? "on" : "off");
    }
    flags[35] = 0;
  } else if (may_release) {
    flags[35] = autosave_hold.enabled;
    autosave_hold.active = false;
    REXLOG_INFO("nsv-autosave: career autosave handed back ({}){}",
                autosave_hold.enabled ? "on" : "off",
                REXCVAR_GET(skate3_nsv_autosave_hold) ? " in Skate 3" : " (skate3_nsv_autosave_hold = false)");
  }
}

// 827B9CF0 creates per-model vehicle animation/bind-pose records. Its normal
// query sees descendants of the native vehicles root, never our isolated root.
// Call the same native builder with that one query redirected to the imported
// root. The builder refuses duplicate keys; neither native records nor the
// native VehiclesDB (byte-identical in both titles) are replaced.
void PrepareOriginalVehiclePoses(PPCContext& context, uint8_t* base, uint32_t manager) {
  if (!manager || lw_pose_query || lw_pose_prepared_manager.load() == manager ||
      !lw_assets_ready || !REXCVAR_GET(skate3_skate2_original_vehicles)) return;
  auto find = context;
  find.r3.u64 = 0x4E740A6670F241A7;  // livingworld_models
  find.r4.u64 = kOriginalVehiclesGroup;  // same name; distinct class
  __imp__sub_82B69B08(find, base);
  if (!find.r3.u32) return;  // DLC vault not registered yet; retry on its asset callback.
  uint32_t before = 0, after = 0;
  GuestU32(base, manager + 0x2ACC, before);
  auto call = context;
  call.r3.u32 = manager;
  lw_pose_models = lw_pose_matches = lw_pose_misses = 0;
  lw_pose_query = true;
  __imp__sub_827B9CF0(call, base);
  lw_pose_query = false;
  GuestU32(base, manager + 0x2ACC, after);
  const bool complete = lw_pose_models != 0 && lw_pose_matches == lw_pose_models && lw_pose_misses == 0;
  if (complete) lw_pose_prepared_manager.store(manager);
  static std::atomic<uint64_t> attempts{0};
  if (complete || LivingWorldLogSample(++attempts))
    REXLOG_INFO("skate2-lw: original vehicle poses manager={:08X} descendants={} matched={} missed={} cache={}->{} complete={}",
              manager, lw_pose_models, lw_pose_matches, lw_pose_misses, before, after, complete);
}

// New San Van's painted audio (tools/build_skate2_audio.py). The Skate 2
// ambience beds Skate 3 does not ship are served where Skate 3 streams any
// bed its own archive lacks: data\audio\<n>_dlc_ambience.snr (resident
// header) and .sns (stream), sub_824D3990, the path its DLC parks use for
// beds 24 and 25. worldpainter.txt is the paint translation the cell-load
// hooks (sub_82964BC8 and friends) apply.
void InstallPaintedAudio(rex::filesystem::VirtualFileSystem* vfs,
                         const std::filesystem::path& audio) {
  int beds = 0;
  std::error_code ec;
  for (const auto& entry : std::filesystem::directory_iterator(audio / "beds", ec)) {
    const std::string name = entry.path().filename().string();
    const auto underscore = name.find('_');
    const std::string_view suffix =
        underscore == std::string::npos ? std::string_view() : std::string_view(name).substr(underscore);
    const bool bed = entry.is_regular_file() && underscore > 0 && underscore < 8 &&
        std::all_of(name.begin(), name.begin() + underscore,
                    [](char c) { return c >= '0' && c <= '9'; }) &&
        (suffix == "_dlc_ambience.snr" || suffix == "_dlc_ambience.sns");
    if (!bed) continue;
    const std::string guest = "\\Device\\Harddisk0\\Partition1\\data\\audio\\" + name;
    if (vfs->RegisterSymbolicLink(guest, "skate2audio:\\beds\\" + name) && vfs->ResolvePath(guest)) {
      ++beds;
    } else {
      REXLOG_WARN("skate2-audio: ambience bed {} not mounted", name);
    }
  }
  std::ifstream file(audio / "worldpainter.txt");
  std::string line;
  while (std::getline(file, line)) {
    std::istringstream fields(line.substr(0, line.find('#')));
    std::string kind, key_text, name;
    uint32_t id = 0;
    if (!(fields >> kind >> id >> key_text >> name)) continue;
    char* end = nullptr;
    const uint64_t key = std::strtoull(key_text.c_str(), &end, 16);
    if (key == 0 || !end || *end != '\0' || (kind != "layer" && kind != "value")) {
      REXLOG_WARN("skate2-audio: invalid worldpainter.txt line '{}'", line);
      continue;
    }
    if (kind == "layer" && name == "audio_reverb" && !REXCVAR_GET(skate3_skate2_reverb)) {
      REXLOG_INFO("skate2-audio: Skate 2 reverb zones off (skate3_skate2_reverb = false)");
      continue;
    }
    (kind == "layer" ? paint_layers : paint_values)[id] = key;
    paint_names[key] = name;
    if (name == "aud_wp_ambiences/nsv_old_town") dlc_ambience_key = key;
    if (name == "aud_wp_ambiences/nsv_dt_main") dlc_downtown_ambience_key = key;
  }
  if (paint_layers.empty() || paint_values.empty()) {
    REXLOG_WARN("skate2-audio: {} has no paint translation; run tools/build_skate2_audio.py",
                (audio / "worldpainter.txt").string());
    paint_layers.clear();
    paint_values.clear();
  }
  REXLOG_INFO("skate2-audio: painted audio ready: {} layers, {} paint values, {} loose bed files",
              paint_layers.size(), paint_values.size(), beds);
}
// Unique directories isolate original dependencies from the retail archives.
// Validate real file opens before enabling census. Every refusal is explicit.
void InstallOriginalLivingWorld(rex::filesystem::VirtualFileSystem* vfs,
                               const std::filesystem::path& folder) {
  if (!REXCVAR_GET(skate3_skate2_original_vehicles) &&
      !REXCVAR_GET(skate3_skate2_original_pedestrians)) {
    REXLOG_INFO("skate2-lw: original actors disabled by settings");
    return;
  }
  const auto refuse = [&](const std::string& reason) {
    REXLOG_ERROR("skate2-lw: original traffic install refused: {}; folder={}", reason, folder.string());
  };
  if (!std::filesystem::is_regular_file(folder / "LIVINGWORLD_COMPLETE_V2")) {
    refuse("missing completion marker"); return;
  }
  std::ifstream ids(folder / "texture_ids.txt");
  std::string magic, token;
  uint32_t count = 0;
  if (!(ids >> magic >> count) || magic != "NSV_LW_TEXTURE_IDS_V1" || !count || count > 4096) {
    refuse("invalid texture inventory header"); return;
  }
  std::unordered_set<uint64_t> parsed;
  for (uint32_t i = 0; i < count; ++i) {
    uint64_t id = 0;
    if (!(ids >> token) || token.size() != 16) { refuse("truncated texture inventory"); return; }
    const auto result = std::from_chars(token.data(), token.data() + token.size(), id, 16);
    if (result.ec != std::errc{} || result.ptr != token.data() + token.size() || !id ||
        !parsed.insert(id).second) { refuse("invalid/duplicate texture ID"); return; }
  }
  if (ids >> token) { refuse("trailing texture inventory data"); return; }
  auto device = std::make_unique<rex::filesystem::HostPathDevice>("skate2lw:", folder / "loose", true);
  if (!device->Initialize() || !vfs->RegisterDevice(std::move(device))) {
    refuse("could not register original asset device"); return;
  }
  for (const char* relative : {"data\\content\\nsv_s2_vehicle", "data\\content\\nsv_s2_livingworld",
       "data\\content\\recipe\\nsv_s2_vehicle", "data\\content\\recipe\\nsv_s2_livingworld",
       "data\\audio\\nsv_s2_traffic", "data\\audio\\nsv_s2_speech"}) {
    // Host check of a guest path: its backslashes are not separators on Linux/macOS,
    // where the unconverted path never named the folder and every original actor
    // install was refused.
    if (std::string_view(relative) == "data\\audio\\nsv_s2_speech" &&
        !std::filesystem::is_directory(folder / "loose" /
                                       rex::string::utf8_fix_path_separators(relative))) continue;
    const std::string guest = "\\Device\\Harddisk0\\Partition1\\" + std::string(relative);
    if (!vfs->RegisterSymbolicLink(guest, "skate2lw:\\" + std::string(relative)) || !vfs->ResolvePath(guest)) {
      refuse("asset directory did not resolve: " + guest); return;
    }
  }
  std::ifstream inventory(folder / "runtime_files.txt");
  uint32_t files = 0;
  if (!(inventory >> magic >> files) || (magic != "NSV_LW_FILES_V1" && magic != "NSV_LW_FILES_V2") || !files || files > 4096) {
    refuse("invalid runtime file inventory"); return;
  }
  const bool complete_actor_inventory = magic == "NSV_LW_FILES_V2";
  std::unordered_set<std::string> traffic_banks, speech_files;
  for (uint32_t i = 0; i < files; ++i) {
    std::string relative, header;
    uint64_t size = 0;
    if (!(inventory >> relative >> size >> header) || relative.find("..") != std::string::npos ||
        !relative.starts_with("data/") || !size || header.size() != 16) {
      refuse("invalid runtime file inventory entry"); return;
    }
    std::replace(relative.begin(), relative.end(), '/', '\\');
    const std::string guest = "\\Device\\Harddisk0\\Partition1\\" + relative;
    rex::filesystem::File* file = nullptr;
    rex::filesystem::FileAction action{};
    const auto status = vfs->OpenFile(nullptr, guest, rex::filesystem::FileDisposition::kOpen,
        rex::filesystem::FileAccess::kGenericRead, false, true, &file, &action);
    std::array<uint8_t, 8> actual{};
    size_t read = 0;
    uint64_t expected = 0;
    const auto hex = std::from_chars(header.data(), header.data() + header.size(), expected, 16);
    bool valid = hex.ec == std::errc{} && hex.ptr == header.data() + header.size() &&
        status == 0 && file && file->entry()->absolute_path() == "skate2lw:\\" + relative &&
        file->entry()->size() == size && file->ReadSync(actual, 0, &read) == 0 && read == 8;
    for (size_t j = 0; j < actual.size(); ++j) valid = valid && actual[j] == uint8_t(expected >> (56 - 8 * j));
    if (file) file->Destroy();
    if (!valid) { refuse("file open/header/size check failed: " + guest); return; }
    const std::string prefix = "data\\audio\\nsv_s2_traffic\\";
    if (relative.starts_with(prefix)) traffic_banks.insert(relative.substr(prefix.size()));
    const std::string speech_prefix = "data\\audio\\nsv_s2_speech\\";
    if (relative.starts_with(speech_prefix)) speech_files.insert(relative.substr(speech_prefix.size()));
  }
  if ((inventory >> token) || traffic_banks.size() != 10) { refuse("incomplete traffic banks"); return; }
  std::ifstream file(folder / "worldpainter.txt");
  std::string line;
  std::unordered_map<uint32_t, uint64_t> values;
  std::unordered_map<uint64_t, std::string> names;
  std::unordered_set<uint32_t> ped_values;
  while (std::getline(file, line)) {
    std::istringstream fields(line.substr(0, line.find('#')));
    std::string kind, key_text, name;
    uint32_t id = 0;
    if (!(fields >> kind >> id >> key_text >> name) || kind != "value" ||
        !name.starts_with("nsv_s2_") ||
        (!name.ends_with("_vehicles_census") && !name.ends_with("_peds_census"))) continue;
    if (name.ends_with("_peds_census")) ped_values.insert(id);
    uint64_t key = 0;
    const auto result = std::from_chars(key_text.data(), key_text.data() + key_text.size(), key, 16);
    if (result.ec != std::errc{} || result.ptr != key_text.data() + key_text.size() ||
        !key || paint_values.contains(id) || !values.emplace(id, key).second) {
      refuse("invalid/conflicting census value: " + line); return;
    }
    names.emplace(key, name);
  }
  if (values.size() != 18 || ped_values.size() != 10) {
    refuse("incomplete original actor census manifest: values=" + std::to_string(values.size()) +
           " pedestrians=" + std::to_string(ped_values.size()) + " (expected 18/10)"); return;
  }
  lw_ped_assets_ready = complete_actor_inventory;
  lw_ped_paint_values = std::move(ped_values);
  lw_texture_ids = std::move(parsed);
  lw_traffic_banks = std::move(traffic_banks);
  lw_paint_values = values;
  paint_values.insert(values.begin(), values.end());
  paint_names.insert(names.begin(), names.end());
  paint_layers[2] = 0x4CAF11B5298E3919;
  paint_names[0x4CAF11B5298E3919] = "livingworld_npc_census";
  paint_layers[5] = 0x7FC53B5B51129A55;  // livingworld_vehicle_census
  paint_names[0x7FC53B5B51129A55] = "livingworld_vehicle_census";
  // Skate 2's no-skate areas (eLayerID 6; Skate 3's livingworld_security_guard_areas, same index). Log 389:
  // zone guards patrolled but never reacted to the player skating among them (no 'alertto' want ever). The
  // trespass check sub_8289B7E8 looks the player's position up in layer 6 (sub_82C0EAC0) and acts only on
  // h64("NoSkateZone_Area") / h64("HighAlert_Area") (sub_82C0E890); untranslated, New San Van's painted
  // areas never matched. Paint values from Skate 2's table (tools/skate2_worldpainter.py VALUES security).
  if (REXCVAR_GET(skate3_skate2_no_skate_areas)) {
    paint_layers[6] = 0xA27CC129860301DBull;  // h64("livingworld_security_guard_areas")
    paint_names[0xA27CC129860301DBull] = "livingworld_security_guard_areas";
    struct Area {
      uint32_t id;
      uint64_t key;  // h64(name)
      const char* name;
    };
    constexpr Area areas[] = {{39, 0xFEF33234DF7839D7ull, "NoSkateZone_Area"},
                              {48, 0x9013FF23169AAE5Full, "NoSkateZone_Buffer"},
                              {147, 0x556A8EE146346927ull, "HighAlert_Area"},
                              {148, 0x49F2C3B4871A25DDull, "HighAlert_Buffer"}};
    for (const Area& area : areas) {
      paint_values.emplace(area.id, area.key);
      paint_names.emplace(area.key, area.name);
    }
    REXLOG_INFO("skate2-lw: Skate 2's no-skate and high-alert areas (layer 6) translated for the security guards");
  }
  lw_assets_ready = true;
  if (speech_files == std::unordered_set<std::string>{"livingworld_Events.evt",
      "livingworldhdr.big", "livingworldsth.big", "samples.big"})
    skate3::pedestrian_speech::Install(folder);
  REXLOG_INFO("skate2-lw: original vehicle assets ready; census_values={} texture_files={} density=original",
              values.size(), lw_texture_ids.size());
  REXLOG_INFO("skate2-lw: dependency opens verified={} traffic_banks={} pedestrians_ready={} navigation_ready={}",
              files, lw_traffic_banks.size(), PreparedPedestrians(), bam_navigation_ready);
}

}  // namespace

void ResumeCareerWhereSaved();
namespace {
// New San Van career resume (see ResumeCareerWhereSaved).
std::filesystem::path nsv_resume_note;   // <app root>/mods/skate2/nsv_resume.txt
std::filesystem::path career_save_root;  // user data root: <XUID>/454108E6/00000001/ALIAS_SKATER/SKATER.P
}  // namespace

void skate3::world_loading::SetCareerSaveRoot(const std::filesystem::path& user_data_root) {
  career_save_root = user_data_root;
}

namespace {
// Skate 2's PedestrianSkeletonPres.abin inside a copy of the native
// miscload.big (every other entry unchanged): the game reads that bank once at
// boot through its own archive reader, so the whole archive is routed. The
// copy must have been made from this exact native archive (marker sizes).
void RouteSkate2PedAnimations(rex::filesystem::VirtualFileSystem* vfs,
                              const std::filesystem::path& app_root) {
  if (!REXCVAR_GET(skate3_skate2_ped_anims)) return;
  constexpr auto guest = "\\Device\\Harddisk0\\Partition1\\data\\big\\miscload.big";
  auto read_marker = [](const std::filesystem::path& file, const char* expected, uint64_t& size,
                        uint64_t& native) {
    std::ifstream marker(file);
    std::string magic, key_size, key_native;
    return (marker >> magic >> key_size >> size >> key_native >> native) && magic == expected &&
        key_size == "size" && key_native == "native";
  };
  // Guard patrols: the same copy with Skate 2's patrol states added to Pedestrian.stategraph.
  std::filesystem::path folder = app_root / "mods" / "skate2" / "ped-anims-v1";
  std::string device_name = "skate2pedanims:";
  uint64_t size = 0, native = 0;
  bool ok = false;
  if (REXCVAR_GET(skate3_skate2_guard_patrols)) {
    const auto patrols = app_root / "mods" / "skate2" / "guard-patrols-v1";
    std::error_code size_ec;
    ok = read_marker(patrols / "GUARD_PATROLS_COMPLETE_V1", "GUARD_PATROLS_COMPLETE_V1", size, native) &&
        std::filesystem::file_size(patrols / "miscload.big", size_ec) == size && !size_ec;
    if (ok) {
      folder = patrols;
      device_name = "skate2guards:";
    } else {
      REXLOG_WARN("skate2: guard patrols absent/stale at {}; run tools/build_skate2_guard_patrols.py; "
                  "guards keep Skate 3's pedestrian AI graph", patrols.string());
    }
  }
  if (!ok) ok = read_marker(folder / "PED_ANIMS_COMPLETE_V1", "PED_ANIMS_COMPLETE_V1", size, native);
  std::error_code ec;
  ok = ok && std::filesystem::file_size(folder / "miscload.big", ec) == size && !ec;
  auto* original = ok ? vfs->ResolvePath(guest) : nullptr;
  ok = ok && original && original->size() == native;
  if (!ok) {
    REXLOG_WARN("skate2: Skate 2 pedestrian animations absent/stale at {}; run tools/build_skate2_ped_anims.py; "
                "Skate 3's bank kept (no bench sitting)", folder.string());
    return;
  }
  auto device = std::make_unique<rex::filesystem::HostPathDevice>(device_name, folder, true);
  const std::string routed = device_name + "\\miscload.big";
  const bool device_ok = device->Initialize() && vfs->RegisterDevice(std::move(device));
  const bool link_ok = device_ok && vfs->RegisterSymbolicLink(guest, routed);
  rex::filesystem::File* file = nullptr;
  rex::filesystem::FileAction action{};
  const auto open_status = link_ok ? vfs->OpenFile(nullptr, guest, rex::filesystem::FileDisposition::kOpen,
                                                   rex::filesystem::FileAccess::kGenericRead, false, true, &file,
                                                   &action)
                                   : ~0u;
  const std::string opened = file ? file->entry()->absolute_path() : std::string();
  const uint64_t opened_size = file ? file->entry()->size() : 0;
  auto normal = [](std::string text) {
    std::replace(text.begin(), text.end(), '/', '\\');
    std::transform(text.begin(), text.end(), text.begin(), [](unsigned char c) { return char(std::tolower(c)); });
    return text;
  };
  ok = link_ok && open_status == 0 && file && normal(opened) == normal(routed) && opened_size == size;
  if (file) file->Destroy();
  if (!ok) {
    if (link_ok) vfs->UnregisterSymbolicLink(guest);
    REXLOG_ERROR("skate2: Skate 2 pedestrian animation route failed (device {}, link {}, open {:#x}, opened '{}' "
                 "{} bytes, expected '{}' {} bytes); Skate 3's bank kept",
                 device_ok, link_ok, uint32_t(open_status), opened, opened_size, routed, size);
    return;
  }
  REXLOG_INFO("skate2: pedestrians use Skate 2's animation bank{} (miscload.big from {})",
              device_name == "skate2guards:" ? " and the guards Skate 2's patrols" : "", folder.string());
}

// Skate 2 goal intro animations (goals package loose/data/scene/anim/nsv_*.abin).
// Log 367: the cutscene loader opens d:\data\scene\anim\<file>; Skate 3's BIG
// layer serves its own scene.big and the rest falls through to the disk, where
// the BIG-directory overlay (skate3bigdirs:) is empty: the film intro's cast
// stood in bind pose and its cars never loaded. Retail DLC never ship cutscene
// animations in their archives. One link per file (the most specific link wins),
// so Skate 3's own animations keep resolving exactly as before.
void RouteSkate2GoalAnimations(rex::filesystem::VirtualFileSystem* vfs, const std::filesystem::path& app_root) {
  if (!REXCVAR_GET(skate3_skate2_goal_intros)) return;
  const auto loose = app_root / "mods" / "skate2" / "goals-v1" / "loose";
  // Cutscene animations (nsv_*.abin, log 367) and the goals' AI skater routes
  // (AIPATH_Challenge_ch_<type>_dwtn_<NN>.rx2, log 380: Hit And Bounce's pros stood still; the route loader
  // opens d:\data\content\aipaths\<file> and finds nothing in a DLC archive).
  struct Folder {
    const char* guest;
    std::filesystem::path host;
    const char* prefix;
    const char* extension;
  };
  const Folder folders[] = {
      {"data\\scene\\anim\\", loose / "data" / "scene" / "anim", "nsv_", ".abin"},
      {"data\\content\\aipaths\\", loose / "data" / "content" / "aipaths", "AIPATH_Challenge_ch_", ".rx2"},
  };
  std::error_code ec;
  std::vector<std::pair<const Folder*, std::string>> files;
  for (const auto& folder : folders)
    for (const auto& entry : std::filesystem::directory_iterator(folder.host, ec)) {
      const std::string name = entry.path().filename().string();
      if (entry.is_regular_file(ec) && name.rfind(folder.prefix, 0) == 0 &&
          entry.path().extension() == folder.extension)
        files.emplace_back(&folder, name);
    }
  if (files.empty()) return;
  auto device = std::make_unique<rex::filesystem::HostPathDevice>("skate2goals:", loose, true);
  if (!device->Initialize() || !vfs->RegisterDevice(std::move(device))) {
    REXLOG_ERROR("skate2-goals: goal intro animations and AI routes not routed (device)");
    return;
  }
  size_t anims = 0, routes = 0;
  for (const auto& [folder, name] : files) {
    const std::string guest = std::string("\\Device\\Harddisk0\\Partition1\\") + folder->guest + name;
    if (vfs->RegisterSymbolicLink(guest, std::string("skate2goals:\\") + folder->guest + name) && vfs->ResolvePath(guest))
      ++(folder == &folders[0] ? anims : routes);
    else
      REXLOG_ERROR("skate2-goals: goal file {}{} did not resolve", folder->guest, name);
  }
  // Log 384: d:\data\content\aipaths does not exist on disk (Skate 3's own routes are in miscload.big),
  // so the route open failed at its parent folder before any file link was consulted. The folder itself
  // is linked to the package's (the game's archive routes never come from this folder).
  if (routes) {
    const std::string folder_guest = "\\Device\\Harddisk0\\Partition1\\data\\content\\aipaths";
    if (!vfs->RegisterSymbolicLink(folder_guest, "skate2goals:\\data\\content\\aipaths") ||
        !vfs->ResolvePath(folder_guest))
      REXLOG_ERROR("skate2-goals: AI route folder did not resolve");
  }
  REXLOG_INFO("skate2-goals: {} goal intro animations and {} AI skater routes routed from {}", anims, routes,
              loose.string());
}
}  // namespace

namespace {
// no_skate_areas.bin (tools/skate2_security_zones.py no_skate_raster): magic, u32 tiles, per tile f32 centre
// x, centre z, half size, then 128 x 128 area codes (row = z, column = x). Immutable after Install.
struct NoSkateTile {
  float cx, cz, half;
  std::vector<uint8_t> codes;
};
std::vector<NoSkateTile> no_skate_tiles;

void LoadNoSkateAreas(const std::filesystem::path& app_root) {
  no_skate_tiles.clear();
  std::ifstream file(app_root / "mods" / "skate2" / "goals-v1" / "no_skate_areas.bin", std::ios::binary);
  if (!file) return;
  char magic[12] = {};
  uint32_t count = 0;
  if (!file.read(magic, 12) || std::memcmp(magic, "NSVNOSKATE1", 11) != 0 ||
      !file.read(reinterpret_cast<char*>(&count), 4) || count > 4096) {
    REXLOG_WARN("skate2-zones: no_skate_areas.bin unreadable; zone guards get no area");
    return;
  }
  for (uint32_t i = 0; i < count; ++i) {
    NoSkateTile t;
    t.codes.resize(128 * 128);
    if (!file.read(reinterpret_cast<char*>(&t.cx), 4) || !file.read(reinterpret_cast<char*>(&t.cz), 4) ||
        !file.read(reinterpret_cast<char*>(&t.half), 4) ||
        !file.read(reinterpret_cast<char*>(t.codes.data()), t.codes.size()) || !(t.half > 0.0f)) {
      no_skate_tiles.clear();
      REXLOG_WARN("skate2-zones: no_skate_areas.bin truncated; zone guards get no area");
      return;
    }
    no_skate_tiles.push_back(std::move(t));
  }
  REXLOG_INFO("skate2-zones: {} tiles of Skate 2 no-skate paint loaded for the zone guards", no_skate_tiles.size());
}
}  // namespace

namespace {
// area_looks.bin v2 (tools/build_skate2_area_looks.py): magic, u32 cubes, u32 tile resolution, u32 layers;
// cubes x (32-byte name, 32^3 RGBA8); u32 tiles + tiles x (f32 centre x, centre z, half size, res x res cube
// index + 1); then fog, sky, exposure, bloom x (u32 eLayerID, u32 records, u32 floats per record, u32 tiles;
// records x (32-byte name, floats); tiles, codes = record index + 1).
struct AreaLookTile {
  float cx, cz, half;
  std::vector<uint8_t> codes;
};
struct AreaLookLayer {
  uint32_t floats = 0;
  std::vector<std::string> names;
  std::vector<float> values;  // records x floats
  std::vector<AreaLookTile> tiles;
};
std::vector<std::string> area_cube_names;
std::vector<std::vector<uint8_t>> area_cubes;
std::vector<AreaLookTile> area_look_tiles;
std::array<AreaLookLayer, 4> area_layers;   // fog, sky, exposure, bloom
uint32_t area_look_res = 0;
constexpr uint32_t kAreaLayerIds[4] = {0x19, 0x1A, 0x1B, 0x1C};
constexpr uint32_t kAreaLayerFloats[4] = {8, 7, 4, 5};

bool ReadAreaTiles(std::ifstream& file, uint32_t count, std::vector<AreaLookTile>& out) {
  for (uint32_t i = 0; i < count; ++i) {
    AreaLookTile t;
    t.codes.resize(size_t(area_look_res) * area_look_res);
    if (!file.read(reinterpret_cast<char*>(&t.cx), 4) || !file.read(reinterpret_cast<char*>(&t.cz), 4) ||
        !file.read(reinterpret_cast<char*>(&t.half), 4) ||
        !file.read(reinterpret_cast<char*>(t.codes.data()), t.codes.size()) || !(t.half > 0.0f)) {
      return false;
    }
    out.push_back(std::move(t));
  }
  return true;
}

int AreaCodeAt(const std::vector<AreaLookTile>& tiles, size_t limit, float x, float z) {
  for (const AreaLookTile& t : tiles) {
    const float u = (x - (t.cx - t.half)) / (2.0f * t.half);
    const float v = (z - (t.cz - t.half)) / (2.0f * t.half);
    if (u >= 0.0f && u < 1.0f && v >= 0.0f && v < 1.0f) {
      const uint8_t code =
          t.codes[size_t(v * float(area_look_res)) * area_look_res + size_t(u * float(area_look_res))];
      return code >= 1 && code <= limit ? int(code) - 1 : -1;
    }
  }
  return -1;
}

void LoadAreaLooks(const std::filesystem::path& app_root) {
  area_cube_names.clear();
  area_cubes.clear();
  area_look_tiles.clear();
  for (AreaLookLayer& l : area_layers) l = AreaLookLayer{};
  std::ifstream file(app_root / "mods" / "skate2" / "area-looks-v1" / "area_looks.bin", std::ios::binary);
  if (!file) return;
  const auto fail = [&](const char* what) {
    area_cube_names.clear();
    area_cubes.clear();
    area_look_tiles.clear();
    for (AreaLookLayer& l : area_layers) l = AreaLookLayer{};
    REXLOG_WARN("skate2-looks: area_looks.bin {}; no Skate 2 area looks", what);
  };
  char magic[12] = {};
  uint32_t head[3] = {};
  if (!file.read(magic, 12) || std::memcmp(magic, "NSVLOOKS2", 9) != 0 ||
      !file.read(reinterpret_cast<char*>(head), sizeof(head)) || head[0] == 0 || head[0] > 64 ||
      head[1] == 0 || head[1] > 256 || head[2] != 5) {
    fail("unreadable (rebuild with tools/build_skate2_area_looks.py)");
    return;
  }
  area_look_res = head[1];
  constexpr size_t kCube = 32 * 32 * 32 * 4;
  for (uint32_t i = 0; i < head[0]; ++i) {
    char name[33] = {};
    std::vector<uint8_t> cube(kCube);
    if (!file.read(name, 32) || !file.read(reinterpret_cast<char*>(cube.data()), cube.size())) {
      fail("truncated (cubes)");
      return;
    }
    area_cube_names.emplace_back(name);
    area_cubes.push_back(std::move(cube));
  }
  uint32_t tiles = 0;
  if (!file.read(reinterpret_cast<char*>(&tiles), 4) || tiles > 8192 ||
      !ReadAreaTiles(file, tiles, area_look_tiles)) {
    fail("truncated (cube tiles)");
    return;
  }
  for (size_t li = 0; li < area_layers.size(); ++li) {
    uint32_t lh[4] = {};
    if (!file.read(reinterpret_cast<char*>(lh), sizeof(lh)) || lh[0] != kAreaLayerIds[li] || lh[1] == 0 ||
        lh[1] > 255 || lh[2] != kAreaLayerFloats[li] || lh[3] > 8192) {
      fail("has an unexpected layer");
      return;
    }
    AreaLookLayer& l = area_layers[li];
    l.floats = lh[2];
    l.values.resize(size_t(lh[1]) * lh[2]);
    for (uint32_t r = 0; r < lh[1]; ++r) {
      char name[33] = {};
      if (!file.read(name, 32) ||
          !file.read(reinterpret_cast<char*>(l.values.data() + size_t(r) * l.floats), 4 * l.floats)) {
        fail("truncated (records)");
        return;
      }
      l.names.emplace_back(name);
    }
    if (!ReadAreaTiles(file, lh[3], l.tiles)) {
      fail("truncated (layer tiles)");
      return;
    }
  }
  REXLOG_INFO("skate2-looks: {} colour cubes, {} fog / {} sky / {} exposure / {} bloom records loaded",
              area_cubes.size(), area_layers[0].names.size(), area_layers[1].names.size(),
              area_layers[2].names.size(), area_layers[3].names.size());
}

// Per-layer crossfade state (UpdateAreaLooks, render thread) and the exposure it publishes to the
// auto-exposure pin (game thread).
struct AreaLayerFade {
  int target = -1;
  double start = 0.0;
  std::array<float, 8> from{}, shown{};
  bool have = false, fading = false;
};
std::array<AreaLayerFade, 4> area_fades;
std::atomic<float> area_exposure{0.0f};
}  // namespace

int skate3::world_loading::AreaColourCubeAt(float x, float z) {
  return AreaCodeAt(area_look_tiles, area_cubes.size(), x, z);
}

int skate3::world_loading::AreaColourCubeCount() { return int(area_cubes.size()); }

const uint8_t* skate3::world_loading::AreaColourCube(int index) {
  return index >= 0 && index < int(area_cubes.size()) ? area_cubes[size_t(index)].data() : nullptr;
}

const char* skate3::world_loading::AreaColourCubeName(int index) {
  return index >= 0 && index < int(area_cube_names.size()) ? area_cube_names[size_t(index)].c_str() : "";
}

bool skate3::world_loading::UpdateAreaLooks(float x, float z, bool enabled, double fade_seconds, bool log,
                                            AreaLookValues* out) {
  if (!enabled || !IsSkate2Gameplay() || area_layers[0].names.empty()) {
    area_exposure.store(0.0f, std::memory_order_relaxed);
    for (AreaLayerFade& f : area_fades) f = AreaLayerFade{};
    return false;
  }
  const double now = std::chrono::duration<double>(std::chrono::steady_clock::now().time_since_epoch()).count();
  static constexpr const char* kLayerNames[4] = {"fog", "sky", "exposure", "bloom"};
  bool all = true;
  for (size_t li = 0; li < area_layers.size(); ++li) {
    const AreaLookLayer& l = area_layers[li];
    AreaLayerFade& f = area_fades[li];
    const int rec = AreaCodeAt(l.tiles, l.names.size(), x, z);
    if (rec >= 0 && rec != f.target) {
      const float* v = l.values.data() + size_t(rec) * l.floats;
      if (!f.have) {
        std::copy(v, v + l.floats, f.shown.begin());
        f.have = true;
      } else {
        f.from = f.shown;
        f.start = now;
        f.fading = true;
      }
      if (log) {
        REXLOG_INFO("skate2-looks: {} {} -> {} at ({:.0f}, {:.0f})", kLayerNames[li],
                    f.target >= 0 ? l.names[size_t(f.target)] : std::string("none"), l.names[size_t(rec)], x, z);
      }
      f.target = rec;
    }
    if (f.fading) {
      const float t = fade_seconds <= 0.0 ? 1.0f : float(std::clamp((now - f.start) / fade_seconds, 0.0, 1.0));
      const float* v = l.values.data() + size_t(f.target) * l.floats;
      for (uint32_t i = 0; i < l.floats; ++i) f.shown[i] = f.from[i] + (v[i] - f.from[i]) * t;
      f.fading = t < 1.0f;
    }
    all = all && f.have;
  }
  if (!all) {
    area_exposure.store(0.0f, std::memory_order_relaxed);
    return false;
  }
  std::copy_n(area_fades[0].shown.begin(), 8, out->fog);
  std::copy_n(area_fades[1].shown.begin(), 7, out->sky);
  std::copy_n(area_fades[2].shown.begin(), 4, out->exposure);
  std::copy_n(area_fades[3].shown.begin(), 5, out->bloom);
  area_exposure.store(out->exposure[2], std::memory_order_relaxed);
  return true;
}

float skate3::world_loading::AreaLookExposure() { return area_exposure.load(std::memory_order_relaxed); }

int skate3::world_loading::NoSkateAreaAt(float x, float z) {
  for (const NoSkateTile& t : no_skate_tiles) {
    const float u = (x - (t.cx - t.half)) / (2.0f * t.half);
    const float v = (z - (t.cz - t.half)) / (2.0f * t.half);
    if (u >= 0.0f && u < 1.0f && v >= 0.0f && v < 1.0f) {
      return t.codes[size_t(v * 128.0f) * 128 + size_t(u * 128.0f)];
    }
  }
  return 0;
}

void skate3::world_loading::Install(rex::filesystem::VirtualFileSystem* vfs,
                                    const std::filesystem::path& app_root) {
  skate2_ready.store(false);
  RouteSkate2PedAnimations(vfs, app_root);
  RouteSkate2GoalAnimations(vfs, app_root);
  LoadNoSkateAreas(app_root);
  LoadAreaLooks(app_root);
  nsv_resume_note = app_root / "mods" / "skate2" / "nsv_resume.txt";
  if (career_save_root.empty()) career_save_root = app_root;
  skate2_streams = {"BAM"};
  // Gate the Skate 2 goals' start markers before any early return: the
  // package's files load on every map whether or not New San Van is enabled.
  nsv_goal_locator_files.clear();
  {
    std::error_code ec;
    const auto markers = app_root / "mods" / "skate2" / "goals-v1" / "loose" / "data" /
                         "content" / "global_locators" / "BAM" / "DIST_DownTown";
    for (const auto& entry : std::filesystem::directory_iterator(markers, ec)) {
      if (!entry.is_regular_file(ec) || entry.path().extension() != ".rx2") continue;
      std::string name = entry.path().filename().string();
      std::transform(name.begin(), name.end(), name.begin(),
                     [](unsigned char c) { return char(std::tolower(c)); });
      nsv_goal_locator_files.insert(std::move(name));
    }
    if (!nsv_goal_locator_files.empty()) {
      REXLOG_INFO("skate2-goals: {} Skate 2 goal marker files; New San Van only{}",
                  nsv_goal_locator_files.size(),
                  REXCVAR_GET(skate3_skate2_goals) ? "" : " (goals off: skate3_skate2_goals = false)");
    }
  }
  // "<kind> <16 hex digits> nsv_<name> ..." per challenge collection; the
  // header lines carry no key.
  nsv_challenge_keys.clear();
  nsv_challenge_names.clear();
  nsv_challenge_streams.clear();
  nsv_teleport_exits.clear();
  nsv_teleport_places.clear();
  nsv_goal_places.clear();
  nsv_goals_placed.clear();
  nsv_challenge_destinations.clear();
  nsv_listed_goals.clear();
  nsv_goal_locators.clear();
  nsv_goal_locator_keys.clear();
  nsv_intro_lines.clear();
  nsv_skate2_scenes.clear();
  nsv_mission_dmos.clear();
  nsv_dmo_world = 0;
  nsv_dmo_world_name.clear();
  {
    std::ifstream list(app_root / "mods" / "skate2" / "goals-v1" / "goals.txt");
    std::string line;
    while (std::getline(list, line)) {
      std::istringstream fields(line);
      std::string kind, key, name;
      if (kind.empty() && (fields >> kind >> key >> name) && kind == "intro" && key.size() == 8) {
        IntroLines lines;
        for (std::string option; fields >> option;) {
          if (option.rfind("speaker=", 0) == 0) lines.speaker = uint32_t(std::strtoul(option.c_str() + 8, nullptr, 10));
          if (option.rfind("line=", 0) == 0) lines.line = uint32_t(std::strtoul(option.c_str() + 5, nullptr, 10));
          if (option.rfind("effect=", 0) == 0) lines.effect = uint32_t(std::strtoul(option.c_str() + 7, nullptr, 10));
        }
        if (!lines.speaker || !lines.line) lines.speaker = lines.line = 0;
        if (lines.line || lines.effect) nsv_intro_lines[uint32_t(std::strtoul(key.c_str(), nullptr, 16))] = lines;
        continue;
      }
      if (kind == "s2scene" && key.size() == 8) {
        nsv_skate2_scenes.insert(uint32_t(std::strtoul(key.c_str(), nullptr, 16)));
        continue;
      }
      if (kind == "dmo" && key.size() == 16 && !name.empty()) {  // mission hull movable object (sub_82C51540)
        nsv_mission_dmos.emplace(std::strtoull(key.c_str(), nullptr, 16), name);
        continue;
      }
      if (kind == "dmobanks" && key.size() == 16 && !name.empty()) {  // Skate 2 maps' DMO banks (sub_828A0AC8)
        nsv_dmo_world = std::strtoull(key.c_str(), nullptr, 16);
        nsv_dmo_world_name = name;
        continue;
      }
      fields.clear();
      fields.str(line);
      kind.clear();
      if (!(fields >> kind >> key >> name) || key.size() != 16 || name.rfind("nsv_", 0) != 0 ||
          !std::all_of(key.begin(), key.end(), [](unsigned char c) { return std::isxdigit(c) != 0; })) {
        continue;
      }
      const uint64_t value = std::strtoull(key.c_str(), nullptr, 16);
      nsv_challenge_keys.insert(value);
      nsv_challenge_names[value] = kind + " " + name;
      if (kind == "goal" || kind == "photo" || kind == "film" || kind == "skate" || kind == "hom" ||
          kind == "race" || kind == "ftl" || kind == "contest" || kind == "1up")
        nsv_listed_goals.insert(value);
      std::vector<std::pair<std::string, std::array<float, 16>>> places;
      for (std::string option; fields >> option;) {
        if (kind == "teleport" && option.rfind("exit=", 0) == 0 && option.size() > 5)
          nsv_teleport_exits.insert(option.substr(5));
        if (kind == "teleport" && option.rfind("to=", 0) == 0 && option.size() > 3)
          nsv_challenge_destinations[value] = option.substr(3);
        if (option.rfind("place=", 0) == 0) {
          // place=<locator>@<16 comma-separated floats>
          const auto at = option.find('@');
          std::array<float, 16> m{};
          size_t n = 0;
          if (at != std::string::npos && at > 6) {
            std::istringstream values(option.substr(at + 1));
            for (std::string v; n < m.size() && std::getline(values, v, ',');) {
              char* end = nullptr;
              m[n] = std::strtof(v.c_str(), &end);
              if (end == v.c_str() || *end) break;
              ++n;
            }
          }
          if (n == m.size() && std::isfinite(m[12]) && std::isfinite(m[13]) && std::isfinite(m[14]))
            places.emplace_back(option.substr(6, at - 6), m);
          else
            REXLOG_WARN("skate2-goals: goals.txt {}: unreadable '{}'", name, option);
        }
        if (option.rfind("stream=", 0) == 0 && option.size() > 7) nsv_challenge_streams[value] = option.substr(7);
        if (option.rfind("locators=", 0) == 0) {
          std::istringstream names(option.substr(9));
          for (std::string locator; std::getline(names, locator, ',');)
            if (!locator.empty()) {
              nsv_goal_locators.insert(locator);
              if (kind == "goal") nsv_goal_locator_keys.emplace(locator, value);
            }
        }
      }
      if (kind == "teleport") {
        // The exits are on the teleport's to= stream, else on its own stream= (BAM by default).
        const auto to = nsv_challenge_destinations.find(value);
        const auto own = nsv_challenge_streams.find(value);
        const std::string exit_stream = to != nsv_challenge_destinations.end() ? to->second
                                        : own != nsv_challenge_streams.end() ? own->second
                                                                             : std::string("BAM");
        for (const auto& [locator, m] : places) {
          if (nsv_teleport_exits.contains(locator))
            nsv_teleport_places[locator] = TeleportPlacement{name, exit_stream, m};
        }
        if (to != nsv_challenge_destinations.end() && places.empty())
          REXLOG_WARN("skate2-goals: goals.txt teleport {} leads to stream {} but places no exit", name, to->second);
      } else if (nsv_listed_goals.contains(value)) {
        const auto own = nsv_challenge_streams.find(value);
        const std::string goal_stream = own != nsv_challenge_streams.end() ? own->second : std::string("BAM");
        for (const auto& [locator, m] : places) {
          if (nsv_goal_locators.contains(locator)) {
            nsv_goal_places[locator] = TeleportPlacement{name, goal_stream, m};
            nsv_goals_placed.insert(value);
          }
        }
      }
    }
    if (!nsv_challenge_keys.empty()) {
      REXLOG_INFO("skate2-goals: {} New San Van challenges (goals.txt); left out of every other map",
                  nsv_challenge_keys.size());
    }
  }
  package_volumes.clear();
  if (REXCVAR_GET(skate3_skate2_goals_log)) {
    std::ifstream list(app_root / "mods" / "skate2" / "goals-v1" / "volumes.txt");
    std::string id, goal, role;
    PackageVolume v;
    while (list >> id >> goal >> role >> v.lo[0] >> v.lo[1] >> v.lo[2] >> v.hi[0] >> v.hi[1] >> v.hi[2]) {
      v.label = id + "(" + goal + " " + role + ")";
      package_volumes.push_back(v);
    }
    if (!package_volumes.empty())
      REXLOG_INFO("skate2-goals: {} goal trigger volumes traced (volumes.txt)", package_volumes.size());
  }
  if (!vfs || !REXCVAR_GET(skate3_skate2_enabled)) return;
  // The prepared map is the release artifact. Its catalogs, global cells,
  // spatial cells and lighting inventory form one complete mounted directory.
  // An original extraction is a build input, never a runtime fallback.
  const auto bam = app_root / "mods" / "skate2" / "world-support-gvr-v1";
  if (!REXCVAR_GET(skate3_skate2_world_support)) {
    REXLOG_WARN("skate2: prepared New San Van map disabled by settings");
    return;
  }
  constexpr std::array<const char*, 8> map_files = {
      "BAM_Pres.xsm", "BAM_Pres.xst", "cPres_Global.xsf",
      "BAM_Sim.xsm", "BAM_Sim.xst", "cSim_Global.xsf",
      "BAM_Tex.xsm", "BAM_Tex.xst"};
  bool map_ready = std::filesystem::is_regular_file(bam / "BAM_COMPLETE_V2");
  for (const auto* name : map_files) {
    std::ifstream file(bam / name, std::ios::binary);
    std::array<char, 8> header{};
    const std::string_view n(name);
    const auto* magic = n.ends_with(".xsm") ? "CMAP\0\0\0\3" :
        n.ends_with(".xst") ? "ATOC\0\0\0\3" : "SFIL\0\0\0\3";
    map_ready = bool(file.read(header.data(), header.size())) &&
        std::memcmp(header.data(), magic, header.size()) == 0 && map_ready;
  }
  std::unordered_set<uint64_t> lighting;
  std::ifstream ids(bam / "lighting_texture_ids.txt");
  map_ready = skate3::world_loading::ReadBamLightingIds(ids, lighting) && map_ready;
  if (!map_ready) {
    REXLOG_ERROR("skate2: prepared map absent/incomplete at {}; run tools/prepare_skate2_world.py", bam.string());
    return;
  }
  // Census needs the authored water/road/crosswalk policy. Older terrain
  // classification bakes must be regenerated by the installer.
  {
    std::ifstream navigation(bam / "NAVIGATION_COMPLETE_V5");
    std::string magic, extra;
    uint32_t cells = 0, polygons = 0;
    bam_navigation_ready = bool(navigation >> magic >> cells >> polygons) &&
        magic == "NSV_NAVIGATION_V5" && cells > 0 && cells <= 4096 &&
        polygons > 0 && polygons <= 1000000 && !(navigation >> extra);
    if (bam_navigation_ready)
      REXLOG_INFO("skate2-lw: prepared navigation cells={} polygons={} policy=water-pavement-crosswalks-v4", cells, polygons);
    else
      REXLOG_WARN("skate2-lw: classified navigation absent/incomplete; New San Van pedestrians disabled; reinstall New San Van");
  }
  skate2_navigation_ready = {bam_navigation_ready};
  skate2_actor_streams = {true};
  auto device = std::make_unique<rex::filesystem::HostPathDevice>("skate2support:", bam, true);
  if (!device->Initialize() || !vfs->RegisterDevice(std::move(device))) {
    REXLOG_ERROR("skate2: could not mount prepared map {}", bam.string());
    return;
  }
  constexpr auto path = "\\Device\\Harddisk0\\Partition1\\data\\content\\world\\stream\\BAM";
  if (!vfs->RegisterSymbolicLink(path, "skate2support:")) {
    REXLOG_ERROR("skate2: prepared map VFS alias could not be registered");
    return;
  }
  // OpenFile, not just ResolvePath: parent-first opens must select this
  // directory for the complete map, including the texture collection.
  for (const auto* name : map_files) {
    rex::filesystem::File* file = nullptr;
    rex::filesystem::FileAction action{};
    const auto status = vfs->OpenFile(nullptr, std::string(path) + "\\" + name,
        rex::filesystem::FileDisposition::kOpen, rex::filesystem::FileAccess::kGenericRead,
        false, true, &file, &action);
    const bool valid = status == 0 && file &&
        file->entry()->absolute_path() == std::string("skate2support:\\") + name &&
        file->entry()->size() == std::filesystem::file_size(bam / name);
    if (file) file->Destroy();
    if (!valid) {
      REXLOG_ERROR("skate2: prepared map file routing check failed: {}", name);
      return;
    }
  }
  if (REXCVAR_GET(skate3_skate2_texture_identity))
    bam_lighting_ids = std::move(lighting);
  REXLOG_INFO("skate2: prepared BAM directory enabled; files={} lighting IDs={}",
              bam.string(), bam_lighting_ids.size());
  if (REXCVAR_GET(skate3_skate2_original_proxy)) {
    const auto proxy = app_root / "mods" / "skate2" / "proxy-v1" /
        "data" / "content" / "world" / "stream" / "PROXY";
    std::ifstream catalog(proxy / "PROXY_Pres.xsm", std::ios::binary);
    std::array<char, 8> h{};
    if (catalog.read(h.data(), h.size()) && std::memcmp(h.data(), "CMAP\0\0\0\3", 8) == 0) {
      auto device = std::make_unique<rex::filesystem::HostPathDevice>("skate2proxy:", proxy, true);
      if (device->Initialize() && vfs->RegisterDevice(std::move(device))) {
        constexpr auto proxy_path = "\\Device\\Harddisk0\\Partition1\\data\\content\\world\\skate2_proxy\\PROXY";
        bam_proxy_ready = vfs->RegisterSymbolicLink(proxy_path, "skate2proxy:") &&
            vfs->ResolvePath(std::string(proxy_path) + "\\PROXY_Pres.xsm");
      }
    }
    REXLOG_INFO("skate2: original PROXY loose collection ready={}", bam_proxy_ready);
  }
  if (REXCVAR_GET(skate3_skate2_original_sky_water)) {
    // Skate 2 loads its skydome and ocean as fixed district models; Skate 3
    // loads one data-driven model pair per world (828A1460). A separate route
    // keeps native world/models paths untouched. Unique S2_ basenames matter:
    // the guest derives resource IDs from the basename (82CFF8B0), and native
    // miscload.big has a different DIST_Water.rx2.
    const auto models = app_root / "mods" / "skate2" / "sky-water-v1";
    bool ready = std::filesystem::is_regular_file(models / "SKY_WATER_COMPLETE_V1");
    for (const char* name : kSkyWaterFiles) {
      std::ifstream file(models / name, std::ios::binary);
      std::array<char, 8> h{};
      ready = ready && bool(file.read(h.data(), h.size())) &&
          std::memcmp(h.data(), "\x89RW4xb2\0", 8) == 0;
    }
    std::unordered_set<uint64_t> model_lighting;
    std::ifstream model_ids(models / "lighting_texture_ids.txt");
    ready = ready && skate3::world_loading::ReadBamLightingIds(model_ids, model_lighting);
    if (ready) {
      auto device = std::make_unique<rex::filesystem::HostPathDevice>("skate2models:", models, true);
      constexpr auto models_path = "\\Device\\Harddisk0\\Partition1\\data\\content\\world\\skate2_models";
      ready = device->Initialize() && vfs->RegisterDevice(std::move(device)) &&
          vfs->RegisterSymbolicLink(models_path, "skate2models:");
      for (const char* name : kSkyWaterFiles) {
        if (!ready) break;
        rex::filesystem::File* file = nullptr;
        rex::filesystem::FileAction action{};
        const auto status = vfs->OpenFile(nullptr, std::string(models_path) + "\\" + name,
            rex::filesystem::FileDisposition::kOpen, rex::filesystem::FileAccess::kGenericRead,
            false, true, &file, &action);
        ready = status == 0 && file &&
            file->entry()->absolute_path() == std::string("skate2models:\\") + name &&
            file->entry()->size() == std::filesystem::file_size(models / name);
        if (file) file->Destroy();
      }
    }
    // The hashed lighting pages (two with bit62 set) need the same exact-ID
    // binding bridge as BAM's own lighting exports.
    if (ready && REXCVAR_GET(skate3_skate2_texture_identity))
      bam_lighting_ids.insert(model_lighting.begin(), model_lighting.end());
    bam_models_ready = ready;
    bam_night_sky = ready && REXCVAR_GET(skate3_skate2_night);
    bam_skate3_sky = ready && !bam_night_sky && !REXCVAR_GET(skate3_skate2_sky);
    if (ready) {
      REXLOG_INFO("skate2: original skydome/ocean models ready; lighting IDs={}; sky={}",
                  bam_lighting_ids.size(),
                  bam_night_sky    ? "night (Sanitarium sky textures)"
                  : bam_skate3_sky ? "Skate 3 (sky textures)"
                                   : "Skate 2");
    } else {
      REXLOG_WARN("skate2: original skydome/ocean models absent/invalid at {}; run tools/build_skate2_sky_water.py; template world model retained",
                  models.string());
    }
  }
  // Skate 2's DLC maps (tools/build_skate2_dlc_maps.py) and the Training
  // Facility interior (tools/build_skate2_training_facility.py, round 393):
  // each world stream is mounted at data/content/world/stream/<Stream>, the
  // same layout as BAM, and runs in BAM's place for the New San Vanelona
  // entries (and the goals package's teleports) that name it.
  const auto mount_streams = [&](const std::filesystem::path& dlc, const char* marker, const char* device_name,
                                 const char* what, const char* tool) {
    if (!std::filesystem::is_regular_file(dlc / marker)) return;
    std::unordered_set<uint64_t> dlc_lighting;
    std::ifstream dlc_ids(dlc / "lighting_texture_ids.txt");
    auto device = std::make_unique<rex::filesystem::HostPathDevice>(device_name, dlc, true);
    if (skate3::world_loading::ReadBamLightingIds(dlc_ids, dlc_lighting) &&
        device->Initialize() && vfs->RegisterDevice(std::move(device))) {
      std::string mounted;
      for (const auto& entry : std::filesystem::directory_iterator(dlc)) {
        if (!entry.is_directory()) continue;
        const std::string stream = entry.path().filename().string();
        const std::string guest =
            "\\Device\\Harddisk0\\Partition1\\data\\content\\world\\stream\\" + stream;
        std::ifstream catalog(entry.path() / (stream + "_Pres.xsm"), std::ios::binary);
        std::array<char, 8> h{};
        if (stream.size() < 64 && StreamIndex(stream) < 0 && catalog.read(h.data(), h.size()) &&
            std::memcmp(h.data(), "CMAP\0\0\0\3", 8) == 0 &&
            vfs->RegisterSymbolicLink(guest, std::string(device_name) + "\\" + stream) &&
            vfs->ResolvePath(guest + "\\" + stream + "_Pres.xsm")) {
          skate2_streams.push_back(stream);
          const bool classic = stream == "DLC_School" || stream == "DLC_Community_Center" || stream == "DLC_Parkade";
          uint32_t cells = 0, polygons = 0, census = 0, roads = 0;
          std::string nav_magic, actor_magic, extra;
          std::ifstream nav(entry.path() / "NAVIGATION_COMPLETE_V5");
          std::ifstream actors(entry.path() / "LIVINGWORLD_COMPLETE_V9");
          const bool ready = classic && bool(nav >> nav_magic >> cells >> polygons) &&
              nav_magic == "NSV_NAVIGATION_V5" && cells > 0 && cells <= 4096 &&
              polygons > 0 && polygons <= 1000000 && !(nav >> extra) &&
              bool(actors >> actor_magic >> census >> roads) && actor_magic == "NSV_DLC_LIVINGWORLD_V9" &&
              census > 0 && census <= 4096 && roads > 0 && roads <= 4096 && !(actors >> extra);
          skate2_navigation_ready.push_back(ready);
          skate2_actor_streams.push_back(ready);
          if (classic)
            REXLOG_INFO("skate2-lw: DLC livingworld stream={} ready={} census_cells={} roads={} navigation_cells={} polygons={} policy=water-roadways-crosswalks-v4",
                        stream, ready, census, roads, cells, polygons);
          mounted += (mounted.empty() ? "" : ", ") + stream;
        } else {
          REXLOG_WARN("skate2: {} stream {} not mounted", what, stream);
        }
      }
      // Their hashed lighting pages need the same exact-ID binding bridge.
      if (REXCVAR_GET(skate3_skate2_texture_identity))
        bam_lighting_ids.insert(dlc_lighting.begin(), dlc_lighting.end());
      REXLOG_INFO("skate2: {} streams ready: {}", what, mounted);
    } else {
      REXLOG_WARN("skate2: {} streams at {} invalid; run {}", what, dlc.string(), tool);
    }
  };
  mount_streams(app_root / "mods" / "skate2" / "dlc-maps-v1", "DLC_MAPS_COMPLETE_V1", "skate2dlc:", "DLC map",
                "tools/build_skate2_dlc_maps.py");
  mount_streams(app_root / "mods" / "skate2" / "training-facility-v1", "TRAINING_FACILITY_COMPLETE_V1",
                "skate2tf:", "Training Facility", "tools/build_skate2_training_facility.py");
  // Skate 2's world audio maps (tools/build_skate2_audio.py), mounted at
  // data\audio\skate2. While New San Van or a DLC map loads, the audio world
  // takes them in place of the template district's maps (sub_828DCCF8).
  const auto audio = app_root / "mods" / "skate2" / "audio-v1";
  if (REXCVAR_GET(skate3_skate2_world_audio) && std::filesystem::is_directory(audio) &&
      !std::filesystem::is_regular_file(audio / "AUDIO_COMPLETE_V2")) {
    REXLOG_WARN("skate2-audio: {} is incomplete or older than this build; "
                "run tools/build_skate2_audio.py and tools/build_nsv_dlc.py", audio.string());
  }
  if (REXCVAR_GET(skate3_skate2_world_audio) &&
      std::filesystem::is_regular_file(audio / "AUDIO_COMPLETE_V2")) {
    constexpr std::string_view guest = "\\Device\\Harddisk0\\Partition1\\data\\audio\\skate2";
    auto device = std::make_unique<rex::filesystem::HostPathDevice>("skate2audio:", audio, true);
    if (device->Initialize() && vfs->RegisterDevice(std::move(device)) &&
        vfs->RegisterSymbolicLink(std::string(guest), "skate2audio:")) {
      std::ifstream list(audio / "worlds.txt");
      std::string line, ready;
      while (std::getline(list, line)) {
        std::istringstream fields(line.substr(0, line.find('#')));
        std::string stream, assignment;
        if (!(fields >> stream)) continue;
        std::array<std::string, kAudioRoles.size()> maps;
        bool valid = StreamIndex(stream) >= 0;
        while (valid && fields >> assignment) {
          const auto equals = assignment.find('=');
          const auto role = std::find(kAudioRoles.begin(), kAudioRoles.end(),
                                      std::string_view(assignment).substr(0, equals));
          const std::string map = equals == std::string::npos ? "" : assignment.substr(equals + 1);
          std::error_code ec;
          const auto size = std::filesystem::file_size(audio / map, ec);
          // A map is a u32 count and 72-byte records.
          valid = role != kAudioRoles.end() && !map.empty() && map.size() < 64 && !ec &&
                  size >= 4 && (size - 4) % 72 == 0 &&
                  vfs->ResolvePath(std::string(guest) + "\\" + map);
          if (valid) maps[role - kAudioRoles.begin()] = map;
        }
        if (valid && std::none_of(maps.begin(), maps.end(), [](const auto& m) { return m.empty(); })) {
          skate2_audio_maps[stream] = maps;
          ready += (ready.empty() ? "" : ", ") + stream;
        } else {
          REXLOG_WARN("skate2-audio: invalid line '{}'; run tools/build_skate2_audio.py", line);
        }
      }
      REXLOG_INFO("skate2-audio: Skate 2 world audio maps ready: {}", ready);
      if (REXCVAR_GET(skate3_skate2_painted_audio)) {
        InstallPaintedAudio(vfs, audio);
      }
    } else {
      REXLOG_WARN("skate2-audio: could not mount {}", audio.string());
    }
  }
  InstallOriginalLivingWorld(vfs, app_root / "mods" / "skate2" / "livingworld-v1");
  skate2_ready.store(true);
  ResumeCareerWhereSaved();
  REXLOG_INFO("skate2: prepared BAM files ready; press Ctrl+F7 during unpaused gameplay; files={}",
              bam.string());
}

uint64_t skate3::world_loading::RenderWorldIdentity() {
  return render_world_identity.load(std::memory_order_acquire);
}

uint32_t skate3::world_loading::NativeIndoorLightingMap(uint64_t world_identity) {
  const uint64_t paired = indoor_world_identity.load(std::memory_order_acquire);
  return (paired >> 3) == world_identity ? uint32_t(paired & 7) : 0;
}

bool skate3::world_loading::IsSkate2Gameplay() {
  return bam_gameplay.load() && skate2_loading.load();
}

// BAM uses the existing proxy lifecycle (828A12B8 / 828A1310 / 828A13B0).
// Only its startup paths differ. The original 828A1058 reads those paths from
// the template world's attributes; Danny Way has no proxy collection at all.
// Reproduce its no-archive startup branch with the normal path formatter and
// collection registrar, leaving load, activation, association and teardown to
// the guest. The pending target is consumed once, not inferred from a stale
// gameplay flag while transitioning back to another map.
extern "C" REX_FUNC(sub_828A1058) {
  const uint64_t target = bam_proxy_target_world.load();
  if (!bam_proxy_ready || !target || target != ctx.r4.u64) {
    __imp__sub_828A1058(ctx, base);
    return;
  }
  const uint32_t object = ctx.r3.u32;
  uint32_t owner = 0, manager = 0, collection_manager = 0, state = 0, archive = 0;
  if (!GuestU32(base, 0x830CEB84, owner) ||
      !GuestU32(base, owner + 61020, manager) ||
      !GuestU32(base, manager + 16, collection_manager) || collection_manager < 0x10000 ||
      !GuestU32(base, manager + 40, state) || state != 8 ||
      !GuestU32(base, object + 1044, archive) || archive != 0 ||
      GuestString(base, manager + 576) != "proxy" || ctx.r1.u32 < 0x10000) {
    bam_proxy_target_world.store(0);
    REXLOG_ERROR("skate2-proxy: startup layout/lifecycle check failed; retaining native startup; manager={:08X} state={} archive={:08X}", manager, state, archive);
    __imp__sub_828A1058(ctx, base);
    return;
  }
  bam_proxy_target_world.store(0);
  REX_STORE_U64(object + 8, target);
  base[object + 16] = 0;  // No BIG mount: VFS provides the verified loose files.
  constexpr char parent[] = "data/content/world/skate2_proxy";
  constexpr char folder[] = "PROXY";
  std::memcpy(base + object + 272, parent, sizeof(parent));
  std::memcpy(base + object + 528, folder, sizeof(folder));
  std::memcpy(base + object + 784, parent, sizeof(parent));
  auto call = ctx;
  const uint32_t frame = (ctx.r1.u32 - 256) & ~15u;
  REX_STORE_U32(frame, ctx.r1.u32);
  call.r1.u64 = frame;
  call.r3.u64 = 0;  // Pres, as in the original startup branch.
  call.r4.u64 = object + 784;
  call.r5.u64 = object + 528;
  call.r6.u64 = manager + 64;
  call.r7.u64 = manager + 320;
  sub_828D8240(call, base);
  call.r3.u64 = frame + 128;
  call.r4.u64 = collection_manager;
  call.r5.u64 = manager + 64;
  call.r6.u64 = manager + 320;
  call.r7.u64 = 0;
  sub_82C97620(call, base);
  const uint64_t registration = REX_LOAD_U64(frame + 128);
  REX_STORE_U64(manager + 32, registration);
  REX_STORE_U32(manager + 40, 0);
  base[object + 1040] = 0;
  bam_proxy_manager.store(manager);
  REXLOG_INFO("skate2-proxy: registered original collection manager={:08X} id={:016X} folder='{}' catalog='{}' suffix='{}'",
      manager, registration, GuestString(base, manager + 64),
      GuestString(base, manager + 320), GuestString(base, manager + 576));
}

// World model component (vtable slots 82315A20..): Start 828A1460 reads three
// world attributes into +16 root ("data/content"), +272 model and +528 texture
// pack names, then queues "<root>/<name>.rx2" for each; OnStarted 828A1830 adds
// the loaded pair to the world (82C9CAB8), Stop 828A18B8 removes it (82C9CB50)
// and Release 828A1940 drops both requests. Every step re-hashes the stored
// names, so substituting them during Start keeps the whole lifecycle coherent.
// New San Van inherits the template world's pair (Danny Way: its sky, trees,
// mountains and mist). Skate 2 instead loads two fixed district models, the
// skydome and the ocean: the real component carries the skydome, and a second
// instance of the same guest code, on a transient guest-stack object holding
// only these fields, carries the ocean through the mirrored lifecycle.
// Skate 3's sky (skate3_skate2_sky=false) and the night sky
// (skate3_skate2_night) add nothing here: the native renderer draws this
// Skate 2 dome with their textures (PrepareSky below).
namespace {
struct ModelNames {
  uint32_t object;
  const char* model;
  const char* textures;
  unsigned written;
};
thread_local ModelNames* model_names = nullptr;
constexpr ModelNames kSkybox{0, "world/skate2_models/S2_DIST_skybox",
                             "world/skate2_models/S2_DIST_skybox_Textures", 0};
constexpr ModelNames kOcean{0, "world/skate2_models/S2_DIST_Water",
                            "world/skate2_models/S2_DIST_Water_Textures", 0};
constexpr uint32_t kModelManagerOwner = 0x830CEB84;  // 828A1460's r31/r29 source
constexpr uint32_t kShadowBytes = 800;               // fields end at +528+256

// Resource IDs: textures before models, as 828A1460 queues them.
struct SkyWaterState {
  uint32_t object = 0;
  uint64_t world = 0;
  std::array<uint64_t, 4> ids{};  // sky textures, sky model, ocean textures, ocean model
  std::array<bool, 4> added{};
  bool pending = false;
  std::chrono::steady_clock::time_point since{};
};
std::mutex sky_water_mutex;
SkyWaterState sky_water;
constexpr std::array<const char*, 4> kSkyWaterRoles = {
    "sky-textures", "sky-model", "ocean-textures", "ocean-model"};

// A guest call frame below the current stack pointer: [frame, frame+32) is
// the callee's linkage area, the shadow object follows it.
struct GuestScratch {
  uint32_t frame, shadow;
};
GuestScratch MakeScratch(uint8_t* base, uint32_t sp) {
  const uint32_t shadow = (sp - kShadowBytes - 64) & ~15u;
  const uint32_t frame = (shadow - 64) & ~15u;
  REX_STORE_U32(frame, sp);
  return {frame, shadow};
}

void WriteShadow(uint8_t* base, uint32_t shadow, uint32_t real, uint64_t world) {
  std::memset(base + shadow, 0, kShadowBytes);
  std::memcpy(base + shadow, base + real, 4);  // vtable word, for completeness
  REX_STORE_U64(shadow + 8, world);
  std::memcpy(base + shadow + 16, base + real + 16, 256);  // same root
  std::memcpy(base + shadow + 272, kOcean.model, std::strlen(kOcean.model) + 1);
  std::memcpy(base + shadow + 528, kOcean.textures, std::strlen(kOcean.textures) + 1);
}

uint64_t ModelId(PPCContext& ctx, uint8_t* base, uint32_t frame, uint32_t out, uint32_t name) {
  auto call = ctx;
  call.r1.u64 = frame;
  call.r3.u64 = out;
  call.r4.u64 = name;
  sub_82CFF8B0(call, base);
  return REX_LOAD_U64(out);
}

bool ModelLoaded(PPCContext& ctx, uint8_t* base, uint32_t frame, uint32_t manager, uint64_t id) {
  auto call = ctx;
  call.r1.u64 = frame;
  call.r3.u64 = manager;
  call.r4.u64 = id;
  sub_82CFD4C8(call, base);
  return call.r3.u32 != 0;
}

bool SkyWaterMirror(uint32_t object) {
  std::lock_guard lock(sky_water_mutex);
  return object != 0 && object == sky_water.object;
}
}  // namespace

// Only overrides while a Start above has published names for this thread;
// otherwise a plain pass-through of the leaf string copy.
extern "C" REX_FUNC(sub_82AE95C0) {
  ModelNames* names = model_names;
  const uint32_t destination = ctx.r3.u32;
  const uint32_t limit = ctx.r5.u32;
  __imp__sub_82AE95C0(ctx, base);
  if (!names || limit < 256) return;
  const char* value = destination == names->object + 272 ? names->model :
      destination == names->object + 528 ? names->textures : nullptr;
  if (!value) return;
  std::memcpy(base + destination, value, std::strlen(value) + 1);
  ++names->written;
}

// A world's DMO bank load (vtable 0x82315AC0 +8; r4 = world key, kept at +8): on a Skate 2 map, the package's
// world record's banks (nsv_dmo_world) in place of the template district's.
extern "C" REX_FUNC(sub_828A0AC8) {
  const uint64_t target = dmo_target_world.load();
  if (target && nsv_dmo_world) {
    if (ctx.r4.u64 == target) {
      dmo_target_world.store(0);
      REXLOG_INFO("skate2-dmo: world {:016X} loads the movable-object banks of {} ({:016X})", target,
                  nsv_dmo_world_name, nsv_dmo_world);
      ctx.r4.u64 = nsv_dmo_world;
    } else {
      REXLOG_WARN("skate2-dmo: bank load for world {:016X} while {:016X} is armed; left as is", ctx.r4.u64, target);
    }
  }
  __imp__sub_828A0AC8(ctx, base);
}

extern "C" REX_FUNC(sub_828A1460) {
  const uint32_t object = ctx.r3.u32;
  const uint64_t world = ctx.r4.u64;
  const uint64_t target = bam_model_target_world.load();
  if (!bam_models_ready || !target || target != world) {
    {
      std::lock_guard lock(sky_water_mutex);
      if (sky_water.object == object) {
        // Restarted for another world without Release: stop mirroring.
        REXLOG_WARN("skate2-sky-water: component {:08X} restarted for {:016X}; ocean instance detached",
                    object, world);
        sky_water = {};
      }
    }
    __imp__sub_828A1460(ctx, base);
    return;
  }
  bam_model_target_world.store(0);
  const uint32_t sp = ctx.r1.u32;
  if (sp < 0x10000 || object < 0x10000) {
    REXLOG_ERROR("skate2-sky-water: invalid component/stack; template model retained");
    __imp__sub_828A1460(ctx, base);
    return;
  }
  ModelNames sky = kSkybox;
  sky.object = object;
  model_names = &sky;
  __imp__sub_828A1460(ctx, base);
  model_names = nullptr;
  const auto root = GuestString(base, object + 16);
  const bool sky_ok = sky.written == 2 && GuestString(base, object + 272) == kSkybox.model &&
      GuestString(base, object + 528) == kSkybox.textures;
  REXLOG_INFO("skate2-sky-water: start component={:08X} world={:016X} root='{}' skybox={} model='{}' textures='{}'",
              object, world, root, sky_ok, GuestString(base, object + 272), GuestString(base, object + 528));
  if (!sky_ok) {
    // The template lacks the attribute(s): no names were copied, so nothing
    // was substituted. Leave the original result alone; no ocean mirror.
    REXLOG_ERROR("skate2-sky-water: template world model attributes absent; original S2 sky/ocean not loaded");
    return;
  }
  // Ocean: the same guest Start on a transient object whose names are
  // copied the same way, so its requests use the retail queue arguments.
  const auto scratch = MakeScratch(base, sp);
  WriteShadow(base, scratch.shadow, object, world);
  ModelNames ocean = kOcean;
  ocean.object = scratch.shadow;
  auto call = ctx;
  call.r1.u64 = scratch.frame;
  call.r3.u64 = scratch.shadow;
  call.r4.u64 = world;
  model_names = &ocean;
  __imp__sub_828A1460(call, base);
  model_names = nullptr;
  const bool ocean_ok = ocean.written == 2 &&
      GuestString(base, scratch.shadow + 272) == kOcean.model &&
      GuestString(base, scratch.shadow + 528) == kOcean.textures;
  SkyWaterState state;
  state.object = object;
  state.world = world;
  const uint32_t out = scratch.shadow + kShadowBytes - 16;
  state.ids[0] = ModelId(ctx, base, scratch.frame, out, object + 528);
  state.ids[1] = ModelId(ctx, base, scratch.frame, out, object + 272);
  state.ids[2] = ModelId(ctx, base, scratch.frame, out, scratch.shadow + 528);
  state.ids[3] = ModelId(ctx, base, scratch.frame, out, scratch.shadow + 272);
  REXLOG_INFO("skate2-sky-water: ocean instance queued={} ids sky=({:016X},{:016X}) ocean=({:016X},{:016X})",
              ocean_ok, state.ids[0], state.ids[1], state.ids[2], state.ids[3]);
  if (!ocean_ok) return;
  std::lock_guard lock(sky_water_mutex);
  sky_water = state;
}

// OnStarted: the guest adds only resources that are already resident. Record
// what it (and the mirror) added; anything still loading is added once
// resident by PollSkyWater instead of being silently skipped.
extern "C" REX_FUNC(sub_828A1830) {
  const uint32_t object = ctx.r3.u32;
  const uint32_t sp = ctx.r1.u32;
  const auto saved = ctx;
  __imp__sub_828A1830(ctx, base);
  if (!SkyWaterMirror(object)) return;
  const auto scratch = MakeScratch(base, sp);
  uint64_t world;
  std::array<uint64_t, 4> ids;
  {
    std::lock_guard lock(sky_water_mutex);
    world = sky_water.world;
    ids = sky_water.ids;
  }
  WriteShadow(base, scratch.shadow, object, world);
  auto call = saved;
  call.r1.u64 = scratch.frame;
  call.r3.u64 = scratch.shadow;
  __imp__sub_828A1830(call, base);
  uint32_t manager = 0;
  std::array<bool, 4> loaded{};
  if (GuestU32(base, kModelManagerOwner, manager) && manager >= 0x10000)
    for (size_t i = 0; i < ids.size(); ++i)
      loaded[i] = ModelLoaded(call, base, scratch.frame, manager, ids[i]);
  std::lock_guard lock(sky_water_mutex);
  if (sky_water.object != object) return;
  sky_water.added = loaded;
  sky_water.pending = !(loaded[0] && loaded[1] && loaded[2] && loaded[3]);
  sky_water.since = std::chrono::steady_clock::now();
  REXLOG_INFO("skate2-sky-water: started component={:08X} resident sky=({},{}) ocean=({},{}) pending={}",
              object, loaded[0], loaded[1], loaded[2], loaded[3], sky_water.pending);
}

// Stop removes whatever is resident, for the real pair and the ocean pair.
extern "C" REX_FUNC(sub_828A18B8) {
  const uint32_t object = ctx.r3.u32;
  const uint32_t sp = ctx.r1.u32;
  const auto saved = ctx;
  __imp__sub_828A18B8(ctx, base);
  if (!SkyWaterMirror(object)) return;
  const auto scratch = MakeScratch(base, sp);
  uint64_t world;
  {
    std::lock_guard lock(sky_water_mutex);
    world = sky_water.world;
    sky_water.pending = false;
    sky_water.added = {};
  }
  WriteShadow(base, scratch.shadow, object, world);
  auto call = saved;
  call.r1.u64 = scratch.frame;
  call.r3.u64 = scratch.shadow;
  __imp__sub_828A18B8(call, base);
  REXLOG_INFO("skate2-sky-water: stopped component={:08X} next_world={:016X}", object, saved.r4.u64);
}

extern "C" REX_FUNC(sub_828A1940) {
  const uint32_t object = ctx.r3.u32;
  const uint32_t sp = ctx.r1.u32;
  const auto saved = ctx;
  __imp__sub_828A1940(ctx, base);
  if (!SkyWaterMirror(object)) return;
  const auto scratch = MakeScratch(base, sp);
  uint64_t world;
  {
    std::lock_guard lock(sky_water_mutex);
    world = sky_water.world;
    sky_water = {};
  }
  WriteShadow(base, scratch.shadow, object, world);
  auto call = saved;
  call.r1.u64 = scratch.frame;
  call.r3.u64 = scratch.shadow;
  __imp__sub_828A1940(call, base);
  REXLOG_INFO("skate2-sky-water: released component={:08X}", object);
}

namespace {
// Gameplay-thread follow-up for resources that became resident after
// OnStarted. Bounded: gives up (logged) after two minutes.
void PollSkyWater(PPCContext& ctx, uint8_t* base) {
  std::array<uint64_t, 4> ids;
  std::array<bool, 4> added;
  uint32_t object;
  {
    std::lock_guard lock(sky_water_mutex);
    if (!sky_water.pending) return;
    if (std::chrono::steady_clock::now() - sky_water.since > std::chrono::minutes(2)) {
      sky_water.pending = false;
      REXLOG_WARN("skate2-sky-water: resources still not resident after 2 min sky=({},{}) ocean=({},{})",
                  sky_water.added[0], sky_water.added[1], sky_water.added[2], sky_water.added[3]);
      return;
    }
    ids = sky_water.ids;
    added = sky_water.added;
    object = sky_water.object;
  }
  uint32_t manager = 0;
  if (ctx.r1.u32 < 0x11000 || !GuestU32(base, kModelManagerOwner, manager) || manager < 0x10000) return;
  const uint32_t frame = (ctx.r1.u32 - 256) & ~15u;
  REX_STORE_U32(frame, ctx.r1.u32);
  for (size_t i = 0; i < ids.size(); ++i) {
    if (added[i] || !ModelLoaded(ctx, base, frame, manager, ids[i])) continue;
    {
      std::lock_guard lock(sky_water_mutex);
      if (sky_water.object != object || !sky_water.pending || sky_water.added[i]) return;
      sky_water.added[i] = true;
    }
    auto call = ctx;
    call.r1.u64 = frame;
    call.r3.u64 = manager;
    call.r4.u64 = ids[i];
    sub_82C9CAB8(call, base);  // the add OnStarted would have issued
    REXLOG_INFO("skate2-sky-water: late add {} id={:016X}", kSkyWaterRoles[i], ids[i]);
  }
  std::lock_guard lock(sky_water_mutex);
  if (sky_water.object == object)
    sky_water.pending = !(sky_water.added[0] && sky_water.added[1] &&
                          sky_water.added[2] && sky_water.added[3]);
}
}  // namespace

extern "C" REX_FUNC(sub_8247E520) {
  const uint32_t manager = ctx.r3.u32;
  const bool trace = manager == bam_proxy_manager.load() && REXCVAR_GET(skate3_world_load_probe);
  uint32_t before = 0;
  if (trace) GuestU32(base, manager + 40, before);
  __imp__sub_8247E520(ctx, base);
  if (trace) {
    uint32_t after = 0, total = 0, loaded = 0, activated = 0;
    GuestU32(base, manager + 40, after);
    if (before != after) {
      GuestU32(base, manager + 48, total);
      GuestU32(base, manager + 44, loaded);
      GuestU32(base, manager + 52, activated);
      REXLOG_INFO("skate2-proxy: state {} -> {} collections={} loaded={} activation_counter={}",
          before, after, total, loaded, activated);
    }
  }
}

// Read back the guest association, so a successful proxy load cannot be
// mistaken for successful detail/proxy switching. Sparse diagnostics only.
extern "C" REX_FUNC(sub_8247EF40) {
  const uint32_t manager = ctx.r3.u32;
  const uint64_t detail = ctx.r4.u64;
  const int32_t x = ctx.r5.s32, z = ctx.r6.s32;
  const bool trace = manager == bam_proxy_manager.load() && skate2_loading.load() &&
      REXCVAR_GET(skate3_world_load_probe);
  __imp__sub_8247EF40(ctx, base);
  if (!trace) return;
  static std::atomic<uint32_t> checked{0}, matched{0};
  auto call = ctx;
  const uint32_t frame = (ctx.r1.u32 - 128) & ~15u;
  REX_STORE_U32(frame, ctx.r1.u32);
  call.r1.u64 = frame;
  call.r3.u64 = frame + 80;
  call.r4.u64 = manager;
  call.r5.u64 = detail;
  sub_8247F158(call, base);
  const uint64_t proxy = REX_LOAD_U64(frame + 80);
  // Compare against the same invalid GUID constant as 8247F158.
  const uint64_t invalid = REX_LOAD_U64(0x830BBDD0);
  const auto n = ++checked;
  if (proxy != invalid) ++matched;
  if (n <= 8 || (n & (n - 1)) == 0)
    REXLOG_INFO("skate2-proxy: association checked={} matched={} cell=({},{}) detail={:016X} proxy={:016X}",
        n, matched.load(), x, z, detail, proxy);
}

// Do not gate on gameplay: initial bindings occur on the loading screen,
// and removal notifications can outlive the transition away from BAM.
extern "C" REX_FUNC(sub_8280AC58) {
  const auto source = ctx.r4.u64;
  const bool enabled = REXCVAR_GET(skate3_skate2_enabled) &&
      REXCVAR_GET(skate3_skate2_texture_identity);
  const bool lighting = bam_lighting_ids.contains(source);
  const bool changed = skate3::world_loading::TranslateBamTextureBind(
      enabled, uint32_t(ctx.lr), ctx.r4.u64, ctx.r30.u64, lighting);
  const auto target = ctx.r4.u64;
  // r30 is the caller's saved identity, used immediately after this call
  // to choose the low-detail slot. Translating only r4 would select the
  // right record but incorrectly overwrite its high-detail slot.
  __imp__sub_8280AC58(ctx, base);
  if (changed && REXCVAR_GET(skate3_world_load_probe)) {
    static std::array<std::atomic<uint32_t>, 2> count{};
    const auto n = ++count[lighting ? 1 : 0];
    if (n <= 16 || (n & (n - 1)) == 0)
      REXLOG_INFO("world-texture-identity: bind count={} source={:016X} target={:016X} record={:08X} lighting={}",
                  n, source, target, ctx.r3.u32, lighting);
  }
}

extern "C" REX_FUNC(sub_8280AAF0) {
  const auto source = ctx.r5.u64;
  // Texture removal (8279F188's type-0 record: r4 = the unloaded texture
  // object, r5 = its asset ID before translation): the native registry
  // forgets the object, so a channel the game has not bound yet never
  // resolves to freed memory that a later texture reuses. Only while a
  // Skate 2 world is active; Skate 3 maps keep the registry as it was.
  if (uint32_t(ctx.lr) == 0x8279F2D8 && skate2_loading.load()) {
    skate3::native_scene::OnUnregisterTexture(source, ctx.r4.u32);
  }
  const bool enabled = REXCVAR_GET(skate3_skate2_enabled) &&
      REXCVAR_GET(skate3_skate2_texture_identity);
  const bool changed = skate3::world_loading::TranslateBamTextureUnbind(
      enabled, uint32_t(ctx.lr), ctx.r5.u64, bam_lighting_ids.contains(source));
  {
    skate3::world_loading::TextureLookupResetScope invalidate_index(ctx.r3.u32 + 272);
    __imp__sub_8280AAF0(ctx, base);
  }
  if (changed && REXCVAR_GET(skate3_world_load_probe)) {
    static std::atomic<uint32_t> count{0};
    const auto n = ++count;
    if (n <= 16 || (n & (n - 1)) == 0)
      REXLOG_INFO("world-texture-identity: unbind count={} source={:016X}", n, source);
  }
}

void skate3::world_loading::RequestLoad() {
  if (!skate2_ready.load()) {
    REXLOG_WARN("skate2: shortcut unavailable; prepared BAM files not ready");
    return;
  }
  if (skate2_loading.load() || template_world.load()) {
    REXLOG_WARN("skate2: BAM already active/loading; choose a normal location first");
    return;
  }
  load_requested.store(true);
  REXLOG_INFO("skate2: Ctrl+F7 queued normal gameplay teleport");
}

namespace {
void ArmTemplate(uint64_t world) {
  template_world.store(world);
  lw_load_group_pending.store(lw_assets_ready && world && LivingWorldStream(requested_stream.load()));
  lw_template_group_key.store(world);
  lw_load_group_loaded.store(false);
  // Skate 2's distant city proxies surround BAM only, not the DLC maps.
  bam_proxy_target_world.store(bam_proxy_ready && world && requested_stream.load() == 0 ? world : 0);
  bam_model_target_world.store(bam_models_ready && world ? world : 0);
  dmo_target_world.store(nsv_dmo_world && world ? world : 0);
  template_deadline.store(world ? (std::chrono::steady_clock::now() + std::chrono::seconds(60))
                                      .time_since_epoch().count() : 0);
}

// New San Van career saves (skate3_nsv_career_saves). A career saved in New
// San Van keeps New San Van's coordinates under the template district's world
// key (the void of 22 Oct when it loaded into Skate 3's Downtown). The game
// boots straight into the career's world (log 361: the first world load is
// the saved district), so when the latest career save was made in New San Van
// or a Skate 2 DLC map, that district is armed as the template at startup and
// its first load becomes the saved stream again: the skater starts where the
// save left them. Every career save request (sub_82522BB8 kind 0: the six
// autosave triggers) records where it was made; once SKATER.P is rewritten the
// resume note mods/skate2/nsv_resume.txt is written (New San Van) or removed
// (Skate 3). The note names the save file, its size and write time, so a save
// replaced outside the game (another profile, an older backup) never resumes.
struct PendingCareerSave {
  bool active = false, nsv = false;
  uint64_t world = 0;
  std::string stream;
  std::filesystem::file_time_type requested{};
  std::chrono::steady_clock::time_point deadline{}, next_check{};
  std::filesystem::path seen;               // rewritten save, waiting for it to stop changing
  std::filesystem::file_time_type seen_written{};
  uintmax_t seen_size = 0;
};
std::mutex career_save_mutex;
PendingCareerSave pending_career_save;  // guarded by career_save_mutex
std::atomic<bool> resume_armed{false};

std::vector<std::filesystem::path> CareerSaveFiles() {
  std::vector<std::filesystem::path> out;
  std::error_code ec;
  for (const auto& profile : std::filesystem::directory_iterator(career_save_root, ec)) {
    const auto file = profile.path() / "454108E6" / "00000001" / "ALIAS_SKATER" / "SKATER.P";
    if (std::filesystem::is_regular_file(file, ec)) out.push_back(file);
  }
  return out;
}

int64_t FileTicks(const std::filesystem::file_time_type& t) {
  return int64_t(t.time_since_epoch().count());
}

void NoteCareerSaveRequest(uint8_t* base) {
  if (!REXCVAR_GET(skate3_nsv_career_saves) || nsv_resume_note.empty()) return;
  std::lock_guard lock(career_save_mutex);
  PendingCareerSave& p = pending_career_save;
  p.active = true;
  p.nsv = skate2_loading.load();
  p.world = WorldField(base, 48);
  const int stream = loaded_stream.load();
  p.stream = p.nsv && stream >= 0 && stream < int(skate2_streams.size()) ? skate2_streams[stream] : std::string();
  p.requested = std::filesystem::file_time_type::clock::now();
  p.deadline = std::chrono::steady_clock::now() + std::chrono::seconds(60);
  p.next_check = std::chrono::steady_clock::now() + std::chrono::milliseconds(500);
  p.seen.clear();
  REXLOG_INFO("nsv-autosave: career save requested in {} (world {:016X}{})",
              p.nsv ? "New San Van" : "a Skate 3 map", p.world, p.nsv ? ", stream " + p.stream : std::string());
}

// Gameplay frames: once the requested save has rewritten SKATER.P, write or
// remove the resume note.
void PollCareerSave() {
  std::lock_guard lock(career_save_mutex);
  PendingCareerSave& p = pending_career_save;
  if (!p.active) return;
  const auto now = std::chrono::steady_clock::now();
  if (now < p.next_check) return;
  p.next_check = now + std::chrono::milliseconds(500);
  std::error_code ec;
  for (const auto& file : CareerSaveFiles()) {
    const auto written = std::filesystem::last_write_time(file, ec);
    if (ec || written < p.requested) continue;
    const auto size = std::filesystem::file_size(file, ec);
    if (ec) continue;
    // Settled: the same write time and size on two checks 500 ms apart.
    if (file != p.seen || written != p.seen_written || size != p.seen_size) {
      p.seen = file;
      p.seen_written = written;
      p.seen_size = size;
      return;
    }
    p.active = false;
    p.seen.clear();
    if (p.nsv && IsCityDistrict(p.world) && !p.stream.empty()) {
      std::ofstream note(nsv_resume_note, std::ios::binary | std::ios::trunc);
      note << "NSV_RESUME_V1\n"
           << "save " << rex::path_to_utf8(file) << "\n"
           << "size " << size << "\n"
           << "written " << FileTicks(written) << "\n"
           << fmt::format("world {:016X}\n", p.world) << "stream " << p.stream << "\n";
      REXLOG_INFO("nsv-autosave: career saved in New San Van ({}); the next launch starts there", p.stream);
    } else {
      std::filesystem::remove(nsv_resume_note, ec);
      REXLOG_INFO("nsv-autosave: career saved{}", p.nsv ? " (New San Van, no resume: unexpected world)" : "");
    }
    return;
  }
  if (now > p.deadline) {
    p.active = false;
    REXLOG_INFO("nsv-autosave: no career save file changed within 60 s of the request");
  }
}
}  // namespace

// Startup, after the Skate 2 streams are ready: a valid resume note arms its
// district for the career's first world load.
void ResumeCareerWhereSaved() {
  if (!REXCVAR_GET(skate3_nsv_career_saves) || nsv_resume_note.empty()) return;
  std::ifstream in(nsv_resume_note, std::ios::binary);
  if (!in) return;
  std::string line, save, stream;
  uint64_t size = 0, world = 0;
  int64_t written = 0;
  bool version = false;
  while (std::getline(in, line)) {
    std::istringstream fields(line);
    std::string key;
    fields >> key;
    if (key == "NSV_RESUME_V1") version = true;
    else if (key == "save") save = line.substr(5);
    else if (key == "size") fields >> size;
    else if (key == "written") fields >> written;
    else if (key == "world") fields >> std::hex >> world;
    else if (key == "stream") fields >> stream;
  }
  std::error_code ec;
  const std::filesystem::path file = rex::to_path(save);
  // Write times compare within 2 s (the note is written once the file stopped
  // changing; filesystems round times).
  const int64_t two_seconds = int64_t(std::chrono::duration_cast<std::filesystem::file_time_type::duration>(
                                          std::chrono::seconds(2)).count());
  const bool same = version && !save.empty() && std::filesystem::is_regular_file(file, ec) &&
                    std::filesystem::file_size(file, ec) == size &&
                    std::llabs(FileTicks(std::filesystem::last_write_time(file, ec)) - written) <= two_seconds;
  const int stream_index = StreamIndex(stream);
  if (!same || stream_index < 0 || !IsCityDistrict(world)) {
    REXLOG_INFO("nsv-autosave: resume note ignored ({})",
                !same ? "the career save changed since" : "unknown stream or world");
    return;
  }
  requested_stream.store(stream_index);
  ArmTemplate(world);
  resume_armed.store(true);
  REXLOG_INFO("nsv-autosave: the career was last saved in New San Van ({}); its first load (world {:016X}) "
              "starts there", stream, world);
}

// Career save requests: r4 = kind (0 = the career profile).
extern "C" REX_FUNC(sub_82522BB8) {
  if (ctx.r4.u32 == 0) NoteCareerSaveRequest(base);
  __imp__sub_82522BB8(ctx, base);
}

// Locations-menu pick of a New San Van spot (skate3_nsv_menu.cpp). Chooses the
// world key the retail teleport step runs with: inside New San Van (+40 ==
// +48) on the same Skate 2 stream, the loaded key, which makes it an in-world
// teleport; otherwise a city district armed as BAM template with +40
// invalidated, which makes it the event3 reload that the template hook turns
// into the spot's stream (BAM or a DLC map).
bool skate3::world_loading::ArmMenuSpawn(uint8_t* base, const std::string& label,
                                         const std::string& stream, uint64_t& world_key) {
  if (!skate2_ready.load()) {
    REXLOG_WARN("skate2: New San Van spot '{}' unavailable; prepared BAM files not ready", label);
    return false;
  }
  const int stream_index = StreamIndex(stream);
  if (stream_index < 0) {
    REXLOG_WARN("skate2: '{}' needs world stream {}; run the New San Van setup (tools/build_skate2_dlc_maps.py, "
                "tools/build_skate2_training_facility.py)",
                label, stream);
    return false;
  }
  if (template_world.load()) {
    REXLOG_WARN("skate2: New San Van load already in progress; ignoring '{}'", label);
    return false;
  }
  const uint64_t loaded = WorldField(base, 40), current = WorldField(base, 48);
  if (skate2_loading.load() && loaded == current && IsCityDistrict(loaded) &&
      loaded_stream.load() == stream_index) {
    world_key = loaded;
    REXLOG_INFO("skate2: Locations menu relocation to '{}' inside {}", label, stream);
    return true;
  }
  requested_stream.store(stream_index);
  // Always Downtown's template (user, log 424: the career save loaded Skate 3's Downtown, a void). New San
  // Van used to inherit the district it was entered from; entered from University it ran under
  // University's world key while every package goal, teleport and the game's own career save name
  // Downtown's (the goals' WORLD_KEY): log 422's void at Monster Open, log 423's University goal hulls
  // falling over New San Van, and log 424's resume refused (note University, save Downtown). One template
  // on every entry path keeps those keys in agreement; the load is a full reload either way (+40 invalid).
  world_key = kDowntownWorld;
  uint64_t raw_loaded, raw_world;
  std::memcpy(&raw_loaded, base + kWorldState + 40, 8);
  std::memcpy(&raw_world, base + kWorldState + 48, 8);
  menu_previous_loaded.store(raw_loaded);
  menu_previous_world.store(raw_world);
  const uint64_t invalid = ~uint64_t(0);
  std::memcpy(base + kWorldState + 40, &invalid, 8);
  ArmTemplate(world_key);
  HoldCareerAutosave(base, false);
  REXLOG_INFO("skate2: Locations menu load of '{}' stream={} template={:016X} (world was {:016X})",
              label, stream, world_key, current);
  return true;
}

// ---- Game memory pools (round 369) ----
// Slappy's Deathrace crash (log 452, dump skate3.exe.9420.dmp): the 7th deathrace started in a row came
// back from a pool allocation with nothing and the game's arena load (sub_82CFF000) copied the mission
// file into guest address 0 on the rwfilesys thread. The dump holds no guest memory, so the log has to
// name the pool. The game's tables: pools at 0x82FDF420 (20-byte rows {name, id, kind, ?, size}, 25 of
// them; ChallengeHeap is only 3 MiB), memory categories at 0x82FDF618 (28-byte rows {name, budget, ?,
// main pool id, physical pool id, ...}, 77 of them: 'Challenge' -> ChallengeHeap). At runtime the
// categories route through manager+49588 + category*108: +0 the primary route, +4 the fallback, each
// route's first word the allocator; general heaps (vtable 0x823177E4, log049) keep capacity +12, used +16
// and peak +20.
namespace {
constexpr uint32_t kPoolTable = 0x82FDF420, kPoolRows = 25;
constexpr uint32_t kCategoryTable = 0x82FDF618, kCategoryRows = 77;
constexpr uint32_t kGeneralHeapVtable = 0x823177E4;

uint32_t PoolWord(uint8_t* base, uint32_t object, uint32_t offset) {
  uint32_t value = 0;
  if (object >= 0x10000 && object <= 0xfffe0000) GuestU32(base, object + offset, value);
  return value;
}

struct PoolMargin {
  uint32_t allocator = 0, capacity = 0, used = 0, peak = 0;
  std::string name;
};

// Every general heap the categories route to, named from the pool table (by the category's main pool id
// for primary routes, else by a unique capacity match).
std::vector<PoolMargin> ReadPoolMargins(uint8_t* base) {
  std::vector<PoolMargin> out;
  const uint32_t manager = PoolWord(base, PoolWord(base, 0x830CFEEC, 0), 4);
  const uint32_t entries = PoolWord(base, manager, 49588);
  if (entries < 0x10000 || entries > 0xfffd0000) return out;
  const auto pool_name = [&](uint32_t id) {
    return id < kPoolRows ? GuestString(base, PoolWord(base, kPoolTable + id * 20, 0)) : std::string();
  };
  for (uint32_t c = 0; c < kCategoryRows; ++c) {
    for (const uint32_t route_offset : {0u, 4u}) {
      const uint32_t allocator = PoolWord(base, PoolWord(base, entries + c * 108, route_offset), 0);
      if (allocator < 0x10000 || PoolWord(base, allocator, 0) != kGeneralHeapVtable) continue;
      if (std::any_of(out.begin(), out.end(), [&](const PoolMargin& m) { return m.allocator == allocator; })) {
        continue;
      }
      PoolMargin m;
      m.allocator = allocator;
      m.capacity = PoolWord(base, allocator, 12);
      m.used = PoolWord(base, allocator, 16);
      m.peak = PoolWord(base, allocator, 20);
      if (route_offset == 0) m.name = pool_name(PoolWord(base, kCategoryTable + c * 28, 12));
      if (m.name.empty()) {
        uint32_t matches = 0;
        for (uint32_t id = 0; id < kPoolRows; ++id) {
          if (PoolWord(base, kPoolTable + id * 20, 16) == m.capacity) {
            ++matches;
            m.name = pool_name(id);
          }
        }
        if (matches != 1) m.name = fmt::format("pool {:08X}", allocator);
      }
      out.push_back(std::move(m));
    }
  }
  // Fullest first.
  std::sort(out.begin(), out.end(), [](const PoolMargin& a, const PoolMargin& b) {
    return uint64_t(a.used) * std::max(b.capacity, 1u) > uint64_t(b.used) * std::max(a.capacity, 1u);
  });
  return out;
}

std::string DescribePoolMargins(const std::vector<PoolMargin>& pools) {
  std::string s;
  for (const PoolMargin& m : pools) {
    if (!s.empty()) s += ", ";
    s += fmt::format("{} {:.2f}/{:.2f} MiB (peak {:.2f})", m.name, m.used / 1048576.0, m.capacity / 1048576.0,
                     m.peak / 1048576.0);
  }
  return s.empty() ? std::string("not readable yet") : s;
}

std::string DescribeAllocator(uint8_t* base, uint32_t allocator) {
  for (const PoolMargin& m : ReadPoolMargins(base)) {
    if (m.allocator == allocator) {
      return fmt::format("{} ({:.2f} of {:.2f} MiB used, peak {:.2f})", m.name, m.used / 1048576.0,
                         m.capacity / 1048576.0, m.peak / 1048576.0);
    }
  }
  return fmt::format("allocator {:08X}", allocator);
}

std::string CategoryName(uint8_t* base, uint32_t category) {
  return category < kCategoryRows ? GuestString(base, PoolWord(base, kCategoryTable + category * 28, 0))
                                  : fmt::format("category {}", category);
}
}  // namespace

// ---- New San Van goal starts: the game state and the black screen (round 371) ----
// User (round 371): starting a New San Van goal (walking up to it or from the map), the sign-up screen showed
// Skate 3's Downtown behind it, and the skater showed for a moment before the sign-up screen and before the
// intro. Log 452: the goal start teleports within the city (BeforeRetailTeleport, 'stays in the city') and the
// game then leaves its gameplay state (sub_8270C890 event 4) for the sign-up screen; that cleared bam_gameplay
// until gameplay resumed (event 0), so for those 4-7 s New San Van's own handling was off (Skate 3's
// inherited Downtown backdrop unhidden, the area look back at Skate 3's; the goal script trace tagged the
// sign-up's Challenge.GetHighScore '[s3]'). After the sign-up, gameplay ran: StartPresentation +85 ms, the
// intro scene start +1.1 s, the intro's first published frame +1 s more: 2.2 s of the skater.
// Round 372 (log 453): (1) a contest calls StartPresentation again at every round start (no scene follows):
// each blacked out the running goal for the 4 s fallback (HUD over black). Only a goal's START blacks out now:
// its first presentation since the goal start (goal_start_presented; cleared at the goal's end
// (Progression.CompleteChallenge / ChallengeCompleted), a Challenge Map start, or leaving gameplay). (2) A
// walk-up start neither teleports nor leaves the gameplay state: the sign-up shows over the goal's fixed camera
// and accepting runs PinAI (goals with AI competitors) ~150 ms before StartPresentation: black from there.
namespace {
std::atomic<int64_t> in_city_transition_ms{0};  // the next gameplay-state exit keeps New San Van on
std::atomic<int64_t> goal_sign_up_ms{0};        // an in-city goal start whose sign-up is pending
std::atomic<bool> goal_start_presented{false};  // the current goal's start presentation ran (goal under way)
std::atomic<bool> goal_black_accepted{false};   // the presentation phase followed an accepted sign-up
enum GoalBlackPhase : int {
  kBlackOff,
  kBlackBeforeSignUp,     // Challenge Map goal start -> its sign-up / loading screen
  kBlackAccepted,         // sign-up accepted (PinAI) or gameplay resumed after it -> StartPresentation
  kBlackPresentation,     // the goal's first StartPresentation -> the intro scene starts (else: no intro)
  kBlackIntroLoading,     // intro scene start -> its first published scene
  kBlackIntroPublished,   // -> the renderer draws that scene
};
std::atomic<int> goal_black_phase{kBlackOff};
std::atomic<int64_t> goal_black_phase_ms{0};
std::atomic<uint64_t> goal_black_end_generation{0};

int64_t SteadyNowMs() {
  return std::chrono::duration_cast<std::chrono::milliseconds>(
             std::chrono::steady_clock::now().time_since_epoch())
      .count();
}

void SetGoalBlack(int phase, const char* why) {
  static constexpr const char* kNames[] = {"off", "on until the sign-up screen shows",
                                           "on, the sign-up was accepted",
                                           "on, waiting for the intro scene", "on, the intro is loading",
                                           "on until the intro's first frame is drawn"};
  const int old = goal_black_phase.exchange(phase);
  goal_black_phase_ms.store(SteadyNowMs());
  if (old != phase && REXCVAR_GET(skate3_skate2_goals_log)) {
    REXLOG_INFO("skate2-goals: goal start black screen {} ({})", kNames[phase], why);
  }
}

// Goal script steps (main thread).
void GoalBlackOnScript(const char* name) {
  const bool ended = std::strcmp(name, "Progression.CompleteChallenge") == 0 ||
                     std::strcmp(name, "ChallengeCompleted") == 0;
  if (ended) {
    // The goal is over (finished or quit): the next presentation belongs to the next goal's start.
    goal_start_presented.store(false);
    if (goal_black_phase.load() != kBlackOff) SetGoalBlack(kBlackOff, name);
    return;
  }
  if (!skate3::world_loading::IsSkate2Gameplay() || !REXCVAR_GET(skate3_skate2_goal_start_black)) return;
  const int phase = goal_black_phase.load();
  const bool presented = goal_start_presented.load();
  if (std::strcmp(name, "ChallengePresentation.StartPresentation") == 0) {
    // The goal's start presentation (after an accepted sign-up, a Challenge Map start, or the first one of a
    // goal started without either signal); later ones (contest rounds) leave the screen alone.
    if (phase == kBlackAccepted || phase == kBlackBeforeSignUp || (phase == kBlackOff && !presented)) {
      goal_black_accepted.store(phase != kBlackOff);
      goal_start_presented.store(true);
      SetGoalBlack(kBlackPresentation, "the goal's start presentation");
    } else if (phase == kBlackOff) {
      goal_start_presented.store(true);
    }
  } else if (std::strcmp(name, "PinAI") == 0) {
    // Accepting a walk-up sign-up: the AI competitors are pinned to their start spots first.
    if (phase == kBlackOff && !presented) SetGoalBlack(kBlackAccepted, "PinAI, the sign-up was accepted");
  } else if (std::strcmp(name, "NotifyChallengeRunning") == 0 || std::strcmp(name, "HUD.RegisterHUD") == 0 ||
             std::strcmp(name, "SetupObjectiveHUDData") == 0) {
    goal_start_presented.store(true);
    if (phase == kBlackAccepted || phase == kBlackPresentation) {
      SetGoalBlack(kBlackOff, name);  // the goal runs without an intro
    }
  }
}
}  // namespace

bool skate3::world_loading::GoalStartBlack(uint64_t scene_generation, bool ui_up) {
  const int phase = goal_black_phase.load(std::memory_order_relaxed);
  if (phase == kBlackOff) return false;
  if (!REXCVAR_GET(skate3_skate2_goal_start_black)) {
    SetGoalBlack(kBlackOff, "switched off");
    return false;
  }
  const int64_t age = SteadyNowMs() - goal_black_phase_ms.load(std::memory_order_relaxed);
  switch (phase) {
    case kBlackBeforeSignUp:
      if (ui_up && age >= 50) {
        SetGoalBlack(kBlackOff, "the sign-up screen is up");
        return false;
      }
      if (age > 1500) {
        SetGoalBlack(kBlackOff, "1.5 s without the sign-up screen");
        return false;
      }
      return true;
    case kBlackAccepted:
      if (age > 400) {
        SetGoalBlack(kBlackOff, "no presentation 400 ms after the sign-up (cancelled)");
        return false;
      }
      return true;
    case kBlackPresentation:
      // After an accepted sign-up the intro can take ~1.1 s to start (log 453 deathraces); a start
      // presentation seen without an accepted sign-up gives up sooner.
      if (age > (goal_black_accepted.load(std::memory_order_relaxed) ? 4000 : 2000)) {
        SetGoalBlack(kBlackOff, "no intro scene after the start presentation");
        return false;
      }
      return true;
    case kBlackIntroLoading:
      if (age > 10000) {
        SetGoalBlack(kBlackOff, "the intro published nothing for 10 s");
        return false;
      }
      return true;
    case kBlackIntroPublished:
      if (scene_generation >= goal_black_end_generation.load(std::memory_order_relaxed) || age > 2000) {
        SetGoalBlack(kBlackOff, "the intro's first frame");
        return false;
      }
      return true;
  }
  return false;
}

void skate3::world_loading::GoalStartScenePublished(uint64_t generation) {
  int expected = kBlackIntroLoading;
  if (goal_black_phase.load(std::memory_order_relaxed) == kBlackIntroLoading) {
    goal_black_end_generation.store(generation, std::memory_order_relaxed);
    if (goal_black_phase.compare_exchange_strong(expected, kBlackIntroPublished)) {
      goal_black_phase_ms.store(SteadyNowMs());
    }
  }
}

// Inside BAM the loaded world (+40) is the template district, so a retail
// destination in that district would compare equal and teleport to Skate 3
// coordinates inside New San Van. An invalid +40 forces the full reload.
// User, log 422: New San Van entered from the University map loads with University's world as its template
// (+40 CB473E68A2EAFABA), while every package goal and teleport names Downtown's (4773016A41B2E05E, the
// template New San Van normally loads under). Starting Monster Open from the Challenge Map then compared unequal,
// forced a full reload into Skate 3's retail Downtown and placed the skater at the goal's coordinates in the void.
// A package locator naming the goals' world while New San Van is loaded under another template is the same city:
// the teleport names the loaded template instead, exactly the Downtown-template case.
constexpr uint64_t kNewSanVanGoalsWorld = 0x4773016A41B2E05Eull;  // tools/build_skate2_goals.py WORLD_KEY

int skate3::world_loading::PackageTeleportExit(const std::string& locator, std::string& teleport,
                                               std::string& stream, std::array<float, 16>& matrix) {
  if (!skate2_loading.load()) return 0;
  const auto it = nsv_teleport_places.find(locator);
  if (it == nsv_teleport_places.end()) return 0;
  teleport = it->second.teleport;
  stream = it->second.stream;
  matrix = it->second.matrix;
  const int current = loaded_stream.load();
  const bool here = current >= 0 && current < int(skate2_streams.size()) && skate2_streams[current] == stream;
  return here ? 1 : 2;
}

bool skate3::world_loading::PackageGoalStartElsewhere(const std::string& locator, std::string& goal,
                                                     std::string& stream, std::array<float, 16>& matrix) {
  if (!skate2_loading.load()) return false;
  const auto it = nsv_goal_places.find(locator);
  if (it == nsv_goal_places.end() || StreamIndex(it->second.stream) < 0) return false;
  const int current = loaded_stream.load();
  if (current >= 0 && current < int(skate2_streams.size()) && skate2_streams[current] == it->second.stream)
    return false;
  goal = it->second.teleport;
  stream = it->second.stream;
  matrix = it->second.matrix;
  return true;
}

uint64_t skate3::world_loading::BeforeRetailTeleport(uint8_t* base, uint64_t world,
                                                      const std::string& locator) {
  if (!skate2_loading.load() || world == kNewSanVanWorld) return world;
  const bool package = nsv_teleport_exits.contains(locator) || nsv_goal_locators.contains(locator);
  const uint64_t loaded = WorldField(base, 40);
  if (package && world == kNewSanVanGoalsWorld && loaded != world && loaded != ~uint64_t(0) && loaded != 0) {
    REXLOG_INFO("skate2: New San Van {} to '{}' names world {:016X}; New San Van is loaded under template {:016X}, "
                "the same city",
                nsv_teleport_exits.contains(locator) ? "teleport" : "goal start", locator, world, loaded);
    world = loaded;
  }
  if (world == loaded && package) {
    REXLOG_INFO("skate2: New San Van {} to '{}' stays in the city (no reload)",
                nsv_teleport_exits.contains(locator) ? "teleport" : "goal start", locator);
    // The world stays New San Van: the gameplay-state exit that follows (sign-up screen, teleport) keeps
    // New San Van's handling on (see sub_8270C890), also if that exit came first.
    in_city_transition_ms.store(SteadyNowMs());
    if (skate2_loading.load()) bam_gameplay.store(true);
    if (!nsv_teleport_exits.contains(locator)) {
      goal_start_presented.store(false);  // a new goal starts
      if (REXCVAR_GET(skate3_skate2_goal_start_black)) {
        goal_sign_up_ms.store(SteadyNowMs());
        SetGoalBlack(kBlackBeforeSignUp, "goal start");
      }
    }
    // Goals log: every pool's margin as the previous goal hands over (round 369: a pool ran out on the
    // 7th deathrace in a row; a pool whose 'used' climbs goal after goal keeps something per goal).
    if (REXCVAR_GET(skate3_skate2_goals_log)) {
      REXLOG_INFO("skate2-goals: memory pools at {} '{}' (fullest first): {}",
                  nsv_teleport_exits.contains(locator) ? "teleport" : "goal start", locator,
                  DescribePoolMargins(ReadPoolMargins(base)));
    }
    if (const auto it = nsv_goal_locator_keys.find(locator); it != nsv_goal_locator_keys.end()) {
      map_start_goal.store(it->second);
      map_start_until.store(std::chrono::duration_cast<std::chrono::milliseconds>(
                                std::chrono::steady_clock::now().time_since_epoch()).count() + 60000);
    }
    return world;
  }
  lw_load_group_pending.store(false);
  lw_load_group_loaded.store(false);
  const uint64_t invalid = ~uint64_t(0);
  std::memcpy(base + kWorldState + 40, &invalid, 8);
  REXLOG_INFO("skate2: leaving New San Van for world {:016X}; forcing a full reload", world);
  return world;
}

// Log012 establishes event3 -> 82706F50 -> 82720B50 as the normal menu
// teleport. Run that same branch on the gameplay thread, without replay flags.
extern "C" REX_FUNC(sub_8270C890) {
  // The gameplay state's events: 0 enter, 1 update, 4 exit. An exit for an in-city goal start or teleport
  // (BeforeRetailTeleport just before) keeps New San Van's handling on: the world does not change (round 371:
  // the sign-up screen showed Skate 3's Downtown backdrop). Any other exit (frontend, a full reload) clears it.
  if (ctx.r4.u32 == 0 || ctx.r4.u32 == 1) {
    bam_gameplay.store(skate2_loading.load());
    if (ctx.r4.u32 == 0) {
      const int64_t sign_up = goal_sign_up_ms.exchange(0);
      if (sign_up && SteadyNowMs() - sign_up < 600000 && skate2_loading.load() &&
          REXCVAR_GET(skate3_skate2_goal_start_black) && !goal_start_presented.load()) {
        SetGoalBlack(kBlackAccepted, "gameplay resumed after the sign-up screen");
      }
    }
  } else if (ctx.r4.u32 == 4) {
    const int64_t mark = in_city_transition_ms.exchange(0);
    if (mark && SteadyNowMs() - mark < 2000 && skate2_loading.load()) {
      if (REXCVAR_GET(skate3_skate2_goals_log)) {
        REXLOG_INFO("skate2: the gameplay state paused for an in-city goal start or teleport; New San Van stays on");
      }
    } else {
      if (skate2_loading.load() && REXCVAR_GET(skate3_skate2_goals_log)) {
        REXLOG_INFO("skate2: the gameplay state exited with no in-city goal start or teleport just before; New "
                    "San Van's handling is off until gameplay resumes");
      }
      bam_gameplay.store(false);
      goal_start_presented.store(false);
      if (goal_black_phase.load() != kBlackOff) SetGoalBlack(kBlackOff, "left gameplay");
    }
  }
  skate3::freeze_capture::GameplayUpdate freeze_update(ctx.r4.u32 == 1);
  if (ctx.r4.u32 == 1 && skate3::freeze_capture::Enabled() &&
      skate3::world_loading::IsSkate2Gameplay()) {
    freeze_base.store(base);
    freeze_gameplay.store(ctx.r3.u32);
  }
  if (ctx.r4.u32 == 1) PollSkyWater(ctx, base);
  if (ctx.r4.u32 == 1) HoldCareerAutosave(base, true);
  if (ctx.r4.u32 == 1) PollCareerSave();
  if (ctx.r4.u32 == 1 && template_world.load() && template_deadline.load() &&
      std::chrono::steady_clock::now().time_since_epoch().count() > template_deadline.load()) {
    REXLOG_WARN("skate2: template {:016X} expired without a world load; cleared",
                template_world.load());
    ArmTemplate(0);
    // A declined menu teleport left +40 invalid; put the world state back.
    uint64_t raw_loaded;
    std::memcpy(&raw_loaded, base + kWorldState + 40, 8);
    if (raw_loaded == ~uint64_t(0) && menu_previous_loaded.load()) {
      const uint64_t loaded = menu_previous_loaded.exchange(0);
      const uint64_t world = menu_previous_world.exchange(0);
      std::memcpy(base + kWorldState + 40, &loaded, 8);
      std::memcpy(base + kWorldState + 48, &world, 8);
    }
  }
  if (ctx.r4.u32 == 1 && REXCVAR_GET(skate3_world_load_probe)) {
    static auto last = std::chrono::steady_clock::time_point{};
    const auto now = std::chrono::steady_clock::now();
    if (now - last >= std::chrono::seconds(1)) {
      last = now;
      REXLOG_INFO("world-view: gameplay bam={} cumulative prepare={} sort={} render={}",
                  skate2_loading.load(), view_stage_calls[0].load(),
                  view_stage_calls[1].load(), view_stage_calls[2].load());
    }
  }
  if (ctx.r4.u32 == 1 && load_requested.exchange(false)) {
    uint32_t owner = 0, child = 0, hi = 0, lo = 0;
    std::array<uint8_t, 64> self{};
    std::array<uint8_t, 48> child_bytes{};
    const uint32_t self_address = ctx.r3.u32;
    if (!GuestU32(base, self_address + 4, owner) ||
        !GuestU32(base, owner + 116, child) ||
        !GuestU32(base, kWorldState + 48, hi) ||
        !GuestU32(base, kWorldState + 52, lo) ||
        self_address < 0x10000 || child < 0x10000 ||
        !skate3::native_scene::GuestTryCopy(self.data(), base + self_address, self.size()) ||
        !skate3::native_scene::GuestTryCopy(child_bytes.data(), base + child, child_bytes.size()) ||
        !self[44] || child_bytes[40] || ctx.r1.u32 < 0x11000 ||
        (hi == 0xffffffff && lo == 0xffffffff) || (!hi && !lo)) {
      REXLOG_WARN("skate2: teleport rejected; gameplay loader is not ready");
    } else {
      // Downtown's template on every entry path (see ArmMenuSpawn).
      const uint64_t world = kDowntownWorld;
      // A_RobsPark from Skate 2 Location XML, reports/skate2_world_locations.json.
      // Candidate spawn: runtime validation of its support geometry is pending.
      constexpr std::array<float, 16> transform = {
        0, 0, -1, 0, 0, 1, 0, 0, 1, 0, 0, 0,
        588.861694f, -54.231647f, 996.504822f, 1
      };
      // Reserve an aligned guest stack frame; callees grow below it. Use a
      // context copy so the intercepted callback's register contract survives.
      auto call = ctx;
      const uint32_t frame = (ctx.r1.u32 - 256) & ~15u;
      call.r1.u64 = frame;
      for (uint32_t i = 0; i < transform.size(); ++i) {
        uint32_t bits;
        std::memcpy(&bits, &transform[i], 4);
        bits = __builtin_bswap32(bits);
        std::memcpy(base + frame + 80 + i * 4, &bits, 4);
      }
      uint64_t previous, previous_world;
      std::memcpy(&previous, base + kWorldState + 40, 8);
      std::memcpy(&previous_world, base + kWorldState + 48, 8);
      // +48 names the world to load: a DLC map or park is replaced by
      // Downtown, whose loader layout the template hook accepts.
      const uint64_t world_be = __builtin_bswap64(world);
      std::memcpy(base + kWorldState + 48, &world_be, 8);
      const uint64_t invalid = ~uint64_t(0);
      std::memcpy(base + kWorldState + 40, &invalid, 8);
      requested_stream.store(0);  // Ctrl+F7 always loads BAM.
      ArmTemplate(world);
      call.r3.u64 = child;
      call.r4.u64 = frame + 80;
      call.r5.s64 = -1;
      call.r6.u64 = 0;
      call.r7.u64 = 0;
      call.r8.u64 = 0;
      call.r9.u64 = 0;
      sub_82706F50(call, base);
      if (call.r3.u32 & 0xff) {
        call.r3.u64 = self_address;
        call.r4.u64 = 0x8270C7D0; // Continuation used by retail event3.
        call.r5.u64 = child;
        sub_82720B50(call, base);
        REXLOG_INFO("skate2: normal teleport started template={:016X} spawn=A_RobsPark (588.862,-54.232,996.505)", world);
        return;
      }
      ArmTemplate(0);
      std::memcpy(base + kWorldState + 40, &previous, 8);
      std::memcpy(base + kWorldState + 48, &previous_world, 8);
      REXLOG_WARN("skate2: normal teleport handler declined transition");
    }
  }
  __imp__sub_8270C890(ctx, base);
}

// cMsgInitAutosave (478AA499), posted by the ICE TriggerAutoSave action and
// career events. Logging only: while the switch is held clear the handler
// takes its own no-autosave branch (see HoldCareerAutosave).
extern "C" REX_FUNC(sub_825DE0B8) {
  if (CareerAutosaveHeld()) {
    static std::atomic<uint32_t> skipped{0};
    const auto n = ++skipped;
    if (n <= 16 || (n & (n - 1)) == 0)
      REXLOG_INFO("nsv-autosave: autosave request {} skipped while New San Van is loaded", n);
  } else if (REXCVAR_GET(skate3_skate2_goals_log)) {
    // Log 358: a Downtown Own the Spot personal best (not owned) was gone after
    // a relaunch; the dev career save is dated 22 Oct. Name every autosave.
    static std::atomic<uint32_t> logged{0};
    uint32_t game = 0;
    GuestU32(base, kGameObject, game);
    const uint8_t on = game >= 0x10000 && game <= 0xFFFFFF00 ? base[game + 35] : 0;
    if (logged.fetch_add(1) < 32)
      REXLOG_INFO("nsv-autosave: career autosave message (cMsgInitAutosave) from {:08X}, autosave {}",
                  uint32_t(ctx.lr), on ? "on" : "off");
  }
  __imp__sub_825DE0B8(ctx, base);
}

// Career save requests (skate3_skate2_goals_log): sub_827CD298 marks the
// career manager's save pending (+55); its update (sub_827CF570) turns that
// into cMsgInitAutosave. Callers: a counter in sub_8264FCF8 and sub_827CD150.
extern "C" REX_FUNC(sub_827CD298) {
  if (REXCVAR_GET(skate3_skate2_goals_log)) {
    static std::atomic<uint32_t> logged{0};
    if (logged.fetch_add(1) < 32)
      REXLOG_INFO("nsv-autosave: career save requested from {:08X} ({})", uint32_t(ctx.lr),
                  skate3::world_loading::IsSkate2Gameplay() ? "New San Van" : "Skate 3 map");
  }
  __imp__sub_827CD298(ctx, base);
}

// Trace actual state-machine transitions before selecting a replacement for
// the replay-specific self+604 request used in the first shortcut experiment.
extern "C" REX_FUNC(sub_826DFB30) {
  if (REXCVAR_GET(skate3_world_load_probe)) {
    static std::atomic<uint32_t> count{0};
    if (count.fetch_add(1) < 1024) {
      uint32_t previous = 0;
      GuestU32(base, ctx.r3.u32 + 8, previous);
      REXLOG_INFO("world-transition: state object={:08X} old={:08X} next={:08X} enter={} finish={} caller={:08X}",
                  ctx.r3.u32, previous, ctx.r4.u32, ctx.r5.u32, ctx.r6.u32, uint32_t(ctx.lr));
    }
  }
  __imp__sub_826DFB30(ctx, base);
}

extern "C" REX_FUNC(sub_8270B3D0) {
  {
    uint32_t event = 0, type = 0;
    if (GuestU32(base, ctx.r4.u32, event) && GuestU32(base, event + 8, type)) {
      skate3::menu_probe::OnGameplayEvent(base, uint32_t(ctx.lr), ctx.r1.u32, ctx.r3.u32, event,
                                          type);
    }
  }
  if (REXCVAR_GET(skate3_world_load_probe)) {
    static std::atomic<uint32_t> count{0};
    uint32_t event = 0, type = 0;
    if (count.fetch_add(1) < 2048 && GuestU32(base, ctx.r4.u32, event) && GuestU32(base, event + 8, type)) {
      REXLOG_INFO("world-transition: gameplay event={} object={:08X} payload={:08X} caller={:08X}",
                  type, ctx.r3.u32, event, uint32_t(ctx.lr));
    }
  }
  __imp__sub_8270B3D0(ctx, base);
}

extern "C" REX_FUNC(sub_8251C3C8) {
  skate3::menu_probe::OnLocationMenuAction(base, uint32_t(ctx.lr), ctx.r1.u32, ctx.r3.u32);
  if (REXCVAR_GET(skate3_world_load_probe))
    REXLOG_INFO("world-transition: location menu action begin object={:08X}", ctx.r3.u32);
  __imp__sub_8251C3C8(ctx, base);
  if (REXCVAR_GET(skate3_world_load_probe)) {
    for (uint32_t offset : {24u, 32u, 40u, 48u, 56u}) {
      uint32_t hi = 0, lo = 0;
      if (GuestU32(base, kWorldState + offset, hi) && GuestU32(base, kWorldState + offset + 4, lo))
        REXLOG_INFO("world-transition: location field +{}={:08X}{:08X}", offset, hi, lo);
    }
  }
}

// The streaming-readiness update writes renderer+0x347a4. Main render
// 827FF7D0 tests it AND +0x347a5 before sorting/drawing all 3D views. Log015
// shows preparation continues while both later stages stop. The gate
// override experiment ended at log016 (the gate already passes); this hook
// only reports it, so it runs with the load probe alone (the residency
// bypass that skate3_skate2_render_gate_test still enables lives in
// sub_82478D00).
extern "C" REX_FUNC(sub_826D81A8) {
  const uint32_t monitor = ctx.r3.u32;
  __imp__sub_826D81A8(ctx, base);
  if (!REXCVAR_GET(skate3_world_load_probe)) return;
  uint32_t renderer = 0, begin = 0, end = 0, vtable = 0;
  if (!GuestU32(base, 0x83083C5C, renderer) || !renderer) return;
  const uint32_t view = renderer + 3888;
  if (!GuestU32(base, view, vtable) || vtable != 0x823120F8) return;
  std::array<uint8_t, 2> gates{};
  if (!skate3::native_scene::GuestTryCopy(gates.data(), base + renderer + 0x347a4, 2)) return;
  GuestU32(base, view + 16092, begin);
  GuestU32(base, view + 16096, end);
  const bool override_gate = false; // Log016: this streaming gate already passes.
  static auto last = std::chrono::steady_clock::time_point{};
  const auto now = std::chrono::steady_clock::now();
  if (now - last >= std::chrono::seconds(1)) {
    last = now;
    uint32_t waiting = 0;
    GuestU32(base, monitor + 36, waiting);
    REXLOG_INFO("world-render-gate: bam={} gameplay={} streaming={} resources={} visible_bytes={} monitor_wait={} override={}",
                skate2_loading.load(), bam_gameplay.load(), gates[0], gates[1],
                end >= begin ? end - begin : 0, waiting, override_gate);
  }
}

// Main-render residency query only. Other users of this function (teleport,
// streaming, simulation) retain their original results. Keep the subsequent
// state16 veto in 827FF648 intact.
extern "C" REX_FUNC(sub_82478D00) {
  const uint32_t caller = uint32_t(ctx.lr);
  const uint32_t position = ctx.r4.u32;
  std::array<float, 3> xyz{};
  if (caller == 0x827FF73C) {
    for (size_t i = 0; i < xyz.size(); ++i) {
      uint32_t bits = 0;
      GuestU32(base, position + uint32_t(i * 4), bits);
      std::memcpy(&xyz[i], &bits, 4);
    }
  }
  __imp__sub_82478D00(ctx, base);
  if (caller != 0x827FF73C) return;
  const bool resident = (ctx.r3.u32 & 255) != 0;
  const bool bypass = !resident && skate2_loading.load() && bam_gameplay.load() &&
      REXCVAR_GET(skate3_skate2_render_gate_test);
  if (bypass) ctx.r3.u64 = 1;
  skate3::cheats::OnBlackScreenResidency(resident || bypass);
  if (REXCVAR_GET(skate3_world_load_probe)) {
    static auto last = std::chrono::steady_clock::time_point{};
    const auto now = std::chrono::steady_clock::now();
    if (now - last >= std::chrono::seconds(1)) {
      last = now;
      REXLOG_INFO("world-camera-residency: bam={} gameplay={} position=({:.3f},{:.3f},{:.3f}) resident={} diagnostic_bypass={}",
                  skate2_loading.load(), bam_gameplay.load(), xyz[0], xyz[1], xyz[2], resident, bypass);
    }
  }
}
namespace {
// Event dispatch is nested and synchronous. Preserve the outer context so a
// pause callback can identify the publisher hidden by its generic dispatch LR.
thread_local uint32_t pause_event_caller = 0;
thread_local uint32_t pause_event_object = 0;
}
extern "C" REX_FUNC(sub_82B93960) {
  const uint32_t saved_caller = pause_event_caller;
  const uint32_t saved_object = pause_event_object;
  pause_event_caller = uint32_t(ctx.lr);
  pause_event_object = ctx.r3.u32;
  uint32_t event_type = 0, event_token = 0;
  GuestU32(base, pause_event_object, event_type);
  GuestU32(base, pause_event_object + 4, event_token);
  if (skate2_loading.load() && REXCVAR_GET(skate3_world_load_probe) &&
      event_type == 0xDDC8C41A && event_token == 0x1E309919) {
    // Follow the guest ABI backchain: each caller's saved LR is at
    // caller_sp-8. This reveals the caller above the event wrapper.
    uint32_t sp = ctx.r1.u32;
    for (uint32_t depth = 0; depth < 12; ++depth) {
      uint32_t parent = 0, ret = 0;
      if (!GuestU32(base, sp, parent) || parent <= sp || parent - sp > 0x10000 ||
          !GuestU32(base, parent - 8, ret)) break;
      REXLOG_INFO("world-pause-backtrace: depth={} return={:08X}", depth, ret);
      sp = parent;
    }
  }
  // The Stacks slow-frame samples include this synchronous event chain.
  // Measure only the outer dispatch on NSV; nested events are included in
  // its time once. Home exports the guest render thread's own frame totals.
  const uint64_t event_began = saved_object == 0 && skate3::world_loading::IsSkate2Gameplay()
      ? skate3::perf_recorder::BeginGuestEvent() : 0;
  __imp__sub_82B93960(ctx, base);
  skate3::perf_recorder::EndGuestEvent(event_began, event_type, event_token,
                                     pause_event_caller);
  pause_event_caller = saved_caller;
  pause_event_object = saved_object;
}
namespace {
void TracePauseStack(uint8_t* base, uint32_t object, const char* operation,
                     uint32_t state, uint32_t caller) {
  if (!skate2_loading.load() || !REXCVAR_GET(skate3_world_load_probe)) return;
  uint32_t begin = 0, end = 0, flags = 0, enabled = 0;
  GuestU32(base, object + 8, begin);
  GuestU32(base, object + 12, end);
  GuestU32(base, object + 256, flags);
  GuestU32(base, object + 260, enabled);
  std::string stack;
  if (end >= begin && end - begin <= 256) {
    for (uint32_t at = begin; at < end; at += 4) {
      uint32_t value = 0;
      if (!GuestU32(base, at, value)) break;
      if (!stack.empty()) stack += ',';
      stack += std::to_string(value);
    }
  }
  REXLOG_INFO("world-pause-stack: operation={} state={} caller={:08X} object={:08X} flags={:08X} enabled={:08X} stack=[{}]",
              operation, state, caller, object, flags, enabled, stack);
}
}
extern "C" REX_FUNC(sub_826DB498) {
  const uint32_t object = ctx.r3.u32, state = ctx.r4.u32, caller = uint32_t(ctx.lr);
  if (state == 11 && skate2_loading.load() && REXCVAR_GET(skate3_world_load_probe)) {
    uint32_t type = 0, token = 0, sender = 0;
    GuestU32(base, pause_event_object, type);
    GuestU32(base, pause_event_object + 4, token);
    GuestU32(base, pause_event_object + 12, sender);
    REXLOG_INFO("world-pause-origin: publisher={:08X} event={:08X} type={:08X} token={:08X} sender={:08X}",
                pause_event_caller, pause_event_object, type, token, sender);
  }
  __imp__sub_826DB498(ctx, base);
  TracePauseStack(base, object, "push", state, caller);
}
extern "C" REX_FUNC(sub_826DB530) {
  const uint32_t object = ctx.r3.u32, state = ctx.r4.u32, caller = uint32_t(ctx.lr);
  __imp__sub_826DB530(ctx, base);
  TracePauseStack(base, object, "remove", state, caller);
}
extern "C" REX_FUNC(sub_824D4EE0) {
  const uint32_t caller = uint32_t(ctx.lr), object = ctx.r3.u32;
  __imp__sub_824D4EE0(ctx, base);
  if (caller == 0x827FF76C) {
    skate3::perf_recorder::SetRenderPaused((ctx.r3.u32 & 255) != 0);
  }
  if (caller != 0x827FF76C || !REXCVAR_GET(skate3_world_load_probe)) return;
  // Render-thread-only state: record edges, not once-per-second samples.
  static bool previous = false;
  static auto began = std::chrono::steady_clock::time_point{};
  static uint32_t blocked_frames = 0;
  const bool blocked = (ctx.r3.u32 & 255) != 0;
  const auto now = std::chrono::steady_clock::now();
  if (blocked) ++blocked_frames;
  if (blocked != previous) {
    if (blocked) began = now;
    const double elapsed = blocked ? 0.0 :
        std::chrono::duration<double, std::milli>(now - began).count();
    REXLOG_INFO("world-render-pause: bam={} blocked={} duration_ms={:.2f} frames={}",
                skate2_loading.load(), blocked, elapsed, blocked_frames);
    TracePauseStack(base, object, blocked ? "render-stop" : "render-resume", 0, caller);
    if (!blocked) blocked_frames = 0;
    previous = blocked;
  }
}

namespace {
std::mutex stream_operation_mutex;
std::unordered_map<uint64_t, std::chrono::steady_clock::time_point> stream_operations;
void TraceStreamOperation(uint64_t id, bool unload, bool complete) {
  using skate3::perf_recorder::Activity;
  skate3::perf_recorder::Count(
      complete ? (unload ? Activity::kStreamUnloadDone : Activity::kStreamLoadDone)
               : (unload ? Activity::kStreamUnload : Activity::kStreamLoad));
  if (!bam_gameplay.load() || !REXCVAR_GET(skate3_world_load_probe)) return;
  const auto now = std::chrono::steady_clock::now();
  std::lock_guard lock(stream_operation_mutex);
  int64_t elapsed = -1;
  if (complete) {
    auto it = stream_operations.find(id);
    if (it != stream_operations.end()) {
      elapsed = std::chrono::duration_cast<std::chrono::milliseconds>(now - it->second).count();
      stream_operations.erase(it);
    }
  } else {
    if (stream_operations.size() >= 1024) stream_operations.clear();
    stream_operations[id] = now;
  }
  REXLOG_INFO("world-stream-operation: id={:016X} operation={} phase={} elapsed_ms={}",
              id, unload ? "unload" : "load", complete ? "complete" : "start", elapsed);
}
}  // namespace

extern "C" REX_FUNC(sub_82C95F70) {
  if (uint32_t(ctx.lr) == 0x8247A400) TraceStreamOperation(ctx.r4.u64, false, false);
  __imp__sub_82C95F70(ctx, base);
}
extern "C" REX_FUNC(sub_82C96188) {
  if (uint32_t(ctx.lr) == 0x8247A490) TraceStreamOperation(ctx.r4.u64, true, false);
  __imp__sub_82C96188(ctx, base);
}
extern "C" REX_FUNC(sub_8247C628) {
  TraceStreamOperation(ctx.r4.u64, false, true);
  __imp__sub_8247C628(ctx, base);
}
extern "C" REX_FUNC(sub_8247C6C0) {
  TraceStreamOperation(ctx.r4.u64, true, true);
  __imp__sub_8247C6C0(ctx, base);
}

namespace {
// Log034's pauses are mostly BEFORE the Sim load begins. The selectors at
// 824798C8/82479A40 gate on deferred releases, not only the collection queues.
// All snapshots below are read-only and may span concurrent worker updates.
bool StreamTimingEnabled() {
  return skate3::world_loading::IsSkate2Gameplay() &&
         REXCVAR_GET(skate3_world_load_probe);
}
uint32_t StreamWord(uint8_t* base, uint32_t object, uint32_t offset) {
  uint32_t value = ~0u;
  if (object >= 0x10000 && object <= 0xfffe0000)
    GuestU32(base, object + offset, value);
  return value;
}
uint64_t StreamId(uint8_t* base, uint32_t object, uint32_t offset) {
  return (uint64_t(StreamWord(base, object, offset)) << 32) |
         StreamWord(base, object, offset + 4);
}
uint32_t StreamVectorCount(uint8_t* base, uint32_t object,
                           uint32_t offset, uint32_t stride) {
  const auto begin = StreamWord(base, object, offset);
  const auto end = StreamWord(base, object, offset + 4);
  if (begin == ~0u || end < begin || (end - begin) % stride) return ~0u;
  return (end - begin) / stride;
}
struct ReleaseSnapshot {
  uint32_t submitted, processed, retired, epoch, oldest_epoch, final_queue;
};
ReleaseSnapshot ReadReleaseSnapshot(uint8_t* base, uint32_t manager) {
  ReleaseSnapshot s{
      StreamWord(base, manager, 60916), StreamWord(base, manager, 60920),
      StreamWord(base, manager, 60924), StreamWord(base, manager, 60928),
      ~0u, StreamVectorCount(base, manager, 60880, 4)};
  // 82C9D008 tags each release with epoch+3. 82C9D0D8 requires epoch to
  // strictly exceed that tag, and removes at most 20 ring entries per call.
  if (s.processed != ~0u && s.submitted != ~0u && s.processed < s.submitted) {
    const auto tags = StreamWord(base, manager, 60864);
    s.oldest_epoch = StreamWord(base, tags, (s.processed % 9000) * 4);
  }
  return s;
}
double StreamMilliseconds(std::chrono::steady_clock::duration duration) {
  return std::chrono::duration<double, std::milli>(duration).count();
}
template <typename Context>
void ProcessWorldReleases(Context& ctx, uint8_t* base) {
  if (skate3::freeze_capture::Enabled() && skate3::world_loading::IsSkate2Gameplay()) {
    freeze_base.store(base);
    freeze_stream_manager.store(ctx.r3.u32);
  }
  // Only the normal gameplay updater, before its stream scheduler. Other
  // worlds/callers retain the original one-batch behavior.
  if (!skate3::world_loading::IsSkate2Gameplay() ||
      !REXCVAR_GET(skate3_skate2_release_budget) ||
      uint32_t(ctx.lr) != 0x82477A7C) {
    __imp__sub_82C9D0D8(ctx, base);
    return;
  }
  const uint32_t manager = ctx.r3.u32;
  const auto read = [&]() {
    skate3::release_budget::Progress p;
    if (manager < 0x10000 || manager > 0xfffc0000) return p;
    const uint32_t sys = manager + 61008;
    if (StreamWord(base, sys, 16) != manager) return p;
    const auto count = StreamVectorCount(base, sys, 124, 32);
    p.submitted = StreamWord(base, manager, 60916);
    p.processed = StreamWord(base, manager, 60920);
    p.retired = StreamWord(base, manager, 60924);
    const bool background = REXCVAR_GET(skate3_skate2_release_background);
    p.target = background ? p.submitted : StreamWord(base, sys, 71468);
    p.valid = count <= 64 && p.submitted != ~0u && p.processed != ~0u &&
              p.retired != ~0u && p.target != ~0u;
    p.sim_pending = count != 0 || background;
    return p;
  };
  const auto before = read();
  const auto began = std::chrono::steady_clock::now();
  __imp__sub_82C9D0D8(ctx, base);
  if (!before.valid || !before.sim_pending) return;
  const auto elapsed = [&]() {
    return StreamMilliseconds(std::chrono::steady_clock::now() - began);
  };
  const auto result = skate3::release_budget::DrainExtra(before.processed, read, [&]() {
    // Preserve the mandatory call's returned registers. Each extra call uses
    // the same restored guest stack and original manager argument. No guest
    // pointers or contexts survive this invocation.
    auto batch = ctx;
    batch.r3.u64 = manager;
    __imp__sub_82C9D0D8(batch, base);
  }, elapsed);
  if (result.extra_calls && StreamTimingEnabled()) {
    const auto after = read();
    REXLOG_INFO("world-release-budget: manager={:08X} extra_calls={} processed_before={} processed_after={} retired={} target={} elapsed_ms={:.3f} stop={}",
                manager, result.extra_calls, before.processed, after.processed,
                after.retired, after.target, elapsed(), result.stop);
  }
}
template <typename Context, typename Function>
void TraceSimSelector(Context& ctx, uint8_t* base, Function original,
                      const char* selector) {
  const uint32_t sys = ctx.r3.u32;
  if (!StreamTimingEnabled() || ctx.r4.u32 != 1) {
    original(ctx, base);
    return;
  }
  const auto manager = StreamWord(base, sys, 16);
  const auto release = ReadReleaseSnapshot(base, manager);
  const auto target = StreamWord(base, sys, 71468);
  const auto unload_queue = StreamVectorCount(base, sys, 71028, 8);
  const auto unload_id = StreamId(base, sys, 71424);
  // Use the same runtime sentinel as the original comparison (830BBDD0).
  const auto empty_id = StreamId(base, 0x830BBDD0, 0);
  const auto before = std::chrono::steady_clock::now();
  original(ctx, base);
  const auto now = std::chrono::steady_clock::now();
  const bool selected = (ctx.r3.u32 & 255) != 0;
  const char* reason = "selected";
  if (!selected) {
    // Match the original early-return ordering. Remaining rejection is the
    // per-ID busy test; unknown/invalid snapshots must not claim a gate.
    if (unload_queue == ~0u || target == ~0u || release.retired == ~0u ||
        unload_id == ~uint64_t{0} || empty_id == ~uint64_t{0})
      reason = "snapshot-unavailable";
    else if (unload_queue) reason = "unload-queue";
    else if (unload_id != empty_id) reason = "unload-active";
    else if (target > release.retired) reason = "release-fence";
    else reason = "id-busy-or-raced";
  }
  struct Sample {
    uint32_t sys = 0;
    std::string reason;
    std::chrono::steady_clock::time_point last{};
  };
  static thread_local Sample last;
  if (selected || last.sys != sys || last.reason != reason ||
      now - last.last >= std::chrono::milliseconds(100)) {
    REXLOG_INFO("world-sim-select: selector={} sys={:08X} result={} reason={} target={} submitted={} processed={} retired={} epoch={} oldest_epoch={} final_queue={} unload_queue={} unload_id={:016X} call_ms={:.3f}",
                selector, sys, selected, reason, target, release.submitted,
                release.processed, release.retired, release.epoch,
                release.oldest_epoch, release.final_queue, unload_queue,
                unload_id, StreamMilliseconds(now - before));
    last = {sys, reason, now};
  }
}
template <typename Context, typename Function>
void TraceReleasePhase(Context& ctx, uint8_t* base, Function original,
                       const char* phase) {
  if (!StreamTimingEnabled()) {
    original(ctx, base);
    return;
  }
  const uint32_t manager = ctx.r3.u32;
  const auto before = ReadReleaseSnapshot(base, manager);
  const auto began = std::chrono::steady_clock::now();
  original(ctx, base);
  const auto now = std::chrono::steady_clock::now();
  const auto after = ReadReleaseSnapshot(base, manager);
  struct Sample {
    uint32_t manager = 0;
    bool busy = false;
    uint64_t calls = 0, processed = 0, retired = 0;
    double total_ms = 0, max_ms = 0;
    std::chrono::steady_clock::time_point last{};
  };
  static thread_local std::array<Sample, 2> samples;
  auto& sample = samples[phase[0] == 'p' ? 0 : 1];
  if (sample.manager != manager) sample = {};
  sample.manager = manager;
  ++sample.calls;
  if (before.processed != ~0u && after.processed >= before.processed)
    sample.processed += after.processed - before.processed;
  if (before.retired != ~0u && after.retired >= before.retired)
    sample.retired += after.retired - before.retired;
  const double elapsed = StreamMilliseconds(now - began);
  sample.total_ms += elapsed;
  if (elapsed > sample.max_ms) sample.max_ms = elapsed;
  const bool busy = after.submitted != after.retired || after.final_queue != 0;
  if (elapsed >= 10 || busy != sample.busy ||
      (busy && now - sample.last >= std::chrono::milliseconds(100))) {
    REXLOG_INFO("world-release: phase={} manager={:08X} submitted={} processed={} retired={} epoch={} oldest_epoch={} final_queue={} calls={} processed_delta={} retired_delta={} total_ms={:.3f} max_ms={:.3f}",
                phase, manager, after.submitted, after.processed, after.retired,
                after.epoch, after.oldest_epoch, after.final_queue, sample.calls,
                sample.processed, sample.retired, sample.total_ms, sample.max_ms);
    sample.calls = sample.processed = sample.retired = 0;
    sample.total_ms = sample.max_ms = 0;
    sample.last = now;
  }
  sample.busy = busy;
}
}  // namespace

extern "C" REX_FUNC(sub_824798C8) {
  TraceSimSelector(ctx, base, __imp__sub_824798C8, "nearest");
}
extern "C" REX_FUNC(sub_82479A40) {
  TraceSimSelector(ctx, base, __imp__sub_82479A40, "front");
}

// In normal scheduling, 82479C30 drains Pres unloads before Sim unloads and
// loads. Log036 shows their large release fence still pausing Sim for 200ms+.
// Select the EXISTING Sim work first instead. The common dispatcher reads the
// selected record's operation at +4 (8247A3B8), so it supports either selector.
// This changes priority, not residency, and never interrupts an active load.
extern "C" REX_FUNC(sub_82479B78) {
  const uint32_t sys = ctx.r3.u32, kind = ctx.r4.u32, caller = uint32_t(ctx.lr);
  const auto fallback = [&] { __imp__sub_82479B78(ctx, base); };
  struct PriorityWait {
    uint32_t sys = 0;
    uint64_t id = 0;
    bool exhausted = false;
    std::chrono::steady_clock::time_point began{}, last{};
  };
  static thread_local PriorityWait wait;
  if (!skate3::world_loading::IsSkate2Gameplay() ||
      !REXCVAR_GET(skate3_skate2_sim_priority) || kind != 0 ||
      (caller != 0x8247A22C && caller != 0x8247A30C)) {
    fallback();
    return;
  }
  const auto sim_loads = StreamVectorCount(base, sys, 124, 32);
  const auto sim_unloads = StreamVectorCount(base, sys, 172, 32);
  const auto restricted = StreamWord(base, sys, 71460);
  const auto pressure_flags = StreamWord(base, sys, 71464);
  if (sim_loads && sim_loads <= 64 && StreamTimingEnabled()) {
    static thread_local auto last_consider = std::chrono::steady_clock::time_point{};
    const auto now = std::chrono::steady_clock::now();
    if (now - last_consider >= std::chrono::milliseconds(100)) {
      REXLOG_INFO("world-sim-priority: action=consider caller={:08X} sys={:08X} sim_loads={} sim_unloads={} restricted={} pressure_flags={:08X}",
                  caller, sys, sim_loads, sim_unloads, restricted, pressure_flags);
      last_consider = now;
    }
  }
  if (!sim_loads || sim_loads > 64 || sim_unloads > 64 ||
      restricted != 0 || (pressure_flags >> 24) != 0) {
    wait = {};
    fallback();
    return;
  }
  const auto first = StreamWord(base, sys, 124);
  const auto id = StreamId(base, first, 16);
  if (first < 0x10000 || first > 0xfffe0000 || id == ~uint64_t{0}) {
    wait = {};
    fallback();
    return;
  }
  const auto now = std::chrono::steady_clock::now();
  // A changed request starts a new interval. Clear the request on successful
  // selection so revisiting the same boundary receives a fresh budget.
  if (wait.sys != sys || wait.id != id) wait = {sys, id, false, now, {}};
  if (wait.exhausted || now - wait.began >= std::chrono::milliseconds(250)) {
    if (!wait.exhausted && StreamTimingEnabled())
      REXLOG_INFO("world-sim-priority: id={:016X} action=fallback waited_ms={:.3f}",
                  id, StreamMilliseconds(now - wait.began));
    wait.exhausted = true;
    fallback(); // Bounded deferral; never indefinitely starve normal unloads.
    return;
  }
  ctx.r4.u64 = 1;
  const char* action = "unload-sim";
  if (sim_unloads) {
    __imp__sub_82479B78(ctx, base);
  } else if (StreamWord(base, sys, 71456) != 0) {
    action = "load-sim-nearest";
    sub_824798C8(ctx, base);
  } else {
    action = "load-sim-front";
    sub_82479A40(ctx, base);
  }
  const bool selected = (ctx.r3.u32 & 255) != 0;
  if (StreamTimingEnabled() && (selected ||
      now - wait.last >= std::chrono::milliseconds(100))) {
    REXLOG_INFO("world-sim-priority: id={:016X} action={} selected={} waited_ms={:.3f}",
                id, action, selected, StreamMilliseconds(now - wait.began));
    wait.last = now;
  }
  if (selected && !sim_unloads) wait = {};
}
extern "C" REX_FUNC(sub_82C9D0D8) {
  TraceReleasePhase(ctx, base, [](auto& call, uint8_t* memory) {
    ProcessWorldReleases(call, memory);
  }, "process");
}
extern "C" REX_FUNC(sub_82C9D3F0) {
  TraceReleasePhase(ctx, base, __imp__sub_82C9D3F0, "retire");
}

namespace {
thread_local bool building_bam_sim_neighbors = false;
thread_local uint32_t expanded_sim_queries = 0;
}

extern "C" REX_FUNC(sub_82476158) {
  // Only the first query call per cell, inside 8247CB80. Later iterator
  // calls reuse these stack-local bounds and must not expand them again.
  if (building_bam_sim_neighbors && uint32_t(ctx.lr) == 0x8247CDAC) {
    constexpr std::array<uint32_t, 4> offsets{16, 24, 32, 40};
    std::array<float, 4> bounds{};
    bool valid = true;
    for (unsigned i = 0; i < 4; ++i) {
      uint32_t bits = 0;
      valid &= GuestU32(base, ctx.r3.u32 + offsets[i], bits);
      std::memcpy(&bounds[i], &bits, 4);
    }
    if (valid && skate3::sim_extent::Expand(bounds)) {
      for (unsigned i = 0; i < 4; ++i) {
        uint32_t bits;
        std::memcpy(&bits, &bounds[i], 4);
        bits = __builtin_bswap32(bits);
        std::memcpy(base + ctx.r3.u32 + offsets[i], &bits, 4);
      }
      ++expanded_sim_queries;
    }
  }
  __imp__sub_82476158(ctx, base);
}

// Compare the engine-built neighbor lists in native worlds and BAM. This is
// setup-time only; adapt BAM Sim query extents without changing the index.
extern "C" REX_FUNC(sub_8247CB80) {
  const auto group = ctx.r3.u32;
  const bool previous_scope = building_bam_sim_neighbors;
  const auto previous_count = expanded_sim_queries;
  building_bam_sim_neighbors = skate2_loading.load() &&
      REXCVAR_GET(skate3_skate2_sim_grid_extent) &&
      StreamWord(base, group, 24) == 1 && StreamWord(base, group, 600) == 200;
  expanded_sim_queries = 0;
  __imp__sub_8247CB80(ctx, base);
  const auto adjusted = expanded_sim_queries;
  building_bam_sim_neighbors = previous_scope;
  expanded_sim_queries = previous_count;
  if (adjusted) REXLOG_INFO("world-sim-grid-extent: group={:08X} expanded_queries={} extent=195 grid_step=200", group, adjusted);
  if (!REXCVAR_GET(skate3_world_load_probe)) return;
  const auto kind = StreamWord(base, group, 24);
  const auto begin = StreamWord(base, group, 608);
  const auto end = StreamWord(base, group, 612);
  if (kind > 2 || begin == ~0u || end < begin || (end - begin) % 384 ||
      (end - begin) / 384 > 4096) return;
  const auto count = (end - begin) / 384;
  uint32_t minimum = ~0u, maximum = 0, single = 0, total = 0;
  for (uint32_t i = 0; i < count; ++i) {
    const auto neighbors = StreamWord(base, begin + i * 384, 376);
    if (neighbors > 64) return;
    if (neighbors < minimum) minimum = neighbors;
    if (neighbors > maximum) maximum = neighbors;
    single += neighbors == 1;
    total += neighbors;
  }
  REXLOG_INFO("world-neighbor-config: bam={} group={:08X} kind={} grid_step={} cells={} neighbors_min={} neighbors_max={} single_cell_lists={} neighbor_total={}",
              skate2_loading.load(), group, kind, StreamWord(base, group, 600),
              count, count ? minimum : 0, maximum, single, total);
}

// Capture the worker descriptor and decoder arguments during BAM loading and
// gameplay. Persist low-output evidence before entering the guest decoder.
// Never fake successful decompression or replace the guest allocation.
namespace {
thread_local std::array<uint32_t, 8> decompression_descriptor{};
thread_local bool decompression_descriptor_active = false;
}
extern "C" REX_FUNC(sub_82A86A40) {
  if (!skate2_loading.load() || !REXCVAR_GET(skate3_world_load_probe)) {
    __imp__sub_82A86A40(ctx, base); return;
  }
  const auto previous = decompression_descriptor;
  const auto previous_active = decompression_descriptor_active;
  decompression_descriptor_active = true;
  for (uint32_t i = 0; i < 8; ++i)
    decompression_descriptor[i] = StreamWord(base, ctx.r3.u32, i * 4);
  __imp__sub_82A86A40(ctx, base);
  decompression_descriptor = previous;
  decompression_descriptor_active = previous_active;
}

extern "C" REX_FUNC(sub_82A867C8) {
  skate3::perf_recorder::WorkTimelineScope work(skate3::perf_recorder::WorkPhase::kGuestDecompress);
  skate3::perf_recorder::Count(skate3::perf_recorder::Activity::kDecompress);
  if (skate2_loading.load() && REXCVAR_GET(skate3_world_load_probe)) {
    uint32_t header0 = 0, header1 = 0;
    GuestU32(base, ctx.r4.u32, header0);
    GuestU32(base, ctx.r4.u32 + 4, header1);
    const auto& d = decompression_descriptor;
    static std::atomic<uint32_t> decoder_samples{0};
    if (ctx.r3.u32 < 0x20000 || decoder_samples.fetch_add(1) < 64)
    REXLOG_INFO("world-decompress-begin: output={:08X} input={:08X} r5={:08X} r6={:08X} caller={:08X} header={:08X}{:08X} descriptor_valid={} descriptor=[{:08X},{:08X},{:08X},{:08X},{:08X},{:08X},{:08X},{:08X}]",
                ctx.r3.u32, ctx.r4.u32, ctx.r5.u32, ctx.r6.u32, uint32_t(ctx.lr),
                header0, header1, decompression_descriptor_active,
                d[0], d[1], d[2], d[3], d[4], d[5], d[6], d[7]);
    if (ctx.r3.u32 < 0x20000) {
      // Flush a small independent evidence file before entering the failing
      // guest routine; asynchronous logger buffers may not survive a crash.
      static std::mutex evidence_mutex;
      std::lock_guard lock(evidence_mutex);
      std::ofstream evidence("skate2_decompression_failure.txt", std::ios::app);
      evidence << std::hex << "output=" << ctx.r3.u32 << " input=" << ctx.r4.u32
               << " caller=" << uint32_t(ctx.lr) << " header=" << header0 << ',' << header1
               << " descriptor_valid=" << decompression_descriptor_active;
      for (auto word : d) evidence << ' ' << word;
      evidence << std::endl;
      REXLOG_ERROR("world-decompress-invalid-output: output={:08X} input={:08X}", ctx.r3.u32, ctx.r4.u32);
    }
  }
  __imp__sub_82A867C8(ctx, base);
}

// Read-only allocation research before introducing any collision retention.
namespace {
thread_local uint32_t spatial_build_object = 0;
thread_local bool spatial_build_reported = false;
}
extern "C" REX_FUNC(sub_82C1E6C0) {
  if (!skate2_loading.load() || !REXCVAR_GET(skate3_world_load_probe)) {
    __imp__sub_82C1E6C0(ctx, base); return;
  }
  const auto object = ctx.r3.u32;
  const auto sources = StreamVectorCount(base, ctx.r4.u32, 0, 4);
  const auto previous_object = spatial_build_object;
  const auto previous_reported = spatial_build_reported;
  spatial_build_object = object;
  spatial_build_reported = false;
  const auto began = std::chrono::steady_clock::now();
  REXLOG_INFO("world-spatial-build: phase=begin object={:08X} sources={} pool={}",
              object, sources, StreamWord(base, object, 80));
  __imp__sub_82C1E6C0(ctx, base);
  REXLOG_INFO("world-spatial-build: phase=end object={:08X} records={} array={:08X} elapsed_ms={:.3f}",
              object, StreamWord(base, object, 36), StreamWord(base, object, 32),
              StreamMilliseconds(std::chrono::steady_clock::now() - began));
  spatial_build_object = previous_object;
  spatial_build_reported = previous_reported;
}
extern "C" REX_FUNC(sub_82C1E568) {
  if (spatial_build_object && !spatial_build_reported) {
    spatial_build_reported = true;
    const auto count = StreamWord(base, spatial_build_object, 36);
    REXLOG_INFO("world-spatial-build: phase=allocation object={:08X} records={} array_bytes={} array={:08X} destination={:08X} tree={:08X} pool={}",
                spatial_build_object, count, uint64_t(count) * 48,
                StreamWord(base, spatial_build_object, 32), ctx.r3.u32,
                StreamWord(base, spatial_build_object, 8),
                StreamWord(base, spatial_build_object, 80));
  }
  __imp__sub_82C1E568(ctx, base);
}
// The stock gameplay update schedules before gathering the current focus.
// A Pres load can therefore claim the serialized loader on the exact frame a
// Sim boundary is crossed (log039, 06:37:14.581). Refresh through the original
// monitor routine before entering the scheduler's locks, using a separate
// register context. Keep the normal post-scheduler refresh for readiness.
template <typename Context>
void GatherBeforeWorldSchedule(Context& ctx, uint8_t* base) {
  if (uint32_t(ctx.lr) != 0x82477A8C ||
      !skate3::world_loading::IsSkate2Gameplay() ||
      !REXCVAR_GET(skate3_skate2_early_gather)) return;
  const uint32_t sys = ctx.r3.u32;
  const auto before = StreamVectorCount(base, sys, 124, 32);
  auto gather = ctx;
  __imp__sub_8247A4B8(gather, base);
  const auto after = StreamVectorCount(base, sys, 124, 32);
  if (StreamTimingEnabled() && before != after) {
    REXLOG_INFO("world-stream-early-gather: sys={:08X} sim_before={} sim_after={} operation={:016X}",
                sys, before, after, StreamId(base, sys, 71408));
  }
}

// The active XSF path uses a 192-byte request, not the older collection task
// below. 82C96300 owns its lifetime and frees it only after this call returns.
// Original 82C96E58 submits at most 16 records / 4 MiB of reference weight per
// invocation. Continue only on observable progress, preserving its ring checks.
extern "C" REX_FUNC(sub_82C96E58) {
  const uint32_t task = ctx.r3.u32, caller = uint32_t(ctx.lr);
  if (caller != 0x82C96334 || !skate3::world_loading::IsSkate2Gameplay()) {
    __imp__sub_82C96E58(ctx, base);
    return;
  }
  struct Snapshot {
    bool valid = false, waiting = false;
    std::array<uint32_t, 4> fields{};
    bool operator==(const Snapshot&) const = default;
  };
  const auto read = [&]() {
    Snapshot s;
    s.fields = {StreamWord(base, task, 32), StreamWord(base, task, 68),
                StreamWord(base, task, 92), StreamWord(base, task, 96)};
    s.valid = s.fields[0] != ~0u && s.fields[2] != ~0u &&
              s.fields[3] != ~0u && s.fields[3] >= s.fields[2] &&
              s.fields[3] - s.fields[2] < 512;
    // Do not build a large worker backlog. A vanilla call submits <=16;
    // allow additional calls only with fewer than48 outstanding records.
    s.waiting = (s.fields[0] >> 24) == 0 &&
                s.fields[3] - s.fields[2] < 48;
    return s;
  };
  const auto before = read();
  const auto began = std::chrono::steady_clock::now();
  __imp__sub_82C96E58(ctx, base);
  const auto elapsed = [&]() {
    return StreamMilliseconds(std::chrono::steady_clock::now() - began);
  };
  skate3::stream_pump::Result result{};
  if (REXCVAR_GET(skate3_skate2_asset_budget) && before.valid) {
    result = skate3::stream_pump::Run(read, [&]() {
      auto pass = ctx;
      pass.r3.u64 = task;
      __imp__sub_82C96E58(pass, base);
    }, elapsed);
  }
  const auto after = read();
  if (StreamTimingEnabled() && (before != after || elapsed() >= 5)) {
    REXLOG_INFO("world-stream-assets: id={:016X} task={:08X} eof={} completed={} submitted={} done={} extra_calls={} elapsed_ms={:.3f} stop={}",
                StreamId(base, task, 24), task, after.fields[1] == ~0u,
                after.fields[2], after.fields[3], after.fields[0] >> 24,
                result.passes, elapsed(), result.stop);
  }
}

// Capture identity before the completion callback publishes its final counter:
// the request may be reclaimed by its owner immediately after publication.
extern "C" REX_FUNC(sub_82C970E8) {
  if (!StreamTimingEnabled()) {
    __imp__sub_82C970E8(ctx, base);
    return;
  }
  const auto task = StreamWord(base, ctx.r3.u32, 4);
  const auto id = StreamId(base, task, 24);
  const auto completed = StreamWord(base, task, 92);
  const auto submitted = StreamWord(base, task, 96);
  const bool last = completed != ~0u && submitted != ~0u &&
                    completed + 1 == submitted;
  __imp__sub_82C970E8(ctx, base);
  if (last) {
    REXLOG_INFO("world-stream-worker: id={:016X} task={:08X} batch_completed={} submitted_snapshot={}",
                id, task, completed + 1, submitted);
  }
}

// Collection tasks stay alive until 82C97BC0 sees state 7 and destroys them.
// Read only around their normal poll; never advance or wait on a worker here.
extern "C" REX_FUNC(sub_82C98B08) {
  if (!StreamTimingEnabled()) {
    __imp__sub_82C98B08(ctx, base);
    return;
  }
  const uint32_t task = ctx.r3.u32;
  const auto before = StreamWord(base, task, 36);
  const auto began = std::chrono::steady_clock::now();
  __imp__sub_82C98B08(ctx, base);
  const auto now = std::chrono::steady_clock::now();
  const auto after = StreamWord(base, task, 36);
  struct Stage { uint32_t state; std::chrono::steady_clock::time_point since; };
  static thread_local std::unordered_map<uint32_t, Stage> stages;
  if (stages.size() > 256) stages.clear();
  auto [it, inserted] = stages.try_emplace(task, Stage{before, began});
  if (it->second.state != before) it->second = {before, began};
  if (before != after || StreamMilliseconds(now - began) >= 5) {
    REXLOG_INFO("world-stream-task: task={:08X} state_before={} state_after={} observed_stage_ms={:.3f} call_ms={:.3f} path='{}'",
                task, before, after, StreamMilliseconds(now - it->second.since),
                StreamMilliseconds(now - began), GuestString(base, task + 296));
  }
  if (after == 7) stages.erase(it);
  else if (before != after) it->second = {after, now};
}

extern "C" REX_FUNC(sub_82479C30) {
  GatherBeforeWorldSchedule(ctx, base);
  if (!StreamTimingEnabled()) {
    __imp__sub_82479C30(ctx, base);
    return;
  }
  const uint32_t sys = ctx.r3.u32;
  const auto sim_before = StreamVectorCount(base, sys, 124, 32);
  const auto began = std::chrono::steady_clock::now();
  __imp__sub_82479C30(ctx, base);
  const auto now = std::chrono::steady_clock::now();
  const auto sim_after = StreamVectorCount(base, sys, 124, 32);
  struct Sample {
    uint32_t sys = 0;
    bool pending = false;
    double max_call_ms = 0, max_gap_ms = 0;
    std::chrono::steady_clock::time_point previous{}, last{};
  };
  static thread_local Sample sample;
  if (sample.sys != sys) sample = {};
  sample.sys = sys;
  const double elapsed = StreamMilliseconds(now - began);
  const double gap = sample.previous.time_since_epoch().count()
      ? StreamMilliseconds(began - sample.previous) : 0;
  if (elapsed > sample.max_call_ms) sample.max_call_ms = elapsed;
  if (gap > sample.max_gap_ms) sample.max_gap_ms = gap;
  sample.previous = began;
  const bool pending = sim_before != 0 || sim_after != 0;
  if (elapsed >= 10 || pending != sample.pending ||
      (pending && now - sample.last >= std::chrono::milliseconds(100))) {
    const auto manager = StreamWord(base, sys, 16);
    const auto release = ReadReleaseSnapshot(base, manager);
    REXLOG_INFO("world-stream-scheduler: sys={:08X} sim_before={} loads=[{},{},{}] unloads=[{},{},{}] operation={:016X} load_active={:016X} unload_active={:016X} release_target={} retired={} submitted={} processed={} epoch={} max_call_ms={:.3f} max_gap_ms={:.3f}",
                sys, sim_before, StreamVectorCount(base, sys, 108, 32),
                sim_after, StreamVectorCount(base, sys, 140, 32),
                StreamVectorCount(base, sys, 156, 32),
                StreamVectorCount(base, sys, 172, 32),
                StreamVectorCount(base, sys, 188, 32),
                StreamId(base, sys, 71408), StreamId(base, sys, 71416),
                StreamId(base, sys, 71424), StreamWord(base, sys, 71468),
                release.retired, release.submitted, release.processed,
                release.epoch, sample.max_call_ms, sample.max_gap_ms);
    sample.last = now;
    sample.max_call_ms = sample.max_gap_ms = 0;
  }
  sample.pending = pending;
}

// The normal update does scheduler -> monitors -> pause query. A newly gathered
// Sim request or a just-completed callback otherwise waits until the next frame
// to be consumed. Run a bounded number of additional scheduler/monitor passes
// on this same gameplay thread. No simulation update, epoch advance or waits.
extern "C" REX_FUNC(sub_8247A4B8) {
  const uint32_t sys = ctx.r3.u32, caller = uint32_t(ctx.lr);
  __imp__sub_8247A4B8(ctx, base);
  if (caller != 0x82477A94 || !skate3::world_loading::IsSkate2Gameplay() ||
      !REXCVAR_GET(skate3_skate2_stream_pump)) return;
  const uint32_t manager = StreamWord(base, sys, 16);
  // 824783E8 constructs type0 at manager+133000 and type1 at +133004.
  const uint32_t monitor = StreamWord(base, manager, 133004);
  if (StreamWord(base, monitor, 32) != 1 ||
      StreamWord(base, monitor, 28) != 1) return;
  struct Snapshot {
    bool valid = false, waiting = false;
    std::array<uint64_t, 15> fields{};
    bool operator==(const Snapshot&) const = default;
  };
  const auto read = [&]() {
    Snapshot s;
    const auto waiting = StreamWord(base, monitor, 28);
    if (StreamWord(base, monitor, 1400) != 1 || waiting > 1) return s;
    const auto cell = StreamWord(base, monitor, 384);
    s.fields = {StreamWord(base, cell, 116), StreamWord(base, monitor, 340),
                StreamVectorCount(base, sys, 124, 32),
                StreamVectorCount(base, sys, 172, 32),
                StreamVectorCount(base, sys, 71012, 8),
                StreamVectorCount(base, sys, 71028, 8),
                StreamId(base, sys, 71408), StreamId(base, sys, 71416),
                StreamId(base, sys, 71424)};
    for (unsigned i = 0; i < 6; ++i)
      if (s.fields[i] == ~uint32_t{0}) return s;
    // The scheduler's outer queues may be unchanged while its XSF reader
    // advances or worker jobs complete. Include the active request in the
    // progress key; otherwise the bounded pump stops a frame too early.
    // sys+8 is the collection manager; its +4 is the loader (82C97BC0).
    const auto collections = StreamWord(base, sys, 8);
    const auto loader = StreamWord(base, collections, 4);
    const auto task = StreamWord(base, loader, 414864);
    if (task == ~0u) return s;
    s.fields[9] = task;
    if (task) {
      s.fields[10] = StreamWord(base, task, 32); // complete byte
      s.fields[11] = StreamWord(base, task, 48); // reader
      s.fields[12] = StreamWord(base, task, 68); // EOF (-1 is valid)
      s.fields[13] = StreamWord(base, task, 92); // consumed
      s.fields[14] = StreamWord(base, task, 96); // submitted
      if (s.fields[10] == ~uint32_t{0} || s.fields[11] == ~uint32_t{0} ||
          s.fields[13] == ~uint32_t{0} || s.fields[14] == ~uint32_t{0}) return s;
    }
    s.valid = true;
    s.waiting = waiting != 0;
    return s;
  };
  const auto began = std::chrono::steady_clock::now();
  const auto elapsed = [&]() {
    return StreamMilliseconds(std::chrono::steady_clock::now() - began);
  };
  const auto result = skate3::stream_pump::Run(read, [&]() {
    // Use the restored guest stack; retain the first call's returned registers.
    auto pass = ctx;
    pass.r3.u64 = sys;
    sub_82479C30(pass, base);
    pass.r3.u64 = sys;
    __imp__sub_8247A4B8(pass, base);
  }, elapsed);
  if (StreamTimingEnabled()) {
    static thread_local auto last = std::chrono::steady_clock::time_point{};
    const auto now = std::chrono::steady_clock::now();
    if (result.passes > 1 || !read().waiting ||
        now - last >= std::chrono::milliseconds(100)) {
      REXLOG_INFO("world-stream-pump: sys={:08X} passes={} stop={} elapsed_ms={:.3f} sim_wait={}",
                  sys, result.passes, result.stop, elapsed(),
                  StreamWord(base, monitor, 28));
      last = now;
    }
  }
}

// Keep the actual native wait result for the rare freeze snapshot.
extern "C" REX_FUNC(sub_82478B30) {
  const uint32_t manager = ctx.r3.u32;
  __imp__sub_82478B30(ctx, base);
  if (skate3::freeze_capture::Enabled() && skate3::world_loading::IsSkate2Gameplay()) {
    freeze_base.store(base);
    freeze_stream_manager.store(manager);
    freeze_pause_result.store(ctx.r3.u32 & 255);
  }
}

// 82477A68 posts cMsgPauseSim(state 11) from 82478B30. That query
// consumes +28 of the monitors updated here. Capture their actual cell lists,
// rather than the deferred event dispatch stack. Never change readiness.
extern "C" REX_FUNC(sub_8247DF98) {
  const uint32_t monitor = ctx.r3.u32;
  __imp__sub_8247DF98(ctx, base);
  if (!REXCVAR_GET(skate3_world_load_probe)) return;
  uint32_t kind = 0, waiting = 0, count = 0, ready = 0, bytes = 0;
  if (!GuestU32(base, monitor + 32, kind) || kind > 2 ||
      !GuestU32(base, monitor + 28, waiting) ||
      !GuestU32(base, monitor + 1400, count) || count > 64) return;
  const bool bam = bam_gameplay.load();
  if (!bam && kind != 1) return;
  GuestU32(base, monitor + 340, ready);
  GuestU32(base, monitor + 348, bytes);
  // Read-only diagnostic snapshots: the worker may update a cell's status
  // concurrently. The original monitor result remains the authoritative wait.
  struct Cell { uint32_t hi, lo, state, category, bytes; };
  std::array<Cell, 64> cells{};
  uint64_t signature = 14695981039346656037ull;
  for (uint32_t i = 0; i < count; ++i) {
    uint32_t entry = 0, flags = 0;
    auto& c = cells[i];
    if (!GuestU32(base, monitor + 384 + 16 * i, entry) || !entry ||
        !GuestU32(base, entry + 64, c.hi) ||
        !GuestU32(base, entry + 68, c.lo) ||
        !GuestU32(base, entry + 116, flags)) return;
    c.state = (flags >> 8) & 255;
    c.category = flags >> 24;
    GuestU32(base, entry + 104, c.bytes);
    for (auto value : {c.hi, c.lo, c.state})
      signature = (signature ^ value) * 1099511628211ull;
  }
  struct Sample {
    uint32_t waiting = ~0u;
    uint64_t signature = 0;
    std::chrono::steady_clock::time_point last{}, since{};
  };
  static std::mutex mutex;
  static std::unordered_map<uint32_t, Sample> samples;
  const auto now = std::chrono::steady_clock::now();
  std::lock_guard lock(mutex);
  if (samples.size() >= 16 && !samples.contains(monitor)) samples.clear();
  auto& previous = samples[monitor];
  const bool edge = previous.waiting != waiting;
  if (!edge && (signature == previous.signature ||
      now - previous.last < std::chrono::milliseconds(500))) return;
  const auto wait_ms = previous.waiting == 1
      ? std::chrono::duration_cast<std::chrono::milliseconds>(now - previous.since).count() : 0;
  if (edge && waiting) previous.since = now;
  REXLOG_INFO("{}-stream-monitor: kind={} monitor={:08X} wait={} elapsed_ms={} cells={} ready={} pending_assets={}",
              bam ? "world" : "native", kind, monitor, waiting, wait_ms, count, ready, bytes);
  for (uint32_t i = 0; i < count; ++i) {
    const auto& c = cells[i];
    REXLOG_INFO("{}-stream-cell: kind={} id={:08X}{:08X} state={} category={} bytes={}",
                bam ? "world" : "native", kind, c.hi, c.lo, c.state, c.category, c.bytes);
  }
  previous.waiting = waiting;
  previous.signature = signature;
  previous.last = now;
}

// Trace the guest view pipeline upstream of mesh capture. Empty captures
// alone cannot distinguish a stopped view pipeline from empty visibility lists.
namespace {
void TraceWorldView(uint8_t* base, uint32_t view, size_t stage) {
  view_stage_calls[stage].fetch_add(1);
  if (!REXCVAR_GET(skate3_world_load_probe)) return;
  static std::mutex mutex;
  static std::array<std::chrono::steady_clock::time_point, 3> last{};
  std::lock_guard<std::mutex> lock(mutex);
  const auto now = std::chrono::steady_clock::now();
  if (now - last[stage] < std::chrono::seconds(1)) return;
  last[stage] = now;
  uint32_t camera = 0, projection = 0;
  GuestU32(base, view + 8, camera);
  if (camera) GuestU32(base, camera + 0x8c, projection);
  std::array<uint32_t, 3> sizes{};
  size_t i = 0;
  for (uint32_t offset : {20128u, 16092u, 20160u}) {
    uint32_t begin = 0, end = 0;
    if (GuestU32(base, view + offset, begin) && GuestU32(base, view + offset + 4, end) && end >= begin)
      sizes[i] = end - begin;
    ++i;
  }
  REXLOG_INFO("world-view: stage={} bam={} view={:08X} camera={:08X} projection23={:08X} candidate_bytes={} visible_bytes={} sorted_bytes={}",
              stage, skate2_loading.load(), view, camera, projection, sizes[0], sizes[1], sizes[2]);
}
}
extern "C" REX_FUNC(sub_827FA7F0) {
  const uint32_t view = ctx.r3.u32;
  __imp__sub_827FA7F0(ctx, base);
  TraceWorldView(base, view, 0);
}
extern "C" REX_FUNC(sub_827FAAA0) {
  const uint32_t view = ctx.r3.u32;
  __imp__sub_827FAAA0(ctx, base);
  TraceWorldView(base, view, 1);
}
extern "C" REX_FUNC(sub_827FB158) {
  TraceWorldView(base, ctx.r3.u32, 2);
  __imp__sub_827FB158(ctx, base);
}

// World loader setup reads the world attribute collection identified by r4.
// The seven fixed 256-byte fields below are populated by sub_82476608; the
// state machine sub_82476AC8 consumes them before issuing asynchronous reads.
extern "C" REX_FUNC(sub_82476608) {
  const uint32_t loader = ctx.r3.u32;
  const uint64_t world = ctx.r4.u64;
  if (resume_armed.exchange(false)) {
    // The world the career's first load names is the save's own: any city district can carry New San Van
    // (log 424: note University CB473E68A2EAFABA from a session entered from University, save Downtown),
    // so the note's district only has to be one; the save (size and write time matched at startup) decides.
    if (world != template_world.load() && IsCityDistrict(world) && IsCityDistrict(template_world.load())) {
      REXLOG_INFO("nsv-autosave: the career's first world {:016X} carries New San Van (note: {:016X})", world,
                  template_world.load());
      ArmTemplate(world);
    }
    if (world == template_world.load()) {
      REXLOG_INFO("nsv-autosave: resuming the career in New San Van (world {:016X})", world);
    } else {
      REXLOG_INFO("nsv-autosave: the first world {:016X} is not the saved district {:016X}; not resumed", world,
                  template_world.load());
      ArmTemplate(0);
    }
  }
  __imp__sub_82476608(ctx, base);
  skate2_loading.store(false);
  bam_gameplay.store(false);
  nsv_challenges_hidden.store(0);
  if (skate2_ready.load() && world == template_world.load() && world != 0) {
    // These are the actual fixed-size fields filled by the original function.
    // Require the observed retail layout before changing either field.
    if (GuestString(base, loader + 364) == "data/content/world/stream") {
      const auto original_name = GuestString(base, loader + 620);
      const auto district_water = GuestString(base, loader + 1644);
      // The armed Skate 2 stream: BAM, or a DLC map (Install keeps names
      // under 64 characters; the field holds 256).
      const int stream_index =
          std::clamp(requested_stream.load(), 0, int(skate2_streams.size()) - 1);
      const std::string& stream = skate2_streams[stream_index];
      // The existing state-1 empty-archive branch advances to state 4 without
      // mounting a BIG. Streaming then opens the stream's paths via VFS.
      base[loader + 108] = 0;
      std::memcpy(base + loader + 620, stream.c_str(), stream.size() + 1);
      loaded_stream.store(stream_index);
      // The template district's own water model (+1644, textures +1900;
      // Downtown's is world/models/DIST_Water_DownTown) is Skate 3 harbor
      // water: a 20 km plane at y -61.8 that covered every New San Van
      // surface below it (the ocean, beaches, channels, low pools, bowl
      // floors) in black. New San Van's water is Skate 2's own (DIST_Water
      // through the world model component, BAM water meshes). Empty fields
      // take the retail no-water path (state 4 -> 8), as worlds without a
      // district water model do.
      base[loader + 1644] = 0;
      base[loader + 1900] = 0;
      skate2_loading.store(true);
      template_world.store(0);
      template_deadline.store(0);
      menu_previous_loaded.store(0);
      REXLOG_INFO("skate2: shortcut loader={:08X} template='{}' -> {} (district water '{}' not loaded)",
                  loader, original_name, stream, district_water);
      HoldCareerAutosave(base, false);
    } else {
      ArmTemplate(0);
      REXLOG_ERROR("skate2: unexpected world configuration; leaving loader unchanged");
    }
  } else {
    bam_proxy_target_world.store(0);
    bam_model_target_world.store(0);
    dmo_target_world.store(0);
  }
  // Publish after the destination/layout checks, independently of the later
  // gameplay callback. RenderScene can keep running throughout a map load.
  const uint64_t serial = (render_world_identity.load(std::memory_order_relaxed) & ~uint64_t(1)) + 2;
  const bool nsv = skate2_loading.load();
  const uint64_t identity = serial | uint64_t(nsv);
  uint32_t indoor_map = 0;
  const int stream = loaded_stream.load();
  if (nsv && stream >= 0 && stream < int(skate2_streams.size())) {
    indoor_map = skate2_streams[stream] == "BAM" ? 1
               : skate2_streams[stream] == "DLC_Community_Center" ? 2
               : skate2_streams[stream] == "DLC_Rob_Fantasy_Plaza" ? 3
               : skate2_streams[stream] == "DLC_School" ? 4
               : skate2_streams[stream] == "DLC_Parkade" ? 5 : 0;
  }
  // Publish the paired selection first: an old identity can only see no
  // lighting mask while the next map is being configured, never its mask.
  indoor_world_identity.store((identity << 3) | indoor_map, std::memory_order_release);
  render_world_identity.store(identity, std::memory_order_release);
  if (!REXCVAR_GET(skate3_world_load_probe)) return;
  REXLOG_INFO("world-load: configure loader={:08X} world={:016X}", loader, world);
  for (uint32_t offset : {108u, 364u, 620u, 1132u, 1388u, 1644u, 1900u}) {
    REXLOG_INFO("world-load: field +{}='{}'", offset, GuestString(base, loader + offset));
  }
}

// Audio side of a world load. The game-state thunk 826DC808 passes the world
// key; this reads the world's aud_worlddata reference into the audio world
// (manager+488, key +272, state +280), whose per-frame update 824A24F8 then
// loads that record's emitter maps through 828DCCF8. It runs before the
// stream loader is configured (run 120: the map request precedes 82476608 by
// about 1 s), so a New San Van load is still the armed template here.
// Goal intro voices (logs 345-347: the fly-by plays silent; the NIS loader
// sub_824A5A08 was never asked for our bank). Retail DLC banks (Maloof, Danny
// Way) are loose files in their package: data/audio/english/<resident>.big
// (the .snr headers) and <NAME>.sns streams, in an aud_bigfiles record with
// the DLC flag, which the boot loader sub_824A47F8 skips. A world's DLC bank
// loads through its aud_worlddata in the per-frame audio loader sub_824A92D8:
// the resident file (folder + resident name, sub_824A49E0 / sub_824A4B28)
// through the package-aware file system, then sub_824A5A08(manager, slot,
// resident, folder, 1); r7 = 1 takes the folder as is ("%s") where base banks
// get "data\%s|", an archive on the disc. New San Van borrows Downtown's world
// record, so no world names nsv_goals_audio: load it the same way, once, when
// New San Van loads. Log 348: the boot path (sub_824A48C8) instead opened
// d:\data\audio\english\nsvgoals_nis.big, an archive that only existed inside
// the goals package; its resident load came back empty and the audio thread
// crashed half a second later. Every step here is checked: without the
// package or its resident file the intros stay silent and nothing is loaded.
constexpr uint64_t kAudBigfilesClass = 0x8DAAF4BDCF82DA94ull;  // h64("aud_bigfiles")
constexpr uint64_t kGoalVoiceRecord = 0x6F9BCDF5F2AFDE50ull;   // h64("nsv_goals_audio")
void LoadGoalVoiceBank(PPCContext& ctx, uint8_t* base) {
  static std::atomic<bool> loaded{false};
  if (!REXCVAR_GET(skate3_skate2_goals) || !REXCVAR_GET(skate3_skate2_goal_intros) ||
      loaded.exchange(true)) {
    return;
  }
  uint32_t manager = 0, heap = 0;
  if (!GuestU32(base, 0x830CFDDC, manager) || manager < 0x10000 ||
      !GuestU32(base, 0x830CFDBC, heap) || heap < 0x10000) {
    loaded.store(false);  // Audio not up yet: the next New San Van load tries again.
    return;
  }
  auto call = ctx;
  call.r3.u64 = kAudBigfilesClass;
  call.r4.u64 = kGoalVoiceRecord;
  sub_82B69B08(call, base);
  const uint32_t collection = call.r3.u32;
  if (collection == 0) {
    REXLOG_WARN("skate2-goals: goal voice record nsv_goals_audio not mounted; goal intros stay silent");
    return;
  }
  auto* memory = rex::system::kernel_memory();
  const uint32_t scratch = memory->SystemHeapAlloc(16 + 256, 16);
  if (!scratch) {
    REXLOG_ERROR("skate2-goals: goal voice bank scratch allocation failed");
    return;
  }
  // The record's slot through an attribute instance, as sub_824A48C8 reads it.
  const uint32_t instance = scratch, path = scratch + 16;
  call = ctx;
  call.r3.u32 = instance;
  call.r4.u32 = collection;
  sub_82B6CC78(call, base);
  call = ctx;
  call.r3.u32 = instance;
  sub_82484248(call, base);
  uint32_t slot = ~0u;
  GuestU32(base, call.r3.u32, slot);
  call = ctx;
  call.r3.u32 = collection;
  sub_82B69978(call, base);  // The instance's collection reference.
  call = ctx;
  call.r3.u64 = kGoalVoiceRecord;
  sub_824A49E0(call, base);
  const uint32_t folder = call.r3.u32;
  call = ctx;
  call.r3.u64 = kGoalVoiceRecord;
  sub_824A4B28(call, base);
  const std::string folder_name = GuestString(base, folder);
  const std::string resident_path = folder_name + GuestString(base, call.r3.u32);
  if (slot > 15 || folder_name.empty() || resident_path.size() <= folder_name.size() ||
      resident_path.size() >= 256) {
    REXLOG_WARN("skate2-goals: goal voice record unreadable (slot {} folder '{}' resident '{}'); intros stay silent",
                slot, folder_name, resident_path);
    memory->SystemHeapFree(scratch);
    return;
  }
  std::memcpy(base + path, resident_path.c_str(), resident_path.size() + 1);
  call = ctx;
  call.r3.u32 = path;
  call.r4.u32 = heap + 112;  // The audio heap sub_824A48C8 loads residents into.
  call.r5.u32 = 0;
  call.r6.u32 = 1;
  call.r7.u32 = 16;
  sub_8298ED88(call, base);
  const uint32_t resident = call.r3.u32;
  memory->SystemHeapFree(scratch);
  if (resident == 0) {
    REXLOG_WARN("skate2-goals: goal voice headers '{}' not found; goal intros stay silent", resident_path);
    return;
  }
  call = ctx;
  call.r3.u32 = manager;
  call.r4.u32 = slot;
  call.r5.u32 = resident;
  call.r6.u32 = folder;  // Formatted into the bank's own buffer.
  call.r7.u32 = 1;
  sub_824A5A08(call, base);
  REXLOG_INFO("skate2-goals: goal voice bank loaded: slot {} headers '{}' streams '{}'", slot, resident_path,
              folder_name);
}

extern "C" REX_FUNC(sub_82489490) {
  const uint64_t world = ctx.r4.u64;
  const bool original = lw_assets_ready && REXCVAR_GET(skate3_skate2_original_vehicles) &&
      world != 0 && world == template_world.load() && LivingWorldStream(requested_stream.load());
  if (lw_original_audio.exchange(original) != original) {
    const auto generation = ++lw_audio_generation;
    REXLOG_INFO("skate2-lw: traffic audio transition requested generation={} source={}",
                generation, original ? "original" : "retail");
  }
  __imp__sub_82489490(ctx, base);
  int stream = -1;
  if (world != 0 && world == template_world.load()) {
    const int requested = requested_stream.load();
    if (requested >= 0 && requested < int(skate2_streams.size()) &&
        skate2_audio_maps.contains(skate2_streams[requested])) {
      stream = requested;
    }
  }
  audio_stream.store(stream);
  if (world != 0 && world == template_world.load()) LoadGoalVoiceBank(ctx, base);
  if (!skate2_audio_maps.empty()) {
    REXLOG_INFO("skate2-audio: world {:016X} audio: {}", world,
                stream >= 0 ? "Skate 2 maps of " + skate2_streams[stream] : std::string("retail"));
  }
}

// Use the audio controller's own thread and native release queue. An audio
// world change does not normally reload traffic's global banks. Release their
// controller reference once, wait for all engines/effects to become unused,
// then arm the existing per-frame loader. Never replace live graph data.
// Subsequent retail worlds restore the retail banks through that same loader.
extern "C" REX_FUNC(sub_824854A8) {
  static uint64_t applied = 0, waiting_frames = 0;
  static bool releasing = false;
  static uint32_t owner = 0, bank_manager = 0;
  const uint64_t generation = lw_audio_generation.load();
  const uint32_t controller = ctx.r3.u32;
  if (generation != applied && controller) {
    uint32_t manager = 0;
    if (GuestU32(base, 0x830CFDCC, manager) && manager) {
      if (owner != controller || bank_manager != manager) {
        owner = controller; bank_manager = manager; releasing = false;
      }
      if (!releasing) {
        auto call = ctx;
        call.r3.u32 = controller;
        __imp__sub_82487408(call, base);
        releasing = true;
        waiting_frames = 0;
        REXLOG_INFO("skate2-lw: traffic audio releasing previous banks generation={}", generation);
      }
      uint32_t occupied = 0, references = 0;
      bool readable = true;
      for (uint32_t group : {9u, 10u}) {
        const uint32_t count = group == 9 ? 8u : 3u;
        for (uint32_t index = 0; index < count; ++index) {
          const uint32_t slot = manager + 12 + (40 * group + index) * 100;
          uint32_t state = 0, refs = 0;
          readable &= GuestU32(base, slot, state) && GuestU32(base, slot + 8, refs);
          occupied += state != 0;
          references += refs;
        }
      }
      if (readable && occupied == 0 && references == 0) {
        // 824854A8 calls 82487168(r4=0) when the traffic phase is 2.
        StoreGuestU32(base, controller + 0x254, 2);
        applied = generation;
        releasing = false;
        REXLOG_INFO("skate2-lw: traffic audio reload armed generation={} source={}",
                    generation, lw_original_audio.load() ? "original" : "retail");
      } else if (LivingWorldLogSample(++waiting_frames)) {
        REXLOG_INFO("skate2-lw: traffic audio waiting generation={} readable={} occupied={} refs={}",
                    generation, readable, occupied, references);
      }
    }
  }
  __imp__sub_824854A8(ctx, base);
}

// Traffic's normal loader uses S3's BIG size index to pack a shared arena.
// Original banks have different sizes. Queue the native owning-buffer loader
// instead, in the same controller slots. Its worker sizes the real file;
// the normal traffic teardown (82487408 -> 828DC760) releases these buffers.
// CSI callback names and consumed engine tuning are shared by both titles;
// retain the native callback registry and load the original sound graphs/data.
extern "C" REX_FUNC(sub_828DC380) {
  const uint32_t group = ctx.r7.u32, index = ctx.r8.u32;
  if (!lw_original_audio.load() || !lw_assets_ready || (group != 9 && group != 10)) {
    __imp__sub_828DC380(ctx, base); return;
  }
  const std::string original = GuestString(base, ctx.r4.u32);
  constexpr std::string_view prefix = "data/audio/";
  const std::string name = original.starts_with(prefix) ? original.substr(prefix.size()) : std::string();
  if (!lw_traffic_banks.contains(name)) { __imp__sub_828DC380(ctx, base); return; }
  // skate3_skate2_original_horns = false keeps Skate 3's own horn bank in New
  // San Van (the other Skate 2 traffic banks still load).
  if (name == "Traffic_Horn.abk" && !REXCVAR_GET(skate3_skate2_original_horns)) {
    static bool logged = false;
    if (!logged) {
      logged = true;
      REXLOG_INFO("skate2-horns: Skate 3's own horns in New San Van (skate3_skate2_original_horns = false)");
    }
    __imp__sub_828DC380(ctx, base);
    return;
  }
  const uint32_t manager = ctx.r3.u32;
  const uint32_t slot = manager + 12 + (40 * group + index) * 100;
  uint32_t state = 0, references = 0;
  if (index >= 40 || !GuestU32(base, slot, state) || !GuestU32(base, slot + 8, references) ||
      state != 0 || references != 0) {
    REXLOG_ERROR("skate2-lw: original traffic bank refused: slot still active group={} index={} state={} refs={}",
                 group, index, state, references);
    __imp__sub_828DC380(ctx, base); return;
  }
  const std::string path = "data/audio/nsv_s2_traffic/" + name;
  const uint32_t guest = rex::system::kernel_memory()->SystemHeapAlloc(uint32_t(path.size() + 1), 16);
  if (!guest) { REXLOG_ERROR("skate2-lw: traffic bank path allocation failed"); __imp__sub_828DC380(ctx, base); return; }
  std::memcpy(base + guest, path.c_str(), path.size() + 1);
  base[slot + 0x58] = 0;  // Owned by the native file loader, not the packed arena.
  ctx.r4.u32 = guest;
  ctx.r5.u32 = group;
  ctx.r6.u32 = index;
  ctx.r7.u32 = 1;  // Native ABK graph/data bank.
  ctx.r8.u32 = 0;
  sub_828DC290(ctx, base);  // the traced request (skate3_audio_module_trace)
  // The job copies its path into the native descriptor before returning.
  rex::system::kernel_memory()->SystemHeapFree(guest);
  if (REXCVAR_GET(skate3_skate2_livingworld_probe))
    REXLOG_INFO("skate2-lw: original traffic bank queued group={} index={} path='{}' allocation=owned", group, index, path);
}

// skate3_skate2_horn_replace: point listed entries of the loaded original
// horn bank's S10A sample table at other entries, before the game registers
// the bank. Only the in-memory copy changes (no file, no rebake). The S10A
// chunk: "S10A", u32 0, u32 count, then count u32 offsets of each sample's
// SNR header + data from the chunk start (Traffic_Horn.abk: 27 samples,
// every third one a looped held horn). Replacements keep their own header,
// so a held horn should replace a held horn.
//
// skate3_skate2_horn_oneshot: Skate 2 stores every third horn as a held horn,
// a looped sample (SNR loop bit, a loop-start word, then a short pre-loop
// block and the loop block) that Skate 2's traffic started and later stopped.
// Skate 3's traffic only fires horns (its own bank has a 1.5 s one-shot in
// each of those slots) and never stops one, so the Skate 2 loop kept playing
// and every further honk stacked another slightly detuned copy on top: the
// flanged "kazoo" horn (audio taps 1794795040/1794795083: horns 1 and 16,
// every harmonic doubled 0.3-1% apart). Each looped sample in the loaded bank
// becomes a one-shot of its loop body: the second block moves to the first
// block's place, the loop bit is cleared and the sample count becomes the
// body's (1.5-2.6 s; Skate 3's own held-horn slots are 1.5 s). The body is a
// self-contained EA-XMA block (the loop restarts decoding there), so it
// decodes exactly as the loop does; vgmstream-checked bit-identical, while
// keeping both blocks as one one-shot decoded only the 0.1 s pre-loop part.
// The short pre-loop onset is dropped. Validated per sample: exactly two
// blocks that add up to its sample count inside its own slot, else untouched.
static void ConvertLoopedHorns(uint8_t* base, uint32_t s10a,
                               const std::vector<uint32_t>& table, uint32_t chunk_end) {
  std::vector<uint32_t> starts;
  starts.reserve(table.size());
  for (uint32_t offset : table) starts.push_back(s10a + offset);
  std::vector<uint32_t> sorted = starts;
  std::sort(sorted.begin(), sorted.end());
  sorted.erase(std::unique(sorted.begin(), sorted.end()), sorted.end());
  std::string converted, skipped;
  for (size_t i = 0; i < starts.size(); ++i) {
    const uint32_t at = starts[i];
    const auto next = std::upper_bound(sorted.begin(), sorted.end(), at);
    const uint32_t end = next == sorted.end() ? chunk_end : *next;
    uint32_t h2 = 0;
    if (end < at + 20 || !GuestU32(base, at + 4, h2) || !(h2 & (1u << 29))) continue;
    const uint32_t total = h2 & 0x1FFFFFFFu;
    uint32_t p = at + 12, samples = 0, blocks = 0, body = 0, body_size = 0, body_samples = 0;
    while (samples < total && p + 8 <= end) {
      uint32_t word = 0, block_samples = 0;
      if (!GuestU32(base, p, word) || !GuestU32(base, p + 4, block_samples)) break;
      const uint32_t size = word & 0xFFFFFFu;
      if (size < 8 || size > end - p) break;
      if (++blocks == 2) {
        body = p;
        body_size = size;
        body_samples = block_samples;
      }
      samples += block_samples;
      p += size;
    }
    const std::string number = std::to_string(i + 1);
    if (samples != total || blocks != 2 || body_samples == 0) {
      skipped += (skipped.empty() ? "" : ", ") + number;
      continue;
    }
    std::memmove(base + at + 8, base + body, body_size);
    std::memset(base + at + 8 + body_size, 0, p - (at + 8 + body_size));
    StoreGuestU32(base, at + 4, (h2 & 0xC0000000u & ~(1u << 29)) | body_samples);
    converted += (converted.empty() ? "" : ", ") + number;
  }
  if (!converted.empty()) {
    REXLOG_INFO("skate2-horns: held horns {} now play once (Skate 3 never stops a horn)",
                converted);
  }
  if (!skipped.empty()) {
    REXLOG_WARN("skate2-horns: held horns {} have an unexpected layout; left looped", skipped);
  }
}

static void ApplyHornReplacements(uint8_t* base, uint32_t slot) {
  const std::string spec = REXCVAR_GET(skate3_skate2_horn_replace);
  const bool oneshot = REXCVAR_GET(skate3_skate2_horn_oneshot);
  if (spec.empty() && !oneshot) {
    return;
  }
  // The slot's +0x4C is the loaded ABKC bank (828DC660, kind 1). Its size
  // comes from the bank's own header (+0x14 = file size, 0x508B0 for
  // Traffic_Horn.abk): the native owning-buffer loader that queues the
  // original banks leaves the slot's +0x50 unset, which made this hook skip
  // every horn fix (log 337: "horn bank not readable"). +0x20 is the S10A
  // sample chunk's offset (registration relocates it to +0x40 afterwards).
  uint32_t data = 0, bytes = 0, magic = 0;
  if (!GuestU32(base, slot + 0x4C, data) || !GuestU32(base, data, magic) ||
      magic != 0x41424B43u || !GuestU32(base, data + 0x14, bytes) || bytes < 64 ||
      bytes > 0x4000000) {  // "ABKC", at most 64 MB
    REXLOG_ERROR("skate2-horns: horn bank not readable; horn fixes skipped");
    return;
  }
  uint32_t s10a = 0, chunk = 0, word = 0;
  if (GuestU32(base, data + 0x20, chunk) && chunk >= 0x24 && chunk + 16 <= bytes &&
      GuestU32(base, data + chunk, word) && word == 0x53313041u) {  // "S10A"
    s10a = data + chunk;
  }
  for (uint32_t at = 0; s10a == 0 && at + 16 <= bytes; at += 4) {
    if (GuestU32(base, data + at, word) && word == 0x53313041u) {
      s10a = data + at;
    }
  }
  uint32_t count = 0;
  if (s10a == 0 || !GuestU32(base, s10a + 8, count) || count == 0 || count > 1024 ||
      s10a + 12 + count * 4 > data + bytes) {
    REXLOG_ERROR("skate2-horns: no sample table in the horn bank; horn fixes skipped");
    return;
  }
  std::vector<uint32_t> table(count);
  for (uint32_t i = 0; i < count; ++i) {
    GuestU32(base, s10a + 12 + i * 4, table[i]);
  }
  if (oneshot) {
    ConvertLoopedHorns(base, s10a, table, data + bytes);
  }
  std::vector<uint32_t> result = table;
  std::string applied;
  size_t pos = 0;
  while (pos < spec.size()) {
    size_t end = spec.find_first_of(", ;", pos);
    if (end == std::string::npos) end = spec.size();
    const std::string pair = spec.substr(pos, end - pos);
    pos = end + 1;
    const size_t eq = pair.find_first_of("=>");
    if (pair.empty() || eq == std::string::npos) continue;
    const int bad = std::atoi(pair.substr(0, eq).c_str());
    const int good = std::atoi(pair.substr(eq + 1).c_str());
    if (bad < 1 || good < 1 || uint32_t(bad) > count || uint32_t(good) > count) {
      REXLOG_ERROR("skate2-horns: ignoring '{}' (horns are 1-{})", pair, count);
      continue;
    }
    result[bad - 1] = table[good - 1];  // from the ORIGINAL table: no chains
    applied += (applied.empty() ? "" : ", ") + std::to_string(bad) + "->" + std::to_string(good);
  }
  for (uint32_t i = 0; i < count; ++i) {
    if (result[i] != table[i]) StoreGuestU32(base, s10a + 12 + i * 4, result[i]);
  }
  if (!applied.empty()) {
    REXLOG_INFO("skate2-horns: replaced horns {} ({} in the bank)", applied, count);
  }
}

// Global locator scan (sub_82910388, "Temp Load Locators Buffer"): walks a
// district's global_locators folder with find-first sub_8298FE90 (state r3,
// folder r4, pattern "*.rx2") and find-next sub_8298FFF8 (state r3); the
// state's +8 byte = found, +0x140 = file name. The *.rx2 loop's call sites
// return to 82910454 (first) and 829105E8 (next). Skate 2 goal marker files
// are skipped when skate3_skate2_goals is off. (9 of the 22 start markers lie
// inside Skate 3 Downtown's area; whether a goal can surface there is open,
// see HANDOFF round 268.)
//
// Round 398 (user, log 490: on Rob's Fantasy Plaza, Around The Outside's giver and start marker were missing, and
// the Challenge Map's teleport to it dropped the skater into the void at (744.5, -1.7, 1043.4)). Skate 3's disc has
// its own copy of that map's arena, global_locators\DYRDEK_FANTASY_PLAZA_PACK\DLC_Rob_Fantasy_Plaza\
// DLC_Rob_Fant_[0x2a2c7864e22311ee].rx2: the same 134 locators as Skate 2's DLC, all moved by (2443.2, -650,
// 2704.7), under the package copy's asset id. Its folder is scanned first, so the package's copy (Skate 2's
// positions, where the DLC map stream stands) never answered: the location teleport, the giver and the start
// marker used Skate 3's positions. A file named like a package arena is now one copy or the other: in the
// package's folder (global_locators\BAM\DIST_DownTown) while the goals are on, anywhere else (Skate 3's copy)
// while they are off. The scan names its folder to find-first (r4).
namespace {
thread_local bool t_marker_folder_known = false;
thread_local bool t_marker_folder_package = false;
thread_local std::string t_marker_folder;
bool IsPackageLocatorFolder(std::string folder) {
  for (char& c : folder) c = c == '/' ? '\\' : char(std::tolower(static_cast<unsigned char>(c)));
  constexpr std::string_view kDir = "global_locators\\bam\\dist_downtown";
  const size_t at = folder.find(kDir);
  if (at == std::string::npos) return false;
  const size_t end = at + kDir.size();
  return end == folder.size() || folder[end] == '\\';
}
}  // namespace

static bool SkipNsvGoalMarkerFile(uint8_t* base, uint32_t state) {
  if (nsv_goal_locator_files.empty() || base[state + 8] == 0) return false;
  std::string name = GuestString(base, state + 0x140);
  std::transform(name.begin(), name.end(), name.begin(),
                 [](unsigned char c) { return char(std::tolower(c)); });
  if (!nsv_goal_locator_files.contains(name)) return false;
  if (t_marker_folder_known && !t_marker_folder_package) {
    // Skate 3's own copy of a package arena (same file name, same asset id).
    if (!REXCVAR_GET(skate3_skate2_goals)) return false;
    static std::mutex skipped_mutex;
    static std::unordered_set<std::string> skipped;
    std::lock_guard<std::mutex> lock(skipped_mutex);
    if (skipped.insert(name).second && REXCVAR_GET(skate3_skate2_goals_log))
      REXLOG_INFO("skate2-goals: Skate 3's copy of {} in '{}' left out: the goals package's copy (same asset id) "
                  "has Skate 2's positions",
                  name, t_marker_folder);
    return true;
  }
  // Log 344: the scan runs at startup and when DLC mounts (sub_826D9040 /
  // sub_826DAB98 -> sub_828A3D50 -> sub_82910388), never on a world load, so
  // skipping unless New San Van was loading kept every marker out. The files
  // now load whenever the goals are on; a Skate 2 goal can only be discovered
  // where its streamed mission hull (trigger volumes) loads, i.e. New San Van.
  if (REXCVAR_GET(skate3_skate2_goals)) {
    static std::mutex logged_mutex;
    static std::unordered_set<std::string> logged;
    std::lock_guard<std::mutex> lock(logged_mutex);
    if (logged.insert(name).second) {
      REXLOG_INFO("skate2-goals: loaded goal marker file {}", name);
    }
    return false;
  }
  return true;
}

// Skate 2 goal intro cutscenes: the goals package adds data\scene\scene_050.bin
// and ice_050.bin (tools/build_skate2_goals.py SCENE_NUMBER), Skate 3's newest
// scene table and ICE database plus the goals' intro scenes. The loaders
// (sub_82823898 for scene_*, sub_82827DE8 for ice_*) keep the highest number
// they find, as they do for the retail DLC files 002-006, so with
// skate3_skate2_goal_intros off these two names are skipped and the game falls
// back to its own newest files.
static bool SkipGoalIntroFile(uint8_t* base, uint32_t state) {
  if (REXCVAR_GET(skate3_skate2_goal_intros) || base[state + 8] == 0) return false;
  std::string name = GuestString(base, state + 0x140);
  std::transform(name.begin(), name.end(), name.begin(),
                 [](unsigned char c) { return char(std::tolower(c)); });
  return name == "scene_050.bin" || name == "ice_050.bin";
}

static void SkipPackageFiles(PPCContext& ctx, uint8_t* base, uint32_t state, bool marker_scan) {
  for (int guard = 0; guard < 256 &&
                      ((marker_scan && SkipNsvGoalMarkerFile(base, state)) || SkipGoalIntroFile(base, state));
       ++guard) {
    auto call = ctx;
    call.r3.u32 = state;
    __imp__sub_8298FFF8(call, base);
  }
}

extern "C" REX_FUNC(sub_8298FE90) {
  const uint32_t state = ctx.r3.u32;
  const bool marker_scan = uint32_t(ctx.lr) == 0x82910454u;
  if (marker_scan) {
    t_marker_folder = GuestString(base, ctx.r4.u32);
    t_marker_folder_known = !t_marker_folder.empty() && t_marker_folder != "<unreadable>";
    t_marker_folder_package = t_marker_folder_known && IsPackageLocatorFolder(t_marker_folder);
  }
  __imp__sub_8298FE90(ctx, base);
  SkipPackageFiles(ctx, base, state, marker_scan);
}

extern "C" REX_FUNC(sub_8298FFF8) {
  const uint32_t state = ctx.r3.u32;
  const bool marker_scan = uint32_t(ctx.lr) == 0x829105E8u;
  __imp__sub_8298FFF8(ctx, base);
  SkipPackageFiles(ctx, base, state, marker_scan);
}

// Mission hull load (sub_82DD52F0 formats the challenge's RequiredChallengeHull
// entry into a 256-byte buffer, r5 here, and calls this from 82DD53B4). Log 346:
// the Poop Deck props hull loaded but its object never appeared, and the
// lighthouse teleport's hull never showed up in the file probes at all.
extern "C" REX_FUNC(sub_82D2AB98) {
  // Log 347: in NSV only goal/props hulls were requested, at goal start; the
  // teleport's never. Skate 3's own teleports ship no stream XML either, so
  // this logs on every map (per map tag) to see when e.g. tele_dwtn_to_dwtnskpk
  // loads in Downtown.
  if (uint32_t(ctx.lr) == 0x82DD53B4u) {
    const bool log = REXCVAR_GET(skate3_skate2_goals_log);
    const bool hidden = NsvChallengesHidden();
    // Package hulls are named nsv_* (naming contract), Skate 3's never are.
    const bool leak = hidden && base[ctx.r5.u32] == 'n' && GuestString(base, ctx.r5.u32).rfind("nsv_", 0) == 0;
    if (log || leak) {
      static std::mutex logged_mutex;
      static std::unordered_set<std::string> logged;
      const bool nsv = skate3::world_loading::IsSkate2Gameplay();
      std::string name = GuestString(base, ctx.r5.u32);
      std::lock_guard<std::mutex> lock(logged_mutex);
      if (logged.size() < 512 && logged.insert(std::string(nsv ? "nsv:" : "s3:") + name).second) {
        // Guest callers (saved LR at back chain - 8): which path asked, e.g.
        // what loads Skate 3's teleport hulls with the world (log 350).
        std::string callers;
        uint32_t frame = ctx.r1.u32;
        for (int i = 0; i < 8; ++i) {
          uint32_t next = 0, lr = 0;
          if (!GuestU32(base, frame, next) || next <= frame || !GuestU32(base, next - 8, lr)) break;
          char text[16];
          std::snprintf(text, sizeof(text), " %08X", lr);
          callers += text;
          frame = next;
        }
        if (leak) {
          // Should not happen since the challenge query gate below.
          REXLOG_WARN("skate2-goals: New San Van hull '{}' requested on another map; callers{}", name, callers);
        } else {
          REXLOG_INFO("skate2-goals: mission hull requested [{}] '{}'; callers{}", nsv ? "nsv" : "s3", name,
                      callers);
        }
      }
    }
  }
  __imp__sub_82D2AB98(ctx, base);
}

// Challenge query (sub_82BD2328, reached through sub_82BD2668 from the hull
// streamer 82DD39C0, the challenge manager 82BD18C0, map/FE code 8254DF70 /
// 82553DD0 and 82D53F70 / 82D57210): splits the challenges of the vector r3
// into matches appended to r4 and the rest appended to r5, by a flag mask,
// World == the current world (the challenge's World attribute, or a caller's
// predicate) and caller predicates. The goals package's challenges carry
// Downtown's world record, which New San Van borrows, so on Skate 3's Downtown
// they matched too: log 348 streamed the statue goal's hull and its props
// (nsv_ots_10_dt22_statue, nsv_otsp_10) there. Off New San Van they move from
// the matches to the rejected list, as any other world's challenge would.
// Challenge key: [[[challenge+16]]+24], as the query reads it.
static uint64_t ChallengeKey(uint8_t* base, uint32_t challenge) {
  uint32_t instance = 0, collection = 0;
  uint64_t key = 0;
  if (!GuestU32(base, challenge + 16, instance) || !GuestU32(base, instance, collection) || collection == 0 ||
      !GuestU64(base, collection + 24, key)) {
    return 0;
  }
  return key;
}

// Append to a guest vector<T*> {begin, end, capacity}: in place while there
// is room, else through the insert the query itself uses when full
// (sub_82723DF0(vector, position, &value)) with the value in a frame below
// the caller's stack pointer.
static void AppendGuestPointer(PPCContext& ctx, uint8_t* base, uint32_t vector, uint32_t value) {
  uint32_t end = 0, capacity = 0;
  if (!GuestU32(base, vector + 4, end) || !GuestU32(base, vector + 8, capacity)) return;
  if (end != 0 && end < capacity) {
    StoreGuestU32(base, end, value);
    StoreGuestU32(base, vector + 4, end + 4);
    return;
  }
  const uint32_t frame = (ctx.r1.u32 - 160) & ~15u;
  StoreGuestU32(base, frame, ctx.r1.u32);  // Back chain.
  StoreGuestU32(base, frame + 80, value);
  auto call = ctx;
  call.r1.u32 = frame;
  call.r3.u32 = vector;
  call.r4.u32 = end;
  call.r5.u32 = frame + 80;
  sub_82723DF0(call, base);
}

// skate3_skate2_goals_log, on New San Van: which queries see each package
// challenge and whether the game's own filters kept it (log 350: the lighthouse
// teleport's hull was never requested, even at the tower). One line per
// challenge, outer caller (the query's caller's caller: hull streamer
// 82DD39C0, challenge manager 82BD18C0, ...) and outcome.
namespace {
// Round 439 (log 534: a 25-film session used up the goals log's per-session line budgets by its 13th film, so
// the later films' points boxes, goal starts and volume answers went unlogged): the budgets restart at each goal
// start (SetupObjectiveHUDData, TraceGoalScript).
std::atomic<uint32_t> goal_trace_epoch{0};

// One more line for a trace site (the caller holds the site's lock): its count restarts when a goal has started
// since the site's last line.
bool GoalTraceLine(uint32_t& epoch, int& lines, int cap) {
  const uint32_t now = goal_trace_epoch.load(std::memory_order_relaxed);
  if (epoch != now) {
    epoch = now;
    lines = 0;
  }
  return lines++ < cap;
}

// Round 439 (user: BLAOW's hip-to-hip transfer never completed; log 534: the air volume 0006E00D03E38706's
// trigger event fired three times, IsInVolume never answered 1 for it, and the log cannot tell whether the
// condition asked while the skater was inside): the time of each package volume's last trigger event, so an
// IsInVolume 'no' within kTriggerAskMs of it is logged.
constexpr int64_t kTriggerAskMs = 250;
std::mutex trigger_event_mutex;
std::unordered_map<uint64_t, std::pair<int64_t, uint32_t>> trigger_events;  // volume -> (ms, event number)

int64_t TraceNowMs() {
  return std::chrono::duration_cast<std::chrono::milliseconds>(
             std::chrono::steady_clock::now().time_since_epoch()).count();
}
}  // namespace

// Trigger volume events reaching the Own the Spot listener (sub_8255BD38, r3
// listener, r4 event: +16 u64 volume ID, +24 event type; it marks a spot found
// when the type matches sub_82563520() and the volume is a goal's
// OTSTriggerBoundary). Skate 2 volume IDs end in its layer 0x03E38706. Lilypads
// still scores 0 (logs 349-351) although its scoring volume 0006480903E38706
// ships in the goal hull with the same box layout as Skate 3's: log every event
// on a package volume (skate3_skate2_goals_log, first 300).
extern "C" REX_FUNC(sub_8255BD38) {
  if (REXCVAR_GET(skate3_skate2_goals_log)) {
    uint64_t volume = 0;
    uint32_t type = 0;
    if (GuestU64(base, ctx.r4.u32 + 16, volume) && GuestU32(base, ctx.r4.u32 + 24, type) &&
        uint32_t(volume) == 0x03E38706u) {
      static uint32_t epoch = 0;
      static int lines = 0;
      std::lock_guard lock(trigger_event_mutex);
      auto& event = trigger_events[volume];
      event = {TraceNowMs(), event.second + 1};
      if (GoalTraceLine(epoch, lines, 300)) {
        REXLOG_INFO("skate2-goals: trigger volume {:016X} event type {} (listener {:08X})", volume, type, ctx.r3.u32);
      }
    }
  }
  __imp__sub_8255BD38(ctx, base);
}

// Why a package teleport is rejected (sub_82BD2328's three terms, log 351):
// flags attribute 73938743BA6C6693 must contain the query's mask r6; World
// (7565CD2A80E93A5E) must equal the query's world instance r7's key (unless a
// predicate r8 decides); then, when r10 names a bypass attribute (the manager
// passes "IgnorePrereqForGlobalStart", 0x820D2678), that bool = 1 passes, else
// the prerequisite object r9 (vtable +4, &challenge key) decides. Round 276
// sets IgnorePrereqForGlobalStart on nsv_teleports.
struct ChallengeQueryArgs {
  uint32_t mask = 0, world = 0, predicate = 0, prereq = 0, instance = 0;
};
static uint32_t ChallengeAttribute(PPCContext& ctx, uint8_t* base, uint32_t challenge, uint64_t attribute) {
  uint32_t instance = 0, collection = 0;
  if (!GuestU32(base, challenge + 20, instance) || !GuestU32(base, instance, collection) || !collection) return 0;
  auto call = ctx;
  call.r3.u32 = collection;
  call.r4.u64 = attribute;
  call.r5.u64 = 0;
  sub_82B72420(call, base);
  return call.r3.u32;
}
static void LogTeleportFilter(PPCContext& ctx, uint8_t* base, uint32_t challenge, const ChallengeQueryArgs& q,
                              uint32_t outer, const std::string& name) {
  uint32_t flags = 0, world_now_hi = 0, world_now_lo = 0, collection = 0;
  uint64_t world = 0;
  if (const uint32_t at = ChallengeAttribute(ctx, base, challenge, 0x73938743BA6C6693ull)) GuestU32(base, at, flags);
  if (const uint32_t at = ChallengeAttribute(ctx, base, challenge, 0x7565CD2A80E93A5Eull)) GuestU64(base, at, world);
  if (q.world && GuestU32(base, q.world, collection) && collection) {
    GuestU32(base, collection + 24, world_now_hi);
    GuestU32(base, collection + 28, world_now_lo);
  }
  uint8_t ignore = 0;
  if (const uint32_t at = ChallengeAttribute(ctx, base, challenge, 0x136812614CD4BCC7ull)) {
    ignore = base[at];
  }
  int prereq = -1;
  uint32_t prereq_fn = 0, vtable = 0;
  if (q.prereq && GuestU32(base, q.prereq, vtable) && GuestU32(base, vtable + 4, prereq_fn) &&
      prereq_fn >= 0x82380000u && prereq_fn < 0x83000000u) {
    const uint64_t key = ChallengeKey(base, challenge);
    const uint32_t frame = (ctx.r1.u32 - 192) & ~15u;
    StoreGuestU32(base, frame, ctx.r1.u32);  // Back chain.
    StoreGuestU32(base, frame + 80, uint32_t(key >> 32));
    StoreGuestU32(base, frame + 84, uint32_t(key));
    auto call = ctx;
    call.r1.u32 = frame;
    call.r3.u32 = q.prereq;
    call.r4.u32 = frame + 80;
    {
      PPCContext& ctx = call;  // REX_CALL_INDIRECT_FUNC uses ctx/base
      REX_CALL_INDIRECT_FUNC(prereq_fn);
    }
    prereq = call.r3.u32 & 0xFF;
  }
  const uint64_t world_now = (uint64_t(world_now_hi) << 32) | world_now_lo;
  REXLOG_INFO("skate2-goals: {} filtered by {:08X}: flags {:08X} vs mask {:08X} ({}), World {:016X} vs {:016X} "
              "({}{}), IgnorePrereqForGlobalStart {}, prerequisites {} (check {:08X}){}",
              name, outer, flags, q.mask, (flags & q.mask) == q.mask ? "ok" : "MISSING",
              world, world_now, world == world_now ? "ok" : "DIFFERENT", q.predicate ? ", caller predicate" : "",
              ignore, prereq < 0 ? "n/a" : prereq ? "met" : "NOT MET", prereq_fn,
              q.instance ? "" : " (this query has no bypass attribute)");
}

static void LogNsvChallengeQuery(PPCContext& ctx, uint8_t* base, uint32_t sp, uint32_t vector, uint32_t from,
                                 bool kept, const ChallengeQueryArgs& q) {
  uint32_t begin = 0, end = 0, chain = 0, outer = 0;
  if (!GuestU32(base, vector, begin) || !GuestU32(base, vector + 4, end) || end < begin) return;
  if (GuestU32(base, sp, chain) && chain > sp) GuestU32(base, chain - 8, outer);
  static std::mutex mutex;
  static std::unordered_set<std::string> seen;
  for (uint32_t read = begin + from * 4; read < end; read += 4) {
    uint32_t challenge = 0;
    if (!GuestU32(base, read, challenge) || !challenge) continue;
    const auto it = nsv_challenge_names.find(ChallengeKey(base, challenge));
    if (it == nsv_challenge_names.end()) continue;
    char tag[24];
    std::snprintf(tag, sizeof(tag), " %08X %d", outer, kept ? 1 : 0);
    std::lock_guard<std::mutex> lock(mutex);
    if (seen.size() >= 200 || !seen.insert(it->second + tag).second) continue;
    REXLOG_INFO("skate2-goals: challenge query from {:08X}: {} {}", outer, it->second,
                kept ? "kept" : "filtered out by the game");
    // Logs 354-355: the goal-arrow query 82D5402C rejected all 22 goals on
    // arrival in New San Van; one goal passed only after its spot was found.
    // Which term rejects them: once per goal and query caller.
    if (!kept) LogTeleportFilter(ctx, base, challenge, q, outer, it->second);
  }
}

// User, log 423: rails fell out of the sky again and again over a New San Van road. New San Van had been
// entered from Skate 3's University map, so it loaded under University's template; the hull streamer
// (82DD39C0 -> 82BD2668 -> here) then matched University's own ots_univ_02 (its World is the template
// district, the query's current world) and streamed that goal's props at University coordinates, in mid-air
// over New San Van. Every Skate 2 map (New San Van, the DLC maps) loads under one of the three city districts
// (ArmMenuSpawn, the career resume note and the BAM teleport all choose IsCityDistrict), whichever map it was
// entered from, and that district's own challenges match on each of those load paths (Downtown's
// teleport_dwtn_01 hull streamed in New San Van too). They are Skate 3's challenges, not the Skate 2 map's: on
// a Skate 2 map every challenge outside the package whose World is a city district leaves the matches, the
// mirror of the package's challenges leaving Skate 3's maps. Worlds are read once per challenge key.
static bool TemplateChallengeHidden(PPCContext& ctx, uint8_t* base, uint32_t challenge, uint64_t key) {
  if (key == 0 || nsv_challenge_keys.contains(key)) return false;
  static std::mutex mutex;
  static std::unordered_map<uint64_t, uint64_t> worlds;
  uint64_t world = 0;
  bool known = false;
  {
    std::lock_guard<std::mutex> lock(mutex);
    if (const auto it = worlds.find(key); it != worlds.end()) {
      world = it->second;
      known = true;
    }
  }
  if (!known) {
    if (const uint32_t at = ChallengeAttribute(ctx, base, challenge, 0x7565CD2A80E93A5Eull)) GuestU64(base, at, world);
    std::lock_guard<std::mutex> lock(mutex);
    if (worlds.size() < 8192) worlds.emplace(key, world);
  }
  if (!IsCityDistrict(world)) return false;
  static std::atomic<int> lines{0};
  static std::mutex logged_mutex;
  static std::unordered_set<uint64_t> logged;
  if (REXCVAR_GET(skate3_skate2_goals_log)) {
    std::lock_guard<std::mutex> lock(logged_mutex);
    if (logged.size() < 256 && logged.insert(key).second && lines.fetch_add(1) < 64) {
      REXLOG_INFO("skate2-goals: Skate 3 challenge {:016X} (World {:016X}) left out of this Skate 2 map's "
                  "challenge queries (loaded template {:016X})",
                  key, world, WorldField(base, 40));
    }
  }
  return true;
}

extern "C" REX_FUNC(sub_82BD2328) {
  const uint32_t matches = ctx.r4.u32, rejects = ctx.r5.u32, sp = ctx.r1.u32;
  ChallengeQueryArgs query;
  query.mask = ctx.r6.u32;
  query.world = ctx.r7.u32;
  query.predicate = ctx.r8.u32;
  query.prereq = ctx.r9.u32;
  query.instance = ctx.r10.u32;
  uint32_t begin = 0, end = 0;
  // Every query is filtered per challenge (NsvChallengeHidden): off the
  // Skate 2 maps all package challenges leave the matches, on them the ones
  // of another stream.
  const bool hide = !nsv_challenge_keys.empty() && GuestU32(base, matches, begin) &&
                    GuestU32(base, matches + 4, end) && end >= begin;
  const uint32_t first = hide ? (end - begin) / 4 : 0;
  const bool trace = !NsvChallengesHidden() && REXCVAR_GET(skate3_skate2_goals_log) && !nsv_challenge_keys.empty() &&
                     skate3::world_loading::IsSkate2Gameplay();
  uint32_t trace_matches = 0, trace_rejects = 0;
  if (trace) {
    uint32_t b = 0, e = 0;
    if (GuestU32(base, matches, b) && GuestU32(base, matches + 4, e) && e >= b) trace_matches = (e - b) / 4;
    if (GuestU32(base, rejects, b) && GuestU32(base, rejects + 4, e) && e >= b) trace_rejects = (e - b) / 4;
  }
  __imp__sub_82BD2328(ctx, base);
  if (trace) {
    LogNsvChallengeQuery(ctx, base, sp, matches, trace_matches, true, query);
    LogNsvChallengeQuery(ctx, base, sp, rejects, trace_rejects, false, query);
  }
  if (!hide || !GuestU32(base, matches, begin) || !GuestU32(base, matches + 4, end) || end < begin) return;
  // Every hidden challenge must reach the rejects (a dropped one is lost to
  // the caller): 43 package challenges with the DLC map goals.
  std::vector<uint32_t> moved;
  const bool skate2_map = !NsvChallengesHidden();
  size_t template_moved = 0;
  uint32_t write = begin + first * 4;
  for (uint32_t read = write; read < end; read += 4) {
    uint32_t challenge = 0;
    GuestU32(base, read, challenge);
    const uint64_t key = challenge != 0 ? ChallengeKey(base, challenge) : 0;
    if (challenge != 0 && NsvChallengeHidden(key)) {
      moved.push_back(challenge);
      continue;
    }
    if (challenge != 0 && skate2_map && TemplateChallengeHidden(ctx, base, challenge, key)) {
      moved.push_back(challenge);
      ++template_moved;
      continue;
    }
    if (write != read) StoreGuestU32(base, write, challenge);
    write += 4;
  }
  const size_t count = moved.size();
  if (count == 0) return;
  StoreGuestU32(base, matches + 4, write);
  for (const uint32_t challenge : moved) AppendGuestPointer(ctx, base, rejects, challenge);
  if (count > template_moved && nsv_challenges_hidden.fetch_add(count - template_moved) == 0) {
    REXLOG_INFO("skate2-goals: New San Van challenges left out of this map's challenge queries (first: {})",
                count);
  }
}

// Challenge key list filter (sub_82562C78; keeps the u64 keys of the vector r4
// whose challenge has attribute F9A9A1DDED84A643 set, FD40 clear, type r3 and
// a loaded Location locator; returns the count). Round 272 also dropped the
// package's keys here off New San Van; log 349 then had NSV goal arrows appear
// only on discovery (seen from afar before), with no other change able to
// remove them, so this is a list built while another map was current and kept.
// Diagnostic only now (skate3_skate2_goals_log): which callers list package
// challenges, on which map.
extern "C" REX_FUNC(sub_82562C78) {
  const uint32_t list = ctx.r4.u32, type = ctx.r3.u32, caller = uint32_t(ctx.lr);
  __imp__sub_82562C78(ctx, base);
  uint32_t begin = 0, end = 0;
  if (!REXCVAR_GET(skate3_skate2_goals_log) || nsv_challenge_keys.empty() || !GuestU32(base, list, begin) ||
      !GuestU32(base, list + 4, end) || end < begin) {
    return;
  }
  uint32_t ours = 0;
  for (uint32_t read = begin; read + 8 <= end; read += 8) {
    uint64_t key = 0;
    if (GuestU64(base, read, key) && nsv_challenge_keys.contains(key)) ++ours;
  }
  static std::atomic<int> lines{0};
  if (ours != 0 && lines.fetch_add(1) < 64) {
    REXLOG_INFO("skate2-goals: challenge list from {:08X} (type {}) on {}: {} entries, {} New San Van", caller, type,
                NsvChallengesHidden() ? "another map" : "New San Van", (end - begin) / 8, ours);
  }
}

// Pause menu Challenge Map (FEChallengeMap; user, 19 Nov: start the Skate 2
// goals from there like Skate 3's). Its listing (cMapListingManager,
// sub_82D0C1C0 RebuildListing) is data: skatercollections map_listing records
// (tabs progression/location, active, completed, all; online ones) whose
// Listing names a map_filter record, a Lua snippet run per item
// (BuildNodeFromFilter sub_82D0C890 -> sub_82D0CD20(manager, filter r4, item
// r5 = {u64 class, u64 collection, ...}, &pushed r6, Lua state r7) -> keep).
// 'active' keeps challenges with ChallengeStatus.IsChallengeActive(item.Name)
// (sub_827D0C40: key = h64(name) via sub_82B73AC0, true when the key is in the
// career's active list); the type filters ('ots', 'photo', 'film', 'skate')
// test GlobalData.ChallengeType. Skate 2's goals are not in Skate 3's
// progression, so they were never active. Start Challenge
// (TeleportAndStartChallenge sub_82839210) marks the start and teleports
// through the location teleport sub_828646E0 (teleporter vtable 82315390
// slot 9) with the goal's World and locator: BeforeRetailTeleport keeps that
// hop in the city (nsv_goal_locators).
// Here: the package's challenges never reach a filter where they are hidden
// (other maps, other Skate 2 streams), and on their own stream the 'active'
// test answers true for the playable goals.
namespace {
constexpr uint64_t kChallengesClass = 0x8876E0B556740E36ull;  // h64("challenges")
thread_local uint64_t t_map_item = 0;       // package goal whose map filter runs now
thread_local int t_active_query = 0;        // inside IsChallengeActive: 1 = want the key, 2 = got it
thread_local uint64_t t_active_key = 0;
std::mutex map_listing_mutex;
std::unordered_set<uint64_t> map_listing_logged;
std::atomic<uint64_t> map_listing_hidden{0};
}  // namespace

extern "C" REX_FUNC(sub_82D0CD20) {  // map listing: does item r5 pass filter r4?
  uint64_t cls = 0, key = 0;
  const bool challenge = !nsv_challenge_keys.empty() && GuestU64(base, ctx.r5.u32, cls) && cls == kChallengesClass &&
                         GuestU64(base, ctx.r5.u32 + 8, key);
  const bool ours = challenge && nsv_challenge_keys.contains(key);
  // Round 396 (user: 'Yes, list them'): on a Skate 2 map the Challenge Map lists every Skate 2 map's playable goals
  // (the DLC maps' goals in New San Van and the other way round); Start on one from another map reloads into its
  // map (PackageGoalStartElsewhere). Its own hull, volumes and world queries stay on its own map
  // (NsvChallengeHidden); teleports and groups, and every package goal on Skate 3's maps, stay out as before.
  const bool listed_elsewhere = ours && !NsvChallengesHidden() && nsv_listed_goals.contains(key) &&
                                nsv_goals_placed.contains(key) &&
                                [&] {
                                  const auto it = nsv_challenge_streams.find(key);
                                  return StreamIndex(it == nsv_challenge_streams.end() ? std::string("BAM")
                                                                                        : it->second) >= 0;
                                }();
  if (ours && NsvChallengeHidden(key) && !listed_elsewhere) {
    ctx.r3.u64 = 0;  // never shown off its own map (the Lua filter does not run, nothing pushed)
    if (map_listing_hidden.fetch_add(1) == 0 && REXCVAR_GET(skate3_skate2_goals_log))
      REXLOG_INFO("skate2-goals: New San Van challenges left out of this map's Challenge Map");
    return;
  }
  // User, log 366: in a Skate 2 map the Challenge Map lists only that map's Skate 2 goals. Skate
  // 3's challenges (and the map's locations, which are not challenges) stay as they are elsewhere.
  if (challenge && !ours && !NsvChallengesHidden() && REXCVAR_GET(skate3_skate2_goals_challenge_map)) {
    ctx.r3.u64 = 0;
    static std::atomic<bool> logged{false};
    if (REXCVAR_GET(skate3_skate2_goals_log) && !logged.exchange(true))
      REXLOG_INFO("skate2-goals: Skate 3's challenges left out of the Challenge Map in New San Van");
    return;
  }
  const uint64_t saved = t_map_item;
  t_map_item = ours && nsv_listed_goals.contains(key) ? key : 0;
  const uint32_t filter = ctx.r4.u32;
  __imp__sub_82D0CD20(ctx, base);
  t_map_item = saved;
  // User, log 382: the Challenge Map has no S.K.A.T.E. category for New San Van's S.K.A.T.E. games.
  // Each filter's verdict on each package goal, once (goals log): which filter drops them.
  if (ours && REXCVAR_GET(skate3_skate2_goals_log)) {
    uint64_t filter_key = 0;
    GuestU64(base, filter + 8, filter_key);
    static std::unordered_set<uint64_t> verdicts;
    std::lock_guard lock(map_listing_mutex);
    if (verdicts.size() < 4096 && verdicts.insert(key * 31 + filter).second) {
      const auto it = nsv_challenge_names.find(key);
      REXLOG_INFO("skate2-goals: map filter {:08X} ({:016X}) {} {}", filter, filter_key,
                  ctx.r3.u32 ? "passes" : "drops", it == nsv_challenge_names.end() ? "?" : it->second);
    }
  }
}

// Round 408 (user: Skate 2 races "Own It only, remove the Kill It line too"). sub_82641F58(challenge handle r3,
// float* r4) reads a race's Kill It time (challenge_global_data 59D3D4996319A190) for the front end: whether it
// resolves decides whether a race (ChallengeType 19) has a Kill It tier (sub_8264C9C8 at 8264CD68) and the
// "Win The Race In Under" line with the time (8264D1CC, ID_OBJECTIVE_DEATH_RACE_KILL). The attribute resolves
// through the parent records, so a race can't leave it out: Skate 3's 'races' group holds 120. skate2_race_goals
// sets 0.0 on every Skate 2 race (Skate 2's races have no Kill It time; every Skate 3 race has 60-130 s); a Kill
// It time that is not above 0 reads as none, as race_shared's own 'KilledItTime > 0' check treats the heat's.
extern "C" REX_FUNC(sub_82641F58) {
  const uint32_t out = ctx.r4.u32;
  __imp__sub_82641F58(ctx, base);
  uint32_t bits = 0;
  if ((ctx.r3.u32 & 0xFF) == 0 || !GuestU32(base, out, bits)) return;
  float seconds;
  std::memcpy(&seconds, &bits, sizeof(seconds));
  if (!(seconds > 0.0f)) ctx.r3.u64 = 0;
}

// Round 410 (user: the sign-up "still cycles from Own It to Kill It with the Kill It space blank").
// sub_827CDA70(challenge id r3) = "is this challenge killable" for the front end: the Lua bindings
// IsChallengeKillable / IsCurrentChallengeKillable (825BF068 / 825BF220, 825BF0B8), the killable count at
// 825B0884 and 82648D34. challenge_info (the sign-up poster and the map panel) cycles Own It / Kill It when
// it says yes. It answers yes for every race (ChallengeType 19) without looking further, and for anything
// else when the challenge has a Kill It objective list (sub_82641FD8). A race's Kill It is its time: the
// same check as sub_8264C9C8's Kill It objective count (8264CD68) applies here, so a race whose Kill It time
// does not resolve above 0 (sub_82641F58 above) is not killable. Every Skate 3 race has one (60-130 s), so
// only the Skate 2 races (0.0) change. Same frame as the original: handle at +0x50 of a 0x70-byte frame.
constexpr uint64_t kChallengeGlobalDataClass = 0xA4F35B159D7432B5ull;  // h64("challenge_global_data")
extern "C" REX_FUNC(sub_827CDA70) {
  const uint64_t id = ctx.r3.u64;
  const uint32_t sp = ctx.r1.u32;
  __imp__sub_827CDA70(ctx, base);
  if ((ctx.r3.u32 & 0xFF) == 0 || sp < 0x10000) return;
  auto call = ctx;
  call.r3.u64 = kChallengeGlobalDataClass;
  call.r4.u64 = id;
  sub_82B69B08(call, base);
  const uint32_t collection = call.r3.u32;
  const uint32_t frame = (sp - 0x70) & ~15u;
  REX_STORE_U32(frame, sp);
  const uint32_t handle = frame + 0x50, seconds = frame + 0x58;
  call = ctx;
  call.r1.u64 = frame;
  call.r3.u64 = handle;
  call.r4.u64 = collection;
  sub_82B6CC78(call, base);
  uint32_t record = 0;
  if (!GuestU32(base, handle, record) || record == 0) return;
  call = ctx;
  call.r1.u64 = frame;
  call.r3.u64 = handle;
  sub_824639E8(call, base);  // -> ChallengeType
  uint32_t type = 0;
  bool no_kill_time = false;
  if (GuestU32(base, call.r3.u32, type) && type == 0x13) {
    REX_STORE_U32(seconds, 0);
    call = ctx;
    call.r1.u64 = frame;
    call.r3.u64 = handle;
    call.r4.u64 = seconds;
    sub_82641F58(call, base);  // The override above: no Kill It time unless above 0.
    no_kill_time = (call.r3.u32 & 0xFF) == 0;
  }
  if (GuestU32(base, handle, record) && record != 0) {
    call = ctx;
    call.r1.u64 = frame;
    call.r3.u64 = record;
    sub_82B69978(call, base);
  }
  if (no_kill_time) ctx.r3.u64 = 0;
}

extern "C" REX_FUNC(sub_82B73AC0) {  // h64(string r3, length r4)
  __imp__sub_82B73AC0(ctx, base);
  if (t_active_query == 1) {
    t_active_key = ctx.r3.u64;
    t_active_query = 2;
  }
}

extern "C" REX_FUNC(sub_827D0C40) {  // Lua ChallengeStatus.IsChallengeActive(name) -> bool
  const uint32_t lua = ctx.r3.u32;
  const bool asked = t_map_item != 0 && REXCVAR_GET(skate3_skate2_goals_challenge_map);
  if (asked) {
    t_active_query = 1;
    t_active_key = 0;
  }
  __imp__sub_827D0C40(ctx, base);
  if (!asked) return;
  const bool same = t_active_query == 2 && t_active_key == t_map_item;
  t_active_query = 0;
  uint32_t top = 0, value = 0;
  if (!same || !GuestU32(base, lua + 8, top) || !GuestU32(base, top - 8, value) || value != 0) return;
  StoreGuestU32(base, top - 8, 1);  // the boolean IsChallengeActive pushed
  if (!REXCVAR_GET(skate3_skate2_goals_log)) return;
  std::lock_guard<std::mutex> lock(map_listing_mutex);
  if (map_listing_logged.size() < 160 && map_listing_logged.insert(t_map_item).second) {
    const auto it = nsv_challenge_names.find(t_map_item);
    REXLOG_INFO("skate2-goals: Challenge Map lists {} as active", it == nsv_challenge_names.end() ? "?" : it->second);
  }
}

// Sample bank loader (slot r4, resident r5, path r6: a disc archive formatted
// as "data\%s|", or with r7 = 1 a package folder as is). Package banks load
// rarely (a DLC world's bank, the goal voices): one line each with
// skate3_skate2_goals_log.
// Speech requests (sub_824A4EE8: manager r3, speaker r4, line r5, r6, r7 ->
// r3; lines >= 5000 and speaker 40 take their own branches) and sample
// lookups (sub_824A63F0: manager, speaker r4, line r5 -> 2 = not loaded).
// Log 349: the goal voice bank loaded (slot 3; Skate 2 Reda = speaker 40,
// lines 5035...) yet the Lilypads intro stayed silent. One line per distinct
// speaker/line with skate3_skate2_goals_log, at most 160.
static void LogSpeechRequest(const char* what, uint32_t speaker, uint32_t line, uint32_t r6, uint32_t r7,
                             uint32_t result, uint32_t caller) {
  static std::mutex mutex;
  static std::unordered_set<uint64_t> seen;
  std::lock_guard<std::mutex> lock(mutex);
  const uint64_t key = (uint64_t(what[0]) << 56) | (uint64_t(speaker & 0xFFFF) << 32) | line;
  if (seen.size() >= 160 || !seen.insert(key).second) return;
  REXLOG_INFO("skate2-goals: speech {} speaker {} line {} (r6 {:08X} r7 {:08X}) -> {} from {:08X}", what, speaker,
              line, r6, r7, result, caller);
}

extern "C" REX_FUNC(sub_824A4EE8) {
  const uint32_t speaker = ctx.r4.u32, line = ctx.r5.u32, r6 = ctx.r6.u32, r7 = ctx.r7.u32;
  const uint32_t caller = uint32_t(ctx.lr);
  __imp__sub_824A4EE8(ctx, base);
  if (REXCVAR_GET(skate3_skate2_goals_log)) LogSpeechRequest("request", speaker, line, r6, r7, ctx.r3.u32, caller);
}

extern "C" REX_FUNC(sub_824A63F0) {
  const uint32_t speaker = ctx.r4.u32, line = ctx.r5.u32, caller = uint32_t(ctx.lr);
  __imp__sub_824A63F0(ctx, base);
  if (REXCVAR_GET(skate3_skate2_goals_log)) LogSpeechRequest("lookup", speaker, line, 0, 0, ctx.r3.u32, caller);
}

// Career prerequisite check (prerequisite object vtable +4 = sub_827CEEC0,
// object r3, &challenge key r4): met when the object's vt8 says prerequisites
// are off, else when the key is in the career's unlocked list ([obj+68], nodes
// with the key at +8). Log 356: the goal-arrow query 82D5402C rejected all 22
// New San Van goals on this term alone (flags and World passed); a goal enters
// the list only when its spot is found, and New San Van saves nothing.
extern "C" REX_FUNC(sub_827CEEC0) {
  uint64_t key = 0;
  const bool ours = REXCVAR_GET(skate3_skate2_goal_arrows) && !nsv_challenge_keys.empty() &&
                    skate3::world_loading::IsSkate2Gameplay() && GuestU64(base, ctx.r4.u32, key) &&
                    nsv_challenge_keys.contains(key);
  __imp__sub_827CEEC0(ctx, base);
  if (!ours || (ctx.r3.u32 & 0xFF)) return;
  ctx.r3.u64 = 1;
  static std::atomic<bool> logged{false};
  if (REXCVAR_GET(skate3_skate2_goals_log) && !logged.exchange(true))
    REXLOG_INFO("skate2-goals: New San Van goals count as unlocked for the career prerequisite check (arrows shown)");
}

// World-wide goals on arrival in New San Van (log 353: the lighthouse teleport
// had no marker and its trigger never fired although the skater stood in it).
// Teleports start only from the challenge manager's global pass (sub_82BD17C0
// -> sub_82BD18C0 -> query 82BD19B4), after which the teleport's own update
// (sub_82BD0E98 -> vt80) requests its hull. The pass runs when a goal session
// starts (sub_82551E58 -> sub_82552650, only when the game MODE changes, from
// sub_82552750) and on goal events. Free skate in Downtown and free skate in
// New San Van are the same mode, and the Downtown pass ran while the package's
// goals were held off that map, so on arrival nothing started the teleport:
// log 352 got it at 09:53 only by a menu query, log 353 at 11:14 only when the
// Lilypads trigger fired. Run the same refresh once per New San Van visit,
// from the manager's own update on the game thread.
std::atomic<uint64_t> nsv_goal_refresh_world{0};
extern "C" REX_FUNC(sub_82BD0E98) {  // challenge manager update (manager r3, dt r4)
  const uint32_t manager = ctx.r3.u32;
  __imp__sub_82BD0E98(ctx, base);
  if (!REXCVAR_GET(skate3_skate2_goals) || nsv_challenge_keys.empty() ||
      !skate3::world_loading::IsSkate2Gameplay() || loaded_stream.load() < 0) {
    return;
  }
  const uint64_t world = skate3::world_loading::RenderWorldIdentity();
  if (world == 0 || nsv_goal_refresh_world.exchange(world) == world) return;
  auto call = ctx;
  call.r3.u32 = manager;
  sub_82BD17C0(call, base);
  if (REXCVAR_GET(skate3_skate2_goals_log))
    REXLOG_INFO("skate2-goals: New San Van arrival: refreshed the world-wide goals (teleports) of manager {:08X}",
                manager);
}

// A goal's tDMOResetInfo take-out (modes 1/2, start handler sub_8255EA68) calls
// the DMO manager's vt+36 = sub_82C51540(manager, volume, enable 0): every
// movable object whose bounds meet the volume gets flag byte +152 bit 0x80
// (enabled) = 0, the hull's own props included; the end handler sub_8255EEB8
// puts them back (mode 1: vt+36(volume, 1); mode 2 restores what the start
// saved). A hull's objects spawn enabled (sub_82C4F228 sets 0x80 on every
// object of its list), and Skate 2's challenge start leaves its hull's props in
// place (log 412: with the take-out ported Projects Picnic had none; round 402,
// log 494: without it Can You Spell Girl's trick area kept the world's picnic
// table inside the mission's own kicker, plus a rail, couch, barriers and
// pallets, and the AI skaters ran off on foot). So objects of the package's
// mission hulls (goals.txt "dmo <key> <hull>", the manager's map key) keep
// their enabled bit through a take-out. Map at manager+36: buckets [+40],
// count [+44], node {u64 key, +8 object, +16 next} (sub_82C4EEC8 looks up
// by key the same way).
extern "C" REX_FUNC(sub_82C51540) {
  const uint32_t manager = ctx.r3.u32, volume = ctx.r4.u32;
  const bool take_out = (ctx.r5.u32 & 1) == 0;
  std::vector<std::pair<uint32_t, uint64_t>> kept;  // object, key
  uint32_t buckets = 0, count = 0, seen = 0;
  if (take_out && !nsv_mission_dmos.empty() && !NsvChallengesHidden() && GuestU32(base, manager + 40, buckets) &&
      GuestU32(base, manager + 44, count) && buckets && count < 0x100000) {
    for (uint32_t i = 0; i < count && seen < 200000; ++i) {
      uint32_t node = 0;
      if (!GuestU32(base, buckets + i * 4, node)) break;
      for (uint32_t steps = 0; node && steps < 4096 && seen < 200000; ++steps, ++seen) {
        uint64_t key = 0;
        uint32_t object = 0, next = 0;
        if (!GuestU64(base, node, key) || !GuestU32(base, node + 8, object) || !GuestU32(base, node + 16, next))
          break;
        if (object >= 0x10000 && nsv_mission_dmos.contains(key) && (base[object + 152] & 0x80))
          kept.emplace_back(object, key);
        node = next;
      }
    }
  }
  __imp__sub_82C51540(ctx, base);
  for (const auto& [object, key] : kept) base[object + 152] |= 0x80;
  if (take_out && REXCVAR_GET(skate3_skate2_goals_log) && !nsv_mission_dmos.empty()) {
    static std::atomic<int> lines{0};
    if (lines.fetch_add(1) < 32) {
      std::string hulls;
      for (const auto& [object, key] : kept) {
        const auto& hull = nsv_mission_dmos.at(key);
        if (hulls.find(hull) == std::string::npos) hulls += (hulls.empty() ? "" : ",") + hull;
      }
      REXLOG_INFO("skate2-goals: DMO take-out (manager {:08X}, volume {:08X}): {} map entries, kept {} mission "
                  "objects enabled ({})", manager, volume, seen, kept.size(), hulls.empty() ? "none" : hulls);
    }
  }
}

// Round 439 (user, TEST 438: The Streets Are Calling's second objective, a nollie into a grind on a picnic table,
// had no table at the marker; Closing the Circuit's kicker ramp, also a movable prop of its goal hull, was there).
// The table is its hull's one movable object (EB001D 'PinNicTable_Medium_DMO_1001', key F73D3249821F8247,
// definition 00017FB3, model 00014641: the same as New San Van's 36 world tables), inside objective 2's volume
// 00074BCC. That film resets its boundary's movables at the start (Skate 2 tDMOResetInfo mode 0, the manager's
// vt+0x18 sub_82C511E0); Closing the Circuit has no reset, Over The Rainbow takes them out (mode 2). Log 534:
// Over The Rainbow's take-out found none of its hull's movables in the manager 0.6 s after the hull request, so
// hull movables spawn after the start. Not found yet which step drops the table, so the goals log follows the
// package hulls' movables through each step: a stream registering a hull's spawn list (sub_8285B080: spawned
// now, deferred to the running challenge's list +0x688, or skipped when no challenge runs), the list spawn
// (sub_82C4F228), the challenge start (sub_8255EA68: deferred lists; +0x898 asks sub_8255F960 to spawn them),
// the deferred spawn, the restart spawn (sub_8255EBE0) and a boundary reset. Each line lists the hull movables in
// the manager's map (enabled bit 0x80 of +152, position +0x30, home +0x70). 60 lines a goal.
namespace {
std::mutex dmo_trace_mutex;
uint32_t dmo_trace_epoch = 0;
int dmo_trace_lines = 0;

float DmoF32(uint8_t* base, uint32_t address) {
  uint32_t bits = 0;
  GuestU32(base, address, bits);
  float value;
  std::memcpy(&value, &bits, 4);
  return value;
}

bool DmoTraceOn() {
  return REXCVAR_GET(skate3_skate2_goals_log) && !nsv_mission_dmos.empty();
}

// The package hull a spawn list belongs to (count +4, records +12, 0x80 bytes each, key +96), or "".
std::string DmoListHull(uint8_t* base, uint32_t list) {
  uint32_t count = 0, first = 0;
  if (list < 0x10000 || !GuestU32(base, list + 4, count) || !GuestU32(base, list + 12, first) || count > 4096)
    return {};
  for (uint32_t i = 0; i < count; ++i) {
    uint64_t key = 0;
    if (!GuestU64(base, first + i * 0x80 + 96, key)) break;
    if (auto it = nsv_mission_dmos.find(key); it != nsv_mission_dmos.end()) return it->second;
  }
  return {};
}

// The package hulls' movables in the manager's map (+36: buckets +40, count +44, node {u64 key, +8 object,
// +16 next}), at most 6 listed.
std::string DmoMissionState(uint8_t* base, uint32_t manager) {
  uint32_t buckets = 0, count = 0, seen = 0, found = 0;
  if (manager < 0x10000 || !GuestU32(base, manager + 40, buckets) || !GuestU32(base, manager + 44, count) ||
      !buckets || count >= 0x100000)
    return "no movable-object map";
  std::string listed;
  for (uint32_t i = 0; i < count && seen < 200000; ++i) {
    uint32_t node = 0;
    if (!GuestU32(base, buckets + i * 4, node)) break;
    for (uint32_t steps = 0; node && steps < 4096 && seen < 200000; ++steps, ++seen) {
      uint64_t key = 0;
      uint32_t object = 0, next = 0, flags = 0, held = 0;
      if (!GuestU64(base, node, key) || !GuestU32(base, node + 8, object) || !GuestU32(base, node + 16, next))
        break;
      auto it = nsv_mission_dmos.find(key);
      // Round 441 (user, TEST 440: Projects Picnic's quarter pipe under the awning not seen, while log 536 had all
      // five on at their homes; The Streets Are Calling's table, the same state in 439, had no model): the first
      // 64 words of each hull movable once per goal, to compare one that draws with one that does not.
      if (it != nsv_mission_dmos.end() && object >= 0x10000) {
        static std::unordered_set<uint64_t> dumped;
        static uint32_t dumped_epoch = ~0u;
        const uint32_t now = goal_trace_epoch.load(std::memory_order_relaxed);
        if (dumped_epoch != now) {
          dumped_epoch = now;
          dumped.clear();
        }
        if (dumped.size() < 8 && dumped.insert(key).second) {
          std::string words;
          for (uint32_t w = 0; w < 64; ++w) {
            uint32_t v = 0;
            GuestU32(base, object + w * 4, v);
            words += fmt::format("{}{:08X}", w % 8 ? " " : (w ? " | " : ""), v);
          }
          REXLOG_INFO("skate2-goals: hull movable {:016X} ({}) object {:08X}: {}", key, it->second, object, words);
        }
      }
      if (it != nsv_mission_dmos.end() && object >= 0x10000 && ++found <= 6) {
        GuestU32(base, object + 152, flags);
        GuestU32(base, object + 148, held);
        listed += fmt::format("; {:016X} ({}) {} at ({:.2f}, {:.2f}, {:.2f}) home ({:.2f}, {:.2f}, {:.2f}) "
                              "flags {:02X} held {:08X}", key, it->second, (flags >> 24) & 0x80 ? "on" : "OFF",
                              DmoF32(base, object + 0x30), DmoF32(base, object + 0x34), DmoF32(base, object + 0x38),
                              DmoF32(base, object + 0x70), DmoF32(base, object + 0x74), DmoF32(base, object + 0x78),
                              flags >> 24, held);
      }
      node = next;
    }
  }
  return fmt::format("{} hull movables in the map ({} entries){}", found, seen, listed);
}

void DmoChallengeLine(uint8_t* base, uint32_t challenge, const char* step) {
  if (!DmoTraceOn() || !skate3::world_loading::IsSkate2Gameplay() || challenge < 0x10000) return;
  uint32_t begin = 0, end = 0, pending = 0, manager = 0;
  GuestU32(base, challenge + 0x688, begin);
  GuestU32(base, challenge + 0x68C, end);
  GuestU32(base, challenge + 0x898, pending);
  GuestU32(base, challenge + 0x22C, manager);
  std::string keys;
  const uint32_t lists = end >= begin && end - begin < 0x400 ? (end - begin) / 8 : 0;
  for (uint32_t i = 0; i < lists && i < 4; ++i) {
    uint64_t key = 0;
    if (GuestU64(base, begin + i * 8, key)) keys += fmt::format(" {:016X}", key);
  }
  std::lock_guard lock(dmo_trace_mutex);
  if (!GoalTraceLine(dmo_trace_epoch, dmo_trace_lines, 60)) return;
  REXLOG_INFO("skate2-goals: hull movables: challenge {:08X} {}: {} deferred lists{}, spawn pending {:08X}; {}",
              challenge, step, lists, keys, pending, DmoMissionState(base, manager));
}
}  // namespace

// A stream registers its assets (world r3, entries r4 = {begin, end} of entry pointers, flags r5); an entry
// (+0 key, +8 type, +12 data) of type 31 is a movable-object spawn list. Flags 0x4 without 0x100: the list goes to
// the running challenge's list (+0x688 of [[world+0xDC]+0x1B8], running = byte +0x1C 1), nothing when none runs;
// otherwise sub_82C4EFF0 spawns and registers it now (manager [[world+0xD4]+0x9240]).
extern "C" REX_FUNC(sub_8285B080) {
  const uint32_t world = ctx.r3.u32, assets = ctx.r4.u32, flags = ctx.r5.u32;
  std::vector<std::pair<uint64_t, std::string>> lists;
  std::string branch;
  if (DmoTraceOn()) {
    uint32_t begin = 0, end = 0;
    if (GuestU32(base, assets, begin) && GuestU32(base, assets + 4, end) && begin <= end && end - begin < 0x4000) {
      for (uint32_t at = begin; at < end; at += 4) {
        uint32_t entry = 0, type = 0, data = 0;
        uint64_t key = 0;
        if (!GuestU32(base, at, entry) || !GuestU32(base, entry + 8, type) || type != 31) continue;
        if (!GuestU64(base, entry, key) || !GuestU32(base, entry + 12, data)) continue;
        std::string hull = DmoListHull(base, data);
        if (!hull.empty()) lists.emplace_back(key, std::move(hull));
      }
    }
    if (!lists.empty()) {
      if ((flags & 4) && !(flags & 0x100)) {
        uint32_t holder = 0, challenge = 0, state = 0;
        const bool running = GuestU32(base, world + 0xDC, holder) && GuestU32(base, holder + 0x1B8, challenge) &&
                             GuestU32(base, challenge + 0x1C, state) && (state >> 24) == 1;
        branch = running ? fmt::format("deferred to the running challenge {:08X}", challenge)
                         : fmt::format("SKIPPED: no running challenge ({:08X})", challenge);
      } else {
        branch = "spawned now";
      }
    }
  }
  __imp__sub_8285B080(ctx, base);
  if (lists.empty()) return;
  uint32_t holder = 0, manager = 0;
  GuestU32(base, world + 0xD4, holder);
  GuestU32(base, holder + 0x9240, manager);
  std::lock_guard lock(dmo_trace_mutex);
  for (const auto& [key, hull] : lists) {
    if (GoalTraceLine(dmo_trace_epoch, dmo_trace_lines, 60))
      REXLOG_INFO("skate2-goals: hull movables: {} registers spawn list {:016X} (flags {:X}): {}; {}", hull, key,
                  flags, branch, DmoMissionState(base, manager));
  }
}

// A spawn list's objects created (manager r3, list r4, r5: keep an existing object / take a saved transform).
extern "C" REX_FUNC(sub_82C4F228) {
  const uint32_t manager = ctx.r3.u32, list = ctx.r4.u32, keep = ctx.r5.u32 & 0xFF;
  std::string hull = DmoTraceOn() ? DmoListHull(base, list) : std::string();
  __imp__sub_82C4F228(ctx, base);
  if (hull.empty()) return;
  const uint32_t result = ctx.r3.u32 & 0xFF;
  std::lock_guard lock(dmo_trace_mutex);
  if (GoalTraceLine(dmo_trace_epoch, dmo_trace_lines, 60))
    REXLOG_INFO("skate2-goals: hull movables: {}'s spawn list created (keep existing {}) -> {}; {}", hull, keep,
                result, DmoMissionState(base, manager));
}

extern "C" REX_FUNC(sub_8255EA68) {  // challenge start: tDMOResetInfo, then +0x898 when lists are deferred
  const uint32_t challenge = ctx.r3.u32;
  __imp__sub_8255EA68(ctx, base);
  DmoChallengeLine(base, challenge, "start");
}

extern "C" REX_FUNC(sub_8255EBE0) {  // challenge restart: tDMOResetInfo, then (r5) its deferred lists spawn
  const uint32_t challenge = ctx.r3.u32, spawn = ctx.r5.u32 & 0xFF;
  __imp__sub_8255EBE0(ctx, base);
  DmoChallengeLine(base, challenge, spawn ? "restart, deferred lists spawned" : "restart");
}

extern "C" REX_FUNC(sub_8255F960) {  // deferred lists spawn when +0x898 is set
  const uint32_t challenge = ctx.r3.u32;
  uint32_t pending = 0;
  const bool trace = DmoTraceOn() && GuestU32(base, challenge + 0x898, pending) && pending;
  __imp__sub_8255F960(ctx, base);
  if (trace) DmoChallengeLine(base, challenge, "deferred lists spawned");
}

extern "C" REX_FUNC(sub_82C511E0) {  // DMO manager vt+0x18: reset the movables in a boundary (mode 0)
  const uint32_t manager = ctx.r3.u32, volume = ctx.r4.u32;
  __imp__sub_82C511E0(ctx, base);
  if (!DmoTraceOn() || !skate3::world_loading::IsSkate2Gameplay()) return;
  std::lock_guard lock(dmo_trace_mutex);
  if (GoalTraceLine(dmo_trace_epoch, dmo_trace_lines, 60))
    REXLOG_INFO("skate2-goals: hull movables: boundary reset (manager {:08X}, volume {:08X}); {}", manager, volume,
                DmoMissionState(base, manager));
}

// Own the Spot script trace (skate3_skate2_goals_log). The goal logic is the
// compiled Lua state graph challenge_stategraph/ownthespot_shared_mlui:
// wait_for_trigger -> view_nis -> setup_hud -> challenge_setup ->
// challenge_running -> complete; points count only while running. Lilypads
// never scored (logs 345-357) although its scoring volume fires. Each native
// function the script calls is logged (map, caller), at most 24 lines per
// function, so a Skate 3 spot and Lilypads in one run show where ours stops.
namespace {
// The native's Lua arguments (r3 = lua_State: +8 top, +12 base; 8-byte values {value, type}, float numbers;
// strings: TString, text at +16), e.g. "(2, false, true)". Round 401: which skater each S.K.A.T.E. AI call
// names (log 493: both AIs of Can You Spell Girl? left the trick area every round).
std::string GoalScriptArguments(uint8_t* base, uint32_t lua) {
  uint32_t top = 0, stack = 0;
  if (lua < 0x10000 || !GuestU32(base, lua + 8, top) || !GuestU32(base, lua + 12, stack) || stack < 0x10000 ||
      top < stack || top - stack > 64 || (top - stack) % 8) {
    return "";
  }
  std::string out = "(";
  for (uint32_t at = stack; at < top; at += 8) {
    uint32_t value = 0, type = 0;
    if (!GuestU32(base, at, value) || !GuestU32(base, at + 4, type)) break;
    if (at != stack) out += ", ";
    switch (type) {
      case 0: out += "nil"; break;
      case 1: out += value ? "true" : "false"; break;
      case 3: {
        float number;
        std::memcpy(&number, &value, sizeof(number));
        out += fmt::format("{:g}", number);
        break;
      }
      case 4: {
        std::string text;
        for (uint32_t i = 0; i < 40; ++i) {
          char c = 0;
          if (!skate3::native_scene::GuestTryCopy(&c, base + value + 16 + i, 1) || !c) break;
          text.push_back(c >= 32 && c < 127 ? c : '?');
        }
        out += "'" + text + "'";
        break;
      }
      case 5: out += "table"; break;
      default: out += fmt::format("type {}", type); break;
    }
  }
  return out + ")";
}

void TraceGoalScript(const char* name, uint32_t caller, uint8_t* base, uint32_t lua) {
  if (!REXCVAR_GET(skate3_skate2_goals_log)) return;
  static std::mutex mutex;
  static std::unordered_map<std::string, int> counts;
  std::lock_guard<std::mutex> lock(mutex);
  if (std::strcmp(name, "SetupObjectiveHUDData") == 0) goal_trace_epoch.fetch_add(1, std::memory_order_relaxed);
  static uint32_t epoch = 0;
  if (epoch != goal_trace_epoch.load(std::memory_order_relaxed)) {
    epoch = goal_trace_epoch.load(std::memory_order_relaxed);
    counts.clear();
  }
  if (counts[name]++ >= 24) return;
  REXLOG_INFO("skate2-goals: goal script [{}] {}{} (from {:08X})",
              skate3::world_loading::IsSkate2Gameplay() ? "nsv" : "s3", name, GoalScriptArguments(base, lua),
              caller);
}
}  // namespace
// luaL_error(L, fmt, ...) (r4 format, varargs r5..r10): every argument/type
// check of a native ends here. Outside a protected call the error reaches
// luaD_throw's panic path and exit(): log 399's Cougar Mtn. Massacre ended
// that way (Map.AddRaceCheckPoint got nil, "kUInt64MetaTable expected"; exit
// ran the static destructors, the animation runtime was torn down and the
// render thread crashed on it). The formatted message is logged (goals log,
// capped) so a script error names itself instead of surfacing as a crash.
// Log 400: the next race start ended the same way through the VM instead
// (luaV_gettable -> luaG_typeerror -> luaG_runerror sub_82915DA0 ->
// luaG_errormsg -> luaD_throw -> exit), with no luaL_error line. Both message
// builders are logged (goals log, capped), and luaD_throw's fatal path (no
// error handler: [L+96] == 0) always logs the error object before exit().
namespace {
std::string GuestCallerChain(uint8_t* base, uint32_t frame);  // defined with the AI slot traces below

// printf-style text from a guest format string and its integer/pointer varargs (r5..r10).
std::string FormatGuestVarargs(uint8_t* base, uint32_t format, const uint32_t (&args)[6]) {
  const std::string fmt_text = GuestString(base, format);
  std::string message;
  size_t next = 0;
  for (size_t i = 0; i < fmt_text.size(); ++i) {
    if (fmt_text[i] != '%' || i + 1 >= fmt_text.size()) {
      message.push_back(fmt_text[i]);
      continue;
    }
    const char spec = fmt_text[++i];
    if (spec == '%') {
      message.push_back('%');
    } else if (next >= std::size(args)) {
      message += "?";
    } else if (spec == 's') {
      message += GuestString(base, args[next++]);
    } else if (spec == 'd' || spec == 'i') {
      message += std::to_string(int32_t(args[next++]));
    } else if (spec == 'c') {
      message.push_back(char(args[next++]));
    } else {
      message += fmt::format("<%{} {:08X}>", spec, args[next++]);
    }
  }
  return message;
}

void LogLuaErrorFormat(const char* where, PPCContext& ctx, uint8_t* base) {
  if (!REXCVAR_GET(skate3_skate2_goals_log)) return;
  static std::atomic<int> lines{0};
  if (lines.fetch_add(1, std::memory_order_relaxed) >= 48) return;
  const uint32_t args[6] = {ctx.r5.u32, ctx.r6.u32, ctx.r7.u32, ctx.r8.u32, ctx.r9.u32, ctx.r10.u32};
  REXLOG_WARN("lua-error ({}): {} (from {:08X}; callers{})", where, FormatGuestVarargs(base, ctx.r4.u32, args),
              uint32_t(ctx.lr), GuestCallerChain(base, ctx.r1.u32));
}
}  // namespace

// luaL_error(L, fmt, ...): argument/type checks of natives.
extern "C" REX_FUNC(sub_829135E8) {
  LogLuaErrorFormat("native", ctx, base);
  __imp__sub_829135E8(ctx, base);
}

// luaG_runerror(L, fmt, ...): VM errors ("attempt to index field 'X' (a nil value)", ...).
extern "C" REX_FUNC(sub_82915DA0) {
  LogLuaErrorFormat("script", ctx, base);
  __imp__sub_82915DA0(ctx, base);
}

// luaD_throw(L, errcode): with no error handler ([L+96] == 0) Lua calls the
// panic function and exit(). Lua 5.1 layout here: L->top at +8, 8-byte
// TValues {value, tt}; a string (tt 4) points at a TString whose length is at
// +12 and characters at +16.
extern "C" REX_FUNC(sub_8291B6C8) {
  uint32_t handler = 1;
  if (GuestU32(base, ctx.r3.u32 + 96, handler) && handler == 0) {
    uint32_t top = 0, value = 0, tag = 0, length = 0;
    std::string text = "<not a string>";
    if (GuestU32(base, ctx.r3.u32 + 8, top) && GuestU32(base, top - 8, value) && GuestU32(base, top - 4, tag) &&
        tag == 4 && GuestU32(base, value + 12, length)) {
      text.clear();
      for (uint32_t i = 0; i < std::min<uint32_t>(length, 400); ++i) {
        char c = 0;
        if (!skate3::native_scene::GuestTryCopy(&c, base + value + 16 + i, 1)) break;
        text.push_back(c >= 32 && c < 127 ? c : '?');
      }
    }
    REXLOG_ERROR("lua-error: unprotected Lua error (status {}), the game exits now: {} (callers{})", ctx.r4.u32,
                 text, GuestCallerChain(base, ctx.r1.u32));
  }
  __imp__sub_8291B6C8(ctx, base);
}
#define GOAL_SCRIPT_TRACE(address, name)   extern "C" REX_FUNC(sub_##address) {     TraceGoalScript(name, uint32_t(ctx.lr), base, ctx.r3.u32);     GoalBlackOnScript(name);     __imp__sub_##address(ctx, base);   }
GOAL_SCRIPT_TRACE(827D0960, "Challenge.ActivateChallenge")
GOAL_SCRIPT_TRACE(82856F30, "ChallengePresentation.StartPresentation")
GOAL_SCRIPT_TRACE(82838CA0, "HUD.RegisterHUD")
GOAL_SCRIPT_TRACE(82851C48, "SetupObjectiveHUDData")
GOAL_SCRIPT_TRACE(82C61100, "Objectives.ChangeObjectivePointsRequirement")
GOAL_SCRIPT_TRACE(82C61500, "Objectives.SetEvaluationStatus")
GOAL_SCRIPT_TRACE(82840600, "NotifyChallengeRunning")
// AI natives of objectives_shared (films/photos with competitors; name table at 0x82314xxx).
GOAL_SCRIPT_TRACE(8284A248, "SpawnAIAtLocation")
GOAL_SCRIPT_TRACE(8284ADC8, "PinAI")
GOAL_SCRIPT_TRACE(8284A950, "RepositionAI")
GOAL_SCRIPT_TRACE(8284A918, "UnspawnAI")
GOAL_SCRIPT_TRACE(8283FEF0, "GetChallengeType")
GOAL_SCRIPT_TRACE(8284BC50, "GetNumCompetitors")
GOAL_SCRIPT_TRACE(8284B338, "SelectCharacters")
GOAL_SCRIPT_TRACE(8284A3F0, "GetPathCount")
GOAL_SCRIPT_TRACE(82844648, "ChallengeManager.SetResetScoring")
GOAL_SCRIPT_TRACE(82C65108, "GetAccumulatedPoints (second table)")
GOAL_SCRIPT_TRACE(827D0F98, "Challenge.GetHighScore")
GOAL_SCRIPT_TRACE(827D1108, "Challenge.SetHighScore")
GOAL_SCRIPT_TRACE(828389A0, "Discovery.SetDiscoveryStatus")
GOAL_SCRIPT_TRACE(8283FD00, "Progression.CompleteChallenge")
GOAL_SCRIPT_TRACE(8283D650, "ChallengeCompleted")
// S.K.A.T.E. AI natives (round 393, log 482: Library S.K.A.T.E.'s pro stood idle). Skate 3's 'skate' state graph
// has a leading AI pick a path: FilterReset, FilterPaths(SkateChallengePaths), GetCharacterPercentageWill-
// DoABDTrick, Skate.StartSkatePath; a following AI copies with FollowTrickPattern.
GOAL_SCRIPT_TRACE(8284A598, "FilterReset")
GOAL_SCRIPT_TRACE(8284A4C8, "FilterPaths")
GOAL_SCRIPT_TRACE(8284B770, "GetCharacterPercentageWillDoABDTrick")
GOAL_SCRIPT_TRACE(82847FB8, "Skate.StartSkatePath")
GOAL_SCRIPT_TRACE(8284B108, "FollowTrickPattern")
// Teleport state graph natives (round 397: name the script that reset a nil volume, log 488).
GOAL_SCRIPT_TRACE(82852180, "HUD2.SetupTeleportHUD")
GOAL_SCRIPT_TRACE(82852298, "HUD2.ShowTeleportHUD")
GOAL_SCRIPT_TRACE(828556D8, "Popup.ShowYesNoPopup")
GOAL_SCRIPT_TRACE(82855880, "ShowGenericAttributePopup")
#undef GOAL_SCRIPT_TRACE

// Round 420 (user: "running points" for every New San Van goal with a Kill It target). The films' and photos'
// state graphs (objectives_shared, photo_skate2) show the points box (HUD2 DPO) when the killed-it group has a
// PointRequirement (UseDPOHUD, make_objectives): 0 of the target from the countdown on; each completed objective
// sets it to the group's accumulated points (Objectives.GetAccumulatedPoints) and starts a 1 s timer whose expiry
// sets it back to 0 (challenge_running/timerexpired, DPOTimerID). Skate 2's objectives_shared does the same
// (ChallengeCore chunks 0x181A24 / 0x1568E8), so in both games the total only flashed for a second. For New San Van
// goals the box keeps the total: a 0 the script sends while this attempt has scored is replaced by the last total
// it showed. MakeObjectivesFromGroup (goal start) and ResetObjectives (restart: both groups reset before the box is
// set to 0 again) clear the total. No frame cost: the hooks run on the goal script's own calls.
// Only the films, team films and photos (their HUD group is the goal's Name: nsv_flm_, nsv_afm_, nsv_pho_): Own the
// Spot's box is the current line against a target that changes by stage, and its 0s are meant.
namespace {
std::mutex nsv_running_points_mutex;
std::string nsv_running_points_name;  // HUD group (the goal's Name) the total belongs to
float nsv_running_points = 0.0f;
float nsv_running_points_target = 0.0f;
// Round 457 (user, log 545: The Poop Deck Pool's Kill It box sat at '33 / 1500' for the whole attempt): the goal
// script sets the box from the group whose objective just completed (Objectives.GetAccumulatedPoints(group), then
// HUD2.DPOSetParams against the Kill It target), and an owned photo's replay still runs its Own It group, whose
// objective completes on the first line in the pool. The kept total is the Kill It group's only: the group
// MakeObjectivesFromGroup returned for a live 'ObjectivesKilledIt' (an owned goal's replay; 0 otherwise: every
// total kept as before) and the group of the last GetAccumulatedPoints call.
uint32_t nsv_kill_group = 0;
uint32_t nsv_points_group = 0;

bool KeepsRunningPoints(const std::string& name) {
  return name.starts_with("nsv_flm_") || name.starts_with("nsv_afm_") || name.starts_with("nsv_pho_");
}

void ResetNsvRunningPoints() {
  std::lock_guard<std::mutex> lock(nsv_running_points_mutex);
  nsv_running_points = 0.0f;
  nsv_running_points_target = 0.0f;
  nsv_running_points_name.clear();
}

// Lua argument i (0-based) of a native: {value, type} at base + 8 i; strings: TString, text at +16 (length +12).
bool LuaArgNumber(uint8_t* base, uint32_t lua, uint32_t i, float& out, uint32_t* slot = nullptr) {
  uint32_t top = 0, stack = 0, value = 0, type = 0;
  if (!GuestU32(base, lua + 8, top) || !GuestU32(base, lua + 12, stack) || top < stack + 8 * (i + 1) ||
      !GuestU32(base, stack + 8 * i, value) || !GuestU32(base, stack + 8 * i + 4, type) || type != 3) {
    return false;
  }
  out = std::bit_cast<float>(value);
  if (slot) *slot = stack + 8 * i;
  return true;
}

std::string LuaArgString(uint8_t* base, uint32_t lua, uint32_t i) {
  uint32_t top = 0, stack = 0, value = 0, type = 0, length = 0;
  if (!GuestU32(base, lua + 8, top) || !GuestU32(base, lua + 12, stack) || top < stack + 8 * (i + 1) ||
      !GuestU32(base, stack + 8 * i, value) || !GuestU32(base, stack + 8 * i + 4, type) || type != 4 ||
      !GuestU32(base, value + 12, length) || length > 128) {
    return {};
  }
  std::string text(length, '\0');
  if (length && !skate3::native_scene::GuestTryCopy(text.data(), base + value + 16, length)) return {};
  return text;
}

// Sets HUD group <name>'s points box the way HUD2.DPOSetParams(name, points, target) does (sub_82852D20 without a
// player argument): HUD manager sub_824AD2F0, group = sub_82C10220(manager +240, sub_8296EA10(name)), box =
// sub_8256F348(group), then sub_8266AF68(box, points, target, player) for players 0 and 1. Nothing when the
// group is gone. Runs on a scratch frame 512 bytes below the caller's (the name at frame + 80).
void ShowNsvPointsBox(const PPCContext& ctx, uint8_t* base, const std::string& name, float points, float target) {
  if (name.empty() || name.size() > 128) return;
  PPCContext call = ctx;
  call.r1.u64 = (ctx.r1.u32 - 512u) & ~15u;
  REX_STORE_U32(call.r1.u32, ctx.r1.u32);
  const uint32_t text = call.r1.u32 + 80;
  for (size_t i = 0; i < name.size(); ++i) REX_STORE_U8(text + uint32_t(i), uint8_t(name[i]));
  REX_STORE_U8(text + uint32_t(name.size()), 0);
  sub_824AD2F0(call, base);
  const uint32_t manager = call.r3.u32;
  uint32_t table = 0;
  if (manager < 0x10000 || !GuestU32(base, manager + 240, table) || table < 0x10000) return;
  call.r3.u64 = text;
  sub_8296EA10(call, base);
  call.r4.u64 = call.r3.u32;
  call.r3.u64 = table;
  sub_82C10220(call, base);
  if (call.r3.u32 < 0x10000) return;
  sub_8256F348(call, base);
  const uint32_t box = call.r3.u32;
  if (box < 0x10000) return;
  for (int player = 0; player < 2; ++player) {
    call.r3.u64 = box;
    call.f1.f64 = points;
    call.f2.f64 = target;
    call.r6.s64 = player;
    sub_8266AF68(call, base);
  }
}
}  // namespace

// Round 459 (user: Let's Get Technical shows no markers where its objectives are). MakeObjectivesFromGroup's fifth
// argument is the group's markers switch: it reaches each objective's constructor (sub_82C6D070 r6 ->
// sub_82C726E8's stack byte -> objective +0xF89), which builds the objective's marker group (+0xF84) from its
// VisualIndicators only when that byte is set; sub_82C6E380 then draws an objective's markers while it is live
// (states 2 and 4). objectives_shared's make_objectives passes true for the group the player is after: Own It on a
// first try ('ObjectivesOwned', true), Kill It on an owned goal's replay (Own It false, false; Kill It true, true).
// Skate 3's Kill It parts repeat its Own It parts with their markers. Ours are a points target with no markers, and
// Skate 2 ran a single group, so its part markers (Let's Get Technical's four, vi01-vi04 on its parts; it has no
// Kill It at all) showed on every try. A replay of a goals-package challenge therefore builds its Own It group
// with markers too; goals with goal-level markers (local data VisualIndicators, drawn by countdown/stateenter)
// are unchanged.
namespace {
uint64_t RunningChallengeKey(const PPCContext& ctx, uint8_t* base, uint32_t lua) {
  // sub_828575A8(L): the native's first upvalue, the running challenge's slot (as MakeObjectivesFromGroup reads
  // it); challenge +0x14 is its record instance, the instance's collection holds the key at +0x18.
  PPCContext call = ctx;
  call.r3.u64 = lua;
  sub_828575A8(call, base);
  uint32_t challenge = 0, instance = 0, collection = 0;
  uint64_t key = 0;
  if (call.r3.u32 < 0x10000 || !GuestU32(base, call.r3.u32, challenge) || challenge < 0x10000 ||
      !GuestU32(base, challenge + 0x14, instance) || instance < 0x10000 || !GuestU32(base, instance, collection) ||
      collection < 0x10000 || !GuestU64(base, collection + 0x18, key)) {
    return 0;
  }
  return key;
}
}  // namespace

extern "C" REX_FUNC(sub_82C60CC0) {  // Objectives.MakeObjectivesFromGroup
  TraceGoalScript("Objectives.MakeObjectivesFromGroup", uint32_t(ctx.lr), base, ctx.r3.u32);
  GoalBlackOnScript("Objectives.MakeObjectivesFromGroup");
  ResetNsvRunningPoints();
  const uint32_t lua = ctx.r3.u32;
  // (player, 1, group attribute name, group index, live, ...): log 545, a first try makes ObjectivesOwned live and
  // ObjectivesKilledIt not; an owned goal's replay the other way round.
  const std::string group_name = LuaArgString(base, lua, 2);
  uint32_t top = 0, stack = 0, live_value = 0, live_type = 0;
  const bool live = GuestU32(base, lua + 8, top) && GuestU32(base, lua + 12, stack) && top >= stack + 8 * 5 &&
                    GuestU32(base, stack + 8 * 4, live_value) && GuestU32(base, stack + 8 * 4 + 4, live_type) &&
                    live_type == 1 && live_value != 0;
  if (group_name == "ObjectivesOwned" && live_type == 1 && !live && !nsv_challenge_keys.empty()) {
    const uint64_t key = RunningChallengeKey(ctx, base, lua);
    if (nsv_challenge_keys.contains(key)) {
      REX_STORE_U32(stack + 8 * 4, 1);  // the markers switch (a boolean already)
      if (REXCVAR_GET(skate3_skate2_goals_log)) {
        const auto it = nsv_challenge_names.find(key);
        REXLOG_INFO("skate2-goals: replay of {}: its Own It parts keep their markers",
                    it != nsv_challenge_names.end() ? it->second : fmt::format("{:016X}", key));
      }
    }
  }
  __imp__sub_82C60CC0(ctx, base);
  // It returns the group as a light userdata (sub_82C60CC0's end: {group, 2} pushed).
  uint32_t group = 0, type = 0;
  const bool pushed = ctx.r3.u32 == 1 && GuestU32(base, lua + 8, top) && top >= 8 && GuestU32(base, top - 8, group) &&
                      GuestU32(base, top - 4, type) && type == 2;
  std::lock_guard<std::mutex> lock(nsv_running_points_mutex);
  if (group_name == "ObjectivesKilledIt") {
    nsv_kill_group = pushed && live ? group : 0;  // a first try's Own It box keeps every total (round 420)
  } else if (group_name == "ObjectivesOwned") {
    nsv_kill_group = 0;  // a goal start makes Own It first
  }
  nsv_points_group = 0;
}

// Objectives.GetAccumulatedPoints(group) (sub_82C61448: sums objective +0x2BC over the group): the group the next
// DPOSetParams total belongs to.
extern "C" REX_FUNC(sub_82C61448) {
  TraceGoalScript("Objectives.GetAccumulatedPoints", uint32_t(ctx.lr), base, ctx.r3.u32);
  GoalBlackOnScript("Objectives.GetAccumulatedPoints");
  const uint32_t lua = ctx.r3.u32;
  uint32_t top = 0, stack = 0, group = 0, type = 0;
  if (GuestU32(base, lua + 8, top) && GuestU32(base, lua + 12, stack) && top >= stack + 8 &&
      GuestU32(base, stack, group) && GuestU32(base, stack + 4, type) && type == 2) {
    std::lock_guard<std::mutex> lock(nsv_running_points_mutex);
    nsv_points_group = group;
  }
  __imp__sub_82C61448(ctx, base);
}

// Round 458 (log 546, logs/crash_guest_517133234.txt): confirming a Trees Are Your Friend photo, after the game had
// sat on the photo select screen for two minutes, crashed in the career photo save: 8251F410 writes the INDEX chunk
// through its chunk table entry, and the entry's data pointer was 000425A3. A save object's chunk table (object +4
// begin, +8 end) holds 16-byte entries {tag byte, size + 15, the 16-byte aligned data, the allocation}; sub_82BF78F0
// fills it through sub_82BF79A0, which only ever stores aligned pointers (or 0 when the allocation fails), and no
// game code writes an entry after that. The entry still began with the INDEX tag byte, so the table's block had most
// likely been freed and handed to other code while the save object still pointed to it. Switch on: each table is
// logged when it is filled and checked when its save is built, and the first entry's data and tag words get hardware
// write watches (skate3_write_watch.cpp): the heap writes into a block it frees and the next owner writes into it,
// so the log names the code that did either, with its guest callers.
REXCVAR_DEFINE_BOOL(skate3_debug_save_watch, false, "Skate 3",
                    "Diagnostics (log 546: confirming a photo crashed in the career photo save, its chunk table "
                    "pointing at foreign memory): logs each save's chunk table when it is filled and checks it "
                    "before the save is built; hardware write watches on the newest table's first entry log the "
                    "code that frees or reuses its memory, with the guest callers. Windows only")
    .lifecycle(rex::cvar::Lifecycle::kHotReload);

namespace {
// The chunk table of a save object as text; false if an entry is not as sub_82BF79A0 stores it.
bool SaveChunkTable(uint8_t* base, uint32_t object, std::string& text) {
  uint32_t begin = 0, end = 0;
  if (!GuestU32(base, object + 4, begin) || !GuestU32(base, object + 8, end)) {
    text = " table unreadable";
    return false;
  }
  text = fmt::format(" table {:08X}..{:08X}", begin, end);
  if (end < begin || end - begin > 16 * 16 || (end - begin) % 16 != 0) {
    text += " (bad bounds)";
    return false;
  }
  bool ok = true;
  for (uint32_t entry = begin; entry < end; entry += 16) {
    uint32_t w[4] = {};
    for (uint32_t i = 0; i < 4; ++i) {
      if (!GuestU32(base, entry + 4 * i, w[i])) {
        text += " (entry unreadable)";
        return false;
      }
    }
    const char tag = char(w[0] >> 24);
    // data = the allocation rounded up to 16 bytes, or both 0 when the allocation failed
    const bool good = (w[2] & 15) == 0 && w[2] >= w[3] && w[2] - w[3] < 16;
    ok &= good;
    text += fmt::format(" [{} size {:X} data {:08X} alloc {:08X}{}]", tag >= 32 && tag < 127 ? tag : '?',
                        w[1] >= 15 ? w[1] - 15 : w[1], w[2], w[3],
                        !good ? " DAMAGED" : w[2] == 0 ? " no memory" : "");
  }
  return ok;
}
}  // namespace

// sub_82BF78F0(save object, memory kind): frees the save's old chunks and allocates one per tag of its tag string.
extern "C" REX_FUNC(sub_82BF78F0) {
  const uint32_t object = ctx.r3.u32, kind = ctx.r4.u32, lr = uint32_t(ctx.lr), frame = ctx.r1.u32;
  __imp__sub_82BF78F0(ctx, base);
  if (!REXCVAR_GET(skate3_debug_save_watch)) return;
  std::string table;
  const bool ok = SaveChunkTable(base, object, table);
  uint32_t begin = 0, end = 0;
  GuestU32(base, object + 4, begin);
  GuestU32(base, object + 8, end);
  REXLOG_INFO("save-watch: {} ({:08X}) chunks allocated (kind {}, from {:08X}, callers{}):{}{}",
              GuestString(base, object + 0x24), object, kind, lr, GuestCallerChain(base, frame), table,
              ok ? "" : " - NOT as allocated");
  if (ok && end > begin)
    skate3::write_watch::WatchGuestWords(begin + 8, begin, "save chunk table entry 0 (data word, tag word)");
}

// sub_82BF8910(memcard manager, save object, ...): builds the save (object vtable +4 writes each chunk) and starts
// the write.
extern "C" REX_FUNC(sub_82BF8910) {
  const uint32_t object = ctx.r4.u32;
  if (object && REXCVAR_GET(skate3_debug_save_watch)) {
    std::string table;
    if (SaveChunkTable(base, object, table)) {
      REXLOG_INFO("save-watch: {} ({:08X}) building; chunk table as allocated", GuestString(base, object + 0x24),
                  object);
    } else {
      uint32_t begin = 0;
      GuestU32(base, object + 4, begin);
      std::string words;
      for (uint32_t a = (begin & ~15u) - 32; a < (begin & ~15u) + 96; a += 4) {
        uint32_t w = 0;
        words += GuestU32(base, a, w) ? fmt::format(" {:08X}", w) : std::string(" ????????");
      }
      REXLOG_WARN("save-watch: {} ({:08X}) building with a DAMAGED chunk table (from {:08X}, callers{}):{}; "
                  "words from {:08X}:{}",
                  GuestString(base, object + 0x24), object, uint32_t(ctx.lr), GuestCallerChain(base, ctx.r1.u32),
                  table, (begin & ~15u) - 32, words);
    }
  }
  __imp__sub_82BF8910(ctx, base);
}

// Round 421 (user: "even after bailing and the objectives resetting to incomplete, the score didn't reset to
// zero"): a bail resets both groups (objectives_shared: ResetObjectives twice, no DPOSetParams after), so the box
// kept showing the total this hook had kept; the reset now sets the box to 0 of the same target, as the script's
// own 1 s timer had left it. A restart sets 0 again itself (harmless).
extern "C" REX_FUNC(sub_82C61348) {  // Objectives.ResetObjectives
  TraceGoalScript("Objectives.ResetObjectives", uint32_t(ctx.lr), base, ctx.r3.u32);
  GoalBlackOnScript("Objectives.ResetObjectives");
  std::string shown_name;
  float shown = 0.0f, shown_target = 0.0f;
  {
    std::lock_guard<std::mutex> lock(nsv_running_points_mutex);
    shown_name = nsv_running_points_name;
    shown = nsv_running_points;
    shown_target = nsv_running_points_target;
  }
  ResetNsvRunningPoints();
  __imp__sub_82C61348(ctx, base);
  if (shown > 0.0f && !shown_name.empty() && skate3::world_loading::IsSkate2Gameplay()) {
    ShowNsvPointsBox(ctx, base, shown_name, 0.0f, shown_target);
    if (REXCVAR_GET(skate3_skate2_goals_log)) {
      REXLOG_INFO("skate2-goals: points box '{}' 0 of {:g} (objectives reset; it showed {:g})", shown_name,
                  shown_target, shown);
    }
  }
}

// HUD2.DPOSetParams(name, points, target [, player]) (sub_82852D20: finds the HUD group by name, sub_8266AF68
// stores points at +0x24 and formats the box).
extern "C" REX_FUNC(sub_82852D20) {
  const uint32_t lua = ctx.r3.u32;
  if (skate3::world_loading::IsSkate2Gameplay()) {
    float points = 0.0f, target = 0.0f;
    uint32_t slot = 0;
    const std::string name = LuaArgString(base, lua, 0);
    if (KeepsRunningPoints(name) && LuaArgNumber(base, lua, 1, points, &slot)) {
      LuaArgNumber(base, lua, 2, target);
      float shown = points;
      bool other_group = false;
      {
        std::lock_guard<std::mutex> lock(nsv_running_points_mutex);
        other_group = points > 0.0f && nsv_kill_group != 0 && nsv_points_group != 0 &&
                      nsv_points_group != nsv_kill_group;
        nsv_points_group = 0;
        if (other_group) {
          shown = nsv_running_points_name == name && nsv_running_points_target == target ? nsv_running_points : 0.0f;
          REX_STORE_U32(slot, std::bit_cast<uint32_t>(shown));
        } else if (points > 0.0f) {
          nsv_running_points = points;
          nsv_running_points_target = target;
          nsv_running_points_name = name;
        } else if (points == 0.0f && target > 0.0f && nsv_running_points > 0.0f && nsv_running_points_name == name &&
                   nsv_running_points_target == target) {
          shown = nsv_running_points;
          REX_STORE_U32(slot, std::bit_cast<uint32_t>(shown));
        }
      }
      if (REXCVAR_GET(skate3_skate2_goals_log)) {
        static std::mutex box_mutex;
        static uint32_t epoch = 0;
        static int lines = 0;
        bool log = false;
        {
          std::lock_guard lock(box_mutex);
          log = GoalTraceLine(epoch, lines, 64);
        }
        if (log) {
          REXLOG_INFO("skate2-goals: points box '{}' {:g} of {:g}{} (from {:08X})", name, shown, target,
                      other_group ? fmt::format(" (the script sent {:g}, the Own It group's total)", points)
                      : shown != points ? std::string(" (kept the running total; the script sent 0)") : std::string(),
                      uint32_t(ctx.lr));
        }
      }
    }
  }
  __imp__sub_82852D20(ctx, base);
}

// Round 459 (user: Grab Blaster never shows the list of the tweaked grabs already done, as the goals that ask for
// other different tricks do). That list is the ABD HUD (HUD2.eHUDComponent 14 'abd'; 5 is 'objective', 15 'dpo':
// the table at 83038160). objectives_shared, the same script in both games, shows it in one place only,
// countdown/teleporttransitionfinished: when IsTrackingUniqueTrick (make_objectives: the native
// Objectives.IsTrackedUniqueTrickGroup(), sub_82C60630, true when the goal's local data names a unique trick group
// that resolves), SetABDGestureVisible(name, false), ShowTrickDisplayContext(false), ABDHUDClearList(name),
// Show(name, ABDHUD, true). An anywhere film starts where the skater stands, so no teleport finishes and a first try
// never shows the list (a restart teleports to the session marker and does). challenge_running/objectivecomplete
// still adds each new trick to it (AddLastUniqueTrickToList, ABDHUDRefreshFilmTrickList), and
// complete/stateenter restores the trick display (ShowTrickDisplayContext(true)) and deletes the group. Skate 3's
// own anywhere films name no trick group; Skate 2's Grab Blaster (grabs) and team film part 13 (handplant) do. So
// when a New San Van anywhere film's countdown shows its objectives box (countdown/stateenter's
// HUD2.Show(name, ObjectiveHUD, true)) and the goal tracks unique tricks, the teleport handler's list steps run
// right after it, through the same natives on the caller's Lua stack (its three argument slots, restored after).
// Round 460 (user: yes, show the points box too): the same handler then shows the points box when UseDPOHUD
// (make_objectives: the Kill It group has a PointRequirement; every New San Van team film's is its Kill It target):
// HUD2.DPOSetParams(name, 0, DPOPointRequirement), HUD2.Show(name, DPOHUD, true). Both fields are read from the
// countdown handler's own state table (its register 2, the table make_objectives wrote them to): the caller's
// CallInfo (L->ci +0x14, 24-byte entries {base, func, ...}; this native's own entry checked against L->base) and a
// scan of that table's hash part (Table +7 lsizenode, +0x10 node; 20-byte nodes {value, type, key, key type, next},
// as the guest's luaH_getstr sub_82917238 walks them). The box's running total then follows as before (the
// DPOSetParams hook; the script already set it on every completed objective, with the box hidden).
namespace {
std::atomic<bool> nsv_unique_trick_tracking{false};

// A string-keyed field of a guest Lua table: {value, type}, false when absent.
bool LuaTableField(uint8_t* base, uint32_t table, std::string_view key, uint32_t& value, uint32_t& type) {
  uint8_t lsizenode = 0;
  uint32_t node = 0;
  if (table < 0x10000 || !skate3::native_scene::GuestTryCopy(&lsizenode, base + table + 7, 1) || lsizenode > 16 ||
      !GuestU32(base, table + 0x10, node) || node < 0x10000) {
    return false;
  }
  for (uint32_t i = 0, count = 1u << lsizenode; i < count; ++i) {
    const uint32_t at = node + 20 * i;
    uint32_t key_value = 0, key_type = 0, length = 0;
    if (!GuestU32(base, at + 12, key_type) || key_type != 4 || !GuestU32(base, at + 8, key_value) ||
        key_value < 0x10000 || !GuestU32(base, key_value + 12, length) || length != key.size()) {
      continue;
    }
    char text[64] = {};
    if (length > sizeof(text) || !skate3::native_scene::GuestTryCopy(text, base + key_value + 16, length) ||
        std::string_view(text, length) != key) {
      continue;
    }
    return GuestU32(base, at, value) && GuestU32(base, at + 4, type);
  }
  return false;
}

// The calling Lua function's register r (a native's caller: L->ci - 1). False unless L->ci is this native's.
bool LuaCallerRegister(uint8_t* base, uint32_t lua, uint32_t stack, uint32_t r, uint32_t& value, uint32_t& type) {
  uint32_t ci = 0, ci_base = 0, ci_func = 0, caller_base = 0;
  if (!GuestU32(base, lua + 0x14, ci) || ci < 0x10000 + 24 || !GuestU32(base, ci, ci_base) || ci_base != stack ||
      !GuestU32(base, ci + 4, ci_func) || ci_func != stack - 8 || !GuestU32(base, ci - 24, caller_base) ||
      caller_base < 0x10000 || caller_base + 8 * r >= ci_func) {
    return false;
  }
  return GuestU32(base, caller_base + 8 * r, value) && GuestU32(base, caller_base + 8 * r + 4, type);
}

void ShowAnywhereFilmHud(PPCContext& ctx, uint8_t* base, uint32_t lua) {
  if (!skate3::world_loading::IsSkate2Gameplay()) return;
  uint32_t top = 0, stack = 0;
  if (lua < 0x10000 || !GuestU32(base, lua + 8, top) || !GuestU32(base, lua + 12, stack) || stack < 0x10000 ||
      top != stack + 24) {
    return;
  }
  uint32_t saved[6];
  for (uint32_t i = 0; i < 6; ++i) {
    if (!GuestU32(base, stack + 4 * i, saved[i])) return;
  }
  // (name, ObjectiveHUD, true): string, number 5, boolean true.
  if (saved[1] != 4 || saved[3] != 3 || std::bit_cast<float>(saved[2]) != 5.0f || saved[5] != 1 || saved[4] == 0) {
    return;
  }
  const std::string name = LuaArgString(base, lua, 0);
  if (name.rfind("nsv_afm_", 0) != 0) return;
  const uint64_t result = ctx.r3.u64;
  const auto slot = [&](uint32_t i, uint32_t value, uint32_t type) {
    REX_STORE_U32(stack + 8 * i, value);
    REX_STORE_U32(stack + 8 * i + 4, type);
  };
  const auto call = [&](uint32_t count, void (*native)(PPCContext&, uint8_t*)) {
    REX_STORE_U32(lua + 8, stack + 8 * count);
    ctx.r3.u64 = lua;
    native(ctx, base);
  };
  // The countdown handler's state table (register 2) before any slot changes: UseDPOHUD, DPOPointRequirement.
  uint32_t state = 0, state_type = 0, use_value = 0, use_type = 0, target_value = 0, target_type = 0;
  const bool have_state = LuaCallerRegister(base, lua, stack, 2, state, state_type) && state_type == 5;
  const bool points_box = have_state && LuaTableField(base, state, "UseDPOHUD", use_value, use_type) &&
                          use_type == 1 && use_value != 0 &&
                          LuaTableField(base, state, "DPOPointRequirement", target_value, target_type) &&
                          target_type == 3;
  const bool trick_list = nsv_unique_trick_tracking.load(std::memory_order_relaxed);
  if (trick_list) {
    slot(1, 0, 1);  // HUD2.SetABDGestureVisible(name, false)
    call(2, sub_828525D8);
    slot(0, 0, 1);  // HUD2.ShowTrickDisplayContext(false)
    call(1, sub_82852A20);
    slot(0, saved[0], saved[1]);  // HUD2.ABDHUDClearList(name)
    call(1, sub_82852948);
    slot(0, saved[0], saved[1]);  // HUD2.Show(name, ABDHUD, true)
    slot(1, std::bit_cast<uint32_t>(14.0f), 3);
    slot(2, 1, 1);
    call(3, sub_82850138);
  }
  if (points_box) {
    slot(0, saved[0], saved[1]);  // HUD2.DPOSetParams(name, 0, DPOPointRequirement)
    slot(1, std::bit_cast<uint32_t>(0.0f), 3);
    slot(2, target_value, 3);
    call(3, sub_82852D20);
    slot(0, saved[0], saved[1]);  // HUD2.Show(name, DPOHUD, true)
    slot(1, std::bit_cast<uint32_t>(15.0f), 3);
    slot(2, 1, 1);
    call(3, sub_82850138);
  }
  for (uint32_t i = 0; i < 6; ++i) REX_STORE_U32(stack + 4 * i, saved[i]);
  REX_STORE_U32(lua + 8, top);
  ctx.r3.u64 = result;
  if (REXCVAR_GET(skate3_skate2_goals_log)) {
    REXLOG_INFO("skate2-goals: anywhere film '{}' countdown: trick list {}, points box {}", name,
                trick_list ? "shown" : "not tracked",
                points_box ? fmt::format("shown (0 of {:g})", std::bit_cast<float>(target_value))
                : have_state ? std::string("off (no UseDPOHUD / DPOPointRequirement)")
                             : std::string("not read (state table not found)"));
  }
}
}  // namespace

extern "C" REX_FUNC(sub_82C60630) {  // Objectives.IsTrackedUniqueTrickGroup(): pushes a boolean
  const uint32_t lua = ctx.r3.u32;
  __imp__sub_82C60630(ctx, base);
  uint32_t top = 0, value = 0, type = 0;
  if (lua >= 0x10000 && GuestU32(base, lua + 8, top) && top >= 8 && GuestU32(base, top - 8, value) &&
      GuestU32(base, top - 4, type) && type == 1) {
    nsv_unique_trick_tracking.store(value != 0, std::memory_order_relaxed);
  }
}

// HUD2.Show(name, component, visible) (goals log): when the points box (DPOHUD) is shown or hidden.
extern "C" REX_FUNC(sub_82850138) {
  const uint32_t show_lua = ctx.r3.u32;
  if (REXCVAR_GET(skate3_skate2_goals_log) && skate3::world_loading::IsSkate2Gameplay()) {
    static std::mutex show_mutex;
    static uint32_t epoch = 0;
    static int lines = 0;
    bool log = false;
    {
      std::lock_guard lock(show_mutex);
      log = GoalTraceLine(epoch, lines, 64);
    }
    if (log) {
      REXLOG_INFO("skate2-goals: goal script [nsv] HUD2.Show{} (from {:08X})", GoalScriptArguments(base, ctx.r3.u32),
                  uint32_t(ctx.lr));
    }
  }
  __imp__sub_82850138(ctx, base);
  ShowAnywhereFilmHud(ctx, base, show_lua);
}

// Teleports by locator name (sub_82D54C90: service r3, player r4, &name r5, r7, delay f1; the name is hashed with
// sub_8296EA10 and handed to the teleporter). Reached from TeleportLocalPlayerToLocationName, RepositionAI and
// the challenge code; the retail location teleport sub_828646E0 is a separate path (logged by nsv-menu). Round 393
// (log 482): after Library S.K.A.T.E.'s intro the skater was placed near the world origin (camera (0.6, -21.3,
// -6.7)) while the 'Press A' dialog was up, with no sub_828646E0 call. Goals log: each call's name, hash, player
// and caller (capped), to name the locator the S.K.A.T.E. start asks for.
// Locator registry (round 394, log 485: Library S.K.A.T.E.'s RepositionAI teleports by name to
// 't_3b_01_skate_library_waitlocator01' (the skater) and '..._spawnlocator01' (the pro) both landed at the
// world origin). Names resolve through the locator manager [[0x83083BCC]+0xA8]: sub_82911008 hashes the name
// (sub_8296EA10) and looks it up in a multimap at manager+4 (sub_82910CE8: the entry, or 0); a miss answers the
// manager's default location (manager + 0x10000 - 0x2EE0). A collection's locator groups enter the map when it
// loads (82728350 / 82728458 -> sub_829110C0: each type-0x15 asset -> sub_82911190(manager, asset id, owner,
// context)) and leave with it (sub_82911128 -> sub_829112F0). Goals log, New San Van: each registration and
// removal (asset id, owner, groups), each name lookup that misses, and for each teleport by name whether its
// hash is registered at that moment.
namespace {
uint32_t LocatorNameHash(const std::string& name) {  // sub_8296EA10
  uint32_t hash = 0;
  for (const unsigned char c : name) {
    hash = (hash << 4) + uint32_t(int32_t(int8_t(c)));
    const uint32_t top = hash & 0xF0000000u;
    if (top) hash ^= (top >> 23) ^ top;
  }
  return hash;
}
uint32_t LocatorManager(uint8_t* base) {
  uint32_t game = 0, manager = 0;
  return GuestU32(base, 0x83083BCCu, game) && game >= 0x10000 && GuestU32(base, game + 0xA8, manager) ? manager : 0;
}
bool LocatorLogOn() { return REXCVAR_GET(skate3_skate2_goals_log) && skate2_loading.load(); }
}  // namespace

extern "C" REX_FUNC(sub_82911190) {  // register a locator asset's groups: manager r3, asset id r4, owner r5
  const uint64_t asset = ctx.r4.u64;
  const uint32_t owner = ctx.r5.u32;
  __imp__sub_82911190(ctx, base);
  static std::atomic<int> logged{0};
  if (LocatorLogOn() && logged.fetch_add(1) < 256)
    REXLOG_INFO("skate2-goals: locators registered: asset {:016X} owner {:08X} groups {}", asset, owner, ctx.r3.u32);
}

extern "C" REX_FUNC(sub_829112F0) {  // remove them: same arguments
  const uint64_t asset = ctx.r4.u64;
  const uint32_t owner = ctx.r5.u32;
  __imp__sub_829112F0(ctx, base);
  static std::atomic<int> logged{0};
  if (LocatorLogOn() && logged.fetch_add(1) < 256)
    REXLOG_INFO("skate2-goals: locators removed: asset {:016X} owner {:08X} groups {}", asset, owner, ctx.r3.u32);
}

extern "C" REX_FUNC(sub_82911008) {  // location of a locator name: manager r3, name r4
  const uint32_t manager = ctx.r3.u32;
  const uint32_t name_ptr = ctx.r4.u32;
  __imp__sub_82911008(ctx, base);
  static std::atomic<int> logged{0};
  if (LocatorLogOn() && ctx.r3.u32 == manager + 0x10000u - 0x2EE0u && logged.fetch_add(1) < 128) {
    const std::string name = GuestString(base, name_ptr);
    REXLOG_INFO("skate2-goals: locator '{}' (hash {:08X}) not registered: the default location (from {:08X})",
                name, LocatorNameHash(name), uint32_t(ctx.lr));
  }
}

// Trigger.ResetTriggerVolumeState(volume id) (sub_8283BD88: luaL_checkudata(L, 1, "uint64_tMetaTable"), then the
// reset by id). Round 397 (user, log 488): finishing the film Around The Outside on Rob's Fantasy Plaza (started
// from New San Van's Challenge Map) ended the game: right after Progression.CompleteChallenge a script asked to
// reset a nil volume ("bad argument #1 ... got nil"), an unprotected Lua error. The film's state graph
// (objectives_shared) resets none; those that do are ownthespot_shared_mlui (OTSTriggerBoundary), teleport
// (TeleporterTrigger), contest_shared / spot_battle / freeskate_ol_survival (SpotVolumes[i]) and goto. Round 398 (log
// 490): the five New San Van (BAM) teleports' graphs restart when a goal ends, on Rob's stream too (every Skate 2
// stream keeps Downtown's World key, so a stream switch does not end them), and their TeleporterTrigger is not loaded
// there. Without a volume there is nothing to reset: the call does nothing (a nil argument, logged with its callers)
// instead of ending the game; those teleports never fire off their stream.
extern "C" REX_FUNC(sub_8283BD88) {
  uint32_t stack_base = 0, top = 0, type = 0;
  const bool read = GuestU32(base, ctx.r3.u32 + 12, stack_base) && GuestU32(base, ctx.r3.u32 + 8, top);
  if (read && (stack_base >= top || (GuestU32(base, stack_base + 4, type) && type == 0))) {
    static std::atomic<int> logged{0};
    if (logged.fetch_add(1) < 32)
      REXLOG_WARN("skate2-goals: Trigger.ResetTriggerVolumeState without a volume (nil) skipped [{}] (callers{})",
                  skate3::world_loading::IsSkate2Gameplay() ? "nsv" : "s3", GuestCallerChain(base, ctx.r1.u32));
    ctx.r3.u64 = 0;  // no results
    return;
  }
  __imp__sub_8283BD88(ctx, base);
}

// FrontEnd.ShowGenericAttributePopup (round 397, user, log 489: choosing the stadium's Ramp Elevators ended the
// game with "attempt to call field 'ShowGenericAttributePopup' (a nil value)"). The teleport state graph is Skate
// 2's: a teleport with several exits shows its choice with FrontEnd.ShowGenericAttributePopup(title, description,
// TeleportExitTitles) (wait_for_confirmation). Skate 3 registers that function (sub_82855880: string, string,
// EA::Reflection::Text array) only under 'Popup' (entries 0x82314F58 with ShowYesNoPopup, registrar sub_82855AF0)
// and none of its own teleports has several exits, so the call found nil. The namespace registrars (pointer table
// 0x82FFEEE8) all run with the same arguments; FrontEnd's (sub_828556B0) registers its entries (0x82314CD8,
// {kind, name, function, 0} x 16 bytes, ended by a null name) into a new table through sub_82924FE0, which copies
// each name and closes each function over those arguments. Here it registers FrontEnd's own entries plus that
// function, from a copy in a scratch frame above the callee's stack.
extern "C" REX_FUNC(sub_828556B0) {
  constexpr uint32_t kEntries = 0x82314CD8u, kFrontEnd = 0x82193CD8u;
  constexpr uint32_t kPopupName = 0x82193D14u, kPopup = 0x82855880u;
  uint32_t count = 0, name = 0;
  bool present = false;
  while (count < 512 && GuestU32(base, kEntries + count * 16 + 4, name) && name != 0) {
    present = present || GuestString(base, name) == "ShowGenericAttributePopup";
    ++count;
  }
  if (present || count == 0 || count >= 512) {
    __imp__sub_828556B0(ctx, base);
    return;
  }
  const uint32_t bytes = (count + 2) * 16;
  const uint32_t frame = (ctx.r1.u32 - bytes - 512) & ~15u;
  const uint32_t table = frame + 256;
  std::memcpy(base + table, base + kEntries, size_t(count) * 16);
  StoreGuestU32(base, table + count * 16 + 0, 2);  // a function
  StoreGuestU32(base, table + count * 16 + 4, kPopupName);
  StoreGuestU32(base, table + count * 16 + 8, kPopup);
  StoreGuestU32(base, table + count * 16 + 12, 0);
  std::memset(base + table + (count + 1) * 16, 0, 16);
  // The thunk's own argument order: sub_82924FE0(L, name, r4, r5, entries, r6).
  auto call = ctx;
  call.r1.u64 = frame;
  call.r4.u64 = kFrontEnd;
  call.r5.u64 = ctx.r4.u64;
  call.r6.u64 = ctx.r5.u64;
  call.r7.u64 = table;
  call.r8.u64 = ctx.r6.u64;
  sub_82924FE0(call, base);
  ctx.r3.u64 = call.r3.u64;
  static std::atomic<bool> logged{false};
  if (!logged.exchange(true))
    REXLOG_INFO("skate2-goals: FrontEnd Lua namespace registered with ShowGenericAttributePopup ({} entries + 1; "
                "the teleport state graph's several-exit choice)", count);
}

extern "C" REX_FUNC(sub_82D54C90) {
  if (LocatorLogOn()) {
    static std::atomic<int> logged{0};
    uint32_t name_ptr = 0;
    std::string name;
    if (GuestU32(base, ctx.r5.u32, name_ptr)) name = GuestString(base, name_ptr);
    const uint32_t hash = LocatorNameHash(name);
    // Is the hash in the manager's map now? (sub_82910CE8 is a pure lookup.)
    int registered = -1;
    if (const uint32_t manager = LocatorManager(base)) {
      auto call = ctx;
      call.r3.u32 = manager;
      call.r4.u32 = hash;
      sub_82910CE8(call, base);
      registered = call.r3.u32 != 0;
    }
    if (logged.fetch_add(1) < 128) {
      REXLOG_INFO("skate2-goals: teleport by name '{}' (hash {:08X}, {}) player {:08X} flag {} delay {:.2f} from "
                  "{:08X}{}",
                  name, hash, registered < 0 ? "no locator manager" : registered ? "registered" : "NOT registered",
                  ctx.r4.u32, ctx.r7.u32 & 0xFF, ctx.f1.f64, uint32_t(ctx.lr),
                  nsv_goal_locators.contains(name) || nsv_teleport_exits.contains(name) ? " (package locator)" : "");
    }
  }
  __imp__sub_82D54C90(ctx, base);
}

// Round 432 (user, log 526: Alien Manual Shop's 'Manual-to-Manual Hop' completed on a plain manual on the flat
// ground in front of its marker). Skate 2's spot-film conditions follow the skater through volumes frame by frame
// (Dill's: launch volume then land volume within one line, or the way back: land then launch). Skate 3's film
// framework moves the skater, which Skate 2's conditions never had to survive: after a bail the goal script calls
// Objectives.ResetObjectives and asks for a teleport to the start locator with a delay (sub_82D54C90 queues it,
// sub_82D55FA8 runs it through sub_82D54EB0, ~0.4 s later). Lying in the land volume in between armed the way back,
// the teleport into the launch volume finished it, and the next line (a flat manual) completed the part (17:10:26,
// and at 17:09:04 the same through a session-marker return). In New San Van, for kTeleportResetMs after the
// player's teleport runs, ObjectiveSessionMarker.JustUsedSessionMarker (Lua binding sub_82C690E8: objective byte
// +1164, set by the session-marker message 82C722A0) answers true: the signal Skate 3's own line objectives reset
// on. The film parts' one-line wrapper then clears the Skate 2 condition's own line state (tools/
// skate2_photo_goals.py one_line_points). In the package only film / team film parts and 2 photo conditions read it.
namespace {
constexpr int64_t kTeleportResetMs = 500;
std::atomic<int64_t> g_nsv_player_teleport_ms{-(int64_t(1) << 60)};  // no teleport yet (SteadyNowMs above)
}  // namespace

extern "C" REX_FUNC(sub_82D54EB0) {
  const uint32_t player = ctx.r4.u32;
  __imp__sub_82D54EB0(ctx, base);
  if (player != 0 || !REXCVAR_GET(skate3_skate2_teleport_resets_lines) ||
      !skate3::world_loading::IsSkate2Gameplay())
    return;
  g_nsv_player_teleport_ms.store(SteadyNowMs(), std::memory_order_relaxed);
  if (REXCVAR_GET(skate3_skate2_goals_log)) {
    static std::atomic<int> logged{0};
    if (logged.fetch_add(1) < 64) {
      float cam[3]{};
      skate3::native_scene::GetFrameCamera(cam);
      REXLOG_INFO("skate2-goals: player teleport ran (camera ({:.1f}, {:.1f}, {:.1f})); objectives read "
                  "JustUsedSessionMarker true for {} ms",
                  cam[0], cam[1], cam[2], kTeleportResetMs);
    }
  }
}

// Round 435 (user, log 530: Alien Manual Shop's 'Manual-to-Manual Hop' completed in the air before the second manual
// and before the marker). A session-marker return at 21:39:36.134 moved the skater from the land area (where rolling
// after a line had armed the way back) to the launch area without going through sub_82D54EB0, and the native pulse
// (one evaluation of +1164) did not reset the part: the next line through the launch area finished the way back
// and completed it. The objective manager's handler for the session-marker message 0x2FA1E82C (sub_82C722A0,
// subscribed in sub_82C702C0: r3 manager, r4 message, its player at +16; it sets +1164 through sub_82C6EFF8) now
// opens the same kTeleportResetMs window as the teleport, so the reset holds while the move settles.
extern "C" REX_FUNC(sub_82C722A0) {
  const uint32_t message = ctx.r4.u32;
  __imp__sub_82C722A0(ctx, base);
  if (!REXCVAR_GET(skate3_skate2_teleport_resets_lines) || !skate3::world_loading::IsSkate2Gameplay()) return;
  g_nsv_player_teleport_ms.store(SteadyNowMs(), std::memory_order_relaxed);
  if (REXCVAR_GET(skate3_skate2_goals_log)) {
    static std::atomic<int> logged{0};
    uint32_t player = 0;
    if (logged.fetch_add(1) < 64 && message != 0 && GuestU32(base, message + 16, player)) {
      float cam[3]{};
      skate3::native_scene::GetFrameCamera(cam);
      REXLOG_INFO("skate2-goals: session marker used (message 2FA1E82C, player {}, camera ({:.1f}, {:.1f}, {:.1f})); "
                  "objectives read JustUsedSessionMarker true for {} ms",
                  player, cam[0], cam[1], cam[2], kTeleportResetMs);
    }
  }
}

extern "C" REX_FUNC(sub_82C690E8) {
  const uint32_t lua = ctx.r3.u32;
  __imp__sub_82C690E8(ctx, base);
  if (!REXCVAR_GET(skate3_skate2_teleport_resets_lines) || !skate3::world_loading::IsSkate2Gameplay()) return;
  const int64_t since = SteadyNowMs() - g_nsv_player_teleport_ms.load(std::memory_order_relaxed);
  if (since < 0 || since >= kTeleportResetMs) return;
  uint32_t top = 0, value = 0;
  if (!GuestU32(base, lua + 8, top) || top < 0x10008 || !GuestU32(base, top - 8, value) || value != 0) return;
  StoreGuestU32(base, top - 8, 1);
  if (REXCVAR_GET(skate3_skate2_goals_log)) {
    static std::atomic<int> logged{0};
    if (logged.fetch_add(1) < 32)
      REXLOG_INFO("skate2-goals: JustUsedSessionMarker answered true {} ms after the player's teleport", since);
  }
}

// Own the Spot objectives (skate3_skate2_goals_log). Log 358: in Downtown the
// goal script reacts to every line (wipeout; didnotgetenoughpoints ->
// GetAccumulatedPoints, SetHighScore); in Lilypads it never does after
// NotifyChallengeRunning. The objective manager (subscriptions in
// sub_82C702C0) hands skater messages to its active objective groups (list at
// manager +100, node +20 = group, group +68 active, +64 player). The group
// enter handler sub_82C6E8C0 passes cMsgTriggerEnterCollision (volume ID +16,
// player +24) to each objective (sub_82C74290): type = record attribute
// D7332063BE5CC0EB (sub_82C5FA58), state +1272 (4 = evaluating), inside byte
// +1549, scoring boundary = attribute FC7C6353408B885C, ID at +8
// (sub_82C5FCB0), in-volume list count +1704. Group evaluation
// (sub_82C6E4B0) runs an objective's event handler sub_82C752A8 only in
// state 4; it posts cMsgDidNotGetEnoughPoints / cMsgAllObjectiveComplete to
// the script. Logged: messages per map every 5 s while a goal runs, the
// objective states seen, and the first scoring-area checks in full.
namespace {
constexpr const char* kObjectiveMessages[] = {
    "TriggerEnter", "TriggerExit", "Wipeout", "WipeoutOver", "SequenceBegin", "SequenceComplete",
    "PointsAwarded", "GrindCompleted", "AirCompleted", "TrickComplete", "PlayerResult", "PlayerOverallResult"};
constexpr size_t kObjectiveMessageKinds = std::size(kObjectiveMessages);
struct ObjectiveTrace {
  std::mutex mutex;
  int64_t next_ms = 0;
  uint32_t messages[2][kObjectiveMessageKinds]{};
  uint32_t evaluations[2]{};                            // group evaluations (sub_82C6E4B0)
  std::map<uint32_t, uint32_t> states[2];               // objective state -> count, in group evaluations
  std::map<uint64_t, uint32_t> handled[2];              // (type, state, result) -> count (sub_82C752A8)
  std::map<std::string, std::pair<uint32_t, uint32_t>> conditions[2];  // name -> (met, not met)
  std::string inside[2];                                // last logged in-volume list of a type 5 objective
  int enter_lines[2]{};
  int group_lines[2]{};
  int inside_lines[2]{};
  // Log 372: the 5 s camera sample never caught Rock the Gap's 6 m deep spot volume, so whether the
  // line crossed it stayed unknown. Each evaluation (every frame while a goal runs) compares the
  // camera with every goal volume and logs entries and exits.
  std::vector<uint8_t> camera_inside;
  int crossing_lines = 0;
  uint32_t epoch = 0;  // goal_trace_epoch at the last budget restart (round 439)
};

// Round 439: the objective trace's line budgets restart at each goal start (caller holds t.mutex).
void RestartObjectiveBudgets(ObjectiveTrace& t) {
  const uint32_t now = goal_trace_epoch.load(std::memory_order_relaxed);
  if (t.epoch == now) return;
  t.epoch = now;
  for (int m = 0; m < 2; ++m) t.enter_lines[m] = t.group_lines[m] = t.inside_lines[m] = 0;
  t.crossing_lines = 0;
}
ObjectiveTrace& Objectives() {
  static ObjectiveTrace trace;
  return trace;
}
int ObjectiveMap() { return skate3::world_loading::IsSkate2Gameplay() ? 1 : 0; }

uint32_t ObjectiveAttributePointer(PPCContext& ctx, uint8_t* base, uint32_t objective, bool boundary) {
  auto call = ctx;
  call.r3.u32 = objective + 1552;
  if (boundary) sub_82C5FCB0(call, base);
  else sub_82C5FA58(call, base);
  return call.r3.u32;
}

uint32_t ObjectiveType(PPCContext& ctx, uint8_t* base, uint32_t objective) {
  uint32_t value = 0;
  const uint32_t at = ObjectiveAttributePointer(ctx, base, objective, false);
  if (at < 0x10000 || !GuestU32(base, at, value)) return 0xFFFFFFFFu;
  return value;
}

// Called with the trace locked.
void TrackCameraVolumesLocked(ObjectiveTrace& t) {
  RestartObjectiveBudgets(t);
  if (package_volumes.empty() || ObjectiveMap() != 1 || t.crossing_lines >= 400) return;
  float cam[3]{};
  skate3::native_scene::GetFrameCamera(cam);
  t.camera_inside.resize(package_volumes.size());
  for (size_t i = 0; i < package_volumes.size(); ++i) {
    const auto& v = package_volumes[i];
    const uint8_t in = cam[0] >= v.lo[0] && cam[0] <= v.hi[0] && cam[1] >= v.lo[1] && cam[1] <= v.hi[1] &&
                       cam[2] >= v.lo[2] && cam[2] <= v.hi[2];
    if (in == t.camera_inside[i]) continue;
    t.camera_inside[i] = in;
    if (++t.crossing_lines > 400) return;
    REXLOG_INFO("skate2-goals: camera {} {} at ({:.1f}, {:.1f}, {:.1f})", in ? "entered" : "left", v.label, cam[0],
                cam[1], cam[2]);
  }
}

void ReportObjectivesLocked(ObjectiveTrace& t) {
  TrackCameraVolumesLocked(t);
  const int64_t now = std::chrono::duration_cast<std::chrono::milliseconds>(
                          std::chrono::steady_clock::now().time_since_epoch()).count();
  if (t.next_ms == 0) t.next_ms = now + 5000;
  if (now < t.next_ms) return;
  t.next_ms = now + 5000;
  for (int map = 0; map < 2; ++map) {
    std::string line;
    for (size_t i = 0; i < kObjectiveMessageKinds; ++i) {
      if (t.messages[map][i] == 0) continue;
      line += fmt::format("{}{}={}", line.empty() ? "" : " ", kObjectiveMessages[i], t.messages[map][i]);
    }
    if (line.empty() && t.evaluations[map] == 0) continue;
    std::string states, handled, conditions;
    for (const auto& [name, n] : t.conditions[map])
      conditions += fmt::format(" '{}' met {} not {}", name, n.first, n.second);
    for (const auto& [state, n] : t.states[map]) states += fmt::format(" {}:{}", state, n);
    for (const auto& [key, n] : t.handled[map])
      handled += fmt::format(" type {} state {} result {}:{}", uint32_t(key >> 40), uint32_t(key >> 32) & 0xFF,
                             int32_t(uint32_t(key)), n);
    // The camera trails the skater by a few metres; good enough to tell
    // whether a goal's scoring volume was ever near.
    std::string where;
    if (map == 1 && !package_volumes.empty()) {
      float cam[3]{};
      skate3::native_scene::GetFrameCamera(cam);
      std::string inside;
      for (const auto& v : package_volumes)
        if (cam[0] >= v.lo[0] && cam[0] <= v.hi[0] && cam[1] >= v.lo[1] && cam[1] <= v.hi[1] && cam[2] >= v.lo[2] &&
            cam[2] <= v.hi[2] && inside.size() < 600)
          inside += " " + v.label;
      where = fmt::format("; camera ({:.1f}, {:.1f}, {:.1f}) inside{}", cam[0], cam[1], cam[2],
                          inside.empty() ? std::string(" no goal volume") : inside);
    }
    REXLOG_INFO("skate2-goals: objectives [{}] last 5 s: messages {}; group evaluations {} (objective states{}); "
                "objective event handling{}; conditions{}{}",
                map ? "nsv" : "s3", line.empty() ? std::string("none") : line, t.evaluations[map],
                states.empty() ? std::string(" none") : states, handled.empty() ? std::string(" none") : handled,
                conditions.empty() ? std::string(" none") : conditions, where);
    std::fill(std::begin(t.messages[map]), std::end(t.messages[map]), 0u);
    t.evaluations[map] = 0;
    t.states[map].clear();
    t.handled[map].clear();
    t.conditions[map].clear();
  }
}

void CountObjectiveMessage(size_t kind, const std::string& detail = {}) {
  if (!REXCVAR_GET(skate3_skate2_goals_log)) return;
  // Round 424 (user, log 514: Boot Camp's 'Manny both pads in sequence' never completed though both pad volumes
  // were entered in order): in New San Van each line start / end and trick completion with its time, to see
  // whether a line ends between two volumes of one objective.
  if ((kind == 4 || kind == 5 || kind == 9) && ObjectiveMap() == 1) {
    static std::atomic<int> logged{0};
    if (logged.fetch_add(1) < 600) {
      float cam[3]{};
      skate3::native_scene::GetFrameCamera(cam);
      REXLOG_INFO("skate2-goals: {} at camera ({:.1f}, {:.1f}, {:.1f}){}", kObjectiveMessages[kind], cam[0], cam[1],
                  cam[2], detail);
    }
  }
  ObjectiveTrace& t = Objectives();
  std::lock_guard lock(t.mutex);
  ++t.messages[ObjectiveMap()][kind];
  ReportObjectivesLocked(t);
}
}  // namespace

// Manual.IsManualing (objective Lua binding, table at 82323B14): the objective's sequence record
// (sub_82C73E50 -> +60) float +60 > 0, pushed as a boolean (value at the new top - 8). Goals log, New San Van:
// each change of the answer with the camera, at most 400 lines (round 424, see CountObjectiveMessage).
extern "C" REX_FUNC(sub_82C64230) {
  const uint32_t lua = ctx.r3.u32;
  __imp__sub_82C64230(ctx, base);
  if (!REXCVAR_GET(skate3_skate2_goals_log) || ObjectiveMap() != 1) return;
  uint32_t top = 0, value = 0;
  if (!GuestU32(base, lua + 8, top) || !GuestU32(base, top - 8, value)) return;
  static std::atomic<uint32_t> last{2};
  static std::atomic<int> logged{0};
  if (last.exchange(value) != value && logged.fetch_add(1) < 400) {
    float cam[3]{};
    skate3::native_scene::GetFrameCamera(cam);
    REXLOG_INFO("skate2-goals: Manual.IsManualing -> {} at camera ({:.1f}, {:.1f}, {:.1f})", value, cam[0], cam[1],
                cam[2]);
  }
}

#define OBJECTIVE_MESSAGE(address, kind)  extern "C" REX_FUNC(sub_##address) {  CountObjectiveMessage(kind);  __imp__sub_##address(ctx, base); }
OBJECTIVE_MESSAGE(82C71B28, 0)
OBJECTIVE_MESSAGE(82C71B80, 1)
// Wipeout (kind 2), round 394 (user, log 484: walking into the stadium's teleport area bails the skater every
// time; no teleport was asked for): in New San Van, also each wipeout's camera position and message bytes.
extern "C" REX_FUNC(sub_82C71BD8) {
  CountObjectiveMessage(2);
  if (REXCVAR_GET(skate3_skate2_goals_log) && skate3::world_loading::IsSkate2Gameplay()) {
    static std::atomic<int> logged{0};
    std::array<uint8_t, 48> raw{};
    if (logged.fetch_add(1) < 64 && ctx.r4.u32 >= 0x10000 &&
        skate3::native_scene::GuestTryCopy(raw.data(), base + ctx.r4.u32, raw.size())) {
      float cam[3]{};
      skate3::native_scene::GetFrameCamera(cam);
      std::string hex;
      for (size_t i = 0; i < raw.size(); i += 4)
        hex += fmt::format("{}{:02X}{:02X}{:02X}{:02X}", i ? " " : "", raw[i], raw[i + 1], raw[i + 2], raw[i + 3]);
      REXLOG_INFO("skate2-goals: wipeout at camera ({:.1f}, {:.1f}, {:.1f}): message {:08X} [{}] (from {:08X})",
                  cam[0], cam[1], cam[2], ctx.r4.u32, hex, uint32_t(ctx.lr));
    }
  }
  __imp__sub_82C71BD8(ctx, base);
}
OBJECTIVE_MESSAGE(82C71D20, 3)
OBJECTIVE_MESSAGE(82C71E28, 4)
// SequenceComplete (kind 5). Round 457 (user, log 545: Trees Are Your Friend's gaps and rail matched in two lines
// and it never completed; its last check, GetSequencePoints() >= 700, could not be read): the line's points
// (message +0x14, which sub_82C6DB50 stores in each evaluating objective at +0x2B8).
extern "C" REX_FUNC(sub_82C71E80) {
  std::string detail;
  uint32_t points = 0;
  if (REXCVAR_GET(skate3_skate2_goals_log) && ctx.r4.u32 >= 0x10000 && GuestU32(base, ctx.r4.u32 + 0x14, points))
    detail = fmt::format(" line points {}", int32_t(points));
  CountObjectiveMessage(5, detail);
  __imp__sub_82C71E80(ctx, base);
}
OBJECTIVE_MESSAGE(82C71ED8, 6)
OBJECTIVE_MESSAGE(82C71F48, 7)
OBJECTIVE_MESSAGE(82C71FA0, 8)
OBJECTIVE_MESSAGE(82C72160, 9)
OBJECTIVE_MESSAGE(82C720D0, 10)
OBJECTIVE_MESSAGE(82C72060, 11)
#undef OBJECTIVE_MESSAGE

// Group enter handler: group r3 (player +64, objectives [+0, +4)), message r4.
extern "C" REX_FUNC(sub_82C6E8C0) {
  if (REXCVAR_GET(skate3_skate2_goals_log)) {
    ObjectiveTrace& t = Objectives();
    const int map = ObjectiveMap();
    std::lock_guard lock(t.mutex);
    RestartObjectiveBudgets(t);
    if (t.group_lines[map] < (map ? 40 : 16)) {
      ++t.group_lines[map];
      uint32_t group_player = 0, message_player = 0, first = 0, last = 0;
      uint64_t volume = 0;
      GuestU32(base, ctx.r3.u32 + 64, group_player);
      GuestU32(base, ctx.r4.u32 + 24, message_player);
      GuestU64(base, ctx.r4.u32 + 16, volume);
      GuestU32(base, ctx.r3.u32, first);
      GuestU32(base, ctx.r3.u32 + 4, last);
      REXLOG_INFO("skate2-goals: objectives [{}] group {:08X} enter volume {:016X}: player group {} message {}{}, "
                  "{} objectives",
                  map ? "nsv" : "s3", ctx.r3.u32, volume, group_player, message_player,
                  group_player == message_player ? "" : " (MISMATCH: no objective sees it)",
                  last >= first ? (last - first) / 4 : 0);
    }
  }
  __imp__sub_82C6E8C0(ctx, base);
}

// Objective enter check: objective r3, message r4.
extern "C" REX_FUNC(sub_82C74290) {
  if (REXCVAR_GET(skate3_skate2_goals_log)) {
    ObjectiveTrace& t = Objectives();
    const int map = ObjectiveMap();
    bool log = false;
    {
      std::lock_guard lock(t.mutex);
      RestartObjectiveBudgets(t);
      if (t.enter_lines[map] < (map ? 60 : 24)) {
        ++t.enter_lines[map];
        log = true;
      }
    }
    if (log) {
      const uint32_t objective = ctx.r3.u32;
      uint32_t state = 0, count = 0;
      uint64_t volume = 0, scoring = 0;
      GuestU32(base, objective + 1272, state);
      GuestU32(base, objective + 1704, count);
      GuestU64(base, ctx.r4.u32 + 16, volume);
      const uint32_t type = ObjectiveType(ctx, base, objective);
      const uint32_t boundary = ObjectiveAttributePointer(ctx, base, objective, true);
      if (boundary >= 0x10000) GuestU64(base, boundary + 8, scoring);
      const uint8_t inside_before = base[objective + 1549];
      __imp__sub_82C74290(ctx, base);
      uint32_t state_after = 0, count_after = 0;
      GuestU32(base, objective + 1272, state_after);
      GuestU32(base, objective + 1704, count_after);
      REXLOG_INFO("skate2-goals: objectives [{}] objective {:08X} type {} state {}->{} enter volume {:016X} "
                  "scoring boundary {:016X}{} inside {}->{} in-volume list {}->{}",
                  map ? "nsv" : "s3", objective, int32_t(type), state, state_after, volume, scoring,
                  volume == scoring ? " (match)" : "", inside_before, base[objective + 1549], count, count_after);
      return;
    }
  }
  __imp__sub_82C74290(ctx, base);
}

// Round 454 (user 452: a Spillway Sesh retry sometimes sends Danny Way down a totally different route). StartPath
// asks for any path of the goal's route ('*', path 255: log 542), so which one the leader runs was not logged.
// This logs the path the AI manager's current AI is on ([[[0x830CFD94]+0xDC]+0x180], the AI path record: its
// box at +0 / +0x10, its key at +0x20: 01, district, type, route index, 8-byte tag, path) each time it changes
// while goal objectives are evaluated in New San Van. Skate 2's heats list the paths their leader may take
// (heat AIPaths, applied by AI.FilterPaths in race_shared setup_heat): Spillway 'Strt' 0-6 and 'Vert' 0-4 (its
// route file's street paths are tagged 'St'), not 'C' 0 or 'St' 7-9. Goals log, 80 lines a goal.
static void TrackLeaderPath(uint8_t* base) {
  if (ObjectiveMap() != 1) return;
  static std::mutex mutex;
  static uint32_t last = 0, epoch = ~0u;
  static int lines = 0;
  uint32_t global = 0, ai = 0, path = 0;
  if (!GuestU32(base, 0x830CFD94, global) || !GuestU32(base, global + 0xDC, ai) || ai < 0x10000 ||
      !GuestU32(base, ai + 0x180, path))
    return;
  std::lock_guard lock(mutex);
  const uint32_t now = goal_trace_epoch.load(std::memory_order_relaxed);
  if (now != epoch) {
    epoch = now;
    lines = 0;
    last = 0;
  }
  if (path == last) return;
  last = path;
  if (lines++ >= 80) return;
  uint8_t key[16] = {};
  uint32_t box[6] = {};
  if (path < 0x10000 || !skate3::native_scene::GuestTryCopy(key, base + path + 0x20, sizeof(key)) ||
      !GuestU32(base, path, box[0]) || !GuestU32(base, path + 4, box[1]) || !GuestU32(base, path + 8, box[2]) ||
      !GuestU32(base, path + 0x10, box[3]) || !GuestU32(base, path + 0x14, box[4]) ||
      !GuestU32(base, path + 0x18, box[5])) {
    REXLOG_INFO("skate2-goals: AI route [nsv] leader path {:08X}", path);
    return;
  }
  float f[6];
  for (int i = 0; i < 6; ++i) f[i] = std::bit_cast<float>(box[i]);
  std::string hex, tag;
  for (uint8_t b : key) hex += fmt::format("{:02X}", b);
  for (int i = 7; i < 15 && key[i]; ++i) tag.push_back(key[i] >= 32 && key[i] < 127 ? char(key[i]) : '?');
  REXLOG_INFO("skate2-goals: AI route [nsv] leader on path {:08X}: route index {} tag '{}' path {} (key {}), box "
              "({:.0f}, {:.0f}, {:.0f}) - ({:.0f}, {:.0f}, {:.0f})",
              path, key[6], tag, key[15], hex, f[0], f[1], f[2], f[3], f[4], f[5]);
}

// Group evaluation: group r3 (objectives [+0, +4), state at objective +1272).
extern "C" REX_FUNC(sub_82C6E4B0) {
  if (REXCVAR_GET(skate3_skate2_goals_log)) {
    TrackLeaderPath(base);
    ObjectiveTrace& t = Objectives();
    const int map = ObjectiveMap();
    uint32_t first = 0, last = 0;
    GuestU32(base, ctx.r3.u32, first);
    GuestU32(base, ctx.r3.u32 + 4, last);
    std::lock_guard lock(t.mutex);
    ++t.evaluations[map];
    for (uint32_t at = first; at < last && at - first < 64; at += 4) {
      uint32_t objective = 0, state = 0;
      if (GuestU32(base, at, objective) && objective >= 0x10000 && GuestU32(base, objective + 1272, state) &&
          t.states[map].size() < 16)
        ++t.states[map][state];
    }
    ReportObjectivesLocked(t);
  }
  __imp__sub_82C6E4B0(ctx, base);
}

// Objective condition check (lists at objective +264, +408, +552): condition
// r3 names a Lua function at +12 (inline text) that sub_82C75EC8 calls; r3 out
// = met. Counted per name and map while goal logging is on.
extern "C" REX_FUNC(sub_82C75EC8) {
  if (!REXCVAR_GET(skate3_skate2_goals_log)) {
    __imp__sub_82C75EC8(ctx, base);
    return;
  }
  const std::string name = GuestString(base, ctx.r3.u32 + 12).substr(0, 64);
  __imp__sub_82C75EC8(ctx, base);
  const bool met = (ctx.r3.u32 & 0xFF) != 0;
  ObjectiveTrace& t = Objectives();
  std::lock_guard lock(t.mutex);
  auto& entry = t.conditions[ObjectiveMap()];
  if (entry.size() < 24 || entry.contains(name)) {
    auto& n = entry[name];
    (met ? n.first : n.second)++;
  }
}

// Objective event handler (state 4 only): objective r3 -> result r3.
extern "C" REX_FUNC(sub_82C752A8) {
  if (!REXCVAR_GET(skate3_skate2_goals_log)) {
    __imp__sub_82C752A8(ctx, base);
    return;
  }
  const uint32_t objective = ctx.r3.u32;
  uint32_t state = 0;
  GuestU32(base, objective + 1272, state);
  const uint32_t type = ObjectiveType(ctx, base, objective);
  // The volumes the objective counts the skater inside: a circular list at
  // +1696 (node +0 next, +8 volume ID), as sub_82C65438 walks it.
  std::string inside;
  if (type == 5) {
    uint32_t node = 0;
    GuestU32(base, objective + 1696, node);
    for (int i = 0; i < 16 && node >= 0x10000 && node != objective + 1696; ++i) {
      uint64_t id = 0;
      GuestU64(base, node + 8, id);
      inside += fmt::format(" {:016X}", id);
      if (!GuestU32(base, node, node)) break;
    }
  }
  __imp__sub_82C752A8(ctx, base);
  ObjectiveTrace& t = Objectives();
  std::lock_guard lock(t.mutex);
  const int map = ObjectiveMap();
  RestartObjectiveBudgets(t);
  if (type == 5 && inside != t.inside[map] && t.inside_lines[map] < 40) {
    ++t.inside_lines[map];
    t.inside[map] = inside;
    REXLOG_INFO("skate2-goals: objectives [{}] objective {:08X} type 5 state {} result {} inside{}", map ? "nsv" : "s3",
                objective, state, int32_t(ctx.r3.u32), inside.empty() ? std::string(" none") : inside);
  }
  const uint64_t key = (uint64_t(type & 0xFFFFFF) << 40) | (uint64_t(state & 0xFF) << 32) | ctx.r3.u32;
  if (t.handled[map].size() < 16 || t.handled[map].contains(key)) ++t.handled[map][key];
}

// ObjectiveTrigger.IsInVolume (Lua binding sub_82C65620: parses the quoted decimal id, ignores the name) asks
// sub_82C75148(objective, id): a volume query ([[objective+1588]+4]+8376, vt+28, with objective+8) and a match of
// the id against each returned volume's +176 (name hash) / +184 (instance id). Round 386: BLAOW's hip-to-hip
// transfer (three IsInVolume checks) was met on its first evaluation, before the skater entered any of its
// volumes. Goals log: each change of an (objective, volume) answer, with objective+8, at most 160 lines.
extern "C" REX_FUNC(sub_82C75148) {
  const uint32_t objective = ctx.r3.u32;
  const uint64_t id = ctx.r4.u64;
  uint32_t query = 0;
  GuestU32(base, objective + 8, query);
  __imp__sub_82C75148(ctx, base);
  if (!REXCVAR_GET(skate3_skate2_goals_log)) return;
  const uint32_t answer = ctx.r3.u32 & 0xFF;
  int64_t since = -1;
  uint32_t event = 0;
  if (!answer) {
    std::lock_guard lock(trigger_event_mutex);
    const auto e = trigger_events.find(id);
    if (e != trigger_events.end()) {
      since = TraceNowMs() - e->second.first;
      event = e->second.second;
    }
  }
  static std::mutex mutex;
  static std::map<std::pair<uint32_t, uint64_t>, uint32_t> last;
  static std::map<std::pair<uint32_t, uint64_t>, uint32_t> asked_after;  // (objective, volume) -> event logged
  static uint32_t epoch = 0;
  static int lines = 0;
  std::lock_guard lock(mutex);
  const auto key = std::make_pair(objective, id);
  if (since >= 0 && since <= kTriggerAskMs && asked_after[key] != event && GoalTraceLine(epoch, lines, 160)) {
    asked_after[key] = event;
    REXLOG_INFO("skate2-goals: IsInVolume objective {:08X} volume {:016X} -> 0, {} ms after its trigger event",
                objective, id, since);
  }
  const auto it = last.find(key);
  if (it != last.end() && it->second == answer) return;
  if (!GoalTraceLine(epoch, lines, 160)) return;
  last[key] = answer;
  REXLOG_INFO("skate2-goals: IsInVolume objective {:08X} (+8 {:08X}) volume {:016X} -> {}", objective, query, id,
              answer);
}

// Round 439 (user: Still Flaring It's first part, a gesture while dropping into the first bank, never completed;
// log 534: the part (Skate 2's events: line lands) was evaluated at each line end and never met). Gesture.
// DidAGesture (Lua binding sub_82C69158) answers whether the objective's gesture list (+0x490..+0x494) holds
// any entry; sub_82C73EB8 clears it with the objective's line state (entered volumes +0x6A0 / +0x8D8, grind
// ids +0xB10, sequence points +0x2B8). Goals log: each change of its answer, with the list's size, at most 40
// lines a goal.
extern "C" REX_FUNC(sub_82C69158) {
  const uint32_t lua = ctx.r3.u32;
  uint32_t top = 0;
  GuestU32(base, lua + 8, top);
  __imp__sub_82C69158(ctx, base);
  if (!REXCVAR_GET(skate3_skate2_goals_log) || top < 0x10000) return;
  uint32_t answer = 0;
  GuestU32(base, top, answer);
  static std::mutex mutex;
  static uint32_t epoch = 0;
  static int lines = 0;
  static uint32_t last = 2;
  std::lock_guard lock(mutex);
  if (answer == last) return;
  last = answer;
  if (!GoalTraceLine(epoch, lines, 40)) return;
  REXLOG_INFO("skate2-goals: Gesture.DidAGesture -> {}", answer);
}

// Round 440 (user, TEST 439: Still Flaring It's gesture drop-ins never registered although a gesture and the
// drop-in both happened; Dyrdek's gesture + grind goal works; gestures are the d-pad). Log 535: DidAGesture
// answered 0 at every line end. A gesture reaches an objective only through the manager's cMsgGesturePerformed
// handler (sub_82C723A8: for each group active at +68 whose player +64 is the message's +16, sub_82C74950 per
// objective, which appends the gesture id +20 to the list +0x490 only while the objective's state +1272 is 4);
// the line reset sub_82C73EB8 empties the list. Goals log (40 lines a goal each): each message with the
// objectives offered it (state, list before -> after), and each line reset that empties a non-empty list,
// with its caller.
namespace {
bool GuestU8(uint8_t* base, uint32_t address, uint8_t& value) {
  return address >= 0x10000 && address <= 0xfffffffe &&
         skate3::native_scene::GuestTryCopy(&value, base + address, 1);
}

uint32_t GestureListSize(uint8_t* base, uint32_t objective) {
  uint32_t first = 0, last = 0;
  if (!GuestU32(base, objective + 1168, first) || !GuestU32(base, objective + 1172, last) || last < first)
    return ~0u;
  return (last - first) / 4;
}

std::mutex gesture_trace_mutex;
uint32_t gesture_trace_epoch = 0;
int gesture_trace_lines = 0;
thread_local std::string* gesture_offers = nullptr;
}  // namespace

extern "C" REX_FUNC(sub_82C723A8) {  // objective manager: cMsgGesturePerformed
  const uint32_t msg = ctx.r4.u32;
  if (!REXCVAR_GET(skate3_skate2_goals_log) || msg < 0x10000) {
    __imp__sub_82C723A8(ctx, base);
    return;
  }
  uint32_t player = 0, gesture = 0;
  GuestU32(base, msg + 16, player);
  GuestU32(base, msg + 20, gesture);
  std::string offers;
  gesture_offers = &offers;
  __imp__sub_82C723A8(ctx, base);
  gesture_offers = nullptr;
  std::lock_guard lock(gesture_trace_mutex);
  if (!GoalTraceLine(gesture_trace_epoch, gesture_trace_lines, 40)) return;
  REXLOG_INFO("skate2-goals: GesturePerformed player {} gesture {} ->{}", player, gesture,
              offers.empty() ? std::string(" no objective (no active group of that player)") : offers);
}

// Round 441 (log 536: no cMsgGesturePerformed reached the manager all session, though the user gestured at the
// drop-in many times). The message is posted by the skater's event flush (sub_82DF0878) only on a frame whose flag
// [[skater+60]+14649] is set; sub_82DA4238 copies it from the gesture tracker's +132, which sub_82DA33E0 sets for
// one frame when its count +120 of frames in trick state 37 ([[[tracker]+48]+108]) with the state's byte +112 set
// equals the tuning value [[tracker+80]+432] (Skate 2's sub_82348B58 is the same: +0x78 against attribute
// D588009EC03AA21A).
//
// Round 442 (user, TEST 441: Still Flaring It's gesture drop-ins still never count; log 537: in 40 stretches of
// state 37 the byte +112 was never set). The state is PhysOut_Trick's gesture id (the 'PhysOut_Trick' block at
// [skater+48], copied each frame from the physics' +0x28D4 / +0x28D8; constructor default 37 = none: Skate 3 has 37
// ID_GESTURE_ entries, Skate 2 35, its none 35). Skate 2's count runs on frames whose id is back to none with +112
// set, while the tracker's +0x74 keeps the last gesture's id; sub_82DA4238 copies +0x74 to Scoring2 +188, which
// Gesture.IsGesturing answers (!= 37) and the event flush posts as the gesture id. Skate 3's physics keeps a
// gesture's id up for its whole length (log 537: states 1, 15, 24, the user's d-pad gestures, about 1.5 s each)
// and leaves +112 clear after it, so the count that feeds DidAGesture never runs in Skate 3 (no Skate 3 goal asks
// DidAGesture; its own gesture goals use IsGesturing). New San Van (skate3_skate2_gesture_hold, code + dev true):
// once a gesture's id has been up for the tuning value's frames (30, 0.5 s), the tracker's flag +132 and its copy
// [[skater+60]+14649] are set for that frame, as the count reaching the tuning value sets them, so the event
// flush posts cMsgGesturePerformed with the gesture id. A gesture counts once (not again if Skate 2's own count
// fires in the same gesture). Cost: a few guest reads a skater a frame. Goals log (40 lines a goal): each gesture
// with its id, frames, +112 frames and whether it counted.
namespace {
struct GestureRun {
  uint32_t id = 37, frames = 0, held = 0, threshold = 0;
  bool counted = false, held_rule = false;
};
std::unordered_map<uint32_t, GestureRun> gesture_runs;
}  // namespace

extern "C" REX_FUNC(sub_82DA33E0) {
  const uint32_t tracker = ctx.r3.u32;
  __imp__sub_82DA33E0(ctx, base);
  const bool hold = REXCVAR_GET(skate3_skate2_gesture_hold);
  const bool log = REXCVAR_GET(skate3_skate2_goals_log);
  if ((!hold && !log) || !skate3::world_loading::IsSkate2Gameplay()) return;
  uint32_t owner = 0, trick = 0, state = 0, tuning = 0, threshold = 0, scoring = 0;
  uint8_t held = 0, flag = 0;
  if (!GuestU32(base, tracker, owner) || !GuestU32(base, owner + 48, trick) || !GuestU32(base, trick + 108, state))
    return;
  GuestU8(base, trick + 112, held);
  GuestU8(base, tracker + 132, flag);
  if (!GuestU32(base, tracker + 80, tuning) || !GuestU32(base, tuning + 432, threshold) || threshold == 0 ||
      threshold > 600)
    threshold = 30;
  std::lock_guard lock(gesture_trace_mutex);
  auto it = gesture_runs.find(tracker);
  if (state != 37 || held) {
    GestureRun& r = gesture_runs[tracker];
    if (state != 37) r.id = state;
    ++r.frames;
    if (held) ++r.held;
    r.threshold = threshold;
    if (flag) r.counted = true;  // Skate 2's own count reached the tuning value
    if (hold && !r.counted && state != 37 && r.frames >= threshold && GuestU32(base, owner + 60, scoring) &&
        scoring >= 0x10000) {
      REX_STORE_U8(tracker + 132, 1);
      REX_STORE_U8(scoring + 14649, 1);
      r.counted = r.held_rule = true;
    }
    return;
  }
  if (it == gesture_runs.end()) {
    if (flag && log && GoalTraceLine(gesture_trace_epoch, gesture_trace_lines, 40))
      REXLOG_INFO("skate2-goals: gesture flag set outside a gesture (tracker {:08X}, tuning value {})", tracker,
                  threshold);
    return;
  }
  const GestureRun r = it->second;
  gesture_runs.erase(it);
  if (log && GoalTraceLine(gesture_trace_epoch, gesture_trace_lines, 40))
    REXLOG_INFO("skate2-goals: gesture {} for {} frames on tracker {:08X} (+112 set {} frames, tuning value {}): {}",
                r.id, r.frames, tracker, r.held, r.threshold,
                r.held_rule ? "counted (held past the tuning value)"
                : r.counted ? "counted by Skate 2's own count"
                : hold      ? "not counted (shorter than the tuning value)"
                            : "not counted (gesture hold off)");
}

extern "C" REX_FUNC(sub_82C74950) {  // one objective offered a gesture (appended only in state 4)
  const uint32_t objective = ctx.r3.u32;
  std::string* offers = gesture_offers;
  uint32_t state = 0;
  const uint32_t before = offers ? GestureListSize(base, objective) : 0;
  if (offers) GuestU32(base, objective + 1272, state);
  __imp__sub_82C74950(ctx, base);
  if (offers && offers->size() < 400)
    *offers += fmt::format(" objective {:08X} state {} list {} -> {};", objective, state, before,
                           GestureListSize(base, objective));
}

extern "C" REX_FUNC(sub_82C73EB8) {  // an objective's line reset (gesture list, volumes, grinds, points)
  const uint32_t objective = ctx.r3.u32;
  const uint32_t caller = uint32_t(ctx.lr);
  const uint32_t size = REXCVAR_GET(skate3_skate2_goals_log) ? GestureListSize(base, objective) : 0;
  __imp__sub_82C73EB8(ctx, base);
  if (!size || size == ~0u) return;
  std::lock_guard lock(gesture_trace_mutex);
  if (!GoalTraceLine(gesture_trace_epoch, gesture_trace_lines, 40)) return;
  REXLOG_INFO("skate2-goals: line reset of objective {:08X} (caller {:08X}) empties its {} gesture(s)", objective,
              caller, size);
}

// Round 440 (user, TEST 439: Gone Rogue's footplant onto the handrail never registered). Its part needs
// Tricks.DidSpecificTrickGroupThisFrame("footplants") (sub_82C66ED0) and IsInVolume(the rail) in one frame; log 535
// had the volume answer 1 a dozen times and no trick identities. The binding reads the objective's trick state
// (sub_82C73E50, called from 0x82C66F04) and tests each slot of [state+60]+1032 (count, then 200-byte slots: +132
// active, +198 must be 0, trick key +160) for membership in the group named by its argument (read through
// sub_829254F0, called from 0x82C66F24). Goals log (80 lines a goal): each change of a group's answer or of its
// active slots (key and +198).
namespace {
thread_local uint32_t trick_group_state = 0;
thread_local std::string* trick_group_name = nullptr;
}  // namespace

extern "C" REX_FUNC(sub_82C73E50) {
  const uint32_t caller = uint32_t(ctx.lr);
  __imp__sub_82C73E50(ctx, base);
  if (caller == 0x82C66F08) trick_group_state = ctx.r3.u32;
}

extern "C" REX_FUNC(sub_829254F0) {
  const uint32_t caller = uint32_t(ctx.lr);
  __imp__sub_829254F0(ctx, base);
  if (caller == 0x82C66F28 && trick_group_name) *trick_group_name = GuestString(base, ctx.r3.u32);
}

extern "C" REX_FUNC(sub_82C66ED0) {  // Tricks.DidSpecificTrickGroupThisFrame(group)
  const uint32_t lua = ctx.r3.u32;
  if (!REXCVAR_GET(skate3_skate2_goals_log)) {
    __imp__sub_82C66ED0(ctx, base);
    return;
  }
  std::string group;
  trick_group_state = 0;
  trick_group_name = &group;
  __imp__sub_82C66ED0(ctx, base);
  trick_group_name = nullptr;
  const uint32_t state = trick_group_state;
  uint32_t top = 0, answer = 0;
  if (!GuestU32(base, lua + 8, top) || !GuestU32(base, top - 8, answer)) return;
  std::string slots;
  uint32_t list = 0, count = 0;
  if (state >= 0x10000 && GuestU32(base, state + 60, list) && GuestU32(base, list + 1032, count) && count <= 64) {
    for (uint32_t i = 0; i < count; ++i) {
      const uint32_t slot = list + 1032 + i * 200;
      uint8_t active = 0, held = 0;
      uint64_t key = 0;
      if (!GuestU8(base, slot + 132, active) || !active) continue;
      GuestU8(base, slot + 198, held);
      GuestU64(base, slot + 160, key);
      slots += fmt::format(" {:016X}{}", key, held ? "(+198)" : "");
    }
  } else if (state < 0x10000) {
    slots = " no trick state";
  }
  static std::mutex mutex;
  static std::map<std::string, std::string> last;
  static uint32_t epoch = 0;
  static int lines = 0;
  std::lock_guard lock(mutex);
  std::string& seen = last[group];
  const std::string now = fmt::format("{}|{}", answer, slots);
  if (seen == now) return;
  seen = now;
  if (!GoalTraceLine(epoch, lines, 80)) return;
  REXLOG_INFO("skate2-goals: Tricks.DidSpecificTrickGroupThisFrame('{}') -> {}; active slots:{}", group, answer,
              slots.empty() ? std::string(" none") : slots);
}

// ObjectiveTrigger.EnteredVolumesInOrder (Lua, sub_82C659D8). Skate 3's reads ONE small integer key
// (sub_82925390: a volume id saturates to INT_MAX) and looks it up in a map at [object]+8; Skate 3
// commented out every condition of its own that called it. Skate 2's (82B24648 in its XEX) takes any
// number of volume ids and answers whether the objective's entered-volumes list holds them in that order
// (a subsequence): Skate 2 list at objective +0x668, Skate 3's at +1696 (sub_82C65438 = EnteredVolume walks
// it: circular, node +0 next, +8 u64 id; sub_82C764C0 appends at the tail on each volume entered,
// sub_82C76530 clears it). Round 389 (user: Closing the Circuit's loading-bay gaps, Double the Grinds'
// blind gap and Drop Your Skills never completed): 35 New San Van objectives call it with volume ids, so a
// call with a string argument, two or more arguments or a number past the int range gets Skate 2's answer;
// one small number keeps Skate 3's. Quoted ids (the converter quotes them) compare as exact 64-bit ids,
// numbers as Skate 2 does (float(id) == argument).
extern "C" REX_FUNC(sub_82C659D8) {
  const uint32_t lua = ctx.r3.u32;
  uint32_t top = 0, stack = 0;
  if (!GuestU32(base, lua + 8, top) || !GuestU32(base, lua + 12, stack) || top < stack) {
    __imp__sub_82C659D8(ctx, base);
    return;
  }
  struct Wanted {
    bool exact;
    uint64_t id;
    float value;
  };
  std::vector<Wanted> wanted;
  bool skate2 = (top - stack) / 8 >= 2;
  for (uint32_t at = stack; at + 8 <= top && wanted.size() < 16; at += 8) {
    uint32_t value = 0, type = 0;
    if (!GuestU32(base, at, value) || !GuestU32(base, at + 4, type)) break;
    if (type == 4) {  // string: TString, characters at +16
      const std::string text = GuestString(base, value + 16);
      if (text.empty() || text.find_first_not_of("0123456789") != std::string::npos) break;
      wanted.push_back({true, std::strtoull(text.c_str(), nullptr, 10), 0.0f});
      skate2 = true;
    } else if (type == 3) {  // number: lua_Number is a float in Skate 3 (and Skate 2)
      const float number = std::bit_cast<float>(value);
      if (!(std::fabs(number) < 2147483648.0f)) skate2 = true;
      wanted.push_back({false, 0, number});
    } else {
      break;  // Skate 2 reads arguments while they are numbers
    }
  }
  if (!skate2) {
    __imp__sub_82C659D8(ctx, base);
    return;
  }
  // The objective, the way EnteredVolume gets it: [[sub_828575A8(L)]].
  PPCContext call = ctx;
  call.r1.u64 = (ctx.r1.u32 - 512u) & ~15u;
  REX_STORE_U32(call.r1.u32, ctx.r1.u32);
  call.r3.u64 = lua;
  sub_828575A8(call, base);
  uint32_t holder = 0, objective = 0;
  if (GuestU32(base, call.r3.u32, holder) && holder) GuestU32(base, holder, objective);
  bool answer = false;
  size_t matched = 0;
  if (objective >= 0x10000) {
    const uint32_t head = objective + 1696;
    uint32_t node = 0;
    GuestU32(base, head, node);
    answer = wanted.empty();
    for (int guard = 0; !answer && node >= 0x10000 && node != head && guard < 4096; ++guard) {
      uint32_t hi = 0, lo = 0;
      if (!GuestU32(base, node + 8, hi) || !GuestU32(base, node + 12, lo)) break;
      const uint64_t id = (uint64_t(hi) << 32) | lo;
      const Wanted& w = wanted[matched];
      if (w.exact ? id == w.id : float(double(id)) == w.value) answer = ++matched == wanted.size();
      if (!GuestU32(base, node, node)) break;
    }
  }
  REX_STORE_U32(top, answer ? 1u : 0u);
  REX_STORE_U32(top + 4, 1u);  // boolean
  REX_STORE_U32(lua + 8, top + 8);
  ctx.r3.u64 = 1;
  if (!REXCVAR_GET(skate3_skate2_goals_log)) return;
  static std::mutex mutex;
  static std::map<std::pair<uint32_t, uint64_t>, std::pair<bool, size_t>> last;
  static uint32_t epoch = 0;
  static int lines = 0;
  const uint64_t first = wanted.empty() ? 0 : wanted[0].exact ? wanted[0].id : uint64_t(double(wanted[0].value));
  std::lock_guard lock(mutex);
  const auto key = std::make_pair(objective, first);
  const auto it = last.find(key);
  if (it != last.end() && it->second == std::make_pair(answer, matched)) return;
  if (!GoalTraceLine(epoch, lines, 160)) return;
  last[key] = {answer, matched};
  REXLOG_INFO("skate2-goals: EnteredVolumesInOrder objective {:08X} volumes {} from {:016X}: {} entered in order -> {}",
              objective, wanted.size(), first, matched, answer ? 1 : 0);
}

// Grind.IsGrindingGUID (Lua, sub_82C65D88). Skate 3's reads its argument as a STRING (sub_829254F0 =
// lua_tolstring, sub_82AE8F78 = decimal digits to u64) and compares it exactly with the two ids of the rail
// being ground (grind state [sub_82C73E50(objective)+0x40]: u64 +0x40 / +0x48, while byte +0x50 is set);
// every Skate 3 condition quotes the id (96 calls in db.big). Skate 2's (82B24C38 in its XEX) reads a Lua
// NUMBER and compares it with each id as a single float (82CDDA80 u64 -> double, frsp); its conditions pass
// bare numbers (7 base, 3 DLC), which Skate 3 turns into the rounded float's text and parses (an exponent
// form reads as 1): never the id. Round 418 (user: Boot Camp's 'Grind the ledge' never completed; log 509: in the ledge
// volume, a grind completed, the condition never met): a number argument gets Skate 2's answer; a string
// keeps Skate 3's. Packaged callers: Boot Camp 0, Let's Get Technical 1, Over The Rainbow 1-3, Shoot The View.
// Goals log: each change of an (objective, id) answer or of the rail ids, at most 160 lines.
extern "C" REX_FUNC(sub_82C65D88) {
  const uint32_t lua = ctx.r3.u32;
  uint32_t top = 0, stack = 0, value = 0, type = 0;
  if (!GuestU32(base, lua + 8, top) || !GuestU32(base, lua + 12, stack) || top < stack + 8 ||
      !GuestU32(base, stack, value) || !GuestU32(base, stack + 4, type) || type != 3) {
    __imp__sub_82C65D88(ctx, base);  // a string (Skate 3's own conditions): the exact id
    return;
  }
  const float number = std::bit_cast<float>(value);
  // The objective and its grind state, the way Skate 3's binding gets them: sub_82C73E50([[sub_828575A8(L)]]).
  PPCContext call = ctx;
  call.r1.u64 = (ctx.r1.u32 - 512u) & ~15u;
  REX_STORE_U32(call.r1.u32, ctx.r1.u32);
  call.r3.u64 = lua;
  sub_828575A8(call, base);
  uint32_t holder = 0, objective = 0;
  if (GuestU32(base, call.r3.u32, holder) && holder) GuestU32(base, holder, objective);
  bool grinding = false, answer = false;
  uint64_t ids[2] = {};
  if (objective >= 0x10000) {
    call.r3.u64 = objective;
    sub_82C73E50(call, base);
    uint32_t state = 0, flags = 0;
    if (GuestU32(base, call.r3.u32 + 0x40, state) && GuestU32(base, state + 0x50, flags) && (flags >> 24) != 0 &&
        GuestU64(base, state + 0x40, ids[0]) && GuestU64(base, state + 0x48, ids[1])) {
      grinding = true;
      answer = float(double(ids[0])) == number || float(double(ids[1])) == number;
    }
  }
  REX_STORE_U32(top, answer ? 1u : 0u);
  REX_STORE_U32(top + 4, 1u);  // boolean
  REX_STORE_U32(lua + 8, top + 8);
  ctx.r3.u64 = 1;
  if (!REXCVAR_GET(skate3_skate2_goals_log)) return;
  static std::mutex mutex;
  static std::map<std::pair<uint32_t, uint32_t>, std::pair<bool, uint64_t>> last;
  static uint32_t epoch = 0;
  static int lines = 0;
  std::lock_guard lock(mutex);
  const auto key = std::make_pair(objective, value);
  const auto now = std::make_pair(answer, ids[0] ^ (ids[1] << 1));
  const auto it = last.find(key);
  if (it != last.end() && it->second == now) return;
  if (!GoalTraceLine(epoch, lines, 160)) return;
  last[key] = now;
  REXLOG_INFO("skate2-goals: IsGrindingGUID objective {:08X} wants {:016X} (single float) grinding {} rail {:016X} "
              "{:016X} -> {}", objective, uint64_t(double(number)), grinding ? 1 : 0, ids[0], ids[1], answer ? 1 : 0);
}

// Grind.DidSpecificGrind (Lua, sub_82C65A68): Skate 3's reads a Lua number (single float) and answers whether
// any rail id in the objective's line grind list ([[sub_828575A8(L)]] +0xB10 .. +0xB14, u64 each, compared as
// single floats) matches; Skate 2's conditions pass bare numbers the same way (The Bank Job's works). Round 456
// (user, log 544: Trees Are Your Friend never completed; its gap volumes registered in order twice, each time in
// a line with a grind): goals log only, the game's own answer unchanged: each change of an (objective, id) answer
// or of the line's grind ids, at most 160 lines.
extern "C" REX_FUNC(sub_82C65A68) {
  const uint32_t lua = ctx.r3.u32;
  uint32_t top = 0, stack = 0, value = 0, type = 0;
  const bool trace = REXCVAR_GET(skate3_skate2_goals_log) && GuestU32(base, lua + 8, top) &&
                     GuestU32(base, lua + 12, stack) && top >= stack + 8 && GuestU32(base, stack, value) &&
                     GuestU32(base, stack + 4, type) && type == 3;
  PPCContext call = ctx;
  __imp__sub_82C65A68(ctx, base);
  if (!trace) return;
  const float number = std::bit_cast<float>(value);
  call.r1.u64 = (call.r1.u32 - 512u) & ~15u;
  REX_STORE_U32(call.r1.u32, ctx.r1.u32);
  call.r3.u64 = lua;
  sub_828575A8(call, base);
  uint32_t holder = 0, objective = 0;
  if (GuestU32(base, call.r3.u32, holder) && holder) GuestU32(base, holder, objective);
  std::string list;
  bool answer = false;
  uint64_t mix = 0;
  uint32_t first = 0, last_end = 0;
  if (objective >= 0x10000 && GuestU32(base, objective + 0xB10, first) && GuestU32(base, objective + 0xB14, last_end) &&
      first <= last_end && last_end - first <= 8 * 64) {
    for (uint32_t at = first; at < last_end; at += 8) {
      uint64_t id = 0;
      if (!GuestU64(base, at, id)) break;
      answer = answer || float(double(id)) == number;
      mix = mix * 1099511628211ull ^ id;
      if (at - first < 8 * 8) list += fmt::format(" {:016X}", id);
    }
  }
  static std::mutex mutex;
  static std::map<std::pair<uint32_t, uint32_t>, std::pair<bool, uint64_t>> seen;
  static uint32_t epoch = 0;
  static int lines = 0;
  std::lock_guard lock(mutex);
  const auto key = std::make_pair(objective, value);
  const auto now = std::make_pair(answer, mix);
  const auto it = seen.find(key);
  if (it != seen.end() && it->second == now) return;
  if (!GoalTraceLine(epoch, lines, 160)) return;
  seen[key] = now;
  REXLOG_INFO("skate2-goals: DidSpecificGrind objective {:08X} wants {:016X} (single float); line grinds {}:{} -> {}",
              objective, uint64_t(double(number)), (last_end - first) / 8, list.empty() ? std::string(" none") : list,
              answer ? 1 : 0);
}

// Cutscene audio (log 353): Skate 3's Own the Lot intro otl_dwtn_01 looked up
// its narration (speaker 77 line 8253) and effect (99/8253) at scene start from
// sub_82826C98 (cutscene presenter vtable 823127D0 slot 8): it builds an ICE
// evaluator over the scene (sub_828EE788/828EECC8) and reads channels 141/142,
// then 138 (play?), 139 and 140 (speaker/line) with sub_828EEB20 before the
// lookup. The Skate 2 Lilypads intro made no lookup at all. One line per scene
// start with every channel read inside (skate3_skate2_goals_log).
namespace {
struct SceneAudioTrace {
  bool active = false;   // goals log: every channel read
  bool capture = false;  // the scene's own effect channels (141 type, 142 line), always
  int32_t effect_type = 0, effect_line = 0;
  std::string reads;
};
thread_local SceneAudioTrace t_scene_audio;
}  // namespace

static void Skate2LensWithoutDistance(PPCContext& ctx);  // below, with the Skate 2 scene state

extern "C" REX_FUNC(sub_828EEB20) {  // ICE evaluator r3: value of channel r4
  const uint32_t channel = ctx.r4.u32, from = uint32_t(ctx.lr);
  __imp__sub_828EEB20(ctx, base);
  // The ICEUserChannelLens update's read of channel 102 (bl at 82676D98).
  if (channel == 102 && from == 0x82676D9Cu) Skate2LensWithoutDistance(ctx);
  if (t_scene_audio.capture) {
    if (channel == 141) t_scene_audio.effect_type = ctx.r3.s32;
    if (channel == 142) t_scene_audio.effect_line = ctx.r3.s32;
  }
  if (t_scene_audio.active && t_scene_audio.reads.size() < 400)
    t_scene_audio.reads += " " + std::to_string(channel) + "=" + std::to_string(ctx.r3.s32);
}

static std::atomic<int64_t> g_scene_audio_start_ms{0};
// The playing cutscene (its scene id, set at its audio start) and the unreadable animation samples
// logged for it (sub_82C8E950).
static std::atomic<uint32_t> g_anim_scene{0};
static std::atomic<uint32_t> g_anim_bits_refused{0};

// The cutscene camera's lens (user, log 411: the Creature Style and Busenitz Blitz intros look zoomed
// in, with Skate 3's fisheye; BS Roll and Applebutters look right). Both games' ICE cameras share one
// channel table (EYE 0-2, LOOK 3-5, DUTCH 6, LENS_LENGTH 9, LENS_LENGTH_AUX 10, NEAR_CLIP 11, ...) and an
// ICEUserChannelLens handler that turns the lens length into the camera's angle (atan2 against 15.96,
// sub_828ED1A8). Skate 2's handler (Skate 2 XEX vtable 822AC928 slot 7, sub_82597250) takes channel 9, or
// 10 when channel 101 is set, clamped to the lens table. Skate 3's (sub_82676D48) first reads channel
// 102 and, when set, derives the lens from the distance between the eye and look points (sub_82676778)
// instead. Skate 2's handheld intro cameras aim at look points ~1.8 km away (Creature Style: eye
// (1071.6, 72.0, -483.7), look (-507.1, -262.5, -1203.1)), so that distance lens gave an extreme
// telephoto (logs 410-411: 0.0549, 3.1 degrees, for the whole shot), which the fisheye pass then
// magnified. Round 346 found why channel 102 was set at all: Skate 2's scenes were exported without
// LENS_USE_DYNAMIC (102) and RAWFOCUS_RELATIVE (106), so 102 read the next channel's bits; the goals build
// now gives them Skate 3's layout (skate2_goal_intros.skate3_channel_layout, zeroed blocks: the channels'
// default 0) and the read answers 0 by itself. A Skate 2 scene still reading 1 here is one the build did
// not convert: warn (goals log) and leave the game's value alone.
static void Skate2LensWithoutDistance(PPCContext& ctx) {
  const uint32_t scene = g_anim_scene.load(std::memory_order_relaxed);
  if (ctx.r3.s32 == 0 || !scene || !nsv_skate2_scenes.count(scene)) return;
  static std::atomic<uint32_t> logged{0};
  if (REXCVAR_GET(skate3_skate2_goals_log) && logged.exchange(scene) != scene)
    REXLOG_WARN("skate2-goals: Skate 2 scene {:08X} reads LENS_USE_DYNAMIC (channel 102) = {}: its ICE object is "
                "not in Skate 3's channel layout (rebuild the goals package)",
                scene, ctx.r3.s32);
}
// Cutscene channel trace (goals log): for 3 s from each scene start, the first value each (object,
// channel) samples, both samplers. User, log 404: Appleyard's intro opened with projection m11 315
// (a 0.36 degree field of view; 0.3638 rad = 20.8 degrees) - which channel carries it.
static std::atomic<int64_t> g_channel_trace_until_ms{0};
static std::mutex g_channel_trace_mutex;
static std::unordered_set<uint64_t> g_channel_trace_seen;
static std::atomic<uint32_t> g_scene_audio_polls{0};

extern "C" REX_FUNC(sub_82826C98) {  // cutscene presenter r3, scene id r4: start its audio
  const uint32_t presenter = ctx.r3.u32, scene = ctx.r4.u32;
  const bool log = REXCVAR_GET(skate3_skate2_goals_log);
  const SceneAudioTrace saved = t_scene_audio;
  t_scene_audio = SceneAudioTrace{};
  t_scene_audio.active = log;
  t_scene_audio.capture = true;
  __imp__sub_82826C98(ctx, base);
  const std::string reads = t_scene_audio.reads;
  const int32_t scene_effect_type = t_scene_audio.effect_type, scene_effect_line = t_scene_audio.effect_line;
  t_scene_audio = saved;
  // Log 356: for the Skate 2 Lilypads intro (scene 3671477D) channels 138-140
  // read 0 / unset / 0, so no speech started (Own the Lot: speaker 77, line
  // 8253). With 138 = 1 or 2 the presenter asks [0x830CFDC4] vtable +116
  // (r4 speaker = channel 140, r5 line = channel 139; the lookup that ran from
  // 82826E7C) and keeps speaker +232, line +236, started byte +240, which its
  // update plays. Do the same with the intro's own Reda line (goals.txt).
  // Log 367: the effect line (channels 141/142: vt+104 start, held as speaker
  // 99, vt+108 play) is empty in Skate 2 scenes too, so the pro films'
  // conversations (effect lines) never played; hand it over the same way.
  std::string started;
  const auto it = nsv_intro_lines.find(scene);
  if (REXCVAR_GET(skate3_skate2_goal_intros) && it != nsv_intro_lines.end()) {
    skate3::pedestrian_speech::BeginCutsceneLines();
    // Its lines may keep the fly-by on its last frame for at most 30 s (sub_828272C8, sub_82C5E1D8).
    skate3::pedestrian_speech::HoldIntroUntil(std::chrono::duration_cast<std::chrono::milliseconds>(
                                                  std::chrono::steady_clock::now().time_since_epoch()).count() +
                                              30000);
    intro_scene_started_ms.store(std::chrono::duration_cast<std::chrono::milliseconds>(
                                     std::chrono::steady_clock::now().time_since_epoch()).count(),
                                 std::memory_order_relaxed);
    intro_scene_playing.store(scene, std::memory_order_release);
    uint32_t object = 0, vtable = 0;
    const bool speech_object = GuestU32(base, 0x830CFDC4u, object) && object >= 0x10000 &&
                               GuestU32(base, object, vtable);
    const auto start = [&](uint32_t slot, uint32_t speaker, uint32_t number, const char* what) {
      uint32_t function = 0;
      if (!speech_object || !GuestU32(base, vtable + slot, function) || function < 0x82380000u ||
          function >= 0x83000000u)
        return;
      auto call = ctx;
      call.r3.u32 = object;
      call.r4.u32 = speaker;     // vt+116: speaker, line; vt+104: line
      call.r5.u32 = number;
      if (slot == 104) call.r4.u32 = number;
      {
        PPCContext& ctx = call;  // REX_CALL_INDIRECT_FUNC uses ctx/base
        REX_CALL_INDIRECT_FUNC(function);
      }
      // Log 359: the line stays held for the whole intro (no Skate 3 audio
      // cue in a Skate 2 scene); start it once a channel holds it.
      skate3::pedestrian_speech::ReleaseCutsceneLineWhenHeld(speaker, number);
      started += fmt::format(" -> Skate 2 intro {} speaker {} line {} handed to the cutscene (start {:08X} on {:08X})",
                             what, speaker, number, function, object);
    };
    const IntroLines lines = it->second;
    // The presenter's own order: effect (channels 141/142), then speech (138-140). Log 372: started
    // after the speech, the effect's start (sub_82482D38 first posts to [0x830CFDE4] via
    // sub_8249C2D8) left Reda's Rock the Gap line never held, so it never played.
    // Log 410 (user: Busenitz Blitz's intro has no voice): its scene's own effect channels read 141 = 2,
    // 142 = 32340, a line Skate 3 has no sample for (lookup 2, not loaded); the presenter started that and
    // set +241, so the intro's conversation (99_5029, nis.big) was never handed over. Every other Skate 2
    // intro reads 141 = 0. The intro's own line from Skate 2's data replaces a different scene effect.
    const bool own_effect = scene_effect_type != 0 && scene_effect_line != int32_t(lines.effect);
    if (lines.effect && (base[presenter + 241] == 0 || own_effect)) {
      start(104, 99, lines.effect, "effect");
      base[presenter + 241] = 1;
      if (own_effect)
        started += fmt::format(" (in place of the scene's own effect channels 141={} 142={})", scene_effect_type,
                               scene_effect_line);
    }
    if (lines.line && base[presenter + 240] == 0) {
      start(116, lines.speaker, lines.line, "speech");
      StoreGuestU32(base, presenter + 232, lines.speaker);
      StoreGuestU32(base, presenter + 236, lines.line);
      base[presenter + 240] = 1;
    }
  } else {
    intro_scene_playing.store(0, std::memory_order_release);
  }
  // Every scene start (Skate 3's own intros too, for comparison) traces the
  // speech channels for 12 s, the camera for 1.5 s (user, log 403: the Slappy
  // and Appleyard intros opened sideways / inside an object), and gets its own
  // budget of unreadable-animation-sample lines (sub_82C8E950, 24 per scene).
  g_anim_scene.store(scene, std::memory_order_relaxed);
  g_anim_bits_refused.store(0, std::memory_order_relaxed);
  if (log) {
    std::lock_guard<std::mutex> lock(g_channel_trace_mutex);
    g_channel_trace_seen.clear();
    g_channel_trace_until_ms.store(std::chrono::duration_cast<std::chrono::milliseconds>(
                                       std::chrono::steady_clock::now().time_since_epoch()).count() + 3000,
                                   std::memory_order_relaxed);
  }
  if (log) {
    skate3::pedestrian_speech::WatchCutsceneSpeech(12000);
    skate3::native_scene::TraceCutsceneCamera(scene);
  }
  g_scene_audio_start_ms.store(std::chrono::duration_cast<std::chrono::milliseconds>(
                                   std::chrono::steady_clock::now().time_since_epoch()).count(),
                               std::memory_order_relaxed);
  // Goal start black screen: the presentation's intro scene started; black holds until its first frame.
  if (const int phase = goal_black_phase.load();
      (phase == kBlackPresentation || phase == kBlackAccepted) && skate3::world_loading::IsSkate2Gameplay()) {
    SetGoalBlack(kBlackIntroLoading, "the intro scene started");
  }
  g_scene_audio_polls.store(0, std::memory_order_relaxed);
  static std::atomic<uint32_t> logged{0};
  if (log && logged.fetch_add(1) < 64)
    REXLOG_INFO("skate2-goals: cutscene audio start presenter {:08X} scene {:08X}: channels{}{}", presenter, scene,
                reads.empty() ? std::string(" none read (no scene element)") : reads, started);
}

// The presenter's audio poll (sub_82826EC0, presenter r3 -> 1 once +240 and
// +241 are clear: it calls the speech object's vt+124(speaker +232, line +236)
// while +240 is set and vt+112 while +241 is set). Log 361: the Lilypads
// intro's loading screen lasted exactly as long as Reda's line once we started
// it. When the presenter polls (loading or camera) decides when a held line
// may start: the first calls after each scene start, with the flags and result
// (skate3_skate2_goals_log).
extern "C" REX_FUNC(sub_82826EC0) {
  const bool log = REXCVAR_GET(skate3_skate2_goals_log);
  const uint32_t presenter = ctx.r3.u32;
  const uint8_t speech = base[presenter + 240], effect = base[presenter + 241];
  __imp__sub_82826EC0(ctx, base);
  // Log 371: released 1.2 s after its hold, the film intro's conversation started during the loading
  // screen (the scene took 1.3 s to load), and this poll then waited for it to end before the camera
  // began. Skate 3 plays a held line when its intro starts. Log 410: this poll's first 'done' is not that
  // moment (Projects Picnic's round intro: +34 ms, its camera +988 ms; Navarrette +354 / +989): the
  // announcer began over the loading screen and the gameplay view. The camera getter (sub_827A0DD8)
  // now releases the lines when the scene's camera takes over; this poll only does after 3 s, for a
  // scene whose camera never reports.
  if ((ctx.r3.u32 & 0xFF) != 0 && intro_scene_playing.load(std::memory_order_acquire) != 0) {
    const int64_t now_ms = std::chrono::duration_cast<std::chrono::milliseconds>(
                               std::chrono::steady_clock::now().time_since_epoch()).count();
    if (now_ms - intro_scene_started_ms.load(std::memory_order_relaxed) >= 3000)
      skate3::pedestrian_speech::CutsceneCameraStarted();
  }
  if (!log) return;
  const uint32_t n = g_scene_audio_polls.fetch_add(1, std::memory_order_relaxed);
  if (n >= 6 && (n & 63) != 0) return;
  const int64_t now = std::chrono::duration_cast<std::chrono::milliseconds>(
                          std::chrono::steady_clock::now().time_since_epoch()).count();
  REXLOG_INFO("skate2-goals: cutscene audio poll {} at +{} ms: speech {}->{} effect {}->{} done {}", n + 1,
              now - g_scene_audio_start_ms.load(std::memory_order_relaxed), speech, base[presenter + 240], effect,
              base[presenter + 241], ctx.r3.u32 & 0xFF);
}

// Presenter vtable slot 16 (823127D0 + 64): is scene r4 done (its instance
// state past 1)? Log 367: Rock the Gap's camera ended 8 s into Reda's line
// and the goal began, cutting the line off. While a Skate 2 intro's handed-over
// line still plays, report its scene as not done yet, so the presentation keeps
// the fly-by's last frame until the line ends (skate3_skate2_intro_hold_for_line,
// at most 30 s after the intro started).
// Contest crowd trace (goals log; user, logs 410-412: no crowd at Projects Picnic). Skate 2's and Skate 3's
// contest scripts (contest_shared) do, per round: LivingWorld.ActivateSpectatorWaypoint(SpectatorWaypoints[i])
// and Crowd.LoadLargeCrowd(LargeCrowdData[i]). ActivateSpectatorWaypoint (sub_8284D1E0) takes its
// tSpectatorSpawnInfo (sub_82912518 arg 1; +8 the waypoint's instance id), looks the object up in the
// world object registry ([0x82085494] vt+12 by id) and hands a waypoint to the living world; an unknown id
// does nothing, silently. Projects Picnic's four (DIST_Projects|c_1a_01_street_rnd1_spectators1..4,
// 0x00074FA8..AB03E38706) are in no Skate 2 file scanned (not by name, id or hash) and Skate 2 gives it no
// large crowd. LoadLargeCrowd (sub_8284C070): tLargeCrowd (+8 crowd volume id, +16 density, +20 flag).
// One line per call, whether the registry knows the waypoint, at most 64.
static uint32_t ContestCrowdArg(PPCContext& ctx, uint8_t* base) {
  auto call = ctx;
  call.r4.u64 = 1;
  sub_82912518(call, base);
  return call.r3.u32;
}
static bool ContestCrowdLogging() {
  static std::atomic<uint32_t> lines{0};
  return REXCVAR_GET(skate3_skate2_goals_log) && lines.fetch_add(1, std::memory_order_relaxed) < 64;
}

extern "C" REX_FUNC(sub_8284D1E0) {  // LivingWorld.ActivateSpectatorWaypoint(tSpectatorSpawnInfo)
  if (!ContestCrowdLogging()) {
    __imp__sub_8284D1E0(ctx, base);
    return;
  }
  const uint32_t info = ContestCrowdArg(ctx, base);
  uint64_t id = 0;
  uint32_t object = 0, registry = 0, vtable = 0, lookup = 0;
  if (info >= 0x10000 && GuestU64(base, info + 8, id) && GuestU32(base, 0x82085494u, registry) && registry >= 0x10000 &&
      GuestU32(base, registry, vtable) && GuestU32(base, vtable + 12, lookup) && lookup >= 0x82380000u &&
      lookup < 0x83000000u) {
    auto call = ctx;
    call.r3.u32 = registry;
    call.r4.u64 = id;
    {
      PPCContext& ctx = call;  // REX_CALL_INDIRECT_FUNC uses ctx/base
      REX_CALL_INDIRECT_FUNC(lookup);
    }
    object = call.r3.u32;
  }
  __imp__sub_8284D1E0(ctx, base);
  REXLOG_INFO("skate2-goals: contest spectator waypoint {:016X}: {}", id,
              object ? fmt::format("object {:08X} in the world registry", object)
                     : std::string("no such object loaded (nothing spawns)"));
}

std::atomic<uint32_t> g_crowd_load_generation{0};  // LoadLargeCrowd calls (the registry dump's trigger)
extern "C" REX_FUNC(sub_8284C070) {  // Crowd.LoadLargeCrowd(tLargeCrowd)
  g_crowd_load_generation.fetch_add(1, std::memory_order_relaxed);
  if (!ContestCrowdLogging()) {
    __imp__sub_8284C070(ctx, base);
    return;
  }
  const uint32_t info = ContestCrowdArg(ctx, base);
  uint64_t id = 0;
  uint32_t density = 0, flag = 0;
  if (info >= 0x10000) {
    GuestU64(base, info + 8, id);
    GuestU32(base, info + 16, density);
    GuestU32(base, info + 20, flag);
  }
  float d;
  std::memcpy(&d, &density, sizeof(d));
  __imp__sub_8284C070(ctx, base);
  REXLOG_INFO("skate2-goals: contest large crowd volume {:016X} density {:.2f} flag {}", id, d, flag);
}

// A large crowd request's progress (user, log 414: Monster Open loads six crowd volumes, density 0.5, and no
// crowd appears). LoadLargeCrowd queues a 72-byte node (sub_82D5B2F0: +0 the crowd's +12, +4 state, +24 the
// volume id, +36 density, +48/+52 its spawned members); sub_82D5A458 advances it each frame. State 0 looks the
// id up in the three volume sets at [node+0]+8376 (sub_82DD7818: count +1104, objects from +80, ids +176 /
// +184) and stays at 0, retrying every frame, while none has it; a volume without a shape (+220 -> 0) ends at
// 4 with no crowd; otherwise 1 (members requested), 2, 3 (spawned, sub_82D5A798 per member), 4 (all placed).
// Goals log: every state change of a Skate 2 volume's node, and one line when a node still waits at state 0
// after 600 updates (with whether any set holds the id then), at most 96 lines.
static std::string LargeCrowdVolumeSets(uint8_t* base, uint32_t holder, uint64_t id) {
  std::string sets;
  for (uint32_t set = 0; set < 3; ++set) {
    uint32_t s = 0, count = 0, sentinel = 0;
    if (!GuestU32(base, holder + 8376 + 4 * set, s) || s < 0x10000 || !GuestU32(base, s + 1104, count) ||
        !GuestU32(base, s + 2152, sentinel))
      continue;
    sets += fmt::format(" set {}: {} volumes", set, count);
    for (uint32_t i = 0; i < count && i < 256; ++i) {
      uint32_t o = 0;
      uint64_t a = 0, b = 0;
      if (!GuestU32(base, s + 80 + 4 * i, o) || o < 0x10000 || o == sentinel) continue;
      GuestU64(base, o + 176, a);
      GuestU64(base, o + 184, b);
      if (a == id || b == id) sets += fmt::format(" (holds it: {:08X})", o);
    }
  }
  return sets.empty() ? std::string(" no volume sets") : sets;
}

// The large crowd's presentation (user, log 416: no crowd draw of any crowd shader in New San Van, native or
// emulated, while the six volumes place 193 members). Skate 3's CrowdPresentation update (sub_827B3B10) takes
// up to 200 positions from Sk8::Challenge::TheCrowdPositionBuffer ([0x830CFE74] vt+24) and makes an impostor of
// each (sub_827B3BF8, 0x70 bytes at [p+24], count p+28) from a target (sub_827B3CA8): one of at most six crowd
// characters (p+32, count p+36), each picked from the frame context's character types (sub_827B3F80: none
// when ctx+0x190 is 0) and created by the character manager ([0x83083C38]+0x219D0, sub_827BAB28). Without a
// target no impostor is made and nothing draws. Goals log, New San Van gameplay: once a second while the
// presentation updates, each stage's counts, at most 64 lines.
namespace {
struct CrowdPresentationStats {
  uint32_t updates = 0, lookups = 0, no_target = 0, creates = 0, failed_creates = 0;
  uint32_t impostors = 0, targets = 0, types = 0, types_b = 0;
  int64_t since_ms = 0;
};
std::mutex g_crowd_stats_mutex;
CrowdPresentationStats g_crowd_stats;
// Any map (a Skate 3 contest's crowd is the comparison for New San Van's).
bool CrowdPresentationTracing() { return REXCVAR_GET(skate3_skate2_goals_log); }

// The living-world model registry (registry +16: an eastl map, anchor +20, root +28; node right +0, left
// +4, key u32 +16, character type u64 +24, state +0x20, refs +0x24, family +0x28, handle +0x30) is keyed
// by sub_8296EA10 (an ELF-style string hash) of the lowercased recipe name (sub_82AE8B40), in both the
// registration sub_826AFCB8 and the crowd's lookup sub_826B0A08. Host copy, to name the entries.
uint32_t RegistryNameHash(std::string_view name) {
  uint32_t h = 0;
  for (const char raw : name) {
    const char c = raw >= 'A' && raw <= 'Z' ? char(raw + 32) : raw;
    h = (h << 4) + uint32_t(int32_t(int8_t(c)));
    const uint32_t g = h & 0xF0000000u;
    if (g) h ^= g ^ (g >> 23);
  }
  return h;
}
std::mutex registry_names_mutex;
std::unordered_map<uint32_t, std::string> registry_names;  // hash -> recipe, from registrations seen

// Every entry of the registry, named where a registration was seen (round 352: New San Van's contest crowd
// candidates have no entry; this shows what the registry holds at that moment).
void DumpModelRegistry(uint8_t* base, uint32_t registry, const char* why) {
  uint32_t root = 0;
  GuestU32(base, registry + 28, root);
  std::vector<uint32_t> stack, nodes;
  const auto valid = [&](uint32_t node) { return node >= 0x10000 && node != registry + 20; };
  for (uint32_t node = root; (valid(node) || !stack.empty()) && nodes.size() < 512;) {
    if (valid(node) && stack.size() < 64) {
      stack.push_back(node);
      if (!GuestU32(base, node + 4, node)) node = 0;  // left
      continue;
    }
    if (stack.empty()) break;
    node = stack.back();
    stack.pop_back();
    nodes.push_back(node);
    if (!GuestU32(base, node + 0, node)) node = 0;  // right
  }
  REXLOG_INFO("skate2-goals: model registry {:08X} ({}): {} entries", registry, why, nodes.size());
  std::lock_guard lock(registry_names_mutex);
  std::string line;
  for (size_t i = 0; i < nodes.size(); ++i) {
    uint32_t key = 0, state = 0, refs = 0, family = 0, handle = 0;
    uint64_t type = 0;
    GuestU32(base, nodes[i] + 16, key);
    GuestU64(base, nodes[i] + 24, type);
    GuestU32(base, nodes[i] + 0x20, state);
    GuestU32(base, nodes[i] + 0x24, refs);
    GuestU32(base, nodes[i] + 0x28, family);
    GuestU32(base, nodes[i] + 0x30, handle);
    const auto name = registry_names.find(key);
    line += fmt::format(" | {} {:08X} type {:016X} state {} refs {} family {} handle {:08X}",
                        name != registry_names.end() ? name->second : std::string("?"), key, type, state, refs,
                        family, handle);
    if ((i + 1) % 6 == 0 || i + 1 == nodes.size()) {
      REXLOG_INFO("skate2-goals: model registry entries{}", line);
      line.clear();
    }
  }
}
}  // namespace

extern "C" REX_FUNC(sub_827B3B10) {  // CrowdPresentation r3: per-frame update
  const uint32_t presentation = ctx.r3.u32;
  __imp__sub_827B3B10(ctx, base);
  if (!CrowdPresentationTracing()) return;
  uint32_t impostors = 0, targets = 0;
  GuestU32(base, presentation + 0x1C, impostors);
  GuestU32(base, presentation + 0x24, targets);
  const int64_t now = std::chrono::duration_cast<std::chrono::milliseconds>(
                          std::chrono::steady_clock::now().time_since_epoch())
                          .count();
  CrowdPresentationStats s;
  {
    std::lock_guard<std::mutex> lock(g_crowd_stats_mutex);
    g_crowd_stats.updates++;
    g_crowd_stats.impostors = impostors;
    g_crowd_stats.targets = targets;
    if (!g_crowd_stats.since_ms) g_crowd_stats.since_ms = now;
    if (now - g_crowd_stats.since_ms < 1000) return;
    s = g_crowd_stats;
    g_crowd_stats = CrowdPresentationStats{};
    g_crowd_stats.since_ms = now;
  }
  static std::atomic<uint32_t> lines{0};
  if (lines.fetch_add(1, std::memory_order_relaxed) < 64)
    REXLOG_INFO("skate2-goals: crowd presentation {:08X}: {} updates in {} ms, impostors {}, targets {}; target "
                "lookups {} ({} without a target), character types in the frame context {} / {}, crowd "
                "characters created {} ({} failed)",
                presentation, s.updates, now - s.since_ms, s.impostors, s.targets, s.lookups, s.no_target, s.types,
                s.types_b, s.creates, s.failed_creates);
}

// Where the frame context's character types go missing (log 420: the crowd query now finds Skate 2's three
// groups under nsv_s2_challenge_spectators, still 0 types). sub_827B4300 (frame context r3): candidate models from
// sub_827B46E8, each turned into a type key by sub_826B0A08 (from 827B4494) into the map ctx+0x198 (count
// ctx+0x1A4), then kept when the character manager lists the type loaded (sub_827B89F8 from 827B45CC: map nodes
// key +0x10, entry [+0x18] state +0x48 == 1) into ctx[0..] (count ctx+0x190). Goals log, New San Van, at most
// 16 context lines, 24 conversions and 8 loaded lists.
extern "C" REX_FUNC(sub_827B4300) {  // crowd presentation frame context r3
  const uint32_t frame = ctx.r3.u32;
  __imp__sub_827B4300(ctx, base);
  if (!CrowdPresentationTracing()) return;
  uint32_t candidates = 0, kept = 0;
  GuestU32(base, frame + 0x1A4, candidates);
  GuestU32(base, frame + 0x190, kept);
  static std::atomic<uint32_t> lines{0};
  if (lines.fetch_add(1, std::memory_order_relaxed) < 16)
    REXLOG_INFO("skate2-goals: crowd frame context {:08X}: {} candidate character types, {} loaded", frame,
                candidates, kept);
}

// The registry map find (sub_82528840: r3 out node pointer, r4 map, r5 key) inside a traced crowd candidate
// lookup records the node it found.
thread_local bool t_registry_find = false;
thread_local uint32_t t_registry_node = 0;
extern "C" REX_FUNC(sub_82528840) {
  const uint32_t out = ctx.r3.u32;
  __imp__sub_82528840(ctx, base);
  if (!t_registry_find) return;
  t_registry_find = false;
  GuestU32(base, out, t_registry_node);
}

// The registry entry's character type (node +0x18) is written in one place found so far: sub_826B04C8 (the
// living-world model update, from sub_82859E70 / sub_82861318) walks the registry and, for each entry whose
// character manager handle (+0x30, returned by sub_827D60A0 when sub_826AFCB8 registered the recipe) is in
// the manager's loaded list, stores that list's type and moves the state (+0x20) to 3 or 4. So a candidate
// with no type either has no entry (its model was never registered: not in the loaded actor group) or its
// character never loaded. The trace says which (log 421: all 17 New San Van candidates had no type).
extern "C" REX_FUNC(sub_826B0A08) {  // r3 out u64 type key, r4 registry, r5 {model collection, name}
  const uint32_t out = ctx.r3.u32, registry = ctx.r4.u32, info = ctx.r5.u32;
  const bool crowd = uint32_t(ctx.lr) == 0x827B4498u && CrowdPresentationTracing();
  if (crowd) {
    t_registry_find = true;
    t_registry_node = 0;
  }
  __imp__sub_826B0A08(ctx, base);
  if (!crowd) return;
  t_registry_find = false;
  uint32_t record = 0, name_field = 0, name = 0;
  uint64_t model = 0, type = 0;
  if (GuestU32(base, info, record) && record >= 0x10000) GuestU64(base, record + 24, model);
  if (GuestU32(base, info + 4, name_field) && name_field >= 0x10000) GuestU32(base, name_field, name);
  GuestU64(base, out, type);
  std::string entry = "no registry entry";
  const uint32_t node = t_registry_node;
  if (node >= 0x10000 && node != registry + 20) {
    uint32_t state = 0, refs = 0, family = 0, recipe = 0, handle = 0;
    GuestU32(base, node + 0x20, state);
    GuestU32(base, node + 0x24, refs);
    GuestU32(base, node + 0x28, family);
    GuestU32(base, node + 0x2C, recipe);
    GuestU32(base, node + 0x30, handle);
    entry = fmt::format("registry entry state {} (3 loaded), refs {}, family {}, character manager handle {:08X}",
                        state, refs, family, handle);
  }
  const std::string recipe = name >= 0x10000 ? GuestString(base, name) : std::string();
  static std::atomic<uint32_t> lines{0};
  if (lines.fetch_add(1, std::memory_order_relaxed) < 32)
    REXLOG_INFO("skate2-goals: crowd candidate model {:016X} '{}' (registry key {:08X}) -> character type "
                "{:016X} ({})",
                model, recipe, RegistryNameHash(recipe), type, entry);
  // Round 352: the first New San Van miss after each crowd load dumps what the registry holds.
  static std::atomic<uint32_t> dumped_generation{~0u};
  const uint32_t generation = g_crowd_load_generation.load(std::memory_order_relaxed);
  if (entry == "no registry entry" && recipe.starts_with("nsv_s2_") &&
      dumped_generation.exchange(generation, std::memory_order_relaxed) != generation)
    DumpModelRegistry(base, registry, fmt::format("New San Van crowd candidate '{}' missing", recipe).c_str());
}

extern "C" REX_FUNC(sub_827B89F8) {  // character manager r3: loaded type keys into r4[0..r5)
  const uint32_t keys = ctx.r4.u32;
  const bool crowd = uint32_t(ctx.lr) == 0x827B45D0u && CrowdPresentationTracing();
  __imp__sub_827B89F8(ctx, base);
  if (!crowd) return;
  const uint32_t n = ctx.r3.u32;
  std::string list;
  for (uint32_t i = 0; i < n && i < 12; ++i) {
    uint64_t k = 0;
    GuestU64(base, keys + 8 * i, k);
    list += fmt::format(" {:016X}", k);
  }
  static std::atomic<uint32_t> lines{0};
  if (lines.fetch_add(1, std::memory_order_relaxed) < 8)
    REXLOG_INFO("skate2-goals: crowd: the character manager lists {} loaded character types:{}", n, list);
}

extern "C" REX_FUNC(sub_827B3CA8) {  // CrowdPresentation r3, frame context r4: an impostor target or 0
  const uint32_t frame = ctx.r4.u32;
  __imp__sub_827B3CA8(ctx, base);
  if (!CrowdPresentationTracing()) return;
  uint32_t types = 0, types_b = 0;
  GuestU32(base, frame + 0x190, types);
  GuestU32(base, frame + 0x194, types_b);
  std::lock_guard<std::mutex> lock(g_crowd_stats_mutex);
  g_crowd_stats.lookups++;
  if (!ctx.r3.u32) g_crowd_stats.no_target++;
  g_crowd_stats.types = types;
  g_crowd_stats.types_b = types_b;
}

extern "C" REX_FUNC(sub_827BAB28) {  // crowd character manager: create a crowd character (0 = failed)
  __imp__sub_827BAB28(ctx, base);
  if (!CrowdPresentationTracing()) return;
  std::lock_guard<std::mutex> lock(g_crowd_stats_mutex);
  g_crowd_stats.creates++;
  if (!ctx.r3.u32) g_crowd_stats.failed_creates++;
}

extern "C" REX_FUNC(sub_82D5A458) {  // large crowd request node r3: advance one frame
  const uint32_t node = ctx.r3.u32;
  uint32_t before = 0, holder = 0;
  uint64_t id = 0;
  const bool trace = REXCVAR_GET(skate3_skate2_goals_log) && GuestU32(base, node + 4, before) &&
                     GuestU64(base, node + 24, id);
  __imp__sub_82D5A458(ctx, base);
  if (!trace) return;
  static std::atomic<uint32_t> lines{0};
  static std::mutex mutex;
  static std::unordered_map<uint32_t, uint32_t> waiting;  // node -> updates spent at state 0
  uint32_t after = 0, first = 0, last = 0;
  GuestU32(base, node + 4, after);
  GuestU32(base, node + 0, holder);
  GuestU32(base, node + 48, first);
  GuestU32(base, node + 52, last);
  uint32_t waited = 0;
  {
    std::lock_guard<std::mutex> lock(mutex);
    waited = after == 0 ? ++waiting[node] : (waiting.erase(node), 0u);
  }
  if (after != before && lines.fetch_add(1, std::memory_order_relaxed) < 96)
    REXLOG_INFO("skate2-goals: large crowd volume {:016X} (node {:08X}): state {} -> {}, {} members", id, node,
                before, after, last >= first ? (last - first) / 48 : 0);
  if (after == 0 && waited == 600 && lines.fetch_add(1, std::memory_order_relaxed) < 96)
    REXLOG_INFO("skate2-goals: large crowd volume {:016X} (node {:08X}) still unresolved after 600 updates:{}", id,
                node, holder >= 0x10000 ? LargeCrowdVolumeSets(base, holder, id) : std::string(" no crowd holder"));
}

extern "C" REX_FUNC(sub_82827248) {
  const uint32_t scene = ctx.r4.u32;
  __imp__sub_82827248(ctx, base);
  if ((ctx.r3.u32 & 0xFF) == 0 || !REXCVAR_GET(skate3_skate2_intro_hold_for_line) || scene == 0 ||
      intro_scene_playing.load(std::memory_order_acquire) != scene)
    return;
  const int64_t now = std::chrono::duration_cast<std::chrono::milliseconds>(
                          std::chrono::steady_clock::now().time_since_epoch()).count();
  const int64_t elapsed = now - intro_scene_started_ms.load(std::memory_order_relaxed);
  static std::atomic<uint32_t> held_scene{0};
  static std::atomic<int64_t> held_since{0};
  if (elapsed < 30000 && skate3::pedestrian_speech::CutsceneLinesPlaying(base)) {
    if (held_scene.exchange(scene) != scene) {
      held_since.store(now, std::memory_order_relaxed);
      REXLOG_INFO("skate2-goals: intro scene {:08X} ended {} ms in with its line still playing; holding its "
                  "last frame until the line ends", scene, elapsed);
    }
    ctx.r3.u64 = 0;
    return;
  }
  if (held_scene.exchange(0) == scene)
    REXLOG_INFO("skate2-goals: intro scene {:08X} released after holding its last frame {} ms", scene,
                now - held_since.load(std::memory_order_relaxed));
  else if (REXCVAR_GET(skate3_skate2_goals_log))
    REXLOG_INFO("skate2-goals: intro scene {:08X} done {} ms in; no handed-over line playing", scene, elapsed);
  intro_scene_playing.store(0, std::memory_order_release);
}

// Presenter vtable slot 17 (sub_828272C8): is scene r4 playing (instance state 1)? Logs 374/377: Rock
// the Gap's line was cut when the fly-by ended and slot 16 never reported the scene done (its instance
// is already gone, so both queries answer 0). While the intro's handed-over line still plays, answer
// 'playing', so the presentation stays on the fly-by's last frame (the channel stop is held off in
// sub_82C5E1D8).
extern "C" REX_FUNC(sub_828272C8) {
  const uint32_t scene = ctx.r4.u32;
  __imp__sub_828272C8(ctx, base);
  if ((ctx.r3.u32 & 0xFF) != 0 || scene == 0 || intro_scene_playing.load(std::memory_order_acquire) != scene)
    return;
  static std::atomic<uint32_t> holding{0};
  if (skate3::pedestrian_speech::IntroHoldActive() && skate3::pedestrian_speech::IntroLinesStartedPlaying(base)) {
    if (holding.exchange(scene) != scene && REXCVAR_GET(skate3_skate2_goals_log))
      REXLOG_INFO("skate2-goals: intro scene {:08X} finished with its line still playing; reported as playing "
                  "until the line ends", scene);
    ctx.r3.u64 = 1;
    return;
  }
  // Only after a hold: before its instance exists the scene also answers 0.
  if (holding.exchange(0) != scene) return;
  if (REXCVAR_GET(skate3_skate2_goals_log))
    REXLOG_INFO("skate2-goals: intro scene {:08X} line ended; the intro moves on", scene);
  skate3::pedestrian_speech::HoldIntroUntil(0);
  intro_scene_playing.store(0, std::memory_order_release);
}

// Cutscene channel sampler (sub_828EE8E8: out r3, ICE object r4, channel r5, key index r6). A channel's
// key count is the u16 at object + [descriptor (0x830BBEA8 + channel*4) +16] * 16 + 610 and its data at
// object + (channel + 1257) * 4. Logs 373/375: the film intro 4e01 crashed ~9 s into the conversation in
// the bit reader (sub_82C8E950) reading key 0xFFFF of a camera-effect channel (81-83, sub_828F2410) of a
// Skate 2 scene. Log 378: Skate 3's own scenes read key == count all the time (interpolation reads one key
// past the last segment), so only an index beyond the count reads the last key instead. The same holds
// for the second sampler, sub_82C88198 (descriptors 0x830C1424, count +558, data (channel + 1199) * 4).
static void ClampCutsceneKey(PPCContext& ctx, uint8_t* base, uint32_t table, uint32_t count_at) {
  const uint32_t object = ctx.r4.u32, channel = ctx.r5.u32, key = ctx.r6.u32 & 0xFFFF;
  uint32_t descriptor = 0, slot = 0;
  if (object < 0x10000 || channel >= 1024 || !GuestU32(base, table + channel * 4, descriptor) ||
      descriptor < 0x10000 || !GuestU32(base, descriptor + 16, slot) || slot >= 4096)
    return;
  const uint32_t count = REX_LOAD_U16(object + slot * 16 + count_at);
  // Logs 385-386 (Hit And Bounce, ~10 s into the intro): a channel without keys (count 0) asked for key
  // 0xFFFF (-1) and the bit reader read 0xFFFF elements past the track. Key 0 instead.
  if (count == 0) {
    if (key == 0) return;
    static std::atomic<uint32_t> empty{0};
    if (REXCVAR_GET(skate3_skate2_goals_log) && empty.fetch_add(1) < 16)
      REXLOG_INFO("skate2-goals: cutscene channel {} of ICE object {:08X} has no keys; key {} -> 0 (from {:08X})",
                  channel, object, key, uint32_t(ctx.lr));
    ctx.r6.u64 = 0;
    return;
  }
  if (key <= count) return;
  static std::atomic<uint32_t> clamped{0};
  if (REXCVAR_GET(skate3_skate2_goals_log) && clamped.fetch_add(1) < 24)
    REXLOG_INFO("skate2-goals: cutscene channel {} of ICE object {:08X}: key {} beyond its last key {} (from {:08X}); "
                "last key used", channel, object, key, count, uint32_t(ctx.lr));
  ctx.r6.u64 = count;
}

static void TraceCutsceneChannel(uint8_t* base, const char* sampler, uint32_t out, uint32_t object,
                                 uint32_t channel, uint32_t key) {
  const int64_t until = g_channel_trace_until_ms.load(std::memory_order_relaxed);
  if (!until || out < 0x10000 || object < 0x10000) return;
  const int64_t now = std::chrono::duration_cast<std::chrono::milliseconds>(
                          std::chrono::steady_clock::now().time_since_epoch()).count();
  if (now > until) return;
  {
    std::lock_guard<std::mutex> lock(g_channel_trace_mutex);
    if (g_channel_trace_seen.size() >= 192 ||
        !g_channel_trace_seen.insert((uint64_t(object) << 16) ^ (uint64_t(channel) << 1) ^ (sampler[0] == 'B'))
             .second)
      return;
  }
  uint32_t words[4] = {};
  for (int i = 0; i < 4; ++i) GuestU32(base, out + i * 4, words[i]);
  float floats[4];
  std::memcpy(floats, words, sizeof(floats));
  REXLOG_INFO("skate2-goals: cutscene {:08X} channel {} {} of object {:08X} key {}: out {:08X} {:08X} {:08X} "
              "{:08X} ({:.4f} {:.4f} {:.4f} {:.4f})",
              g_anim_scene.load(std::memory_order_relaxed), sampler, channel, object, key, words[0], words[1],
              words[2], words[3], floats[0], floats[1], floats[2], floats[3]);
}

// Skate 2 cutscene camera field of view (log 406, Appleyard's intro: an extreme close-up, projection m11
// 315 = a 0.3637 degree field of view). The camera manager's field of view getter sub_827A0DD8 returns
// DEGREES (sub_827FFBD0 multiplies by pi/180 into ViewCamera::SetProjection, sub_82802B98). It picks one of
// four sources: +4064 (bytes 3922 or 4224 set), +4308 (byte 4304), +4720 (byte 4640: the cutscene camera
// message 0x95A7A8D8, handler sub_827A0E90), else the active camera's +112. In the camera mode Appleyard's
// first shot uses (channel 12 = 1, channel 20 = 0) Skate 3's ICE camera hands channel 14 over as that
// value; Skate 2's data keeps channel 14 in radians there (0.3637 = 20.8 degrees). Hit And Bounce (channel
// 12 = 0) and Slappy's fly-by (channel 20 = 1) take their field of view from other channels and were
// right. So for Skate 2 scenes only: the camera channels 12, 14 and 20 are recorded per ICE object as
// sampled, and a field of view the getter returns that is the channel 14 of an object in that mode is
// converted to degrees. Log 407: the 328 conversion in the message handler never fired (that scene's
// camera reaches the manager through another of the four sources), so it sits on the getter now.
// Log 409 (user: Applebutters, BS Roll and Creature Style FTL intros all look like an extreme close-up;
// BS Roll throughout, Creature Style normal for its last seconds): the getter returned 0.2856, 0.0549 and
// 0.5493 "degrees" in those scenes, and none equalled a recorded channel 14 (BS Roll and Creature Style
// play in the other camera mode, channel 12 = 0 and channel 20 = 1), so the 329 match never fired. The
// value the camera hands the manager is derived from the channels, not channel 14 as is. No shot has a
// field of view under 3.2 degrees and a radians one is always under pi, so in a Skate 2 scene any such
// value is taken as radians, whatever source and camera mode delivered it. The goals log traces the
// getter per scene (source, value, the camera objects' channels 9-24 as last sampled) when it changes.
struct Skate2CameraChannels {
  float ch[32];
  uint32_t seen = 0;     // bit per channel
  uint32_t samples = 0;  // channel 0 (EYE_X) samples: stops moving when the scene's camera is no longer evaluated
};
static std::mutex g_skate2_camera_mutex;
static std::unordered_map<uint32_t, Skate2CameraChannels> g_skate2_camera;
static std::atomic<uint32_t> g_skate2_camera_scene{0};

static void RecordSkate2CameraChannel(uint8_t* base, uint32_t out, uint32_t object, uint32_t channel) {
  if (channel >= 32) return;
  const uint32_t scene = g_anim_scene.load(std::memory_order_relaxed);
  if (!scene || !nsv_skate2_scenes.count(scene) || out < 0x10000) return;
  uint32_t raw = 0;
  if (!GuestU32(base, out, raw)) return;
  float value;
  std::memcpy(&value, &raw, sizeof(value));
  std::lock_guard<std::mutex> lock(g_skate2_camera_mutex);
  if (g_skate2_camera_scene.exchange(scene, std::memory_order_relaxed) != scene) g_skate2_camera.clear();
  Skate2CameraChannels& cam = g_skate2_camera[object];
  cam.ch[channel] = value;
  cam.seen |= 1u << channel;
  if (channel == 0) ++cam.samples;
}

// Round 411 (user: the intro camera movement is weird in several goals). Log 500, Gonz Gap's intro (7A09ED98,
// camera-only, SPACE_EYE/LOOK 1 = world: sub_828F36B0 leaves the vector as is): the channels sample Skate 2's
// keys exactly (eye 2709.333 / -217.806 / -60.470, look 2710.924 / -213.105 / -60.578 at key 0), the ICE camera
// hands them on as (1, 2, 0) (82829860), yet the drawn camera stood 6 m away (-218.21, -55.77, 2713.02: 4.7 m
// higher), rolled ~10 degrees (DUTCH 0) and pitched further down. The native trace (skate3_native_scene.cpp)
// compares the two through the whole intro with this.
bool skate3::world_loading::Skate2SceneCameraSample(uint32_t scene, float eye[3], float look[3], float shake[2],
                                                    uint32_t& samples) {
  if (!scene || g_anim_scene.load(std::memory_order_relaxed) != scene) return false;
  std::lock_guard<std::mutex> lock(g_skate2_camera_mutex);
  if (g_skate2_camera_scene.load(std::memory_order_relaxed) != scene) return false;
  for (const auto& [object, cam] : g_skate2_camera) {
    if ((cam.seen & 0x3F) != 0x3F) continue;
    eye[0] = cam.ch[1], eye[1] = cam.ch[2], eye[2] = cam.ch[0];
    look[0] = cam.ch[4], look[1] = cam.ch[5], look[2] = cam.ch[3];
    shake[0] = (cam.seen >> 23) & 1 ? cam.ch[23] : 0.0f;
    shake[1] = (cam.seen >> 24) & 1 ? cam.ch[24] : 0.0f;
    samples = cam.samples;
    return true;
  }
  return false;
}

// Round 412 (user, log 501: Gonz Gap's intro camera "moves around drastically", Girl S.K.A.T.E.'s starts inside
// geometry). Log 501's drawn camera stood 5 m above the ground (the intro's eye 0.4 m), looked level and 10 deg
// down past the intro's look point, and drifted +z where the eye moves -z; static reading found Skate 2's and
// Skate 3's ICE curve code (sub_828F0BB0 = S2 8283A2C8), shake code and the 13 shake curves (ice_000.bin, slot 36)
// the same. So the trace now follows Skate 3's ICE camera update (sub_828F1C90: sub_828F2C38 builds
// the matrix from the channels through sub_828F3450, then sub_828F2410 applies the camera shake and sub_828F2B58
// the collision avoidance) stage by stage for a playing Skate 2 scene (goals log only).
static skate3::world_loading::Skate2IceCameraStages g_skate2_ice_stages;  // under g_skate2_camera_mutex

static bool Skate2IceStageTraced() {
  if (!REXCVAR_GET(skate3_skate2_goals_log)) return false;
  const uint32_t scene = g_anim_scene.load(std::memory_order_relaxed);
  return scene && nsv_skate2_scenes.count(scene);
}

static void ReadGuestFloats(uint8_t* base, uint32_t at, float* out, int count) {
  for (int i = 0; i < count; ++i) {
    uint32_t raw = 0;
    GuestU32(base, at + 4 * i, raw);
    std::memcpy(&out[i], &raw, sizeof(float));
  }
}

extern "C" REX_FUNC(sub_828F3450) {
  const uint32_t matrix = ctx.r4.u32, eye = ctx.r5.u32, look = ctx.r6.u32;
  __imp__sub_828F3450(ctx, base);
  if (!Skate2IceStageTraced() || matrix < 0x10000 || eye < 0x10000 || look < 0x10000) return;
  std::lock_guard<std::mutex> lock(g_skate2_camera_mutex);
  ReadGuestFloats(base, matrix, g_skate2_ice_stages.built, 16);
  ReadGuestFloats(base, eye, g_skate2_ice_stages.eye, 3);
  ReadGuestFloats(base, look, g_skate2_ice_stages.look, 3);
  g_skate2_ice_stages.scene = g_anim_scene.load(std::memory_order_relaxed);
  ++g_skate2_ice_stages.calls;
}

extern "C" REX_FUNC(sub_828F2410) {
  const uint32_t matrix = ctx.r4.u32;
  __imp__sub_828F2410(ctx, base);
  if (!Skate2IceStageTraced() || matrix < 0x10000) return;
  std::lock_guard<std::mutex> lock(g_skate2_camera_mutex);
  ReadGuestFloats(base, matrix, g_skate2_ice_stages.shaken, 16);
}

extern "C" REX_FUNC(sub_828F2B58) {
  const uint32_t matrix = ctx.r4.u32;
  __imp__sub_828F2B58(ctx, base);
  if (!Skate2IceStageTraced() || matrix < 0x10000) return;
  std::lock_guard<std::mutex> lock(g_skate2_camera_mutex);
  ReadGuestFloats(base, matrix, g_skate2_ice_stages.final_matrix, 16);
}

bool skate3::world_loading::Skate2SceneCameraStages(uint32_t scene,
                                                     skate3::world_loading::Skate2IceCameraStages& out) {
  std::lock_guard<std::mutex> lock(g_skate2_camera_mutex);
  if (!scene || g_skate2_ice_stages.scene != scene || !g_skate2_ice_stages.calls) return false;
  out = g_skate2_ice_stages;
  return true;
}

// Which of the getter's sources answered (its own branch order).
static const char* CameraFovSource(uint8_t* base, uint32_t manager) {
  if (base[manager + 3922] || base[manager + 4224]) return "+4064";
  if (base[manager + 4304]) return "+4308";
  if (base[manager + 4640]) return "+4720 (cutscene message)";
  uint32_t camera = 0;
  if (GuestU32(base, manager + 3656, camera) && camera >= 0x10000 && base[camera + 105]) return "active camera +112";
  return "fallback camera +192";
}

static void TraceSkate2CameraFov(uint8_t* base, uint32_t scene, uint32_t manager, float fov, bool converted) {
  struct Trace {
    uint32_t scene = 0, lines = 0;
    float last = -1.0f;
    const char* source = nullptr;
    std::chrono::steady_clock::time_point start;
  };
  static std::mutex mutex;
  static Trace t;
  const char* source = CameraFovSource(base, manager);
  std::string channels;
  {
    std::lock_guard<std::mutex> lock(mutex);
    if (t.scene != scene) t = Trace{scene, 0, -1.0f, nullptr, std::chrono::steady_clock::now()};
    if (t.lines >= 48 || (source == t.source && std::fabs(fov - t.last) <= 0.05f * std::fabs(t.last))) return;
    ++t.lines;
    t.last = fov;
    t.source = source;
  }
  {
    std::lock_guard<std::mutex> lock(g_skate2_camera_mutex);
    if (g_skate2_camera_scene.load(std::memory_order_relaxed) == scene) {
      int objects = 0;
      for (const auto& [o, cam] : g_skate2_camera) {
        if (++objects > 2) break;
        channels += fmt::format(" | object {:08X}:", o);
        for (int c = 9; c <= 24; ++c)
          if (cam.seen & (1u << c)) channels += fmt::format(" {}={:.4f}", c, cam.ch[c]);
      }
    }
  }
  const double ms = std::chrono::duration<double, std::milli>(std::chrono::steady_clock::now() - t.start).count();
  REXLOG_INFO("skate2-goals: scene {:08X} +{:.0f} ms camera field of view {:.4f} from {}{}{}", scene, ms, fov,
              source, converted ? fmt::format(" (radians: {:.2f} degrees used)", fov * 57.2957795f) : "",
              channels);
}

extern "C" REX_FUNC(sub_827A0DD8) {
  const uint32_t manager = ctx.r3.u32;
  __imp__sub_827A0DD8(ctx, base);
  const uint32_t scene = g_anim_scene.load(std::memory_order_relaxed);
  if (!scene || !nsv_skate2_scenes.count(scene)) return;
  const float fov = float(ctx.f1.f64);
  // Log 412: with Skate 3's distance lens skipped (Skate2LensWithoutDistance) every Skate 2 intro hands
  // the manager degrees from Skate 2's lens path (Navarrette 38.2, Busenitz 24.4, Braydon 39.0, the Projects
  // Picnic round intro 67.2 = 2 * atan(15.96 / 24)). The sub-3.2 values the 329-333 radians conversion
  // corrected were that distance lens's output; the conversion is gone, the trace stays.
  const bool radians = false;
  // The intro's held lines start when its own camera takes over (one of the cutscene sources; the
  // fallback camera is the gameplay view still showing while the scene loads). Log 410: ~1 s after
  // the scene start in every Skate 2 intro.
  if (intro_scene_playing.load(std::memory_order_acquire) == scene &&
      (base[manager + 3922] || base[manager + 4224] || base[manager + 4304] || base[manager + 4640]))
    skate3::pedestrian_speech::CutsceneCameraStarted();
  if (REXCVAR_GET(skate3_skate2_goals_log)) TraceSkate2CameraFov(base, scene, manager, fov, radians);
}

extern "C" REX_FUNC(sub_82C88198) {
  ClampCutsceneKey(ctx, base, 0x830C1424u, 558);
  const uint32_t out = ctx.r3.u32, object = ctx.r4.u32, channel = ctx.r5.u32, key = ctx.r6.u32 & 0xFFFF;
  __imp__sub_82C88198(ctx, base);
  TraceCutsceneChannel(base, "B", out, object, channel, key);
  RecordSkate2CameraChannel(base, out, object, channel);
}

extern "C" REX_FUNC(sub_828EE8E8) {
  ClampCutsceneKey(ctx, base, 0x830BBEA8u, 610);
  const uint32_t out = ctx.r3.u32, object = ctx.r4.u32, channel = ctx.r5.u32, key = ctx.r6.u32 & 0xFFFF;
  __imp__sub_828EE8E8(ctx, base);
  TraceCutsceneChannel(base, "A", out, object, channel, key);
  RecordSkate2CameraChannel(base, out, object, channel);
}

// Packed channel value (sub_82C8EA70: out r3, channel descriptor r4, data r5, element r6; modes 0-4 read
// element r6 through the bit reader sub_82C8E950, otherwise the descriptor's constant at +32). Log 385
// (dump 8008, as dump 17916 of log 373): Hit And Bounce's intro crashed in the bit reader with element
// 0xFFFF, from the pedestrian/scene-actor path (sub_826D7E20, sub_8279E350) via the ICE sampler: a channel
// without keys (count 0, which ClampCutsceneKey leaves alone) asked for key -1. The element 'not found'
// sentinel now takes the descriptor's constant, as a constant channel does, instead of reading 0xFFFF *
// width bits past the track.
extern "C" REX_FUNC(sub_82C8EA70) {
  if ((ctx.r6.u32 & 0xFFFF) == 0xFFFF && ctx.r4.u32 >= 0x10000 && ctx.r3.u32 >= 0x10000) {
    uint32_t constant = 0;
    GuestU32(base, ctx.r4.u32 + 32, constant);
    StoreGuestU32(base, ctx.r3.u32, constant);
    static std::atomic<uint32_t> guarded{0};
    if (REXCVAR_GET(skate3_skate2_goals_log) && guarded.fetch_add(1) < 16)
      REXLOG_INFO("skate2-goals: animation channel {:08X} asked for element 0xFFFF (from {:08X}); its constant "
                  "used", ctx.r4.u32, uint32_t(ctx.lr));
    return;  // r3 still holds out, as the function returns it
  }
  __imp__sub_82C8EA70(ctx, base);
}

// Animation channel bit reader (sub_82C8E950: descriptor r3 (bit width at +28), data r4, element r5; reads
// the bytes holding bits [element * width, element * width + width) of data). Log 391 (dump 6048, Hit And
// Bounce's intro at the second camera, the shot with the security guards): it faulted reading guest
// 0x1FC3BB52, an unmapped page, through sub_828EE978 -> sub_828EE8E8 -> sub_82C8EA70, with an element that
// was not the 0xFFFF sentinel (the guard above passed it). Whether the element or the data pointer is bad is
// not known (the dump has no guest context). Unreadable bytes now read as 0 for that sample, logged with the
// descriptor, data, element, width and caller (goals log).
extern "C" REX_FUNC(sub_82C8E950) {
  const uint32_t descriptor = ctx.r3.u32, data = ctx.r4.u32, element = ctx.r5.u32;
  uint32_t width = 0;
  if (descriptor >= 0x10000 && GuestU32(base, descriptor + 28, width) && width >= 1 && width <= 64) {
    const uint64_t first_bit = uint64_t(width) * element;
    const uint64_t start = uint64_t(data) + (first_bit >> 3);
    const uint64_t length = ((first_bit + width + 7) >> 3) - (first_bit >> 3);
    uint8_t bytes[16];
    if (start + length > 0x100000000ull || data < 0x10000 ||
        !skate3::native_scene::GuestTryCopy(bytes, base + start, size_t(length))) {
      if (REXCVAR_GET(skate3_skate2_goals_log) && g_anim_bits_refused.fetch_add(1) < 24)
        REXLOG_WARN("skate2-goals: animation bits unreadable in scene {:08X} (descriptor {:08X} data {:08X} element "
                    "{} width {} -> {:08X}; from {:08X}); sample read as 0",
                    g_anim_scene.load(std::memory_order_relaxed), descriptor, data, element, width,
                    uint32_t(start), uint32_t(ctx.lr));
      ctx.r3.u64 = 0;
      return;
    }
  }
  __imp__sub_82C8E950(ctx, base);
}

// ---- Goal givers: the character standing at a goal's marker (round 373) ----
// User (round 373, screenshot): Busenitz's Follow the Leader marker had no Busenitz under it; of the three Urban
// Downhill deathrace markers nearby (all three name Freeway) only one had a skater under it. The challenge
// manager's living-world pass (sub_825543E0) queues one request per tGlobalSpawnCharacterInfo entry (64-byte
// requests: +0 challenge, +8 the entry {+8 character key, +24 locator name}, +20 model pending, +24 entity,
// +32 entity id, +40 slot). The spawner sub_82554C68 gives a request one of 8 slots (sub_82554B38: -1 once 8 are
// in use), registers the character's model (sub_826AFCB8 from 82555574) and, once it is loaded, asks the entity
// factory ([0x83085498] vtable +4) for the character; a created one is filed by sub_82D07180 (from 825556E0), a
// refused one leaves +24 empty. Log 454: Busenitz got a slot and his model loaded, yet no Busenitz stood there.
// skate3_skate2_goal_giver_trace logs each step per request (state changes only, capped).
REXCVAR_DEFINE_BOOL(skate3_skate2_goal_giver_trace, false, "Skate 3",
                    "Log New San Van goal givers (the character at a goal marker): slot, model request, creation")
    .lifecycle(rex::cvar::Lifecycle::kHotReload);
namespace {
std::string GiverRequestText(uint8_t* base, uint32_t request) {
  uint32_t challenge = 0, entry = 0, locator = 0;
  uint64_t character = 0;
  GuestU32(base, request, challenge);
  GuestU32(base, request + 8, entry);
  if (entry >= 0x10000) {
    GuestU64(base, entry + 8, character);
    GuestU32(base, entry + 24, locator);
  }
  const uint64_t key = challenge >= 0x10000 ? ChallengeKey(base, challenge) : 0;
  const auto it = nsv_challenge_names.find(key);
  return fmt::format("{} character {:016X} at '{}' (request {:08X})",
                     it == nsv_challenge_names.end() ? fmt::format("challenge {:016X}", key) : it->second, character,
                     locator >= 0x10000 ? GuestString(base, locator) : std::string(), request);
}
void GiverTrace(uint8_t* base, uint32_t request, const std::string& what) {
  if (!skate3::world_loading::IsSkate2Gameplay() || request < 0x10000) return;
  static std::mutex mutex;
  static std::unordered_map<uint32_t, std::string> last;
  static int lines = 0;
  std::lock_guard lock(mutex);
  auto& seen = last[request];
  if (seen == what || lines >= 600) return;
  seen = what;
  ++lines;
  REXLOG_INFO("skate2-givers: {}: {}", GiverRequestText(base, request), what);
}

// The challenge manager's current challenge (sub_82554C68 reads it as [manager+4] vtable +12 right after a
// creation: a giver whose challenge it is gets character flags 0x40 at +3277 and +3276 and loses 0x20 at
// +3276, [entity+5896]). Called the same way as the spawner does.
std::string GiverActiveChallenge(PPCContext& ctx, uint8_t* base, uint32_t manager) {
  uint32_t object = 0, vtable = 0, fn = 0;
  if (manager < 0x10000 || !GuestU32(base, manager + 4, object) || object < 0x10000 ||
      !GuestU32(base, object, vtable) || !GuestU32(base, vtable + 12, fn) || fn < 0x82000000u || fn >= 0x83000000u)
    return "unknown";
  const uint32_t frame = (ctx.r1.u32 - 256) & ~15u;
  StoreGuestU32(base, frame, ctx.r1.u32);  // Back chain.
  auto call = ctx;
  call.r1.u32 = frame;
  call.r3.u32 = object;
  {
    PPCContext& ctx = call;  // REX_CALL_INDIRECT_FUNC uses ctx/base
    REX_CALL_INDIRECT_FUNC(fn);
  }
  const uint32_t challenge = call.r3.u32;
  if (challenge < 0x10000) return "none";
  const uint64_t key = ChallengeKey(base, challenge);
  const auto it = nsv_challenge_names.find(key);
  return it == nsv_challenge_names.end() ? fmt::format("{:016X}", key) : it->second;
}

// Created givers watched for 60 s. Log 457: the creation object's flag bytes stayed 00 and its +496/+528 0.0
// for visible givers too, so the fade lives on the presentation entity (cLivingWorldPresEntity, ticked by
// sub_827C1188: opacity Vector4 +528 = min(spawn ramp +576, distance term), fading byte +580, LOD +16);
// GiverPresTick pairs presentation entities with a watched giver by position.
struct GiverWatch {
  uint32_t request = 0, entity = 0;
  int64_t since_ms = 0;
  float at[3] = {};
  uint32_t pres = 0;        // presentation entity seen standing on the spawn point
  bool reported_none = false;
};
std::mutex giver_watch_mutex;
std::vector<GiverWatch> giver_watch;
std::atomic<int> giver_watch_size{0};

// Empty while the giver exists (its presentation entity reports the rest).
std::string GiverEntityState(uint8_t* base, GiverWatch& w, int64_t now) {
  uint32_t handle = 0;
  GuestU32(base, w.request + 24, handle);
  if (handle == 0) return "gone (request has no entity)";
  if (w.pres == 0 && !w.reported_none && now - w.since_ms > 5000) {
    w.reported_none = true;
    return "no presentation entity ticked on its spawn point 5 s after creation";
  }
  return {};
}

float GuestF32(uint8_t* base, uint32_t address) {
  uint32_t word = 0;
  GuestU32(base, address, word);
  return std::bit_cast<float>(word);
}

const char* FadeLevel(float x) { return x <= 0.004f ? "0" : x >= 0.996f ? "1" : "partial"; }
}  // namespace

namespace skate3::world_loading {
// sub_827C1188 exit (sim thread), every LivingWorld presentation entity: one standing within 1 m (horizontal)
// of a watched giver's spawn point is that giver's; its fade state is logged on change.
void GiverPresTick(PPCContext& ctx, uint8_t* base, uint32_t pres) {
  if (giver_watch_size.load(std::memory_order_relaxed) == 0 || pres < 0x10000 ||
      !REXCVAR_GET(skate3_skate2_goal_giver_trace))
    return;
  // Position: vtable +56 returns a pointer to it (sub_827C1188 uses it for the distance fade).
  uint32_t vtable = 0, fn = 0;
  if (!GuestU32(base, pres, vtable) || !GuestU32(base, vtable + 56, fn) || fn < 0x82000000u || fn >= 0x83000000u)
    return;
  const uint32_t frame = (ctx.r1.u32 - 256) & ~15u;
  StoreGuestU32(base, frame, ctx.r1.u32);  // Back chain.
  auto call = ctx;
  call.r1.u32 = frame;
  call.r3.u32 = pres;
  {
    PPCContext& ctx = call;  // REX_CALL_INDIRECT_FUNC uses ctx/base
    REX_CALL_INDIRECT_FUNC(fn);
  }
  const uint32_t at = call.r3.u32;
  if (at < 0x10000) return;
  const float x = GuestF32(base, at), y = GuestF32(base, at + 4), z = GuestF32(base, at + 8);
  uint32_t request = 0;
  {
    std::lock_guard lock(giver_watch_mutex);
    float best = 1.0f;
    for (GiverWatch& w : giver_watch) {
      const float d = std::hypot(w.at[0] - x, w.at[2] - z);
      if (d < best && std::fabs(w.at[1] - y) < 2.5f) {
        best = d;
        request = w.request;
      }
    }
    if (request == 0) return;
    for (GiverWatch& w : giver_watch)
      if (w.request == request) w.pres = pres;
  }
  uint32_t lod = 0;
  GuestU32(base, pres + 16, lod);
  uint8_t fading = 0;
  skate3::native_scene::GuestTryCopy(&fading, base + pres + 580, 1);
  const std::string state =
      fmt::format("presentation entity {:08X}: opacity {} (spawn ramp {}, fading byte {}), LOD {}, +612/+616 = "
                  "{:.1f}/{:.1f}",
                  pres, FadeLevel(GuestF32(base, pres + 528)), FadeLevel(GuestF32(base, pres + 576)), fading, lod,
                  GuestF32(base, pres + 612), GuestF32(base, pres + 616));
  static std::mutex mutex;
  static std::unordered_map<uint32_t, std::string> last;
  static int lines = 0;
  {
    std::lock_guard lock(mutex);
    auto& seen = last[pres];
    if (seen == state || lines >= 600) return;
    seen = state;
    ++lines;
  }
  GiverTrace(base, request, state);
}
}  // namespace skate3::world_loading

// The goal-giver spawner (manager r3), each living-world update: the watched givers' state on change.
extern "C" REX_FUNC(sub_82554C68) {
  __imp__sub_82554C68(ctx, base);
  if (!REXCVAR_GET(skate3_skate2_goal_giver_trace)) return;
  std::vector<std::pair<uint32_t, std::string>> lines;
  {
    std::lock_guard lock(giver_watch_mutex);
    const int64_t now = SteadyNowMs();
    std::erase_if(giver_watch, [&](const GiverWatch& w) { return now - w.since_ms > 60000; });
    giver_watch_size.store(int(giver_watch.size()), std::memory_order_relaxed);
    for (GiverWatch& w : giver_watch) {
      std::string state = GiverEntityState(base, w, now);
      if (!state.empty()) lines.emplace_back(w.request, std::move(state));
    }
  }
  for (const auto& [request, state] : lines) GiverTrace(base, request, state);
}

// Slot for a request (called with the request in r29 at both sites).
extern "C" REX_FUNC(sub_82554B38) {
  const uint32_t request = ctx.r29.u32, caller = uint32_t(ctx.lr);
  __imp__sub_82554B38(ctx, base);
  // Only the spawner's two calls (sub_82554C68 .. 82555C08) carry the request in r29.
  if (caller > 0x82554C68 && caller < 0x82555C08 && REXCVAR_GET(skate3_skate2_goal_giver_trace)) {
    GiverTrace(base, request, ctx.r3.s32 < 0 ? std::string("no slot (all 8 goal-giver slots in use)")
                                             : fmt::format("slot {}", ctx.r3.s32));
  }
}

// A created goal giver is filed here (entity in r31, request in r29).
extern "C" REX_FUNC(sub_82D07180) {
  if (uint32_t(ctx.lr) == 0x825556E0 && REXCVAR_GET(skate3_skate2_goal_giver_trace)) {
    uint32_t entity_handle = 0;
    GuestU32(base, ctx.r29.u32 + 24, entity_handle);
    // The spawn transform's translation row is the request's +48 (sub_82554C68: lvx v127, r29, r14 = 48).
    float at[3] = {};
    for (int i = 0; i < 3; ++i) {
      uint32_t word = 0;
      GuestU32(base, ctx.r29.u32 + 48 + i * 4, word);
      at[i] = std::bit_cast<float>(word);
    }
    uint8_t request_flag = 0;
    skate3::native_scene::GuestTryCopy(&request_flag, base + ctx.r29.u32 + 12, 1);
    const std::string active = GiverActiveChallenge(ctx, base, ctx.r23.u32);
    GiverTrace(base, ctx.r29.u32,
               fmt::format("created at ({:.2f}, {:.2f}, {:.2f}) (entity {:08X}, handle {:08X}); the challenge manager's "
                           "current challenge: {}; request flag +12 = {}",
                           at[0], at[1], at[2], ctx.r31.u32, entity_handle, active, request_flag));
    std::lock_guard lock(giver_watch_mutex);
    std::erase_if(giver_watch, [&](const GiverWatch& w) { return w.request == ctx.r29.u32; });
    giver_watch.push_back({ctx.r29.u32, ctx.r31.u32, SteadyNowMs(), {at[0], at[1], at[2]}});
    giver_watch_size.store(int(giver_watch.size()), std::memory_order_relaxed);
  }
  __imp__sub_82D07180(ctx, base);
}

// Fixed camera object (vtable 823028A0) slot 18 (sub_825EE2D0): the challenge key its camera (sub_825EDCE8)
// reads at +64. Log 375: after No Mugshots Please the photo editor filmed from Downtown photo_dwtn_01's
// camera; one line per key with skate3_skate2_goals_log.
extern "C" REX_FUNC(sub_825EE2D0) {
  const uint64_t key = ctx.r4.u64;
  if (REXCVAR_GET(skate3_skate2_goals_log)) {
    static std::mutex mutex;
    static std::unordered_set<uint64_t> seen;
    std::lock_guard<std::mutex> lock(mutex);
    if (seen.size() < 64 && seen.insert(key).second) {
      const auto it = nsv_challenge_names.find(key);
      REXLOG_INFO("skate2-goals: fixed camera given challenge {:016X} ({}) from {:08X}", key,
                  it == nsv_challenge_names.end() ? "not a package goal" : it->second, uint32_t(ctx.lr));
    }
  }
  __imp__sub_825EE2D0(ctx, base);
}

// The fixed camera builder itself (sub_825EDCE8): the challenge key at camera object +64 it reads the
// camera from (log 378: the photo editor never called the setter, yet filmed from Downtown photo_dwtn_01's
// camera). One line per key with skate3_skate2_goals_log.
extern "C" REX_FUNC(sub_825EDCE8) {
  uint64_t key = 0;
  if (REXCVAR_GET(skate3_skate2_goals_log) && GuestU64(base, ctx.r3.u32 + 64, key)) {
    static std::mutex mutex;
    static std::unordered_set<uint64_t> seen;
    std::lock_guard<std::mutex> lock(mutex);
    if (seen.size() < 64 && seen.insert(key).second) {
      const auto it = nsv_challenge_names.find(key);
      REXLOG_INFO("skate2-goals: fixed camera built for challenge {:016X} ({}) by camera object {:08X} from {:08X}",
                  key, it == nsv_challenge_names.end() ? "not a package goal" : it->second, ctx.r3.u32,
                  uint32_t(ctx.lr));
    }
  }
  __imp__sub_825EDCE8(ctx, base);
}

// Discovery status lookup (sub_8255C4C8: manager r3, challenge key r4 -> eDiscoveryStatus NotDiscovered 0,
// Discovered 1, SeenIntro 2; Lua Discovery.GetDiscoveryStatus). User, log 378: an Own the Spot started from
// the Challenge Map before its spot was ever found showed 'Spot Found' through the intro into the goal, and
// no arrow or scoring followed (Rock the Gap); started again (then SeenIntro) it worked. A spot the Challenge
// Map is starting (map_start_goal, BeforeRetailTeleport) counts as found: the intro still plays.
REXCVAR_DEFINE_BOOL(skate3_skate2_map_start_found, true, "Skate 3",
                    "New San Van: an Own the Spot started from the Challenge Map counts as already found (no "
                    "'Spot Found' discovery at the start; its intro still plays)")
    .lifecycle(rex::cvar::Lifecycle::kHotReload);
extern "C" REX_FUNC(sub_8255C4C8) {
  const uint64_t key = ctx.r4.u64;
  __imp__sub_8255C4C8(ctx, base);
  // Only a New San Van goal start sets map_start_goal (the gameplay flag reads false during a Challenge Map
  // start: the pause menu's mode 4).
  if (ctx.r3.u32 != 0 || key == 0 || key != map_start_goal.load() || !REXCVAR_GET(skate3_skate2_map_start_found))
    return;
  const int64_t now = std::chrono::duration_cast<std::chrono::milliseconds>(
                          std::chrono::steady_clock::now().time_since_epoch()).count();
  if (now > map_start_until.load()) return;
  ctx.r3.u64 = 1;
  static std::atomic<uint64_t> logged{0};
  if (REXCVAR_GET(skate3_skate2_goals_log) && logged.exchange(key) != key) {
    const auto it = nsv_challenge_names.find(key);
    REXLOG_INFO("skate2-goals: {} started from the Challenge Map before its spot was found; counts as found",
                it == nsv_challenge_names.end() ? std::string("?") : it->second);
  }
}

// Living-world pass of a challenge (sub_825543E0: manager r3, challenge r4; reached from the challenge
// manager's living-world update sub_82553DD0, vtable 822FEC68). It reads the challenge's living-world
// management array (0x555C505A36C3353A, Skate 3's photos/contests/OTL) and its guard spawns on patrol
// waypoints (0x0CBE4B5EE9580E8D, Sk8::Challenge::tSpawnLivingWorldOnWaypointInfo: Skate 2's no-skate
// zones, which the goals package brings back as nsv_nsz_*) and queues each request (sub_825547F0) or
// defers it (sub_82557228, when its entity/category is not resolvable yet). Logged per challenge once a
// minute while skate3_skate2_goals_log is on, to see New San Van's security zones spawn their guards.
// sub_82553AD0 (manager r3, challenge r4; vtable 822FEC6C next to the pass) puts a challenge on the
// living-world list (manager+22792) when sub_8254D870 (character spawns) or sub_8254D8E0 (waypoint
// spawns, 0x0CBE...) finds any. Log 384: no zone reached the pass; this says whether each package
// challenge was offered and listed (goals log, once per challenge).
extern "C" REX_FUNC(sub_82553AD0) {
  const uint32_t manager = ctx.r3.u32, challenge = ctx.r4.u32;
  uint32_t before = 0, after = 0;
  const bool log = REXCVAR_GET(skate3_skate2_goals_log);
  if (log) GuestU32(base, manager + 22796, before);
  __imp__sub_82553AD0(ctx, base);
  if (!log) return;
  GuestU32(base, manager + 22796, after);
  const uint64_t key = ChallengeKey(base, challenge);
  const auto it = nsv_challenge_names.find(key);
  if (it == nsv_challenge_names.end()) return;
  static std::mutex mutex;
  static std::unordered_set<uint64_t> seen;
  std::lock_guard lock(mutex);
  if (seen.insert(key).second)
    REXLOG_INFO("skate2-zones: {} offered to the living-world list: {}", it->second,
                after != before ? "listed" : "not listed (no character or waypoint spawns found)");
}

// AI skater route load (sub_824597B8: r3 route object, r4 route name 'ch_<type>_<district>_<index>'; it opens
// content/aipaths/AIPATH_Challenge_<name>.rx2). Logs 384-389: Hit And Bounce's pros stand still though the
// package's routes are linked (no open failure since 308). Says which route each goal asks for and what the
// loader returned (goals log, New San Van, each name once).
extern "C" REX_FUNC(sub_824597B8) {
  const bool log = REXCVAR_GET(skate3_skate2_goals_log) && skate3::world_loading::IsSkate2Gameplay();
  const std::string name = log ? GuestString(base, ctx.r4.u32) : std::string();
  const uint32_t object = ctx.r3.u32;
  __imp__sub_824597B8(ctx, base);
  if (!log) return;
  static std::mutex mutex;
  static std::unordered_set<std::string> seen;
  std::lock_guard lock(mutex);
  if (seen.size() < 64 && seen.insert(name).second)
    REXLOG_INFO("skate2-goals: AI skater route '{}' requested (object {:08X}) -> {:08X}", name, object, ctx.r3.u32);
}

// Hit And Bounce's pros idle (logs 380-395): the film never asks for its route. The only route request path is
// slot 4 of the challenge system's AI interface (object +12, vtable 0x822FF0CC): sub_82566548 builds
// 'ch_<type>_<district>_<index>' and calls sub_824597B8. Slot 3 (sub_82566740) counts the challenge's
// Competitors (sub_8256D8D8 / sub_8256D970) and sets up the AI skaters. The film logic, Skate 3's shared
// state graph challenge_stategraph\objectives_shared, spawns them from Lua (EnterAiBasedChallenge,
// SpawnAIAtLocation, StartPath ...; its LoadPaths native only returns a constant). Says who calls the two
// slots (guest callers) and which AI natives the script reaches (goals log, each line capped).
namespace {
std::string GuestCallerChain(uint8_t* base, uint32_t frame) {
  std::string callers;
  for (int i = 0; i < 8; ++i) {
    uint32_t next = 0, lr = 0;
    if (!GuestU32(base, frame, next) || next <= frame || !GuestU32(base, next - 8, lr)) break;
    char text[16];
    std::snprintf(text, sizeof(text), " %08X", lr);
    callers += text;
    frame = next;
  }
  return callers;
}

void TraceAiSlot(const char* what, PPCContext& ctx, uint8_t* base) {
  if (!REXCVAR_GET(skate3_skate2_goals_log)) return;
  static std::mutex mutex;
  static int lines = 0;
  static std::string last;  // the teleport loader repeats slot 3 every frame until the hull is in
  std::lock_guard lock(mutex);
  std::string key = fmt::format("{} {:08X} {:08X} {:08X}", what, ctx.r3.u32, ctx.r4.u32, uint32_t(ctx.lr));
  if (lines >= 48 || key == last) return;
  last = std::move(key);
  ++lines;
  REXLOG_INFO("skate2-goals: AI {} [{}] interface {:08X} challenge {:08X} r5 {:08X} from {:08X}; callers{}", what,
              skate3::world_loading::IsSkate2Gameplay() ? "nsv" : "s3", ctx.r3.u32, ctx.r4.u32, ctx.r5.u32,
              uint32_t(ctx.lr), GuestCallerChain(base, ctx.r1.u32));
}

// The AI challenge whose competitors were set up last, and whether its route was loaded since (log 396).
struct AiRouteState {
  uint32_t iface = 0, challenge = 0;
  bool active = false, routed = false;
};
std::mutex g_ai_route_mutex;
AiRouteState g_ai_route;
}  // namespace

// Log 396: the challenge loader (sub_82DD4E08) loads a goal's AI route only in its state 4, which it reaches
// when state 2 marked the goal (asset load type 1, or loader mode [+2076] 8/16 at that moment). A goal started
// from the Challenge Map goes through the teleport loader sub_82709068 instead: it calls slot 1 and slot 3
// (competitor setup) every frame until the hull is in, and never slot 4. Hit And Bounce's script then spawned
// its two pros and ran StartPath with no route loaded: they stood still. No Mugshots (started from its marker)
// took states 3/4 and its two AI skaters skated. When the script enters its AI phase (EnterAiBasedChallenge)
// and the challenge set up last has had no route load, the route is loaded through the same slot 4 call,
// before the AI phase starts, as state 4 does. All maps; acts only when the route is missing.
REXCVAR_DEFINE_BOOL(skate3_challenge_ai_route_on_teleport, true, "Skate 3",
                    "Load an AI challenge's skater route when it was started without the challenge loader's AI "
                    "step (Challenge Map teleport): its pros/AI skaters follow their route instead of standing "
                    "still")
    .lifecycle(rex::cvar::Lifecycle::kHotReload);

extern "C" REX_FUNC(sub_82566740) {  // challenge system AI slot 3: competitors set up
  TraceAiSlot("competitor setup (slot 3)", ctx, base);
  {
    std::lock_guard lock(g_ai_route_mutex);
    if (!g_ai_route.active || g_ai_route.challenge != ctx.r4.u32) {
      g_ai_route = {ctx.r3.u32, ctx.r4.u32, true, false};
    }
  }
  __imp__sub_82566740(ctx, base);
}

extern "C" REX_FUNC(sub_82566548) {  // challenge system AI slot 4: route load
  TraceAiSlot("route load (slot 4)", ctx, base);
  {
    std::lock_guard lock(g_ai_route_mutex);
    if (g_ai_route.challenge == ctx.r4.u32) g_ai_route.routed = true;
  }
  __imp__sub_82566548(ctx, base);
}

// Lua EnterAiBasedChallenge (objectives_shared): see skate3_challenge_ai_route_on_teleport above.
extern "C" REX_FUNC(sub_8284B5B8) {
  TraceGoalScript("EnterAiBasedChallenge", uint32_t(ctx.lr), base, ctx.r3.u32);
  AiRouteState pending;
  {
    std::lock_guard lock(g_ai_route_mutex);
    if (g_ai_route.active && !g_ai_route.routed && REXCVAR_GET(skate3_challenge_ai_route_on_teleport)) {
      pending = g_ai_route;
      g_ai_route.routed = true;
    }
  }
  if (pending.iface >= 0x10000 && pending.challenge >= 0x10000) {
    if (REXCVAR_GET(skate3_skate2_goals_log))
      REXLOG_INFO("skate2-goals: AI route for challenge {:08X} was never loaded (started without the loader's AI "
                  "step); loading it before the AI phase",
                  pending.challenge);
    auto call = ctx;
    call.r3.u64 = pending.iface;
    call.r4.u64 = pending.challenge;
    call.r5.u64 = 0;
    sub_82566548(call, base);
  }
  __imp__sub_8284B5B8(ctx, base);
}

// Lua UnloadPaths: the loaded route is gone; a restart that enters the AI phase again loads it again.
extern "C" REX_FUNC(sub_8284A498) {
  TraceGoalScript("UnloadPaths", uint32_t(ctx.lr), base, ctx.r3.u32);
  {
    std::lock_guard lock(g_ai_route_mutex);
    g_ai_route.routed = false;
  }
  __imp__sub_8284A498(ctx, base);
}

// Competitor count (r3 competitor list, r4 challenge; Competitors array of the global data, or the online
// list): what the Lua GetNumCompetitors and slot 3 see.
extern "C" REX_FUNC(sub_8256D8D8) {
  const uint32_t challenge = ctx.r4.u32, caller = uint32_t(ctx.lr);
  __imp__sub_8256D8D8(ctx, base);
  if (!REXCVAR_GET(skate3_skate2_goals_log)) return;
  static std::mutex mutex;
  static int lines = 0;
  static uint64_t last = 0;
  std::lock_guard lock(mutex);
  const uint64_t key = (uint64_t(challenge) << 32) ^ (uint64_t(caller) << 8) ^ uint32_t(ctx.r3.u32);
  if (lines >= 32 || key == last) return;
  last = key;
  ++lines;
  REXLOG_INFO("skate2-goals: AI competitor count [{}] challenge {:08X} = {} (from {:08X})",
              skate3::world_loading::IsSkate2Gameplay() ? "nsv" : "s3", challenge, ctx.r3.s32, caller);
}

// Log 492 (Alphabet S.K.A.T.E., Mike Carroll): "{0:s} is the leader" and the turn messages showed a blank name.
// Skate 3's S.K.A.T.E. graph (challenge_stategraph\skate; 1up does the same) reads every skater's name once, as
// its single-player setup starts, with Online.GetSkaterName (sub_828464C8: the inline name at +0x20 of skater
// table slot [0x83067068] + index * 168) and keeps it in SkatersList. An AI competitor's slot is registered and
// named only by SpawnAIAtLocation (sub_8245DA78 -> sub_824FF660 kind 3 -> sub_824FF158: the ai_characters record
// of the competitor key at AI object +0x7B8, its +0x18 label 'ID_COMMON_MIKE_CARROLL' localized), which the
// script runs after that read, so the list kept an empty name. Skate 3's own S.K.A.T.E. games name no
// competitors; Skate 2's graph passes no name to these messages. In New San Van, a name read of an AI
// competitor's still-unregistered slot (kind 0, past the humans, competitor key set up by slot 3) names the slot
// with the same sub_824FF158 call the spawn makes (kind 3 for the call); the slot is put back once the native has
// pushed the name, so the spawn registers it as before. Challenge.GetPlayerName (sub_82840238) reads the same
// field. Costs a few guest reads per name read (state entry only).
// Log 493: no name either: the first build read the table pointer from 0x82067068 ('lis r11, -0x7cfa' is
// 0x8306xxxx, not 0x8206xxxx), so every check failed and nothing was named. A read of an AI index the hook
// leaves alone now says why (goals log).
namespace {
constexpr uint32_t kSkaterTable = 0x83067068;    // [0x83067060 + 8] (sub_828464C8, sub_824FF158), 7 slots of 168 bytes
constexpr uint32_t kChallengeGame = 0x830CFD94;  // [+0xDC] challenge system, [+0x180] AI object

struct EarlyAiSlotName {
  uint32_t slot = 0;       // 0: nothing to put back
  uint8_t names[64] = {};  // +0x20 and +0x40 before the call
};

EarlyAiSlotName NameUnspawnedAiSlot(PPCContext& ctx, uint8_t* base, uint32_t index, const char* native) {
  EarlyAiSlotName early;
  uint32_t table = 0, kind = 0, humans = 0, game = 0, system = 0, ai = 0;
  uint64_t key = 0;
  if (index == 0 || index >= 7 || !GuestU32(base, kSkaterTable, table) || !table) return early;
  const uint32_t slot = table + index * 168;
  if (!GuestU32(base, slot + 24, kind) || kind != 0 || !GuestU32(base, table + 0x504, humans) || index < humans ||
      index - humans >= 6 || !GuestU32(base, kChallengeGame, game) || !GuestU32(base, game + 0xDC, system) ||
      !GuestU32(base, system + 0x180, ai) || !GuestU64(base, ai + (index - humans + 0xF7) * 8, key) || !key ||
      key == ~0ull || !skate3::native_scene::GuestTryCopy(early.names, base + slot + 32, sizeof(early.names))) {
    if (REXCVAR_GET(skate3_skate2_goals_log) && kind != 1) {  // kind 1: a human's slot, named by its setup
      static std::atomic<int> skipped{0};
      if (skipped.fetch_add(1) < 8)
        REXLOG_INFO("skate2-goals: {} read skater slot {} (kind {}, humans {}, AI object {:08X}, competitor "
                    "{:016X}): left to the game, name '{}'",
                    native, index, kind, humans, ai, key, GuestString(base, slot + 32));
    }
    return early;
  }
  StoreGuestU32(base, slot + 24, 3);
  auto call = ctx;
  call.r3.u64 = table;
  call.r4.u64 = index;
  sub_824FF158(call, base);
  StoreGuestU32(base, slot + 24, 0);
  early.slot = slot;
  if (REXCVAR_GET(skate3_skate2_goals_log)) {
    static std::atomic<int> lines{0};
    if (lines.fetch_add(1) < 16)
      REXLOG_INFO("skate2-goals: {} read AI competitor slot {} before its spawn: named '{}' (competitor {:016X})",
                  native, index, GuestString(base, slot + 32), key);
  }
  return early;
}

void PutBackAiSlot(uint8_t* base, const EarlyAiSlotName& early) {
  if (early.slot) std::memcpy(base + early.slot + 32, early.names, sizeof(early.names));
}
}  // namespace

extern "C" REX_FUNC(sub_828464C8) {  // Lua Online.GetSkaterName(index)
  EarlyAiSlotName early;
  if (skate3::world_loading::IsSkate2Gameplay()) {
    auto arg = ctx;
    arg.r4.u64 = 1;
    sub_829252F0(arg, base);  // luaL_checkinteger(L, 1), as the native does
    early = NameUnspawnedAiSlot(ctx, base, arg.r3.u32, "Online.GetSkaterName");
  }
  __imp__sub_828464C8(ctx, base);
  PutBackAiSlot(base, early);
}

extern "C" REX_FUNC(sub_82840238) {  // Lua Challenge.GetPlayerName(index)
  EarlyAiSlotName early;
  if (skate3::world_loading::IsSkate2Gameplay()) {
    auto arg = ctx;
    arg.r4.u64 = 1;
    arg.r5.u64 = 0;
    sub_82925390(arg, base);  // luaL_optinteger(L, 1, 0), as the native does
    early = NameUnspawnedAiSlot(ctx, base, arg.r3.u32, "Challenge.GetPlayerName");
  }
  __imp__sub_82840238(ctx, base);
  PutBackAiSlot(base, early);
}

static thread_local int lw_pass_queued = -1;
static thread_local int lw_pass_deferred = 0;
extern "C" REX_FUNC(sub_825547F0) {
  if (lw_pass_queued >= 0) ++lw_pass_queued;
  __imp__sub_825547F0(ctx, base);
}
extern "C" REX_FUNC(sub_82557228) {
  if (lw_pass_queued >= 0) ++lw_pass_deferred;
  __imp__sub_82557228(ctx, base);
}
extern "C" REX_FUNC(sub_825543E0) {
  const bool log = REXCVAR_GET(skate3_skate2_goals_log);
  const uint64_t key = log ? ChallengeKey(base, ctx.r4.u32) : 0;
  if (log) { lw_pass_queued = 0; lw_pass_deferred = 0; }
  __imp__sub_825543E0(ctx, base);
  if (!log) return;
  const int queued = lw_pass_queued, deferred = lw_pass_deferred;
  lw_pass_queued = -1;
  static std::mutex mutex;
  static std::unordered_map<uint64_t, int64_t> last;
  const int64_t now = std::chrono::duration_cast<std::chrono::seconds>(
                          std::chrono::steady_clock::now().time_since_epoch()).count();
  std::lock_guard lock(mutex);
  auto [it, fresh] = last.try_emplace(key, now);
  if (!fresh && now - it->second < 60) return;
  it->second = now;
  const auto name = nsv_challenge_names.find(key);
  REXLOG_INFO("skate2-zones: living-world pass for {:016X} ({}): {} requests queued, {} deferred", key,
              name == nsv_challenge_names.end() ? "not a package challenge" : name->second, queued, deferred);
}

// SceneCharacterAnim::Init (sub_8282E138, object r3; strings 0x82198D80-F18). It looks up the arm and
// leg twist/helper bones of the character's animation skeleton by name (LeftArm, LeftArmTwist,
// LeftShoulder, LeftShoulderHlp, ... RightUpLegHlp), keeps the 20 indices as bytes at +15148, and for a
// skater (Skateboard_Root found, +14996 != -1) the helper solver sub_82474A80 writes pose[index] of
// the two pose buffers (handles {skeleton, buffer} at +15124 and +15132, 48 bytes a bone). A Skate 2
// skater skeleton has no ...Hlp bones: index 255 wrote past the buffer, and the heap free at the
// scene's end crashed (logs 370/371, sub_8282DFE0 -> sub_82B16878). The goals package now ships
// those animations on Skate 3's skeleton (tools/skate2_scene_anims.py); any index still outside the
// skeleton is pointed at its last bone, so the solver stays inside the buffer.
extern "C" REX_FUNC(sub_8282E138) {
  const uint32_t self = ctx.r3.u32;
  __imp__sub_8282E138(ctx, base);
  uint32_t board = 0, skeleton = 0;
  if (!GuestU32(base, self + 14996, board) || board == 0xFFFFFFFFu || !GuestU32(base, self + 15132, skeleton) ||
      skeleton < 0x10000)
    return;
  const uint32_t bones = REX_LOAD_U16(skeleton);
  if (bones == 0 || bones > 255) return;
  uint32_t fixed = 0;
  for (uint32_t k = 0; k < 20; ++k) {
    if (base[self + 15148 + k] < bones) continue;
    base[self + 15148 + k] = uint8_t(bones - 1);
    ++fixed;
  }
  static std::atomic<uint32_t> logged{0};
  if (fixed && REXCVAR_GET(skate3_skate2_goals_log) && logged.fetch_add(1) < 32)
    REXLOG_INFO("skate2-goals: cutscene character {:08X}: {} twist/helper bone(s) missing from its {}-bone "
                "animation skeleton; pointed at its last bone", self, fixed, bones);
  // Hit And Bounce's intro player is missing since 314 put current_player's clip on Skate 3's cac_female /
  // cac_male skeleton (131 bones; the pros keep Skate 2's 148 + 12 = 160): one line per skater character
  // set up in New San Van says whether the player's character exists at all (goals log).
  static std::atomic<uint32_t> listed{0};
  if (REXCVAR_GET(skate3_skate2_goals_log) && skate3::world_loading::IsSkate2Gameplay() &&
      listed.fetch_add(1) < 48)
    REXLOG_INFO("skate2-goals: cutscene skater {:08X}: {}-bone animation skeleton, board bone {}, helper "
                "indices fixed {}", self, bones, board, fixed);
}

// SceneCharacterAnim update (sub_8282EDB8, self r3; it runs the helper solver on the pose buffers at +15124 /
// +15132, {skeleton, buffer}, 48 bytes a bone). Log 396: the intro created the player's cutscene skater
// (131-bone cac_female skeleton) next to the two pros, yet the player is missing in BOTH renderers. In New San
// Van (goals log) every cutscene skater's bones 0 (trajectory), 1 and 8 of both buffers are logged a few times
// per scene: a far, collapsed or non-finite pose shows here.
extern "C" REX_FUNC(sub_8282EDB8) {
  const uint32_t self = ctx.r3.u32;
  __imp__sub_8282EDB8(ctx, base);
  if (!REXCVAR_GET(skate3_skate2_goals_log) || !skate3::world_loading::IsSkate2Gameplay()) return;
  static std::mutex mutex;
  static std::unordered_map<uint32_t, uint32_t> calls;
  static uint32_t lines = 0;
  std::lock_guard lock(mutex);
  if (lines >= 48) return;
  uint32_t& n = calls[self];
  if (calls.size() > 64) calls.clear();
  if (n++ % 120 != 0 || n > 600) return;
  uint32_t skel_a = 0, buf_a = 0, skel_b = 0, buf_b = 0;
  GuestU32(base, self + 15124, skel_a); GuestU32(base, self + 15128, buf_a);
  GuestU32(base, self + 15132, skel_b); GuestU32(base, self + 15136, buf_b);
  if (skel_b < 0x10000 || buf_b < 0x10000) return;
  const uint32_t bones = REX_LOAD_U16(skel_b);
  const auto bone = [&](uint32_t buf, uint32_t i) {
    if (buf < 0x10000 || i >= bones) return std::string("-");
    std::string s;
    for (uint32_t k = 0; k < 12; ++k) {
      uint32_t w = 0;
      GuestU32(base, buf + i * 48 + k * 4, w);
      char t[24];
      std::snprintf(t, sizeof(t), k % 4 == 0 ? " %.3g" : ",%.3g", std::bit_cast<float>(w));
      s += t;
    }
    return s;
  };
  ++lines;
  REXLOG_INFO("skate2-goals: cutscene skater {:08X} update {} ({} bones): A[0]{} A[1]{} | B[0]{} B[1]{} B[8]{}", self,
              n - 1, bones, bone(buf_a, 0), bone(buf_a, 1), bone(buf_b, 0), bone(buf_b, 1), bone(buf_b, 8));
}

extern "C" REX_FUNC(sub_824A5A08) {
  if (REXCVAR_GET(skate3_skate2_goals_log) && (ctx.r7.u32 & 0xFF) == 1) {
    REXLOG_INFO("skate2-goals: package sound bank load: slot {} resident {:08X} folder '{}'", ctx.r4.u32,
                ctx.r5.u32, GuestString(base, ctx.r6.u32));
  }
  __imp__sub_824A5A08(ctx, base);
}

// ---- rw audio core module list ---------------------------------------------------------------------
// Logs 429 / 431 (425's Carverton freeze looked the same): after a contest the guest render thread spun
// forever in sub_82B1DE78, the audio core's "is module ID still linked" walk of its module list
// (0x83036F4C, head at +8; a module's node is module +80 {next, prev}, its ID module +60, so node - 20),
// called from the bank slot manager's free pass sub_828DC8A0 (per frame from sub_828DC0A8 <- the audio
// update sub_82485190): the list had become a loop, and the stuck thread also kept the process alive after
// the window closed (log 432: the next launch stayed black). The bank slot manager (100-byte slots at
// manager + 12 + (40 * group + index) * 100: +0 state 0 free / 1 loaded / 2 loading / 3 released, +4 type,
// +8 references, +12 path, +76 memory, +84 module ID, +88 byte 'not owned' (packed group arena), +96 byte
// registered) registers a loaded type-1 bank with sub_82B1DF50 (from sub_828DC660, ID from 0x830CFFC8);
// a release (sub_828DC760) queues sub_82B1DCD0, which posts the unlink sub_82B1DC00 to the audio core
// thread, and sub_828DC8A0 frees the slot's memory only once its ID has left the list (type 1) or after
// a countdown (type 2). A loop forms when a module's memory is freed while it is still linked and a later
// bank lands at the same address and registers: its node then points back into the old chain. Which
// path frees a linked module is not found yet. Guards (always on, ERROR lines): a slot whose memory is
// still a linked module is not freed (kept: its 'not owned' byte set), a module already linked is not
// linked a second time (the stale link is cut first), and the list is checked once a frame (a loop is cut
// where it closes). skate3_audio_module_trace logs every slot load, release, registration, unlink and
// free, for the round that finds the freeing path.
REXCVAR_DEFINE_BOOL(skate3_audio_module_trace, false, "Skate 3",
                    "Log every audio bank slot load, release, module registration, unlink and free (round "
                    "352: the render thread froze walking a looped audio module list after contests)")
    .lifecycle(rex::cvar::Lifecycle::kHotReload);

namespace {
constexpr uint32_t kAudioModuleHead = 0x83036F4Cu + 8;
thread_local uint32_t t_registering_slot = 0, t_registering_manager = 0;

bool AudioModuleTrace() { return REXCVAR_GET(skate3_audio_module_trace); }

struct AudioModuleWalk {
  int count = 0;
  bool loop = false;        // a node repeats (or more than 4096 nodes)
  bool broken = false;      // a link outside guest memory
  uint32_t loop_from = 0;   // the node whose next closes the loop (0 = the head pointer)
  bool found = false;       // the searched node is linked
  uint32_t found_prev = 0;  // its predecessor (0 = the head pointer)
  bool id_found = false;    // a linked node carries the searched ID
};

AudioModuleWalk WalkAudioModules(uint8_t* base, uint32_t find_node = 0, uint32_t find_id = 0) {
  AudioModuleWalk walk;
  thread_local std::unordered_set<uint32_t> seen;
  seen.clear();
  uint32_t node = 0, previous = 0;
  if (!GuestU32(base, kAudioModuleHead, node)) {
    walk.broken = true;
    return walk;
  }
  while (node != 0) {
    if (node < 0x10000 || node > 0xFFFF0000u) {
      walk.broken = true;
      return walk;
    }
    if (walk.count >= 4096 || !seen.insert(node).second) {
      walk.loop = true;
      walk.loop_from = previous;
      return walk;
    }
    ++walk.count;
    if (node == find_node) {
      walk.found = true;
      walk.found_prev = previous;
    }
    uint32_t id = 0;
    if (find_id != 0 && GuestU32(base, node - 20, id) && id == find_id) walk.id_found = true;
    uint32_t next = 0;
    if (!GuestU32(base, node, next)) {
      walk.broken = true;
      return walk;
    }
    previous = node;
    node = next;
  }
  return walk;
}

// Points `previous`'s next (or the head when 0) at 0: everything from the cut on is unreachable already.
void CutAudioModuleLink(uint8_t* base, uint32_t previous) {
  StoreGuestU32(base, previous ? previous : kAudioModuleHead, 0);
}

std::string DescribeAudioSlot(uint8_t* base, uint32_t manager, uint32_t slot) {
  uint32_t state = 0, type = 0, refs = 0, memory = 0, id = 0;
  GuestU32(base, slot, state);
  GuestU32(base, slot + 4, type);
  GuestU32(base, slot + 8, refs);
  GuestU32(base, slot + 76, memory);
  GuestU32(base, slot + 84, id);
  const uint32_t index = manager != 0 && slot >= manager + 12 ? (slot - manager - 12) / 100 : 0;
  return fmt::format("slot {}/{} '{}' (state {} type {} refs {} memory {:08X} id {} registered {} owned {})",
                     index / 40, index % 40, GuestString(base, slot + 12), state, type, refs, memory, id,
                     base[slot + 96], base[slot + 88] == 0);
}

// The slot's memory is about to be freed: refused (kept) while it is still a linked module.
void GuardAudioSlotFree(uint8_t* base, uint32_t manager, uint32_t slot, const char* path) {
  uint32_t memory = 0;
  if (!GuestU32(base, slot + 76, memory) || memory < 0x10000 || base[slot + 88] != 0) return;
  const AudioModuleWalk walk = WalkAudioModules(base, memory + 80);
  if (walk.found) {
    REXLOG_ERROR("audio-modules: {} would free {} while its module is still linked; the memory is kept "
                 "(round 352 guard)",
                 path, DescribeAudioSlot(base, manager, slot));
    base[slot + 88] = 1;
  } else if (AudioModuleTrace()) {
    REXLOG_INFO("audio-modules: {} frees {}", path, DescribeAudioSlot(base, manager, slot));
  }
}
}  // namespace

// Report successful native graph/data registration, separately from queuing.
extern "C" REX_FUNC(sub_828DC660) {
  const uint32_t slot = ctx.r4.u32, manager = ctx.r3.u32;
  const std::string path = GuestString(base, slot + 12);
  if (path == "data/audio/nsv_s2_traffic/Traffic_Horn.abk") {
    ApplyHornReplacements(base, slot);
  }
  const uint32_t saved_slot = t_registering_slot, saved_manager = t_registering_manager;
  t_registering_slot = slot;
  t_registering_manager = manager;
  __imp__sub_828DC660(ctx, base);
  t_registering_slot = saved_slot;
  t_registering_manager = saved_manager;
  if (AudioModuleTrace()) REXLOG_INFO("audio-modules: loaded {}", DescribeAudioSlot(base, manager, slot));
  if (REXCVAR_GET(skate3_skate2_livingworld_probe) && path.starts_with("data/audio/nsv_s2_traffic/")) {
    uint32_t state = 0, data = 0, bytes = 0;
    GuestU32(base, slot, state); GuestU32(base, slot + 0x4C, data); GuestU32(base, slot + 0x50, bytes);
    REXLOG_INFO("skate2-lw: original traffic bank registered path='{}' state={} data={:08X} bytes={} owned={}",
                path, state, data, bytes, base[slot + 0x58] == 0);
  }
}

// Release (manager r3, group r4, index r5, r6 = queue the unload): the last reference of a loaded slot
// either queues it for sub_828DC8A0 or, without r6 (or for another type), frees its memory at once.
extern "C" REX_FUNC(sub_828DC760) {
  const uint32_t manager = ctx.r3.u32, group = ctx.r4.u32, index = ctx.r5.u32;
  const bool queue = (ctx.r6.u32 & 0xFF) != 0;
  const uint32_t slot = manager + 12 + (40 * group + index) * 100;
  const bool traffic = (group == 9 || group == 10) && index < 40;
  const std::string path = traffic ? GuestString(base, slot + 12) : std::string();
  uint32_t state = 0, type = 0, refs = 0;
  GuestU32(base, slot, state);
  GuestU32(base, slot + 4, type);
  GuestU32(base, slot + 8, refs);
  if (AudioModuleTrace() && refs != 0)
    REXLOG_INFO("audio-modules: release (queue {}) from {:08X}: {}", queue, uint32_t(ctx.lr),
                DescribeAudioSlot(base, manager, slot));
  if (refs == 1 && state != 2 && !((type == 1 || type == 2) && queue))
    GuardAudioSlotFree(base, manager, slot, "an immediate release");
  __imp__sub_828DC760(ctx, base);
  if (path.starts_with("data/audio/nsv_s2_traffic/")) {
    GuestU32(base, slot, state); GuestU32(base, slot + 8, refs);
    REXLOG_INFO("skate2-lw: original traffic bank release group={} index={} state={} refs={}", group, index, state, refs);
  }
}

// Free pass over released slots (manager r3; list sentinel manager + 0x2EE2C, count + 0x2EE34; each
// entry's slot at +8): type 1 is freed once its module ID left the list, type 2 when its +92 countdown
// runs out. The module list is checked first, each frame.
extern "C" REX_FUNC(sub_828DC8A0) {
  const uint32_t manager = ctx.r3.u32;
  const AudioModuleWalk walk = WalkAudioModules(base);
  if (walk.loop) {
    static std::atomic<uint32_t> cuts{0};
    const uint32_t n = cuts.fetch_add(1) + 1;
    REXLOG_ERROR("audio-modules: the module list loops after {} nodes (closing link at {:08X}); cut there so "
                 "the audio update cannot spin (round 352 guard, {} so far)",
                 walk.count, walk.loop_from, n);
    CutAudioModuleLink(base, walk.loop_from);
  } else if (walk.broken) {
    static std::atomic<bool> logged{false};
    if (!logged.exchange(true))
      REXLOG_ERROR("audio-modules: the module list has a link outside guest memory after {} nodes", walk.count);
  }
  uint32_t count = 0;
  const uint32_t sentinel = manager + 0x2EE2C;
  if (GuestU32(base, manager + 0x2EE34, count) && count != 0) {
    uint32_t node = 0;
    GuestU32(base, sentinel, node);
    for (uint32_t i = 0; node != sentinel && node >= 0x10000 && i < 256; ++i) {
      uint32_t slot = 0, type = 0, id = 0, countdown = 0;
      if (GuestU32(base, node + 8, slot) && GuestU32(base, slot + 4, type)) {
        bool frees = false;
        if (type == 1 && GuestU32(base, slot + 84, id)) frees = !WalkAudioModules(base, 0, id).id_found;
        if (type == 2 && GuestU32(base, slot + 92, countdown)) frees = int32_t(countdown) - 1 <= 0;
        if (frees) GuardAudioSlotFree(base, manager, slot, "the free pass");
      }
      if (!GuestU32(base, node, node)) break;
    }
  }
  __imp__sub_828DC8A0(ctx, base);
}

// Unload by module ID (r3): marks the module and posts the unlink (sub_82B1DC00) to the audio core thread.
extern "C" REX_FUNC(sub_82B1DCD0) {
  const uint32_t id = ctx.r3.u32, caller = uint32_t(ctx.lr);
  __imp__sub_82B1DCD0(ctx, base);
  if (AudioModuleTrace())
    REXLOG_INFO("audio-modules: unload of module id {} from {:08X} -> {}", id, caller, int32_t(ctx.r3.u32));
}

// The posted unlink (command r3: module ID at +8), on the audio core thread.
extern "C" REX_FUNC(sub_82B1DC00) {
  uint32_t id = 0;
  GuestU32(base, ctx.r3.u32 + 8, id);
  const bool trace = AudioModuleTrace();
  const bool linked = trace && WalkAudioModules(base, 0, id).id_found;
  __imp__sub_82B1DC00(ctx, base);
  if (trace) REXLOG_INFO("audio-modules: unlinked module id {} (was linked: {})", id, linked);
}

// Slot load requests: asynchronous (manager r3, path r4, group r5, index r6, type r7) and synchronous
// (same registers; sub_828DC158 returns the memory).
extern "C" REX_FUNC(sub_828DC290) {
  if (AudioModuleTrace()) {
    const uint32_t slot = ctx.r3.u32 + 12 + (40 * ctx.r5.u32 + ctx.r6.u32) * 100;
    REXLOG_INFO("audio-modules: load '{}' type {} requested from {:08X} into {}", GuestString(base, ctx.r4.u32),
                ctx.r7.u32, uint32_t(ctx.lr), DescribeAudioSlot(base, ctx.r3.u32, slot));
  }
  __imp__sub_828DC290(ctx, base);
}
extern "C" REX_FUNC(sub_828DC158) {
  if (AudioModuleTrace()) {
    const uint32_t slot = ctx.r3.u32 + 12 + (40 * ctx.r5.u32 + ctx.r6.u32) * 100;
    REXLOG_INFO("audio-modules: synchronous load '{}' type {} from {:08X} into {}",
                GuestString(base, ctx.r4.u32), ctx.r7.u32, uint32_t(ctx.lr),
                DescribeAudioSlot(base, ctx.r3.u32, slot));
  }
  __imp__sub_828DC158(ctx, base);
}

// ---- Random ambient emitters with no aud_emitter record -----------------------
// A random emitter (class vtable 822FBDC8: painted sound zones, the city ambience) keeps a list (sentinel
// +40; node +8 = entry: u64 aud_emitter key, +8 weight, +12 state). sub_828EA290 picks an idle entry by
// weight and has vtable +40 (sub_824A1890) build "data\audio\" + the aud_emitter record's first field (the
// bank name) in a 64-byte stack buffer, copied without a bound. A key with no record gets the default
// layout (0x820D0850), whose first word 0x56000000 is then read as the name: the copy ran through whatever
// lay there and overwrote sub_828EA290's saved registers (logs 444/445, Sewerside -> Mega Park and the
// Locations menu to Mega Park: the bank traced '<invalid or unterminated>', then sub_828EA3D0 read through
// the float 0x3F827049 as its object). Skate 3's own lists only name records it ships; New San Van's come
// from Skate 2 data. Such entries get weight 0 (never picked) and their keys are logged once each.
namespace {
constexpr uint64_t kAudEmitterClass = 0xF0CEF367088EFFF8ull;  // h64("aud_emitter")

bool AudEmitterExists(PPCContext& ctx, uint8_t* base, uint64_t key) {
  auto find = ctx;
  find.r3.u64 = kAudEmitterClass;
  find.r4.u64 = key;
  __imp__sub_82B69B08(find, base);
  return find.r3.u32 != 0;
}

void LogMissingAudEmitter(uint64_t key, uint32_t owner, const char* where) {
  static std::mutex mutex;
  static std::unordered_set<uint64_t> logged;
  std::lock_guard<std::mutex> lock(mutex);
  if (logged.size() < 64 && logged.insert(key).second) {
    REXLOG_WARN("skate2-audio: random emitter {:08X} lists aud_emitter {:016X}, which has no record: {}", owner,
                key, where);
  }
}
}  // namespace

extern "C" REX_FUNC(sub_828EA290) {
  const uint32_t owner = ctx.r3.u32;
  const uint32_t sentinel = owner + 40;
  uint32_t node = 0;
  if (owner >= 0x10000 && GuestU32(base, sentinel, node)) {
    for (uint32_t i = 0; i < 256 && node != sentinel && node >= 0x10000; ++i) {
      uint32_t entry = 0, weight = 0;
      uint64_t key = 0;
      if (GuestU32(base, node + 8, entry) && entry >= 0x10000 && GuestU32(base, entry + 8, weight) &&
          weight != 0 && GuestU64(base, entry, key) && !AudEmitterExists(ctx, base, key)) {
        StoreGuestU32(base, entry + 8, 0);
        LogMissingAudEmitter(key, owner, "never picked");
      }
      if (!GuestU32(base, node, node)) break;
    }
  }
  __imp__sub_828EA290(ctx, base);
}

// The bank path (this r3, key r4, buffer r5, size r6): for a key with no record, the bare prefix instead of a
// copy from the default layout (any other caller of vtable +40).
extern "C" REX_FUNC(sub_824A1890) {
  const uint64_t key = ctx.r4.u64;
  const uint32_t buffer = ctx.r5.u32, size = ctx.r6.u32;
  if (buffer >= 0x10000 && size >= 12 && !AudEmitterExists(ctx, base, key)) {
    static constexpr char kPrefix[] = "data\\audio\\";
    std::memcpy(base + buffer, kPrefix, sizeof(kPrefix));
    LogMissingAudEmitter(key, ctx.r3.u32, "its bank path is left empty");
    return;
  }
  __imp__sub_824A1890(ctx, base);
}

// Emitter map load from the audio world update (return 824A266C): r4 is the
// formatted "data\audio\<map>" in the audio world's own 256-byte buffer.
// For New San Van's audio world each template map is replaced by the Skate 2
// map of the same role (the name prefix: sfx_, music_, reverb_, crowds_,
// speakers_).
extern "C" REX_FUNC(sub_828DCCF8) {
  const int stream = audio_stream.load();
  if (stream >= 0 && uint32_t(ctx.lr) == 0x824A266C) {
    constexpr std::string_view kPrefix = "data\\audio\\";
    const uint32_t path = ctx.r4.u32;
    const std::string original = GuestString(base, path);
    const auto underscore = original.find('_', kPrefix.size());
    if (original.starts_with(kPrefix) && original.ends_with(".ems") &&
        underscore != std::string::npos) {
      const auto role = std::find(
          kAudioRoles.begin(), kAudioRoles.end(),
          std::string_view(original).substr(kPrefix.size(), underscore - kPrefix.size()));
      if (role != kAudioRoles.end()) {
        // skate3_skate2_reverb = false: Skate 2's reverb map is replaced by
        // the empty map the DLC maps already use for that role.
        const bool no_reverb = *role == "reverb" && !REXCVAR_GET(skate3_skate2_reverb);
        const std::string replacement =
            "data\\audio\\skate2\\" +
            (no_reverb ? std::string("empty.ems")
                       : skate2_audio_maps.at(skate2_streams[stream])[role - kAudioRoles.begin()]);
        std::memcpy(base + path, replacement.c_str(), replacement.size() + 1);
        if (REXCVAR_GET(skate3_world_load_probe)) REXLOG_INFO("skate2-audio: {} -> {}", original, replacement);
      }
    }
  }
  __imp__sub_828DCCF8(ctx, base);
}

// ---- Skate 2 WorldPainter layers (tools/skate2_worldpainter.py) -------------
// New San Van's cells keep Skate 2's paint data, which Skate 3 ignores: a
// Skate 2 layer (EB000F: u32 quadtree, u32 dictionary, u64 key) is keyed by
// its eLayerID ((id << 32) | 0x03E387C2), a Skate 3 one by h64 of its name;
// a Skate 2 dictionary value (EB0011) is one word, a paint value index, while
// Skate 3 reads two words at each entry, (word1 << 32) | word0 = h64 of the
// record painted (sub_82C0EAC0). The RW fixups below run as each cell loads;
// after the game's own fixup they rename the translated layers and point each
// Skate 2 dictionary entry at its Skate 3 key in a guest table. Both forms are
// unmistakable (no Skate 3 key carries the Skate 2 asset type; a Skate 3
// dictionary holds two words per value), so Skate 3 cells are never touched.
// A Skate 2 dictionary keeps its own values in entry order after the entry
// table, so a refix after a relocation (unfix 82964A50 turns the redirected
// entries into stray offsets) is translated again from them.
namespace {
constexpr uint32_t kSkate2LayerType = 0x03E387C2;

void CreatePaintTable(uint8_t* base) {
  const uint32_t count = uint32_t(paint_values.size()) + 1;
  const uint32_t table = rex::system::kernel_memory()->SystemHeapAlloc(count * 8, 16);
  if (table == 0) {
    REXLOG_ERROR("skate2-audio: paint key table allocation failed; painted audio disabled");
    return;
  }
  std::memset(base + table, 0, count * 8);
  paint_zero_slot = table;
  uint32_t slot = table + 8;
  for (const auto& [value, key] : paint_values) {
    // Skate 3's dictionary order: the low word, then the high word.
    StoreGuestU32(base, slot, uint32_t(key));
    StoreGuestU32(base, slot + 4, uint32_t(key >> 32));
    paint_slots[value] = slot;
    slot += 8;
  }
}

void TranslatePaintLayer(uint8_t* base, uint32_t layer) {
  uint64_t key = 0;
  if (paint_layers.empty() || !GuestU64(base, layer + 8, key) ||
      uint32_t(key) != kSkate2LayerType) {
    return;
  }
  const uint32_t source_layer = uint32_t(key >> 32);
  const auto it = paint_layers.find(source_layer);
  if (it == paint_layers.end() || (source_layer == 5 && !OriginalVehicles()) ||
      (source_layer == 2 && !OriginalPedestrians())) return;
  StoreGuestU32(base, layer + 8, uint32_t(it->second >> 32));
  StoreGuestU32(base, layer + 12, uint32_t(it->second));
  const uint32_t n = paint_layer_count.fetch_add(1) + 1;
  if (REXCVAR_GET(skate3_world_load_probe) && (n <= 8 || (n & (n - 1)) == 0)) {
    const auto name = paint_names.find(it->second);
  REXLOG_INFO("skate2-audio: paint layer {:02X} -> {} ({} translated)", key >> 32,
                name != paint_names.end() ? name->second : std::string(), n);
  }
}

void TranslatePaintDictionary(uint8_t* base, uint32_t dictionary) {
  uint32_t words = 0, count = 0, table = 0, values = 0;
  if (paint_layers.empty() || !GuestU32(base, dictionary, words) ||
      !GuestU32(base, dictionary + 4, count) || count == 0 || count > 64 || words != count ||
      !GuestU32(base, dictionary + 12, table) || !GuestU32(base, dictionary + 16, values) ||
      table != dictionary + 0x14 || values != table + 8 * count) {
    return;
  }
  std::call_once(paint_table_once, CreatePaintTable, base);
  if (paint_zero_slot == 0) return;
  for (uint32_t i = 0; i < count; ++i) {
    uint32_t value = 0;
    GuestU32(base, values + 4 * i, value);
    const auto it = paint_slots.find(value);
    const bool allowed = !lw_paint_values.contains(value) ||
        (lw_ped_paint_values.contains(value) ? OriginalPedestrians() : OriginalVehicles());
    StoreGuestU32(base, table + 8 * i, allowed && it != paint_slots.end() ? it->second : paint_zero_slot);
    StoreGuestU32(base, table + 8 * i + 4, 2);
  }
  paint_dictionary_count.fetch_add(1);
}
}  // namespace

// EB000F (WorldPainter layer) fixups: quadtree and dictionary references to
// pointers. 82964B58 is the variant taking the arena in r5.
extern "C" REX_FUNC(sub_82964BC8) {
  const uint32_t layer = ctx.r3.u32;
  __imp__sub_82964BC8(ctx, base);
  TranslatePaintLayer(base, layer);
}

extern "C" REX_FUNC(sub_82964B58) {
  const uint32_t layer = ctx.r3.u32;
  __imp__sub_82964B58(ctx, base);
  TranslatePaintLayer(base, layer);
}

// EB0011 (WorldPainter dictionary) fixup: the entry table and value offsets to
// pointers (82964AA0 tail-calls it).
extern "C" REX_FUNC(sub_82964AA8) {
  const uint32_t dictionary = ctx.r3.u32;
  __imp__sub_82964AA8(ctx, base);
  TranslatePaintDictionary(base, dictionary);
}

// Keep the original cache initialization and destruction ownership. Extra
// entries have only imported model keys; retail entity selection is untouched.
extern "C" REX_FUNC(sub_827B9CF0) {
  const uint32_t manager = ctx.r3.u32;
  lw_pose_manager.store(manager);
  lw_pose_prepared_manager.store(0);
  __imp__sub_827B9CF0(ctx, base);
  PrepareOriginalVehiclePoses(ctx, base, manager);
}

extern "C" REX_FUNC(sub_827B9488) {
  uint32_t manager = ctx.r3.u32;
  lw_pose_manager.compare_exchange_strong(manager, 0);
  manager = ctx.r3.u32;
  lw_pose_prepared_manager.compare_exchange_strong(manager, 0);
  __imp__sub_827B9488(ctx, base);
}

// The contest crowd's characters (user, logs 414-419: Monster Open's crowd volumes place 193 members and no
// crowd shows; log 419: every impostor target lookup found 0 character types). The crowd presentation's frame
// context (sub_827B4300 -> sub_827B46E8) lists the category groups under challenge_spectators (this call, from
// 827B4734: large/medium/small_contest -> teen, skater and tourist categories -> their ped types -> every variant
// of their models) and keeps the models the character manager has loaded. In New San Van the loaded peds are
// Skate 2's, prepared under nsv_s2_* (tools/build_skate2_livingworld.py, crowd groups included), so Skate 3's
// groups never meet a loaded model. There the query names nsv_s2_challenge_spectators: Skate 2's own crowd
// groups, as Skate 2 runs the same code on its own records.
constexpr uint64_t kCategoryGroupsClass = 0xD4DD1D82B9981BC5ull;  // h64("livingworld_categorygroups")
constexpr uint64_t kChallengeSpectators = 0x96A090476C57F4B9ull;  // h64("challenge_spectators")
constexpr uint64_t kNsvChallengeSpectators = 0xEACE20FEBAAA6C91ull;  // h64("nsv_s2_challenge_spectators")

extern "C" REX_FUNC(sub_828DA2C8) {
  const uint32_t output = ctx.r5.u32;
  const bool imported = lw_pose_query && ctx.r3.u64 == 0x4E740A6670F241A7 &&
                        ctx.r4.u64 == 0x8BE1D151F9DA2D29 && uint32_t(ctx.lr) == 0x827B9D40;
  if (imported) ctx.r4.u64 = kOriginalVehiclesGroup;
  const bool crowd = uint32_t(ctx.lr) == 0x827B4738u && ctx.r3.u64 == kCategoryGroupsClass &&
                     ctx.r4.u64 == kChallengeSpectators && skate3::world_loading::IsSkate2Gameplay();
  if (crowd) ctx.r4.u64 = kNsvChallengeSpectators;
  __imp__sub_828DA2C8(ctx, base);
  if (crowd && REXCVAR_GET(skate3_skate2_goals_log)) {
    uint32_t begin = 0, end = 0;
    static std::atomic<uint32_t> lines{0};
    if (GuestU32(base, output, begin) && GuestU32(base, output + 4, end) && end >= begin &&
        lines.fetch_add(1, std::memory_order_relaxed) < 16)
      REXLOG_INFO("skate2-goals: contest crowd character groups from nsv_s2_challenge_spectators: {}",
                  (end - begin) / 8);
  }
  if (imported) {
    uint32_t begin = 0, end = 0;
    if (GuestU32(base, output, begin) && GuestU32(base, output + 4, end) && end >= begin)
      lw_pose_models = (end - begin) / 8;
  }
}

extern "C" REX_FUNC(sub_823C3B00) {
  const bool pose = lw_pose_query && uint32_t(ctx.lr) == 0x827B9E70;
  const std::string name = pose ? GuestString(base, ctx.r4.u32) : std::string();
  // Andale identifiers pack six characters per word. Prefixing a filename
  // changes every pose lookup. Keep namespaced file/resource identities and
  // strip the prefix only for the native vehicle animation database lookup.
  if (pose && name.starts_with("nsv_s2_")) {
    lw_pose_recipe = name;
    ctx.r4.u32 += 7;
  } else if (pose) {
    lw_pose_recipe.clear();
  }
  __imp__sub_823C3B00(ctx, base);
}

extern "C" REX_FUNC(sub_82D196A8) {
  const bool pose = lw_pose_query && uint32_t(ctx.lr) == 0x827B9E7C && !lw_pose_recipe.empty();
  __imp__sub_82D196A8(ctx, base);
  if (pose) {
    if (ctx.r3.u32) ++lw_pose_matches; else ++lw_pose_misses;
    if (REXCVAR_GET(skate3_skate2_livingworld_probe))
    REXLOG_INFO("skate2-lw: original vehicle pose recipe='{}' animation={:08X} found={}",
                lw_pose_recipe, ctx.r3.u32, ctx.r3.u32 != 0);
  }
}

// This callback runs on the native presentation resource path. If the DLC
// vault arrived after manager initialization, prepare its metadata here,
// before its first original resource is handed to the presentation cache.
extern "C" REX_FUNC(sub_827B87B0) {
  if (OriginalVehicles()) PrepareOriginalVehiclePoses(ctx, base, lw_pose_manager.load());
  __imp__sub_827B87B0(ctx, base);
}

template <typename Function>
void TraceVehicleModelCache(PPCContext& ctx, uint8_t* base, Function original, const char* kind) {
  const uint64_t key = ctx.r4.u64;
  const bool trace = TrafficPresentationProbe();
  original(ctx, base);
  if (trace) {
    static std::atomic<uint64_t> samples{0};
    const auto n = ++samples;
    if (LivingWorldLogSample(n))
      REXLOG_INFO("skate2-lw: vehicle presentation cache world={} kind={} n={} key={:016X} model={:08X}",
                  OriginalVehicles() ? "NSV" : "retail", kind, n, key, ctx.r3.u32);
  }
}
extern "C" REX_FUNC(sub_827B8928) { TraceVehicleModelCache(ctx, base, __imp__sub_827B8928, "animated"); }
extern "C" REX_FUNC(sub_827B8990) { TraceVehicleModelCache(ctx, base, __imp__sub_827B8990, "static"); }

template <typename Function>
void TraceVehiclePresentation(PPCContext& ctx, uint8_t* base, Function original, const char* kind) {
  const bool trace = TrafficPresentationProbe();
  const uint32_t request = ctx.r4.u32;
  uint64_t key = 0, cache_key = 0;
  if (trace) {
    GuestU64(base, request + 0x30, key); GuestU64(base, request + 0x38, cache_key);
  }
  if (OriginalVehicles()) PrepareOriginalVehiclePoses(ctx, base, ctx.r3.u32);
  original(ctx, base);
  if (trace) {
    static std::atomic<uint64_t> samples{0};
    const auto n = ++samples;
    uint32_t lod = 0, count = 0;
    if (ctx.r3.u32 && GuestU32(base, ctx.r3.u32 + 16, lod) && lod < 3)
      GuestU32(base, ctx.r3.u32 + (lod + 5) * 4, count);
    if (ctx.r3.u32 || LivingWorldLogSample(n))
      REXLOG_INFO("skate2-lw: vehicle presentation create world={} kind={} n={} key={:016X} cache_key={:016X} entity={:08X} lod={} instances={}",
                  OriginalVehicles() ? "NSV" : "retail", kind, n, key, cache_key, ctx.r3.u32, lod, count);
  }
}
extern "C" REX_FUNC(sub_827BC080) { TraceVehiclePresentation(ctx, base, __imp__sub_827BC080, "animated"); }
extern "C" REX_FUNC(sub_827BC4C8) { TraceVehiclePresentation(ctx, base, __imp__sub_827BC4C8, "static"); }

// Observe the mandatory ID+name external bindings, not just bank state=ready.
template <typename Function>
void TraceTrafficBinding(PPCContext& ctx, uint8_t* base, Function original, const char* kind) {
  uint32_t name_ptr = 0, ids = 0;
  const bool trace = lw_original_audio.load() && REXCVAR_GET(skate3_skate2_livingworld_probe);
  if (trace) { GuestU32(base, ctx.r4.u32, name_ptr); GuestU32(base, ctx.r4.u32 + 4, ids); }
  const std::string name = trace ? GuestString(base, name_ptr) : std::string();
  original(ctx, base);
  if (trace && (name.starts_with("TRAFFIC_") || name.starts_with("Grab_") || name == "Skid_ControlDelayGrab"))
    REXLOG_INFO("skate2-lw: traffic binding kind={} name='{}' ids={:08X} result={}", kind, name, ids, ctx.r3.s32);
}

extern "C" REX_FUNC(sub_828E3250) { TraceTrafficBinding(ctx, base, __imp__sub_828E3250, "cue"); }
extern "C" REX_FUNC(sub_828E3148) { TraceTrafficBinding(ctx, base, __imp__sub_828E3148, "callback"); }

// An allocated engine object does not prove its cue instance was registered.
// Keep this read-only and scoped to the native vehicle constructor's callsites.
template <typename Function>
void TraceTrafficCue(PPCContext& ctx, uint8_t* base, Function original, const char* operation, uint32_t caller) {
  const bool trace = TrafficPresentationProbe() && uint32_t(ctx.lr) == caller;
  const uint32_t output = ctx.r5.u32;
  original(ctx, base);
  if (trace) {
    uint32_t instance = 0;
    GuestU32(base, output, instance);
    REXLOG_INFO("skate2-lw: traffic cue world={} operation={} result={} instance={:08X}",
                OriginalVehicles() ? "NSV" : "retail", operation, ctx.r3.s32, instance);
  }
}
extern "C" REX_FUNC(sub_828E2B48) { TraceTrafficCue(ctx, base, __imp__sub_828E2B48, "register", 0x824D5BD8); }
extern "C" REX_FUNC(sub_828E2AF0) { TraceTrafficCue(ctx, base, __imp__sub_828E2AF0, "retry", 0x824D5C24); }

extern "C" REX_FUNC(sub_828E2D18) {
  const bool trace = TrafficPresentationProbe() && uint32_t(ctx.lr) == 0x824D6BA8;
  const uint32_t instance = ctx.r3.u32, parameters = ctx.r4.u32;
  std::array<uint32_t, 4> values{};
  if (trace) {
    GuestU32(base, parameters, values[0]);       // engine RPM
    GuestU32(base, parameters + 4, values[1]);   // spatial control
    GuestU32(base, parameters + 0x34, values[2]); // car speed
    GuestU32(base, parameters + 0x38, values[3]); // engine selector
  }
  __imp__sub_828E2D18(ctx, base);
  if (trace) {
    static std::atomic<uint64_t> samples[2]{};
    const bool imported = OriginalVehicles();
    const auto n = ++samples[imported ? 1 : 0];
    if (LivingWorldLogSample(n))
      REXLOG_INFO("skate2-lw: traffic cue update world={} n={} instance={:08X} rpm={} spatial={} speed={} selector={}",
                  imported ? "NSV" : "retail", n, instance, values[0], values[1], values[2], values[3]);
  }
}

extern "C" REX_FUNC(sub_824D6110) {
  const uint32_t audio = ctx.r3.u32;
  const bool trace = TrafficPresentationProbe();
  uint32_t before = 0;
  if (trace) GuestU32(base, audio + 0x2C, before);
  __imp__sub_824D6110(ctx, base);
  if (trace) {
    static std::atomic<uint64_t> samples{0};
    const auto n = ++samples;
    uint32_t engine = 0, index = 0, sim = 0, state = 0, enabled = 0;
    uint64_t tuning = 0;
    GuestU32(base, audio + 0x2C, engine); GuestU32(base, audio + 0x30, index);
    GuestU32(base, audio + 0x1C, sim); GuestU32(base, audio + 0x10, state);
    if (state) GuestU32(base, state + 0x34, enabled);
    if (sim) GuestU64(base, sim + 0xA8, tuning);
    if ((engine && !before) || LivingWorldLogSample(n))
      REXLOG_INFO("skate2-lw: vehicle audio world={} n={} module={:08X} sim={:08X} enabled={} tuning={:016X} engine={:08X} index={}",
                  OriginalVehicles() ? "NSV" : "retail", n, audio, sim, (enabled >> 24) != 0, tuning, engine, index);
  }
}

// A pending, explicitly armed imported actor stream load is consumed once. Do not infer a
// New San Van request from a stale active-world flag during a retail load.
extern "C" REX_FUNC(sub_826B0B28) {
  // Round 352 (goals log): every actor load group request (does a contest ask for its own group?).
  if (CrowdPresentationTracing()) {
    static std::atomic<uint32_t> lines{0};
    if (lines.fetch_add(1, std::memory_order_relaxed) < 48)
      REXLOG_INFO("skate2-goals: actor load group {:016X} requested from {:08X} (template district's {:016X}, "
                  "New San Van swap pending {})",
                  ctx.r4.u64, uint32_t(ctx.lr), lw_template_group_key.load(), lw_load_group_pending.load());
  }
  if (lw_assets_ready && (REXCVAR_GET(skate3_skate2_original_vehicles) || PreparedPedestriansFor(requested_stream.load())) &&
      ctx.r4.u64 == lw_template_group_key.load() && lw_load_group_pending.exchange(false)) {
    const uint64_t group = OriginalActorGroup();
    PPCContext find = ctx;
    find.r3.u64 = 0x5684E15FE43FBD88;  // livingworld_load_groups
    find.r4.u64 = group;
    __imp__sub_82B69B08(find, base);
    const bool found = find.r3.u32 != 0;
    lw_load_group_loaded.store(found);
    if (found) ctx.r4.u64 = group;
    REXLOG_INFO("skate2-lw: original actor load group key={:016X} found={} collection={:08X}",
                group, found, find.r3.u32);
  }
  __imp__sub_826B0B28(ctx, base);
}

// Keep schema parsing and asset IDs intact. At the shared filename formatter,
// move only explicitly namespaced recipes/models and inventoried S2 textures
// into the unique mounted folders. Full-path asset keys see the adapted path.
// Observe the same inherited family attribute used by 826AFCB8. A correct
// vehicle record reads enum 3 through its linked parent chain; a missing
// parent caused the native fallback to request pedestrian recipe paths.
// Round 352 (goals log): how models leave the registry. sub_826AFF28 (registry r3, recipe name r4) drops one
// reference and erases the entry at zero; sub_826AFFE0 (out r3, registry r4, &node r5) is the erase (it also
// tells the character manager to unload the type). Log 433: at Monster Open's crowd load the registry held
// only 7 of the 35 New San Van ped models registered at the city's load (adults and bums), none of the
// crowd's teens, skaters or tourists.
extern "C" REX_FUNC(sub_826AFF28) {
  const bool trace = CrowdPresentationTracing();
  const std::string name = trace ? GuestString(base, ctx.r4.u32) : std::string();
  const uint32_t caller = uint32_t(ctx.lr);
  __imp__sub_826AFF28(ctx, base);
  static std::atomic<uint32_t> lines{0};
  if (trace && lines.fetch_add(1, std::memory_order_relaxed) < 64)
    REXLOG_INFO("skate2-goals: model reference released '{}' from {:08X}", name, caller);
}
extern "C" REX_FUNC(sub_826AFFE0) {
  const bool trace = CrowdPresentationTracing();
  uint32_t node = 0, key = 0, refs = 0, state = 0;
  if (trace && GuestU32(base, ctx.r5.u32, node)) {
    GuestU32(base, node + 16, key);
    GuestU32(base, node + 0x20, state);
    GuestU32(base, node + 0x24, refs);
  }
  const uint32_t caller = uint32_t(ctx.lr);
  __imp__sub_826AFFE0(ctx, base);
  static std::atomic<uint32_t> lines{0};
  if (trace && lines.fetch_add(1, std::memory_order_relaxed) < 96) {
    std::string name = "?";
    {
      std::lock_guard lock(registry_names_mutex);
      if (const auto it = registry_names.find(key); it != registry_names.end()) name = it->second;
    }
    REXLOG_INFO("skate2-goals: model unregistered '{}' (registry key {:08X}, state {} refs {}) from {:08X}", name,
                key, state, refs, caller);
  }
}

extern "C" REX_FUNC(sub_826AFCB8) {
  if (uint32_t(ctx.lr) == 0x82555574 && REXCVAR_GET(skate3_skate2_goal_giver_trace)) {
    uint32_t name_field = 0, recipe_pointer = 0;
    std::string recipe = "?";
    if (GuestU32(base, ctx.r4.u32 + 4, name_field) && name_field && GuestU32(base, name_field, recipe_pointer))
      recipe = GuestString(base, recipe_pointer);
    GiverTrace(base, ctx.r29.u32, fmt::format("model '{}' requested", recipe));
  }
  // Round 352 (goals log): every registration, named, for the registry dump (DumpModelRegistry).
  if (CrowdPresentationTracing()) {
    uint32_t name_field = 0, recipe_pointer = 0;
    if (GuestU32(base, ctx.r4.u32 + 4, name_field) && name_field && GuestU32(base, name_field, recipe_pointer)) {
      const std::string recipe = GuestString(base, recipe_pointer);
      const uint32_t key = RegistryNameHash(recipe);
      bool fresh = false;
      {
        std::lock_guard lock(registry_names_mutex);
        if (registry_names.size() < 4096) fresh = registry_names.emplace(key, recipe).second;
      }
      static std::atomic<uint32_t> lines{0};
      if (fresh && lines.fetch_add(1, std::memory_order_relaxed) < 160)
        REXLOG_INFO("skate2-goals: model registered '{}' (registry key {:08X}) from {:08X}", recipe, key,
                    uint32_t(ctx.lr));
    }
  }
  if (LivingWorldProbe()) {
    uint32_t collection = 0, name_field = 0, recipe_pointer = 0;
    GuestU32(base, ctx.r4.u32, collection);
    if (GuestU32(base, ctx.r4.u32 + 4, name_field) && name_field)
      GuestU32(base, name_field, recipe_pointer);
    const std::string recipe = GuestString(base, recipe_pointer);
    if (collection && recipe.starts_with("nsv_s2_")) {
      auto call = ctx;
      call.r3.u32 = collection;
      call.r4.u64 = 0xF6897CC7B637850C;
      call.r5.u32 = 0;
      __imp__sub_82B72420(call, base);
      uint32_t family = 0, parent = 0, depth = 0;
      const bool found = call.r3.u32 && GuestU32(base, call.r3.u32, family);
      for (uint32_t node = collection; depth < 32 && GuestU32(base, node + 0x10, parent) && parent; node = parent)
        ++depth;
      REXLOG_INFO("skate2-lw: model recipe='{}' inherited_family={} found={} parent_depth={}",
                  recipe, family, found, depth);
    }
  }
  __imp__sub_826AFCB8(ctx, base);
}

extern "C" REX_FUNC(sub_82AEABB0) {
  const uint32_t output = ctx.r3.u32, capacity = ctx.r4.u32;
  const uint32_t caller = uint32_t(ctx.lr);
  const uint64_t texture = ctx.r7.u64;
  const uint32_t format = ctx.r5.u32;
  const bool actor_path = format == 0x820BF804 || format == 0x820B49CC ||
                          format == 0x820BFE34 || format == 0x820BFDD4;
  __imp__sub_82AEABB0(ctx, base);
  if (!actor_path || !lw_assets_ready || capacity == 0 || capacity > 4096 || ctx.r3.s32 < 0) return;
  std::string path = GuestString(base, output);
  std::string adapted = path;
  for (const char* family : {"vehicle", "livingworld"}) {
    const std::string recipe = "data\\content/recipe/" + std::string(family) + "/nsv_s2_";
    const std::string model = "data\\content\\" + std::string(family) + "\\model\\nsv_s2_";
    const std::string tex = "data\\content\\" + std::string(family) + "\\texture\\";
    if (path.starts_with(recipe)) adapted.insert(std::string("data\\content/recipe/").size(), "nsv_s2_");
    else if (path.starts_with(model)) adapted.insert(std::string("data\\content\\").size(), "nsv_s2_");
    else if (caller == 0x82C26BC8 && path.starts_with(tex) && lw_texture_ids.contains(texture))
      adapted.insert(std::string("data\\content\\").size(), "nsv_s2_");
  }
  if (adapted == path || adapted.size() + 1 > capacity) return;
  std::memcpy(base + output, adapted.c_str(), adapted.size() + 1);
  ctx.r3.u32 = uint32_t(adapted.size());
  static std::atomic<uint64_t> requests{0};
  const auto n = ++requests;
  if (LivingWorldLogSample(n)) REXLOG_INFO("skate2-lw: original asset path n={} '{}'", n, adapted);
}

// EB0013 is the RAIN road AI network. Observe raw counts before its original
// pointer fixup; this neither changes the payload nor registers extra roads.
extern "C" REX_FUNC(sub_82962890) {
  const bool trace = LivingWorldProbe();
  uint32_t intersections = 0, roads = 0, superroads = 0;
  if (trace) {
    GuestU32(base, ctx.r3.u32 + 0x20, intersections);
    GuestU32(base, ctx.r3.u32 + 0x24, roads);
    GuestU32(base, ctx.r3.u32 + 0x28, superroads);
  }
  __imp__sub_82962890(ctx, base);
  if (trace) {
    const auto n = ++lw_road_fixups;
    if (LivingWorldLogSample(n))
      REXLOG_INFO("skate2-lw: RAIN fixup n={} intersections={} roads={} superroads={} result={}",
                  n, intersections, roads, superroads, ctx.r3.u32);
  }
}

// A return from activation is not proof that every link registered successfully.
extern "C" REX_FUNC(sub_826B1B28) {
  const bool trace = LivingWorldProbe();
  const uint64_t asset = ctx.r4.u64;
  __imp__sub_826B1B28(ctx, base);
  if (trace) {
    const auto n = ++lw_road_requests;
    if (LivingWorldLogSample(n))
      REXLOG_INFO("skate2-lw: road activation returned n={} asset={:016X}", n, asset);
  }
}

// Target after the game's scaling; kind 2 = pedestrians, 3 = vehicles.
extern "C" REX_FUNC(sub_826B8A28) {
  const bool trace = LivingWorldProbe();
  const uint32_t kind = ctx.r4.u32, output = ctx.r6.u32, category = ctx.r7.u32;
  __imp__sub_826B8A28(ctx, base);
  if ((OriginalVehicles() && kind == 3) || (OriginalPedestrians() && kind == 2)) {
    uint32_t target = 0;
    if (GuestU32(base, output + 0x18, target))
      StoreGuestU32(base, output + 0x18, lw_load_group_loaded.load() ? target : 0u);
  }
  if (kind == 2) {
    uint32_t target = 0;
    GuestU32(base, output + 0x18, target);
    ped_window_samples.fetch_add(1, std::memory_order_relaxed);
    ped_window_target_sum.fetch_add(target, std::memory_order_relaxed);
    if (!target) ped_window_zero_targets.fetch_add(1, std::memory_order_relaxed);
  }
  if (trace && (kind == 2 || kind == 3)) {
    uint32_t target = 0;
    uint64_t key = 0;
    const bool readable = GuestU32(base, output + 0x18, target) && GuestU64(base, category, key);
    const auto n = ++lw_samples[kind - 2];
    if (LivingWorldLogSample(n))
      REXLOG_INFO("skate2-lw: census sample kind={} n={} readable={} target={} category={:016X}",
                  kind, n, readable, target, key);
  }
}

// Weighted entity selection: do not force a target or override any refusal.
extern "C" REX_FUNC(sub_826B8B88) {
  const bool trace = LivingWorldProbe();
  const uint32_t kind = ctx.r5.u32, population = ctx.r6.u32, output = ctx.r7.u32;
  __imp__sub_826B8B88(ctx, base);
  if (kind == 2) {
    ped_window_selections.fetch_add(1, std::memory_order_relaxed);
    if (ctx.r3.u32) ped_window_accepted.fetch_add(1, std::memory_order_relaxed);
  }
  if (trace && (kind == 2 || kind == 3)) {
    const bool accepted = ctx.r3.u32 != 0;
    uint64_t entity = 0;
    if (accepted) GuestU64(base, output, entity);
    const auto n = ++lw_selections[kind - 2];
    if (accepted) ++lw_selected[kind - 2];
    if (LivingWorldLogSample(n))
      REXLOG_INFO("skate2-lw: census selection kind={} n={} population={} accepted={} entity={:016X}",
                  kind, n, population, accepted, entity);
  }
}

// Population manager (vtable 8230C638). Its +0xA8 enables gate the spawners:
// 0x20 pedestrian spawning (826B7530 -> 826B9940), 0x10 pedestrian census
// sampling (826B90F8), 0x08 vehicles (826B7760). Read-only diagnostics.
namespace {
std::atomic<uint32_t> lw_population{0};
// The challenge living-world enables and the population gates they drive, also under the goals log (user,
// 26 Nov: after quitting Monster Open no ped spawned in New San Van free roam; an earlier run had only security
// guards, some walking on Lake Sherwin's water).
bool ChallengeLivingWorldTrace() {
  return LivingWorldProbe() || (REXCVAR_GET(skate3_skate2_goals_log) && skate2_loading.load());
}
uint32_t PopulationFlags(uint8_t* base) {
  uint32_t word = 0;
  const uint32_t population = lw_population.load(std::memory_order_relaxed);
  return population && GuestU32(base, population + 0xA8, word) ? word >> 24 : 0x100;
}
template <typename Function>
void TracePopulationEnable(PPCContext& ctx, uint8_t* base, Function original, const char* kind) {
  const bool trace = ChallengeLivingWorldTrace();
  const uint32_t before = trace ? PopulationFlags(base) : 0, caller = uint32_t(ctx.lr);
  const bool value = (ctx.r4.u32 & 0xFF) != 0;
  original(ctx, base);
  if (!trace) return;
  const uint32_t after = PopulationFlags(base);
  static std::atomic<uint32_t> calls{0};
  const auto n = ++calls;
  if (before != after || n <= 8)
    REXLOG_INFO("skate2-lw: population enable kind={} value={} flags={:02X}->{:02X} caller={:08X} n={}",
                kind, value, before, after, caller, n);
}
}  // namespace
// 826C1348 is exclusively the retail world-wide pedestrian cooldown:
// active skater state +0x30 -> byte +0x71 refills world+0x2163C to 180s;
// 826BDB50 inverts its result through population vfunc +0x18 (826BDF04).
// Run167 froze both census and factories at FF->DF; vehicle spawning kept
// running. New San Van free roaming does not use this global cooldown.
// Keep the skater state, other population/challenge gates, and retail maps.
extern "C" REX_FUNC(sub_826C1348) {
  const bool nsv = OriginalPedestrians();
  const uint32_t world = ctx.r3.u32;
  __imp__sub_826C1348(ctx, base);
  if (!nsv || !(ctx.r3.u32 & 0xFF)) return;
  uint32_t bits = 0;
  if (!GuestU32(base, world + 0x2163C, bits)) return;
  float seconds = 0;
  std::memcpy(&seconds, &bits, sizeof(seconds));
  if (!(seconds > 0 && seconds <= 180.f)) return;
  StoreGuestU32(base, world + 0x2163C, 0);
  ctx.r3.u64 = 0;
  static std::atomic<uint32_t> cleared{0};
  const auto n = ++cleared;
  if (n == 1 || (LivingWorldProbe() && LivingWorldLogSample(n)))
    REXLOG_INFO("skate2-lw: native pedestrian cooldown cleared seconds={:.3f} skater_state={:08X} trigger={} n={} policy=NewSanVan-free-roam",
                seconds, ctx.r9.u32, ctx.r8.u32 & 0xFF, n);
}

extern "C" REX_FUNC(sub_826B83C8) {
  const bool trace = LivingWorldProbe();
  const uint32_t population = ctx.r3.u32;
  uint32_t ceiling = 0;
  uint64_t entity = 0;
  if (trace) { GuestU32(base, population + 0x94, ceiling); GuestU64(base, ctx.r4.u32, entity); }
  __imp__sub_826B83C8(ctx, base);
  if (trace) {
    static std::atomic<uint64_t> requests{0};
    const auto n = ++requests;
    if (LivingWorldLogSample(n))
      REXLOG_INFO("skate2-lw: vehicle population request n={} ceiling={} entity={:016X} actor={:08X}",
                  n, ceiling, entity, ctx.r3.u32);
  }
}

uint32_t skate3::world_loading::PopulationGatesForLog(uint8_t* base) { return PopulationFlags(base); }

std::string skate3::world_loading::PedSpawnWindowForLog() {
  const uint32_t samples = ped_window_samples.exchange(0, std::memory_order_relaxed);
  const uint32_t sum = ped_window_target_sum.exchange(0, std::memory_order_relaxed);
  const uint32_t zero = ped_window_zero_targets.exchange(0, std::memory_order_relaxed);
  const uint32_t selections = ped_window_selections.exchange(0, std::memory_order_relaxed);
  const uint32_t accepted = ped_window_accepted.exchange(0, std::memory_order_relaxed);
  const uint32_t factory = ped_window_factory.exchange(0, std::memory_order_relaxed);
  const uint32_t created = ped_window_created.exchange(0, std::memory_order_relaxed);
  const uint32_t spawner = ped_window_spawner.exchange(0, std::memory_order_relaxed);
  const uint32_t gated = ped_window_spawner_gated.exchange(0, std::memory_order_relaxed);
  const uint32_t requests = ped_request_calls.exchange(0, std::memory_order_relaxed);
  const uint32_t spawned = ped_request_spawned.exchange(0, std::memory_order_relaxed);
  std::array<uint32_t, kPedRefusals> refused{};
  for (int i = 0; i < kPedRefusals; ++i) refused[i] = ped_request_refused[i].exchange(0, std::memory_order_relaxed);
  const uint32_t flags = ped_refused_flags.load(std::memory_order_relaxed);
  return fmt::format("ped census samples {} (target avg {:.1f}, {} zero; actor group loaded {}), selections {} "
                     "({} accepted), spawner calls {} ({} gated; last population +0x79 {}, global 83082929 {}), "
                     "spawn requests {} ({} spawned; refused: {} population off, {} early, {} no record, {} no "
                     "census slot, {} type/count, {} create; last refused {:016X} at ({:.1f}, {:.1f}), count {} "
                     "limit {} reserve {} forced/12/30 bytes {:06X}), ped factory {} ({} created)",
                     samples, samples ? double(sum) / samples : 0.0, zero, lw_load_group_loaded.load(), selections,
                     accepted, spawner, gated, ped_window_gate_79.load(), ped_window_gate_global.load(), requests,
                     spawned, refused[kPedOff], refused[kPedEarly], refused[kPedNoRecord], refused[kPedNoCensus],
                     refused[kPedTypeOrCount], refused[kPedCreate], ped_refused_key.load(std::memory_order_relaxed),
                     std::bit_cast<float>(ped_refused_x.load(std::memory_order_relaxed)),
                     std::bit_cast<float>(ped_refused_z.load(std::memory_order_relaxed)),
                     ped_refused_count.load(std::memory_order_relaxed),
                     ped_refused_limit.load(std::memory_order_relaxed),
                     ped_refused_reserve.load(std::memory_order_relaxed), flags, factory, created);
}

void skate3::world_loading::NotePedRequestLookup(int which, bool found) {
  if (!t_ped_request.active) return;
  int8_t& slot = which == 0 ? t_ped_request.record : t_ped_request.census;
  if (slot < 0) slot = found ? 1 : 0;
}

namespace skate3::draw_distance {
void EvaluateCensusForBenchmark(PPCContext& ctx, uint8_t* base);  // skate3_draw_distance.cpp
}
// Sk8::LivingWorld::CensusMan::EvaluateCensus: the population for the census
// diagnostics, then the game's call (around the benchmark camera while a
// benchmark run takes the camera over).
extern "C" REX_FUNC(sub_826B71F0) {
  lw_population.store(ctx.r3.u32, std::memory_order_relaxed);
  skate3::draw_distance::EvaluateCensusForBenchmark(ctx, base);
}
extern "C" REX_FUNC(sub_8269B130) { TracePopulationEnable(ctx, base, __imp__sub_8269B130, "pedestrians"); }
extern "C" REX_FUNC(sub_8269B148) { TracePopulationEnable(ctx, base, __imp__sub_8269B148, "pedestrian-census"); }
extern "C" REX_FUNC(sub_8269B160) { TracePopulationEnable(ctx, base, __imp__sub_8269B160, "vehicles"); }

// Sk8::Challenge::tLivingWorldManagement: 825612C0 applies its six packed
// enables (bit1 pedestrians, bit2 pedestrian census, bit3 vehicles); 82561198
// reads them from a challenge collection, 82561250 restores all six.
extern "C" REX_FUNC(sub_825612C0) {
  const bool trace = ChallengeLivingWorldTrace();
  uint32_t packed = 0;
  if (trace) GuestU32(base, ctx.r4.u32, packed);
  const uint32_t caller = uint32_t(ctx.lr), before = trace ? PopulationFlags(base) : 0;
  __imp__sub_825612C0(ctx, base);
  if (trace)
    REXLOG_INFO("skate2-lw: challenge living-world flags value={:02X} pedestrians={} census={} vehicles={} caller={:08X} population_flags={:02X}->{:02X}",
                packed & 0x3F, (packed >> 1) & 1, (packed >> 2) & 1, (packed >> 3) & 1, caller, before, PopulationFlags(base));
}
extern "C" REX_FUNC(sub_82561250) {  // tLivingWorldManagement: restore all six enables
  const bool trace = ChallengeLivingWorldTrace();
  const uint32_t caller = uint32_t(ctx.lr), before = trace ? PopulationFlags(base) : 0;
  __imp__sub_82561250(ctx, base);
  if (trace)
    REXLOG_INFO("skate2-lw: challenge living-world restore caller={:08X} population_flags={:02X}->{:02X}", caller,
                before, PopulationFlags(base));
}
extern "C" REX_FUNC(sub_82561198) {
  if (LivingWorldProbe()) {
    uint32_t instance = 0, collection = 0;
    std::array<uint32_t, 8> words{};
    if (GuestU32(base, ctx.r4.u32 + 0x14, instance) && GuestU32(base, instance, collection))
      for (uint32_t i = 0; i < words.size(); ++i) GuestU32(base, collection + i * 4, words[i]);
    REXLOG_INFO("skate2-lw: challenge living-world source collection={:08X} words={:08X} {:08X} {:08X} {:08X} {:08X} {:08X} {:08X} {:08X}",
                collection, words[0], words[1], words[2], words[3], words[4], words[5], words[6], words[7]);
  }
  __imp__sub_82561198(ctx, base);
}

extern "C" REX_FUNC(sub_826B9940) {  // ped spawner (population r3)
  uint32_t holder = 0;
  uint8_t own = 0, global = 0;
  if (GuestU32(base, ctx.r3.u32 + 0x4C, holder) && holder >= 0x10000) own = base[holder + 0x79];
  global = base[0x83082929u];
  ped_window_spawner.fetch_add(1, std::memory_order_relaxed);
  if (!own || global) ped_window_spawner_gated.fetch_add(1, std::memory_order_relaxed);
  ped_window_gate_79.store(own, std::memory_order_relaxed);
  ped_window_gate_global.store(global, std::memory_order_relaxed);
  __imp__sub_826B9940(ctx, base);
}

extern "C" REX_FUNC(sub_82E22F30) {
  const bool trace = LivingWorldProbe();
  __imp__sub_82E22F30(ctx, base);
  if (t_ped_request.active) t_ped_request.factory = true;
  ped_window_factory.fetch_add(1, std::memory_order_relaxed);
  if (ctx.r3.u32) ped_window_created.fetch_add(1, std::memory_order_relaxed);
  if (trace) {
    const auto n = ++lw_factories[0];
    if (ctx.r3.u32) ++lw_created[0];
    if (LivingWorldLogSample(n))
      REXLOG_INFO("skate2-lw: pedestrian factory n={} actor={:08X}", n, ctx.r3.u32);
  }
}

// Read-only factory road/distance stages. The old trace called all pre-lane
// failures road-query, which also hid the native 15m route-end rejection.
extern "C" REX_FUNC(sub_826B3B18) {
  auto* trace = uint32_t(ctx.lr) == 0x82C364AC ? lw_factory_trace : nullptr;
  __imp__sub_826B3B18(ctx, base);
  if (trace) { trace->closest = ctx.r3.u32; trace->stage = ctx.r3.u32 ? "route-distance" : "closest-road"; }
}
extern "C" REX_FUNC(sub_826B2BA0) {
  auto* trace = uint32_t(ctx.lr) == 0x82C364FC ? lw_factory_trace : nullptr;
  const uint32_t closest = trace ? trace->closest : 0;
  __imp__sub_826B2BA0(ctx, base);
  if (!trace) return;
  trace->superroad = ctx.r3.u32;
  if (!ctx.r3.u32) { trace->stage = "superroad"; return; }
  uint32_t road = 0, index = 0, resource = 0, segments = 0;
  if (!GuestU32(base, closest, road) || !GuestU32(base, closest + 4, index) ||
      !GuestU32(base, road + 4, resource) || !GuestU32(base, resource + 124, segments)) return;
  const uint32_t segment = segments + (index / 2) * 224;
  GuestU32(base, segment + 68, trace->lookup_count);
  GuestU32(base, segment + 72, trace->lookup_pointer);
  uint32_t lanes = 0, normal_bits = 0;
  if (GuestU32(base, road + 8, lanes) &&
      GuestU32(base, lanes + (index / 2) * 48 + 20, normal_bits))
    std::memcpy(&trace->road_normal_y, &normal_bits, 4);
  uint32_t end_bits = 0, length_bits = 0, road_end_bits = 0, road_length_bits = 0, total_bits = 0;
  if (!GuestU32(base, segment + 208, end_bits) || !GuestU32(base, segment + 64, length_bits) ||
      !GuestU32(base, resource + 144, road_end_bits) || !GuestU32(base, resource + 140, road_length_bits) ||
      !GuestU32(base, ctx.r3.u32 + 44, total_bits)) return;
  float end = 0, length = 0, road_end = 0, road_length = 0;
  std::memcpy(&end, &end_bits, 4); std::memcpy(&length, &length_bits, 4);
  std::memcpy(&road_end, &road_end_bits, 4); std::memcpy(&road_length, &road_length_bits, 4);
  std::memcpy(&trace->route_length, &total_bits, 4);
  trace->route_distance = end - length + road_end - road_length;
}

// Trace actual calls made by the native factory, preserving every refusal.
extern "C" REX_FUNC(sub_82E14928) {
  auto* trace = uint32_t(ctx.lr) == 0x82C365CC ? lw_factory_trace : nullptr;
  __imp__sub_82E14928(ctx, base);
  if (trace) {
    trace->stage = "lane-gap";
    ++trace->lane_queries;
    trace->available_lanes += (ctx.r3.u32 & 255) != 0;
  }
}

extern "C" REX_FUNC(sub_82E0D038) {
  const uint32_t caller = uint32_t(ctx.lr);
  auto* trace = caller == 0x82C36378 || caller == 0x82C366CC ? lw_factory_trace : nullptr;
  __imp__sub_82E0D038(ctx, base);
  if (trace) {
    trace->stage = "actor-create";
    trace->attrib_cache = ctx.r3.u32;
  }
}

extern "C" REX_FUNC(sub_82C36300) {
  const bool trace = LivingWorldProbe();
  const uint32_t parameters = ctx.r4.u32;
  uint64_t key0 = 0, key1 = 0;
  uint32_t road_manager = 0, road_vtable = 0, closest_call = 0, superroad_call = 0;
  uint32_t actor_manager = 0, actor_vtable = 0, create_call = 0;
  uint8_t explicit_placement = 0;
  if (trace) {
    GuestU64(base, parameters + 8, key0); GuestU64(base, parameters + 0x10, key1);
    uint32_t tail = 0;
    if (GuestU32(base, parameters + 0x64, tail)) explicit_placement = uint8_t(tail >> 16);
    if (GuestU32(base, 0x830854C0, road_manager) && GuestU32(base, road_manager, road_vtable)) {
      GuestU32(base, road_vtable + 0x3C, closest_call); GuestU32(base, road_vtable + 0x20, superroad_call);
    }
    if (GuestU32(base, ctx.r3.u32 + 0x234, actor_manager) && GuestU32(base, actor_manager, actor_vtable))
      GuestU32(base, actor_vtable + 0x2C, create_call);
  }
  VehicleFactoryTrace progress;
  auto* previous = lw_factory_trace;
  lw_factory_trace = trace ? &progress : nullptr;
  __imp__sub_82C36300(ctx, base);
  lw_factory_trace = previous;
  if (trace) {
    const auto n = ++lw_factories[1];
    if (ctx.r3.u32) ++lw_created[1];
    static int last_stream = -1;
    static uint32_t stream_successes = 0;
    const int stream = loaded_stream.load();
    if (stream != last_stream) { last_stream = stream; stream_successes = 0; }
    const bool first_success = ctx.r3.u32 && ++stream_successes <= 4;
    uint32_t simulation = 0;
    float x = 0.f, y = 0.f, z = 0.f, up_y = 0.f;
    if (ctx.r3.u32 && GuestU32(base, ctx.r3.u32 + 0xA4, simulation)) {
      uint32_t bits = 0;
      if (GuestU32(base, simulation + 0x80, bits)) std::memcpy(&x, &bits, 4);
      if (GuestU32(base, simulation + 0x84, bits)) std::memcpy(&y, &bits, 4);
      if (GuestU32(base, simulation + 0x88, bits)) std::memcpy(&z, &bits, 4);
      if (GuestU32(base, simulation + 0x64, bits)) std::memcpy(&up_y, &bits, 4);
    }
    if (LivingWorldLogSample(n) || first_success)
      REXLOG_INFO("skate2-lw: vehicle factory n={} actor={:08X} stage={} lanes={}/{} cache={:08X} explicit={} keys={:016X}/{:016X} last_virtual={:08X} closest={:08X} superroad={:08X} create={:08X} stream={} closest_result={:08X} superroad_result={:08X} route_distance={:.2f}/{:.2f} road_normal_y={:.3f} lookup_samples={} lookup={:08X} placement=({:.2f},{:.2f},{:.2f}) up_y={:.3f}",
                  n, ctx.r3.u32, progress.stage, progress.available_lanes, progress.lane_queries,
                  progress.attrib_cache, explicit_placement, key0, key1, ctx.ctr.u32, closest_call, superroad_call, create_call, skate2_streams[stream],
                  progress.closest, progress.superroad, progress.route_distance, progress.route_length,
                  progress.road_normal_y, progress.lookup_count, progress.lookup_pointer, x, y, z, up_y);
  }
}

// Native layer attachment, after version validation. Its result is a bool;
// the outer 82937450 loader instead returns bytes consumed, not acceptance.
extern "C" REX_FUNC(sub_829371F0) {
  const bool trace = StreamNavigationReady(loaded_stream.load()) && LivingWorldProbe();
  uint32_t index = 0, polygon_bytes = 0;
  if (trace) {
    GuestU32(base, ctx.r4.u32 + 4, index);
    GuestU32(base, ctx.r4.u32 + 8, polygon_bytes);
  }
  __imp__sub_829371F0(ctx, base);
  if (trace) {
    static std::atomic<uint64_t> attempts{0}, accepted{0};
    const auto n = ++attempts;
    if ((ctx.r3.u32 & 255) != 0) ++accepted;
    if (!(ctx.r3.u32 & 255) || LivingWorldLogSample(n))
      REXLOG_INFO("skate2-lw: navigation attach n={} accepted={} result={} layer={} polygon_bytes={}",
                  n, accepted.load(), ctx.r3.u32 & 255, index, polygon_bytes);
  }
}

// Shared with other AI, including skaters. Preserve every result. Return 3
// identifies an invalid NavPower location; other callers can reject for more reasons.
extern "C" REX_FUNC(sub_82C460E0) {
  const bool trace = LivingWorldProbe();
  __imp__sub_82C460E0(ctx, base);
  if (trace) {
    const auto n = ++lw_nav_queries;
    if (ctx.r3.u32 == 3) ++lw_nav_invalid;
    if (LivingWorldLogSample(n))
      REXLOG_INFO("skate2-lw: NavPower query n={} result={}", n, ctx.r3.u32);
  }
}

// NavPower runtime cut, twin fill (round 423; user, 5 Dec, log 513: the picture froze mid-manual on Boot Camp's last
// objective while sound, the engine and ImGui ran on). An obstacle footprint cut (sub_8292A5B0 on the NavPower
// worker, which holds the NavPower lock) builds its new polygons' half-edges in a workspace: list [r3+4] linked
// through +0; edge +12 twin, +20 next, +24 prev, +44 origin vertex record (position at +4). sub_829401D0 then gives
// every twin-less edge a boundary twin, walking around each end vertex (next(twin(x))) to the next twin-less edge.
// That walk ends whenever twins pair both ways and next/prev agree. In log 513 the cut of polygon 203868
// (DLC_Community_Center, a convex 17 m pentagon) around a 0.9 m footprint split it along X->P->C and slit in one
// footprint edge P-Q', but paired P->C with X->P's twin P->X (already P->X's partner) instead of its reverse C->P:
// the walk around P cycled for ever, the worker kept the lock, and the main thread's ped NavPower query (sub_82C460E0)
// waited behind it. Before the fill, a twin that does not point back is re-paired with the workspace edge that runs
// exactly the other way (twin-less or itself broken), or cleared to a boundary edge when there is none.
namespace {
bool NavEdgeEnds(uint8_t* base, uint32_t edge, std::array<uint32_t, 6>& ends) {
  uint32_t next = 0, from = 0, to = 0;
  if (!GuestU32(base, edge + 20, next) || !GuestU32(base, edge + 44, from) || next < 0x10000 ||
      !GuestU32(base, next + 44, to))
    return false;
  for (int i = 0; i < 3; ++i)
    if (!GuestU32(base, from + 4 + 4 * i, ends[i]) || !GuestU32(base, to + 4 + 4 * i, ends[3 + i])) return false;
  return true;
}

bool NavSamePoint(const uint32_t* a, const uint32_t* b) {
  for (int i = 0; i < 3; ++i) {
    float x, y;
    std::memcpy(&x, a + i, 4);
    std::memcpy(&y, b + i, 4);
    if (!(std::fabs(x - y) <= 1e-3f)) return false;
  }
  return true;
}

void RepairNavCutTwins(uint8_t* base, uint32_t workspace) {
  std::vector<uint32_t> edges;
  uint32_t edge = 0;
  GuestU32(base, workspace + 4, edge);
  while (edge >= 0x10000 && edges.size() < 65536) {
    edges.push_back(edge);
    if (!GuestU32(base, edge, edge)) break;
  }
  const auto twin_of = [&](uint32_t e) {
    uint32_t t = 0;
    GuestU32(base, e + 12, t);
    return t;
  };
  const auto broken = [&](uint32_t e) {
    const uint32_t t = twin_of(e);
    return t != 0 && twin_of(t) != e;
  };
  static std::atomic<int> logged{0};
  for (const uint32_t e : edges) {
    if (!broken(e)) continue;
    const uint32_t old_twin = twin_of(e);
    std::array<uint32_t, 6> mine{};
    uint32_t partner = 0;
    if (NavEdgeEnds(base, e, mine)) {
      for (const uint32_t r : edges) {
        std::array<uint32_t, 6> theirs{};
        if (r == e || (twin_of(r) != 0 && !broken(r)) || !NavEdgeEnds(base, r, theirs)) continue;
        if (NavSamePoint(theirs.data(), mine.data() + 3) && NavSamePoint(theirs.data() + 3, mine.data())) {
          partner = r;
          break;
        }
      }
    }
    StoreGuestU32(base, e + 12, partner);
    if (partner) StoreGuestU32(base, partner + 12, e);
    if (logged.fetch_add(1) < 16) {
      float p[6];
      std::memcpy(p, mine.data(), sizeof(p));
      REXLOG_WARN("navpower: cut edge {:08X} ({:.2f}, {:.2f}, {:.2f}) -> ({:.2f}, {:.2f}, {:.2f}) had twin {:08X} "
                  "that pairs elsewhere; {} ({} edges in the cut)",
                  e, p[0], p[1], p[2], p[3], p[4], p[5], old_twin,
                  partner ? fmt::format("re-paired with its reverse {:08X}", partner)
                          : std::string("made a boundary edge"),
                  edges.size());
    }
  }
}
}  // namespace

// NavPower runtime cut, termination guard for every phase (round 441; user, 11 Dec: "do another pass over the causes
// and solutions and try to really nail it down so that it never recurs"). Both NavPower freezes (423, 433) were one
// phase of a cut on the NavPower worker walking the cut's half-edges for ever, with the NavPower lock held, after the
// links had gone wrong; each fix above mends the one way it went wrong. Every walk in the cut follows next (+20), prev
// (+24) or twin (+12) until it is back at its start or reaches a twin-less edge. When next and prev each map the live
// edges (list [r3+4] through +0) one-to-one onto live edges and every twin is a live edge that pairs back, those walks
// are permutations of a finite set (and a twin-less edge's successor is outside the image of next-after-twin), so
// every one of them ends. Each phase that walks the workspace now checks exactly that first. A cut that fails is
// abandoned through NavPower's own failure return 2 (what it does for a cut of more than 5000 edges): the cut frees
// its workspace and that obstacle stays uncut, so the navmesh keeps its whole polygons. The repairs above still run
// first, so the cases they mend keep their cut. The check runs on the NavPower worker (no main-thread cost; a few
// microseconds per cut of a few hundred edges).
namespace {
thread_local bool nav_cut_abandoned = false;
std::atomic<int> nav_cut_abandon_logged{0};
std::atomic<uint32_t> nav_cut_abandon_total{0};

enum : uint32_t { kNavLinks = 1, kNavTwins = 2, kNavAllTwinned = 4 };

bool NavWorkspaceSound(uint8_t* base, uint32_t workspace, uint32_t checks, std::string& why, size_t& count) {
  std::vector<uint32_t> live;
  std::unordered_set<uint32_t> seen;
  uint32_t last = 0, edge = 0;
  GuestU32(base, workspace + 4, edge);
  while (edge != 0) {
    if (!seen.insert(edge).second) {
      // The original's own walks of this list (edge count, free) would never end either: close it where it loops.
      if (last) StoreGuestU32(base, last, 0);
      why = fmt::format("live edge list loops back to {:08X} (closed there)", edge);
      count = live.size();
      return false;
    }
    live.push_back(edge);
    last = edge;
    if (!GuestU32(base, edge, edge)) {
      why = fmt::format("live edge list runs into unreadable {:08X}", last);
      count = live.size();
      return false;
    }
  }
  count = live.size();
  std::sort(live.begin(), live.end());
  const auto is_live = [&](uint32_t e) { return std::binary_search(live.begin(), live.end(), e); };
  std::vector<uint32_t> nexts, prevs;
  if (checks & kNavLinks) {
    nexts.reserve(live.size());
    prevs.reserve(live.size());
  }
  for (const uint32_t e : live) {
    if (checks & kNavLinks) {
      uint32_t next = 0, prev = 0;
      GuestU32(base, e + 20, next);
      GuestU32(base, e + 24, prev);
      if (!is_live(next) || !is_live(prev)) {
        why = fmt::format("edge {:08X} links to next {:08X} / prev {:08X}, not both live edges", e, next, prev);
        return false;
      }
      nexts.push_back(next);
      prevs.push_back(prev);
    }
    if (checks & (kNavTwins | kNavAllTwinned)) {
      uint32_t twin = 0, back = 0;
      GuestU32(base, e + 12, twin);
      if (twin == 0) {
        if (checks & kNavAllTwinned) {
          why = fmt::format("edge {:08X} has no twin after the twin fill", e);
          return false;
        }
        continue;
      }
      if (twin == e || !is_live(twin) || !GuestU32(base, twin + 12, back) || back != e) {
        why = fmt::format("edge {:08X} has twin {:08X} that is not a live edge pairing back (it names {:08X})", e,
                          twin, back);
        return false;
      }
    }
  }
  for (auto* targets : {&nexts, &prevs}) {
    std::sort(targets->begin(), targets->end());
    const auto twice = std::adjacent_find(targets->begin(), targets->end());
    if (twice != targets->end()) {
      why = fmt::format("two edges share the {} edge {:08X}", targets == &nexts ? "next" : "prev", *twice);
      return false;
    }
  }
  return true;
}

// Checks the workspace before a phase; false = the cut is (now) abandoned.
bool NavCutPhaseSound(uint8_t* base, uint32_t workspace, uint32_t checks, const char* phase) {
  if (nav_cut_abandoned) return false;
  std::string why;
  size_t count = 0;
  if (NavWorkspaceSound(base, workspace, checks, why, count)) return true;
  nav_cut_abandoned = true;
  const uint32_t total = nav_cut_abandon_total.fetch_add(1) + 1;
  if (nav_cut_abandon_logged.fetch_add(1) < 16)
    REXLOG_WARN("navpower: cut abandoned before {} ({} live edges): {}; the obstacle stays uncut ({} so far)",
                phase, count, why, total);
  return false;
}
}  // namespace

extern "C" REX_FUNC(sub_8292A5B0) {
  nav_cut_abandoned = false;
  __imp__sub_8292A5B0(ctx, base);
  nav_cut_abandoned = false;
}

extern "C" REX_FUNC(sub_829401D0) {
  RepairNavCutTwins(base, ctx.r3.u32);
  // Its only caller, sub_829404F0, then walks next-after-twin around each new boundary vertex until it is back at
  // the start (82940684..829406F8) over the list it passed at r4 - 16 (count at r4 - 12); an abandoned cut skips
  // that walk by emptying the count.
  const bool from_cut = ctx.lr == 0x82940668;
  if (!NavCutPhaseSound(base, ctx.r3.u32, kNavLinks | kNavTwins, "the twin fill")) {
    if (from_cut) StoreGuestU32(base, ctx.r4.u32 - 12, 0);
    return;
  }
  const uint32_t workspace = ctx.r3.u32, list = ctx.r4.u32;
  __imp__sub_829401D0(ctx, base);
  if (!NavCutPhaseSound(base, workspace, kNavLinks | kNavAllTwinned, "the boundary walk") && from_cut)
    StoreGuestU32(base, list - 12, 0);
}

// The two ways on from the twin fill (sub_8292A5B0 returns their nonzero result after freeing the workspace).
extern "C" REX_FUNC(sub_82941278) {
  if (!NavCutPhaseSound(base, ctx.r3.u32, kNavLinks | kNavTwins, "the edge collapse")) {
    ctx.r3.u64 = 2;
    return;
  }
  __imp__sub_82941278(ctx, base);
}

extern "C" REX_FUNC(sub_82944960) {
  if (!NavCutPhaseSound(base, ctx.r3.u32, kNavLinks | kNavTwins, "the hole merge")) {
    ctx.r3.u64 = 2;
    return;
  }
  __imp__sub_82944960(ctx, base);
}

// Triangulation of the bridged rings: both callers take a nonzero result as a failed cut.
extern "C" REX_FUNC(sub_8294A668) {
  if (nav_cut_abandoned) {
    ctx.r3.u64 = 2;
    return;
  }
  __imp__sub_8294A668(ctx, base);
}

extern "C" REX_FUNC(sub_8294AE20) {
  if (nav_cut_abandoned) {
    ctx.r3.u64 = 2;
    return;
  }
  __imp__sub_8294AE20(ctx, base);
}

// Ring walks the hole merge runs between its bridges (results unused by every caller).
extern "C" REX_FUNC(sub_829446D0) {
  if (nav_cut_abandoned) return;
  __imp__sub_829446D0(ctx, base);
}

// Per-ring setup walk (next until back at the start). The workspace's other user, sub_829361A8 (which rebuilds
// polygons into a workspace through the same twin fill), calls it right before its own way out: more than 127
// polygons (r23) skips the commit and frees the workspace (829364BC). An abandoned rebuild takes that way.
extern "C" REX_FUNC(sub_8293FED8) {
  if (nav_cut_abandoned) {
    if (ctx.lr == 0x82936418) ctx.r23.u64 = 128;
    return;
  }
  __imp__sub_8293FED8(ctx, base);
}

extern "C" REX_FUNC(sub_829361A8) {
  nav_cut_abandoned = false;
  __imp__sub_829361A8(ctx, base);
  nav_cut_abandoned = false;
}

// NavPower runtime cut, hole bridging (round 433; user, 9 Dec, log 528: the world froze again during Busenitz Blitz,
// the same picture as round 423 but a different loop). Before it triangulates, the cut (sub_82941278) collapses tiny
// edges (sub_8293FC70), first moving any entry of its (outer ring, hole ring) pair list off the edge it removes
// (sub_8293FA40). sub_8293FD68 then bridges each hole to its outer ring, walking both rings (+20 next) until they come
// back to their start edges. A footprint hole that collapses away completely leaves its pair naming a freed edge
// (+68 flag 0x20, off the workspace's live list [r3+4] linked through +0): in log 528 a hole near (1339.3, 129.2,
// -762.5) was cut to two edges that were each other's twin; the entry was moved from one to the other and back, both
// were freed, and the walk from the freed start edge circled a freed self-loop for ever while the worker held the
// NavPower lock, so the main thread's ped queries waited behind it. The live workspace was a sound hexagon. A pair
// whose rings are not closed loops of live edges has no hole left to bridge, so it is dropped before the bridge.
namespace {
bool NavLiveRing(uint8_t* base, uint32_t start, const std::vector<uint32_t>& live) {
  uint32_t edge = start;
  for (size_t steps = 0; steps < live.size(); ++steps) {
    if (!std::binary_search(live.begin(), live.end(), edge) || !GuestU32(base, edge + 20, edge)) return false;
    if (edge == start) return true;
  }
  return false;
}

void DropCollapsedNavHoles(uint8_t* base, uint32_t workspace, uint32_t pairs) {
  uint32_t data = 0, count = 0;
  if (!GuestU32(base, pairs, data) || !GuestU32(base, pairs + 4, count) || data < 0x10000 || count == 0 ||
      count > 65536)
    return;
  std::vector<uint32_t> live;
  uint32_t edge = 0;
  GuestU32(base, workspace + 4, edge);
  while (edge >= 0x10000 && live.size() < 65536) {
    live.push_back(edge);
    if (!GuestU32(base, edge, edge)) break;
  }
  std::sort(live.begin(), live.end());
  static std::atomic<int> logged{0};
  uint32_t kept = 0;
  for (uint32_t i = 0; i < count; ++i) {
    uint32_t ring[2] = {};
    if (!GuestU32(base, data + 8 * i, ring[0]) || !GuestU32(base, data + 8 * i + 4, ring[1])) return;
    const bool outer_ok = NavLiveRing(base, ring[0], live), hole_ok = NavLiveRing(base, ring[1], live);
    if (outer_ok && hole_ok) {
      if (kept != i) {
        StoreGuestU32(base, data + 8 * kept, ring[0]);
        StoreGuestU32(base, data + 8 * kept + 4, ring[1]);
      }
      ++kept;
      continue;
    }
    if (logged.fetch_add(1) < 16) {
      const uint32_t dead = hole_ok ? ring[0] : ring[1];
      uint32_t vertex = 0, flags = 0;
      std::array<uint32_t, 3> p{};
      GuestU32(base, dead + 68, flags);
      if (GuestU32(base, dead + 8, vertex))
        for (int c = 0; c < 3; ++c) GuestU32(base, vertex + 8 + 4 * c, p[c]);
      float xyz[3];
      std::memcpy(xyz, p.data(), sizeof(xyz));
      REXLOG_WARN("navpower: hole bridge pair {} of {} names {} ring {:08X} (flags {:08X}) near ({:.2f}, {:.2f}, "
                  "{:.2f}) that is no longer a closed loop of live edges (collapsed away); pair dropped "
                  "({} live edges)",
                  i, count, hole_ok ? "outer" : "hole", dead, flags, xyz[0], xyz[1], xyz[2], live.size());
    }
  }
  if (kept != count) StoreGuestU32(base, pairs + 4, kept);
}
}  // namespace

extern "C" REX_FUNC(sub_8293FD68) {
  DropCollapsedNavHoles(base, ctx.r3.u32, ctx.r4.u32);
  // Edge collapse can free edges whose twins are then dropped, so only the ring links are required here; the bridge
  // and the triangulation after it walk next/prev.
  if (!NavCutPhaseSound(base, ctx.r3.u32, kNavLinks, "the hole bridge")) {
    StoreGuestU32(base, ctx.r4.u32 + 4, 0);
    return;
  }
  const uint32_t workspace = ctx.r3.u32;
  __imp__sub_8293FD68(ctx, base);
  NavCutPhaseSound(base, workspace, kNavLinks, "the triangulation");
}

void LogLivingWorldSummary(uint8_t* base, uint32_t broadcaster) {
  if (!LivingWorldProbe() || !skate3::world_loading::IsSkate2Gameplay()) return;
  static auto next = std::chrono::steady_clock::time_point{};
  const auto now = std::chrono::steady_clock::now();
  if (now < next) return;
  next = now + std::chrono::seconds(5);
  uint64_t peds = 0, vehicles = 0;
  const bool readable = GuestU64(base, broadcaster + 0x820 + 16 * 2, peds) &&
                        GuestU64(base, broadcaster + 0x820 + 16 * 3, vehicles);
  REXLOG_INFO("skate2-lw: active stream={} pedestrians={} vehicles={} navigation_ready={}",
              skate2_streams[loaded_stream.load()], OriginalPedestrians(), OriginalVehicles(),
              StreamNavigationReady(loaded_stream.load()));
  if (OriginalVehicles())
    REXLOG_INFO("skate2-lw: original vehicle traffic; load_group_loaded={} density=original", lw_load_group_loaded.load());
  else
    REXLOG_INFO("skate2-lw: diagnostic only; census translation disabled");
  REXLOG_INFO("skate2-lw: original pedestrians enabled={} load_group_loaded={} (speech reports separately)",
              OriginalPedestrians(), lw_load_group_loaded.load());
  REXLOG_INFO("skate2-lw: census under player readable={} npc={:016X} vehicle={:016X}",
              readable, peds, vehicles);
  // Cumulative process totals across BAM visits, not resident actor counts.
  REXLOG_INFO("skate2-lw: totals RAIN={} road_activation={} samples={}/{} selections={}/{} "
              "selected={}/{} factories={}/{} created={}/{} nav_queries={} nav_invalid={}",
              lw_road_fixups.load(), lw_road_requests.load(), lw_samples[0].load(), lw_samples[1].load(),
              lw_selections[0].load(), lw_selections[1].load(), lw_selected[0].load(), lw_selected[1].load(),
              lw_factories[0].load(), lw_factories[1].load(), lw_created[0].load(), lw_created[1].load(),
              lw_nav_queries.load(), lw_nav_invalid.load());
  uint32_t ceiling = 0, world = 0, pool = 0, resident = 0, density_bits = 0;
  const uint32_t population = lw_population.load(std::memory_order_relaxed);
  GuestU32(base, population + 0x94, ceiling); GuestU32(base, population + 0x8C, density_bits);
  if (GuestU32(base, 0x830CFD94, world) && GuestU32(base, world + 0xD4, world) &&
      GuestU32(base, world + 0xAA0, pool)) GuestU32(base, pool + 0x10, resident);
  float density = 0; std::memcpy(&density, &density_bits, 4);
  uint32_t state_manager = 0, state = 0, cost_bits = 0;
  float native_cost = -1;
  if (GuestU32(base, 0x83083BCC, state_manager) && GuestU32(base, state_manager + 8, state) &&
      state && GuestU32(base, state + 0x7C, cost_bits)) std::memcpy(&native_cost, &cost_bits, 4);
  REXLOG_INFO("skate2-lw: vehicle population ceiling={} resident={} density_scale={:.3f} native_cost={:.3f}",
              ceiling, resident, density, native_cost);
  // Memory category 14 "Audio" (retail AudioHeap, 30 MiB budget) holds speech
  // banks and archives and every audio-core voice. A general heap (vtable
  // 823177E4) keeps capacity/used/peak at +12/+16/+20; others log vtable only.
  const uint32_t pools = StreamWord(base, StreamWord(base, StreamWord(base, 0x830CFEEC, 0), 4), 0xC1B4);
  std::array<uint32_t, 8> audio{};
  for (uint32_t route = 0; route < 2 && pools >= 0x10000 && pools <= 0xfffd0000; ++route) {
    const uint32_t allocator = StreamWord(base, StreamWord(base, pools + 14 * 108, route * 4), 0);
    const uint32_t vtable = StreamWord(base, allocator, 0);
    audio[route * 4] = vtable;
    if (vtable == 0x823177E4)
      for (uint32_t i = 1; i < 4; ++i) audio[route * 4 + i] = StreamWord(base, allocator, 8 + 4 * i);
  }
  REXLOG_INFO("skate2-lw: population_flags={:02X} audio_pool primary={:08X} cap={} used={} peak={} "
              "fallback={:08X} cap={} used={} peak={}",
              PopulationFlags(base), audio[0], audio[1], audio[2], audio[3], audio[4], audio[5], audio[6], audio[7]);
}

// Skate 3 kept Skate 2's no-skate zone guard handling (sub_826B8038: r3 the living-world owner, r4 a spawn
// request with the entity key at +0 and its position at +64): for an entity keyed exactly h64("security_nsz01")
// or h64("security_nsz02") (hashes cached at 0x830E9950 / 0x830E9948, init bits 1|2 at 0x830E9958) it looks up
// WorldPainter layer 6 (security guard areas) at the guard's position and, inside one, runs further
// living-world setup (sub_8254ED30, sub_826B0A90, sub_8269A6E8). Logs 389-395: New San Van's zone guards are
// the prepared nsv_s2_security_nsz01/02 and layer 6 is untranslated (translating it emptied City Hall,
// round 310), so this never ran and the guards never acted as zone guards. In New San Van the cache names the
// prepared guards and this call alone gets the area from Skate 2's paint (no_skate_areas.bin).
constexpr uint64_t kAreaKeys[5] = {0, 0xFEF33234DF7839D7ull /*NoSkateZone_Area*/, 0x9013FF23169AAE5Full,
                                   0x556A8EE146346927ull /*HighAlert_Area*/, 0x49F2C3B4871A25DDull};
thread_local bool t_zone_guard_query = false;
thread_local float t_zone_guard_x = 0.0f, t_zone_guard_z = 0.0f;
thread_local int t_zone_guard_area = -1;
// Log 396 (317): the routine only REFUSES a zone guard outside a painted area and then hands it to the ordinary
// living-world spawn; nothing in it makes guards react to skating. With it on, City Hall's yellow guards never
// spawned and Hit And Bounce's were refused every frame (result 0). Off by default.
REXCVAR_DEFINE_BOOL(skate3_skate2_zone_guards, false, "Skate 3",
                    "New San Van: Skate 3's leftover no-skate zone guard spawn filter applies to the zone guards "
                    "(Skate 2's painted no-skate areas, answered only to that code). Off: they spawn like any "
                    "patrolling ped (log 396: on, City Hall's guards never spawned)")
    .lifecycle(rex::cvar::Lifecycle::kHotReload);

static void StoreGuestU64(uint8_t* base, uint32_t address, uint64_t value) {
  StoreGuestU32(base, address, uint32_t(value >> 32));
  StoreGuestU32(base, address + 4, uint32_t(value));
}

extern "C" REX_FUNC(sub_826B8038) {
  const bool nsv = skate3::world_loading::IsSkate2Gameplay() && REXCVAR_GET(skate3_skate2_zone_guards);
  StoreGuestU64(base, 0x830E9950u, nsv ? 0xCE11A3B3EAEDFDB8ull : 0x74ED302D84808459ull);  // nsz01
  StoreGuestU64(base, 0x830E9948u, nsv ? 0x9D5CA4A5D4AD2212ull : 0x8894625376EE1158ull);  // nsz02
  uint32_t init = 0;
  if (GuestU32(base, 0x830E9958u, init)) StoreGuestU32(base, 0x830E9958u, init | 3u);
  const uint32_t request = ctx.r4.u32;
  uint32_t hi = 0, lo = 0, xw = 0, zw = 0;
  const bool read = nsv && GuestU32(base, request, hi) && GuestU32(base, request + 4, lo) &&
                    GuestU32(base, request + 64, xw) && GuestU32(base, request + 72, zw);
  const uint64_t key = (uint64_t(hi) << 32) | lo;
  t_zone_guard_query = read && (key == 0xCE11A3B3EAEDFDB8ull || key == 0x9D5CA4A5D4AD2212ull);
  t_zone_guard_x = std::bit_cast<float>(xw);
  t_zone_guard_z = std::bit_cast<float>(zw);
  t_zone_guard_area = -1;
  const uint32_t population = ctx.r3.u32;
  uint32_t pop_word = 0, limit = 0, count = 0, game = 0, world = 0, reserve_list = 0, reserve = 0, gates = 0;
  GuestU32(base, population + 168, pop_word);
  GuestU32(base, population + 152, limit);
  GuestU32(base, population + 156, count);
  GuestU32(base, request + 80, gates);  // bytes +80 (limit 12), +81, +82 (limit 30), +83
  uint8_t forced = 0;
  if (request >= 0x10000) forced = base[request + 84];
  if (GuestU32(base, 0x830CFD94u, game) && GuestU32(base, game + 212, world) &&
      GuestU32(base, world + 32, reserve_list))
    GuestU32(base, reserve_list + 16, reserve);
  const PedRequestTrace saved_trace = t_ped_request;
  t_ped_request = PedRequestTrace{};
  t_ped_request.active = true;
  __imp__sub_826B8038(ctx, base);
  const PedRequestTrace seen = t_ped_request;
  t_ped_request = saved_trace;
  ped_request_calls.fetch_add(1, std::memory_order_relaxed);
  if (ctx.r3.u32) {
    ped_request_spawned.fetch_add(1, std::memory_order_relaxed);
  } else {
    const PedRefusal why = !(pop_word & 0x80000000u) ? kPedOff
                           : seen.record < 0       ? kPedEarly
                           : seen.record == 0      ? kPedNoRecord
                           : seen.census == 0      ? kPedNoCensus
                           : seen.factory          ? kPedCreate
                                                   : kPedTypeOrCount;
    ped_request_refused[why].fetch_add(1, std::memory_order_relaxed);
    uint32_t key_hi = 0, key_lo = 0, px = 0, pz = 0;
    GuestU32(base, request, key_hi);
    GuestU32(base, request + 4, key_lo);
    GuestU32(base, request + 64, px);
    GuestU32(base, request + 72, pz);
    ped_refused_key.store((uint64_t(key_hi) << 32) | key_lo, std::memory_order_relaxed);
    ped_refused_x.store(px, std::memory_order_relaxed);
    ped_refused_z.store(pz, std::memory_order_relaxed);
    ped_refused_count.store(count, std::memory_order_relaxed);
    ped_refused_limit.store(limit, std::memory_order_relaxed);
    ped_refused_reserve.store(reserve, std::memory_order_relaxed);
    // +80 (limit 12) and +82 (limit 30) as the top two bytes, +84 (no limit) as the low byte.
    ped_refused_flags.store(((gates >> 24) << 16) | (((gates >> 8) & 0xFF) << 8) | forced,
                            std::memory_order_relaxed);
  }
  const bool asked = t_zone_guard_query && t_zone_guard_area >= 0;
  t_zone_guard_query = false;
  static std::atomic<uint32_t> logged{0};
  if (asked && REXCVAR_GET(skate3_skate2_goals_log) && logged.fetch_add(1) < 24)
    REXLOG_INFO("skate2-zones: zone guard {:016X} at ({:.1f}, {:.1f}): Skate 2 area {} (0 none, 1 no-skate, 2 buffer, "
                "3 high alert, 4 its buffer); result {:08X}",
                key, t_zone_guard_x, t_zone_guard_z, t_zone_guard_area, ctx.r3.u32);
}

// Layer-6 area record lookup (sub_826C39F8: r4 a position; layer 6 value -> record, 0 without one). Its
// callers are ped-AI conditions (sub_82E0FC90/FD60/FE30, sub_82E400B8: 'inside the security area named X')
// and sub_826B5790. Yellow guards ignore the player skating (user, 389-396): says whether the guards' AI
// asks this at all in New San Van, from where, and what Skate 2's paint holds there (goals log, capped).
extern "C" REX_FUNC(sub_826C39F8) {
  const uint32_t caller = uint32_t(ctx.lr), pos = ctx.r4.u32;
  __imp__sub_826C39F8(ctx, base);
  if (!REXCVAR_GET(skate3_skate2_goals_log) || !skate3::world_loading::IsSkate2Gameplay()) return;
  static std::mutex mutex;
  static std::unordered_map<uint32_t, int> per_caller;
  std::lock_guard lock(mutex);
  if (per_caller.size() > 16 || per_caller[caller]++ >= 6) return;
  // The position is a 2D (x, z) pair (log 397: +8 repeated x).
  uint32_t xw = 0, zw = 0;
  GuestU32(base, pos, xw); GuestU32(base, pos + 4, zw);
  const float x = std::bit_cast<float>(xw), z = std::bit_cast<float>(zw);
  REXLOG_INFO("skate2-zones: security area lookup from {:08X} at ({:.1f}, {:.1f}): Skate 2 area {} -> {:08X}",
              caller, x, z, skate3::world_loading::NoSkateAreaAt(x, z), ctx.r3.u32);
}

// Missing DLC ambience uses the selected existing city record through the
// native WorldPainter result. No extra player, loop, archive or guest write.
extern "C" REX_FUNC(sub_82C0EAC0) {
  const uint32_t layer = ctx.r4.u32;
  if (t_zone_guard_query && layer == 6) {
    t_zone_guard_area = skate3::world_loading::NoSkateAreaAt(t_zone_guard_x, t_zone_guard_z);
    ctx.r3.u64 = kAreaKeys[t_zone_guard_area >= 0 && t_zone_guard_area < 5 ? t_zone_guard_area : 0];
    return;
  }
  __imp__sub_82C0EAC0(ctx, base);
  if (ctx.r3.u64 != 0 || layer != 7 || !skate2_loading.load()) return;
  const int index = loaded_stream.load();
  if (index < 0 || index >= int(skate2_streams.size())) return;
  const uint64_t bed = skate3::native_policy::DlcAmbienceBed(
      skate2_streams[index], dlc_ambience_key, dlc_downtown_ambience_key);
  // These verified records were loaded once from the prepared metadata.
  ctx.r3.u64 = skate3::native_policy::AmbienceFallback(ctx.r3.u64, layer, true,
      bed != 0 && REXCVAR_GET(skate3_skate2_world_audio) &&
      REXCVAR_GET(skate3_skate2_painted_audio), skate2_streams[index], bed);
}

// WorldPainter broadcaster (per frame): each enabled layer's value under the
// player, cached at this+0x820 + 16 * layer (Skate 3 eLayerID: 7 ambience,
// 8 sound zones, 10 reverb). Logs New San Van's audio paint as it changes.
extern "C" REX_FUNC(sub_82C0EA00) {
  const uint32_t self = ctx.r3.u32;
  __imp__sub_82C0EA00(ctx, base);
  LogLivingWorldSummary(base, self);
  if (paint_layers.empty() || !skate3::world_loading::IsSkate2Gameplay()) return;
  static constexpr std::array<std::pair<uint32_t, const char*>, 3> kLayers = {
      {{7, "ambience"}, {8, "sound zone"}, {10, "reverb"}}};
  static std::array<uint64_t, 3> last = {~0ull, ~0ull, ~0ull};
  static uint32_t logged = 0;
  for (size_t i = 0; i < kLayers.size(); ++i) {
    uint64_t value = 0;
    if (!GuestU64(base, self + 0x820 + 16 * kLayers[i].first, value) || value == last[i]) continue;
    last[i] = value;
    if (REXCVAR_GET(skate3_world_load_probe) && logged++ < 500) {
      const auto name = paint_names.find(value);
      char hex[20];
      std::snprintf(hex, sizeof(hex), "%016llX", static_cast<unsigned long long>(value));
      REXLOG_INFO("skate2-audio: painted {} -> {}", kLayers[i].second,
                  value == 0 ? std::string("none")
                  : name != paint_names.end() ? name->second
                                              : std::string(hex));
    }
  }
}

// Ambience bed player: starts bed r4 (the number in an aud_wp_ambiences
// record; Skate 3's own archive or a loose <n>_dlc_ambience bed).
extern "C" REX_FUNC(sub_824D3590) {
  if (!paint_layers.empty() && skate3::world_loading::IsSkate2Gameplay()) {
    static uint32_t logged = 0;
    if (REXCVAR_GET(skate3_world_load_probe) && logged++ < 200) REXLOG_INFO("skate2-audio: ambience bed {}", ctx.r4.s32);
  }
  __imp__sub_824D3590(ctx, base);
}

// Loose bed load (a bed number Skate 3's archive lacks): appends
// data\audio\<n>_dlc_ambience.snr to the bed table (16 spare slots).
extern "C" REX_FUNC(sub_824D3990) {
  const int32_t bed = ctx.r4.s32;
  __imp__sub_824D3990(ctx, base);
  static uint32_t logged = 0;
  if (logged++ < 64) REXLOG_INFO("skate2-audio: ambience bed {} requested (loose bed path)", bed);
}

// Record allocation inputs at the boundary implicated by the 007 crash dump.
// Do not suppress the failure or substitute memory: the request and lookup
// class distinguish an oversized request from earlier guest-memory corruption.
extern "C" REX_FUNC(sub_82990768) {
  if (skate2_loading.load()) {
    const uint32_t size = ctx.r4.u32;
    const uint32_t rounded = (size + 15u) & ~15u;
    uint32_t size_class = 0xffffffff;
    if (rounded && rounded <= 2048) {
      GuestU32(base, 0x8307058c + ((rounded - 1u) / 16u) * 4u, size_class);
    }
    static std::atomic<uint32_t> count{0};
    if ((REXCVAR_GET(skate3_world_load_probe) && count.fetch_add(1) < 64) || !rounded ||
        (rounded <= 2048 && size_class >= 20)) {
      REXLOG_INFO("skate2: small-alloc object={:08X} size={:08X} rounded={} class={:08X} caller={:08X}",
                  ctx.r3.u32, size, rounded, size_class, uint32_t(ctx.lr));
    }
  }
  __imp__sub_82990768(ctx, base);
}

namespace {
std::mutex allocation_evidence_mutex;

// Read-only snapshots: preserve original allocator routing, including fallback.
// The pool registry and 108-byte entries are addressed by 828AAE90/8298E020.
void WriteGuestWords(std::ostream& out, uint8_t* base, const char* label,
                     uint32_t address, uint32_t words) {
  out << '\n' << label << " address=" << std::hex << address;
  for (uint32_t i = 0; i < words; ++i) {
    uint32_t value = 0;
    if (uint64_t(address) + i * 4 > 0xfffffffb ||
        !GuestU32(base, address + i * 4, value)) {
      out << " unreadable@" << i * 4; break;
    }
    if (i % 8 == 0) out << '\n' << address + i * 4 << ':';
    out << ' ' << value;
  }
  out << '\n';
}

void CapturePoolEvidence(uint8_t* base, uint32_t pool, uint32_t size,
                         uint32_t caller, bool failed) {
  if (pool >= 256) return;
  const auto registry = StreamWord(base, 0x830CFEEC, 0);
  const auto manager = StreamWord(base, registry, 4);
  const auto entries = StreamWord(base, manager, 49588);
  if (entries < 0x10000 || entries > 0xfffd0000) return;
  const auto entry = entries + pool * 108;
  std::lock_guard lock(allocation_evidence_mutex);
  std::ofstream out("skate2_pool_evidence.txt", std::ios::app);
  out << std::hex << "pool=" << pool << " size=" << size
      << " caller=" << caller << " failed=" << failed << '\n';
  WriteGuestWords(out, base, "pool-entry", entry, 27);
  for (uint32_t offset : {0u, 4u}) {
    const auto route = StreamWord(base, entry, offset);
    const auto allocator = StreamWord(base, route, 0);
    const auto vtable = StreamWord(base, allocator, 0);
    out << "route_offset=" << offset << " allocator=" << allocator
        << " vtable=" << vtable << " allocate=" << StreamWord(base, vtable, 8) << '\n';
    WriteGuestWords(out, base, "route", route, 12);
    WriteGuestWords(out, base, "allocator", allocator, 1024);
  }
  out << std::endl;
  REXLOG_INFO("world-pool-evidence: pool={} failed={} entry={:08X} file=skate2_pool_evidence.txt",
              pool, failed, entry);
}
}  // namespace

extern "C" REX_FUNC(sub_828AAE90) {
  const auto size = ctx.r3.u32, pool = ctx.r4.u32, caller = uint32_t(ctx.lr);
  const bool probe = skate2_loading.load() && REXCVAR_GET(skate3_world_load_probe);
  if (probe && pool == 11) {
    static std::atomic<bool> captured{false};
    if (!captured.exchange(true)) CapturePoolEvidence(base, pool, size, caller, false);
  }
  if (probe) {
    static std::atomic<uint32_t> count{0};
    if (count.fetch_add(1) < 128) {
      REXLOG_INFO("skate2: alloc size={:08X} pool={} debug_name={:08X} flags={} caller={:08X}",
                  ctx.r3.u32, ctx.r4.u32, ctx.r5.u32, ctx.r6.u32, uint32_t(ctx.lr));
    }
  }
  __imp__sub_828AAE90(ctx, base);
  if (size && !ctx.r3.u32) {
    // Every failure, any map (round 369; was New San Van loading only). `pool` is the memory category.
    static std::atomic<uint32_t> failures{0};
    const auto ordinal = failures.fetch_add(1) + 1;
    if (ordinal <= 8 || (ordinal & (ordinal - 1)) == 0)
      REXLOG_ERROR("world-allocation-failed: size={} category={} ({}) caller={:08X} ordinal={}", size, pool,
                   CategoryName(base, pool), caller, ordinal);
    static std::array<std::atomic<uint32_t>, 256> pool_failures{};
    if (probe && pool < pool_failures.size() && pool_failures[pool].fetch_add(1) < 2)
      CapturePoolEvidence(base, pool, size, caller, true);
  }
}

// 8298DBC0 copies the static allocator descriptions into the manager, before
// 8298D938 creates backing heaps. Modify only the verified StreamerHeap and
// AudioHeap rows (five words each, 20 bytes apart by allocator ID).
extern "C" REX_FUNC(sub_8298DBC0) {
  const auto expand = [&](uint32_t config, auto rule, bool enabled, const char* message) {
    std::array<uint32_t, 5> row{};
    for (uint32_t i = 0; i < row.size(); ++i) row[i] = StreamWord(base, config, i * 4);
    if (!rule(enabled, row)) return;
    const auto encoded = __builtin_bswap32(row[4]);
    std::memcpy(base + config + 16, &encoded, sizeof(encoded));
    REXLOG_INFO("{}", message);
  };
  const bool skate2 = REXCVAR_GET(skate3_skate2_enabled);
  expand(0x82FDF560, skate3::world_loading::ExpandStreamerHeapConfig,
         skate2 && REXCVAR_GET(skate3_skate2_stream_heap_test),
         "world-stream-heap-config: original_mib=39 requested_mib=64 startup=true");
  expand(0x82FDF5EC, skate3::world_loading::ExpandAudioHeapConfig,
         skate2 && REXCVAR_GET(skate3_skate2_audio_heap),
         "audio-heap-config: original_mib=30 requested_mib=34 startup=true");
  expand(0x82FDF54C, skate3::world_loading::ExpandSystemHeapConfig,
         skate2 && REXCVAR_GET(skate3_skate2_system_heap),
         "system-heap-config: original_mib=10 requested_mib=16 startup=true");
  expand(0x82FDF5B0, skate3::world_loading::ExpandLivingWorldHeapConfig,
         skate2 && REXCVAR_GET(skate3_skate2_lw_heap),
         "lw-heap-config: original_mib=5 requested_mib=8 startup=true");
  __imp__sub_8298DBC0(ctx, base);
}

namespace {
// Count the face-animated characters' render object was created with by the last sub_827BA570 (0: not seen).
std::atomic<uint32_t> full_hand_face_render_count{0};

// Face pose buffers. sub_827BA570 ends by allocating three 'FaceBindPoseBuffer's (align128(48 x bones) + 256
// bytes, bones = u16 at [[manager+10348]+52]) from the memory category [0x83036284]'s allocator ([[0x830CFEEC]+4]
// + 0xC1B4 + category x 108 + 12, vtable +4: size, name, 1, alignment 128, 0) into manager+10332/+10336/+10340.
// The face-animated draw pass (sub_827BD258) gives character i the pointer at manager+10332+4i, so a 4th
// character took manager+10344 (the animation object) as its buffer and wrote its pose over that object (logs
// 459 and 461: float 1.0 read as a pointer in sub_828D1890 / sub_828C9910). Eight buffers of our own come from the
// same allocator (log 463: 49 bones, 2688 bytes each, as the game's three); FaceAnimatedPoseTable hands the draw
// pass a table of them. Round 380: each has a guard of the same size behind it, filled with kFacePoseGuard and
// checked after every draw pass (FaceAnimatedPoseCheck): log 463 crashed once more after a film goal was quit
// (float data in a collision list read by sub_8268CB40), so an overrun is caught, logged and kept off the
// neighbouring memory instead of guessed at.
constexpr uint8_t kFacePoseGuard = 0xA5;
std::mutex face_pose_mutex;
uint32_t face_pose_manager = 0, face_pose_table = 0, face_pose_size = 0;
std::array<uint32_t, skate3::world_loading::kFullHandFacePresentations> face_pose_buffers{};

uint32_t AllocateFacePoseBuffer(PPCContext& ctx, uint8_t* base, uint32_t size) {
  uint32_t table = 0, categories = 0, category = 0, vtable = 0, fn = 0;
  if (!GuestU32(base, 0x830CFEEC, table) || table < 0x10000 || !GuestU32(base, table + 4, categories) ||
      categories < 0x10000 || !GuestU32(base, 0x83036284, category) || category > 255)
    return 0;
  uint32_t entry = 0;
  if (!GuestU32(base, categories + 0xC1B4, entry) || entry < 0x10000) return 0;
  const uint32_t allocator = entry + category * 108 + 12;
  if (!GuestU32(base, allocator, vtable) || vtable < 0x10000 || !GuestU32(base, vtable + 4, fn) ||
      uint32_t(fn - REX_CODE_BASE) >= uint32_t(REX_CODE_SIZE))
    return 0;
  const uint32_t frame = (ctx.r1.u32 - 512) & ~15u;
  StoreGuestU32(base, frame, ctx.r1.u32);  // Back chain.
  auto call = ctx;
  call.r1.u32 = frame;
  call.r3.u64 = allocator;
  call.r4.u64 = size;
  call.r5.u64 = 0x821AA2BC;  // "FaceBindPoseBuffer", the game's own name for them
  call.r6.u64 = 1;
  call.r7.u64 = 128;
  call.r8.u64 = 0;
  {
    PPCContext& ctx = call;  // REX_CALL_INDIRECT_FUNC uses ctx/base
    REX_CALL_INDIRECT_FUNC(fn);
  }
  return call.r3.u32 >= 0x10000 ? call.r3.u32 : 0;
}
}  // namespace

uint32_t skate3::world_loading::FaceAnimatedPoseTable(uint8_t* base, uint32_t manager) {
  if (full_hand_face_render_count.load() != kFullHandFacePresentations) return 0;
  std::lock_guard lock(face_pose_mutex);
  if (manager != face_pose_manager || !face_pose_table) return 0;
  for (uint32_t i = 0; i < face_pose_buffers.size(); ++i)
    StoreGuestU32(base, face_pose_table + 4 * i, face_pose_buffers[i]);
  return face_pose_table;
}

void skate3::world_loading::FaceAnimatedPoseCheck(uint8_t* base) {
  std::lock_guard lock(face_pose_mutex);
  if (!face_pose_size) return;
  static std::atomic<uint32_t> reports{0};
  for (uint32_t i = 0; i < face_pose_buffers.size(); ++i) {
    uint8_t* guard = base + face_pose_buffers[i] + face_pose_size;
    uint32_t last = face_pose_size;  // One past the last overwritten guard byte, from the end.
    while (last > 0 && guard[last - 1] == kFacePoseGuard) --last;
    if (!last) continue;
    const uint32_t n = reports.fetch_add(1) + 1;
    if (n <= 16 || (n & (n - 1)) == 0)
      REXLOG_ERROR("giver-presentations: face pose buffer {} (character {} in the draw order) overran its {} bytes "
                   "by up to {} bytes; the guard kept it off other memory (report {})", i, i + 1, face_pose_size,
                   last, n);
    std::memset(guard, kFacePoseGuard, last);
  }
}

// Living-world presentation manager setup, part 1 (before the stores, from sub_827B96A0): creates the
// face-animated characters' render object through the renderer's factory with count 3 (see skate3_stream_heap.h
// and sub_82474408 below). Each setup starts from "not grown"; if the factory hook did not see the call, the
// stores keep Skate 3's sizes and the line names what the object's vtable held.
extern "C" REX_FUNC(sub_827BA570) {
  full_hand_face_render_count.store(0);
  const uint32_t manager = ctx.r3.u32;
  __imp__sub_827BA570(ctx, base);
  if (full_hand_face_render_count.load() == skate3::world_loading::kFullHandFacePresentations) {
    // Eight face pose buffers sized as the game's three, each followed by an equal guard (see
    // AllocateFacePoseBuffer); without them the stores stay at Skate 3's sizes (the draw pass then never sees more
    // than three characters).
    uint32_t anim = 0, skeleton = 0;
    uint16_t bones = 0;
    if (GuestU32(base, manager + 10348, anim) && anim >= 0x10000 && GuestU32(base, anim + 52, skeleton) &&
        skeleton >= 0x10000 && skate3::native_scene::GuestTryCopy(&bones, base + skeleton, 2))
      bones = __builtin_bswap16(bones);
    const uint32_t size = ((48u * bones + 127u) & ~127u) + 256u;
    std::lock_guard lock(face_pose_mutex);
    bool ok = bones > 0 && bones < 1024;
    if (ok && !face_pose_table) face_pose_table = rex::system::kernel_memory()->SystemHeapAlloc(4 * 8, 16);
    ok = ok && face_pose_table;
    for (uint32_t& buffer : face_pose_buffers) {
      buffer = ok ? AllocateFacePoseBuffer(ctx, base, 2 * size) : 0;
      ok = ok && buffer;
      if (buffer) std::memset(base + buffer + size, kFacePoseGuard, size);
    }
    face_pose_manager = ok ? manager : 0;
    face_pose_size = ok ? size : 0;
    if (ok) {
      REXLOG_INFO("giver-presentations: {} face pose buffers of {} bytes ({} bones), each with a {}-byte guard",
                  face_pose_buffers.size(), size, bones, size);
    } else {
      full_hand_face_render_count.store(0);
      REXLOG_WARN("giver-presentations: face pose buffers not allocated ({} bones); Skate 3's 3 face-animated "
                  "characters kept", bones);
    }
  }
  if (full_hand_face_render_count.load() == 0 && REXCVAR_GET(skate3_skate2_enabled) &&
      REXCVAR_GET(skate3_skate2_giver_presentations)) {
    uint32_t world = 0, vtable = 0, factory = 0;
    GuestU32(base, 0x83083C38, world);
    if (world >= 0x10000) GuestU32(base, world + 0x3CFC4, vtable);
    if (vtable >= 0x10000) GuestU32(base, vtable, factory);
    REXLOG_WARN("giver-presentations: the render object was not made through sub_82474408 (world {:08X}, vtable "
                "{:08X}, factory {:08X}); Skate 3's 3 face-animated characters kept", world, vtable, factory);
  }
}

// The renderer's factory: slot 0 of vtable 0x822FBB38, the object sub_82473DA0 builds at [0x83083C38] + 0x3CFC4;
// r8 = the instance count, passed to sub_828CF6D8 as the instance buffer's capacity. Log 460: the 376 run-time
// route read the global at 0x82083C38 (lis -31992 is 0x8308, not 0x8208) and found nothing; hooked by address. Only the
// call creating the face-animated characters' render object (from sub_827BA570, returning to 0x827BA6FC) changes.
extern "C" REX_FUNC(sub_82474408) {
  if (uint32_t(ctx.lr) == 0x827BA6FC && REXCVAR_GET(skate3_skate2_enabled) &&
      REXCVAR_GET(skate3_skate2_giver_presentations)) {
    const uint32_t count = ctx.r8.u32;
    const uint32_t grown = skate3::world_loading::FullHandFaceRenderCount(true, count);
    ctx.r8.u64 = grown;
    full_hand_face_render_count.store(grown);
    REXLOG_INFO("giver-presentations: face-animated characters' render object {} -> {}", count, grown);
  }
  __imp__sub_82474408(ctx, base);
}

// ---- GameInputBroadcaster event queue (round 382) ----
// User (rounds 380-382): quitting Jake Brown's film crashed (logs 463, 466; crash report 466): sub_8268CB40, the
// broadcaster's dispatch (vtable 0x82307960 slot 2, called from the FE 2D render through sub_826656F8), read its
// queued events from guest address 0 (0x3F800000 there, so it looked like float data). The broadcaster (584 bytes,
// built by sub_8268D6F8) queues event objects (0x60 apart, from its owner's pool at +576) in a fixed vector:
// begin +8, end +12, capacity +16, 128 inline slots at +24, lock +544. The report showed begin 0, end 0x26C,
// capacity 0x400: the queue grew past its 128 slots (155 events) and the growth's allocation returned null, so
// the vector moved to address 0 and the next pushes wrote there. Retail has no working overflow for it. Each new
// broadcaster gets a queue of kBroadcastQueue slots in guest memory instead, so it never grows; queue sizes past
// Skate 3's 128 are logged (they would have crashed).
REXCVAR_DEFINE_BOOL(skate3_input_queue_room, true, "Skate 3",
                    "Give the game's input event queues room for 1024 events (Skate 3: 128, and a burst past "
                    "that crashed after quitting a goal); restart required");
namespace {
constexpr uint32_t kBroadcastQueue = 1024;
}  // namespace

extern "C" REX_FUNC(sub_8268D6F8) {
  __imp__sub_8268D6F8(ctx, base);
  const uint32_t broadcaster = ctx.r3.u32;
  if (broadcaster < 0x10000 || !REXCVAR_GET(skate3_input_queue_room)) return;
  uint32_t begin = 0, end = 0, capacity = 0;
  if (!GuestU32(base, broadcaster + 8, begin) || !GuestU32(base, broadcaster + 12, end) ||
      !GuestU32(base, broadcaster + 16, capacity) || begin != broadcaster + 24 || end != begin ||
      capacity != begin + 512) {
    REXLOG_WARN("input-queue: broadcaster {:08X} not in its new state (begin {:08X} end {:08X} capacity {:08X}); "
                "Skate 3's 128 slots kept", broadcaster, begin, end, capacity);
    return;
  }
  const uint32_t queue = rex::system::kernel_memory()->SystemHeapAlloc(kBroadcastQueue * 4, 16);
  if (!queue) return;
  StoreGuestU32(base, broadcaster + 8, queue);
  StoreGuestU32(base, broadcaster + 12, queue);
  StoreGuestU32(base, broadcaster + 16, queue + kBroadcastQueue * 4);
  static std::atomic<uint32_t> made{0};
  if (made.fetch_add(1) < 8)
    REXLOG_INFO("input-queue: broadcaster {:08X} queue {:08X}, room for {} events (Skate 3: 128)", broadcaster, queue,
                kBroadcastQueue);
}

// The broadcaster's dispatch (r4 = the broadcaster): queue sizes past Skate 3's 128, new peaks only.
extern "C" REX_FUNC(sub_8268CB40) {
  uint32_t begin = 0, end = 0;
  if (GuestU32(base, ctx.r4.u32 + 8, begin) && GuestU32(base, ctx.r4.u32 + 12, end) && end > begin) {
    static std::atomic<uint32_t> peak{128};
    const uint32_t queued = (end - begin) / 4;
    uint32_t seen = peak.load();
    while (queued > seen && !peak.compare_exchange_weak(seen, queued)) {
    }
    if (queued > seen)
      REXLOG_WARN("input-queue: {} events queued on broadcaster {:08X} (Skate 3 holds 128)", queued, ctx.r4.u32);
  }
  __imp__sub_8268CB40(ctx, base);
}

// The living-world presentation stores are built here (sub_827B8238, after sub_827BA570: r3 store, r4 element
// size, r5 count, r6 memory category, r7 name). FullHandFaceStoreCount (skate3_stream_heap.h) sizes the
// face-animated characters' three stores for 8 instead of 3, only when their render object was made for 8.
extern "C" REX_FUNC(sub_82970810) {
  if (REXCVAR_GET(skate3_skate2_enabled) && REXCVAR_GET(skate3_skate2_giver_presentations) &&
      full_hand_face_render_count.load() == skate3::world_loading::kFullHandFacePresentations) {
    const uint32_t count = ctx.r5.u32;
    const uint32_t grown = skate3::world_loading::FullHandFaceStoreCount(true, ctx.r7.u32, count);
    if (grown != count) {
      ctx.r5.u64 = grown;
      REXLOG_INFO("giver-presentations: '{}' {} -> {} ({} bytes each)", GuestString(base, ctx.r7.u32), count,
                  grown, ctx.r4.u32);
    }
  }
  __imp__sub_82970810(ctx, base);
}

// Catch direct virtual calls as well as 828AAE90. The BigFile decoder's
// allocator interface bypassed the narrower probe in log049.
extern "C" REX_FUNC(sub_82990398) {
  const auto allocator = ctx.r3.u32, size = ctx.r4.u32;
  const auto alignment = ctx.r5.u32, flags = ctx.r7.u32, caller = uint32_t(ctx.lr);
  __imp__sub_82990398(ctx, base);
  const bool loading_probe = skate2_loading.load() && REXCVAR_GET(skate3_world_load_probe);
  // Every failure, any map (round 369: the Slappy's Deathrace crash left no line because this was gated on
  // the loading and living-world probes). An error, capped: the first 16, then powers of two.
  if (size && !ctx.r3.u32) {
    static std::atomic<uint32_t> failures{0};
    const auto ordinal = failures.fetch_add(1) + 1;
    if (ordinal <= 16 || (ordinal & (ordinal - 1)) == 0) {
      REXLOG_ERROR("world-general-allocation-failed: {} could not give {} bytes (alignment {}, flags {:08X}) "
                   "to caller {:08X}, callers{}; ordinal {} (a memory category with a second route then "
                   "tries that pool)",
                   DescribeAllocator(base, allocator), size, alignment, flags, caller,
                   GuestCallerChain(base, ctx.r1.u32), ordinal);
      if (ordinal == 1) {
        REXLOG_ERROR("world-general-allocation-failed: memory pools now (fullest first): {}",
                     DescribePoolMargins(ReadPoolMargins(base)));
      }
    }
    if (loading_probe && ordinal <= 2) CapturePoolEvidence(base, 16, size, caller, true);
  }
}

// rw::audio::core patch creation (System+0x24 allocator). Native callers such
// as the skater splice voice 82488DD0 dereference the result unchecked; run141
// crashed calling through a null patch. Record the failing request.
extern "C" REX_FUNC(sub_82B48C48) {
  const uint32_t type = ctx.r4.u32, modules = ctx.r5.u32, caller = uint32_t(ctx.lr);
  __imp__sub_82B48C48(ctx, base);
  if (!ctx.r3.u32 && skate3::world_loading::IsSkate2Gameplay()) {
    static std::atomic<uint32_t> failures{0};
    const auto ordinal = failures.fetch_add(1) + 1;
    if (ordinal <= 16 || (ordinal & (ordinal - 1)) == 0)
      REXLOG_ERROR("skate2-audio: voice patch allocation failed type={} modules={} caller={:08X} ordinal={}",
                   type, modules, caller, ordinal);
  }
}

// Module registration (module r3, relocation table r4); see the module list notes above. Log048 faults
// inside the second relocation table of this routine: with the world load probe its input is captured
// BEFORE the original's in-place fixups, including during the load screen.
extern "C" REX_FUNC(sub_82B1DF50) {
  const uint32_t module = ctx.r3.u32;
  const AudioModuleWalk walk = WalkAudioModules(base, module + 80);
  if (walk.found) {
    REXLOG_ERROR("audio-modules: module {:08X} is registered again while its old registration is still "
                 "linked (from {:08X}, {}); the stale link is cut first (round 352 guard)",
                 module, uint32_t(ctx.lr),
                 t_registering_slot ? DescribeAudioSlot(base, t_registering_manager, t_registering_slot)
                                    : std::string("no slot"));
    CutAudioModuleLink(base, walk.found_prev);
  } else if (walk.loop) {
    REXLOG_ERROR("audio-modules: the module list loops after {} nodes before registering {:08X}; cut at "
                 "{:08X} (round 352 guard)",
                 walk.count, module, walk.loop_from);
    CutAudioModuleLink(base, walk.loop_from);
  }
  if (!skate2_loading.load() || !REXCVAR_GET(skate3_world_load_probe)) {
    __imp__sub_82B1DF50(ctx, base);
    if (AudioModuleTrace()) {
      uint32_t id = 0;
      GuestU32(base, module + 60, id);
      REXLOG_INFO("audio-modules: linked module {:08X} id {} ({} linked before) for {}", module, id, walk.count,
                  t_registering_slot ? DescribeAudioSlot(base, t_registering_manager, t_registering_slot)
                                     : std::string("no slot"));
    }
    return;
  }
  const auto table = ctx.r4.u32;
  const auto caller = uint32_t(ctx.lr);
  {
    static std::mutex fixup_evidence_mutex;
    std::lock_guard lock(fixup_evidence_mutex);
    std::ofstream out("skate2_fixup_evidence.txt", std::ios::app);
    out << std::hex << "begin object=" << module << " table=" << table << " caller=" << caller << '\n';
    WriteGuestWords(out, base, "header", module, 32);
    WriteGuestWords(out, base, "table-1", table, 64);
    // The original computes delta = table - object[48], then adds the
    // table offsets at52/56. Do not interpret these fields as absolute ptrs.
    const auto delta = table - StreamWord(base, module, 48);
    WriteGuestWords(out, base, "table-2", delta + StreamWord(base, module, 52), 64);
    WriteGuestWords(out, base, "table-3", delta + StreamWord(base, module, 56), 64);
    out << std::endl;
  }
  REXLOG_INFO("world-fixup: phase=begin object={:08X} table={:08X} caller={:08X}", module, table, caller);
  __imp__sub_82B1DF50(ctx, base);
  REXLOG_INFO("world-fixup: phase=end object={:08X}", module);
}

extern "C" REX_FUNC(sub_8298FA10) {
  if (skate2_loading.load() && REXCVAR_GET(skate3_world_load_probe)) {
    const auto path = GuestString(base, ctx.r3.u32 + 12);
    if (path.find("BAM") != std::string::npos) {
      uint32_t state = 0, size = 0, buffer = 0;
      GuestU32(base, ctx.r3.u32 + 268, state);
      GuestU32(base, ctx.r3.u32 + 292, size);
      GuestU32(base, ctx.r3.u32 + 312, buffer);
      std::array<uint32_t, 6> words{};
      for (uint32_t i = 0; i < words.size(); ++i) GuestU32(base, buffer + i * 4, words[i]);
      REXLOG_INFO("skate2: read-complete path='{}' state={} size={} buffer={:08X} header={:08X} {:08X} {:08X} {:08X} {:08X} {:08X}",
                  path, state, size, buffer, words[0], words[1], words[2], words[3], words[4], words[5]);
    }
  }
  __imp__sub_8298FA10(ctx, base);
}

extern "C" REX_FUNC(sub_82476AC8) {
  if (REXCVAR_GET(skate3_world_load_probe)) {
    static std::mutex mutex;
    static std::unordered_map<uint32_t, uint32_t> states;
    uint32_t state;
    if (GuestU32(base, ctx.r3.u32, state)) {
      std::lock_guard lock(mutex);
      auto [it, inserted] = states.try_emplace(ctx.r3.u32, state);
      if (inserted || it->second != state) {
        REXLOG_INFO("world-load: loader={:08X} state={} caller={:08X}",
                    ctx.r3.u32, state, uint32_t(ctx.lr));
        it->second = state;
      }
    }
  }
  __imp__sub_82476AC8(ctx, base);
}

// This guest entry is called at 8247715C with r4 = the constructed .xsm path.
// Trace at the guest boundary: filesystem failures alone omit archive hits.
extern "C" REX_FUNC(sub_82A87508) {
  skate3::perf_recorder::Count(skate3::perf_recorder::Activity::kFileRequest);
  if (REXCVAR_GET(skate3_world_load_probe)) {
    const auto path = GuestString(base, ctx.r4.u32);
    if (path.find("world") != std::string::npos || path.find("BAM") != std::string::npos) {
      static std::atomic<uint32_t> count{0};
      if (count.fetch_add(1, std::memory_order_relaxed) < 4096) {
        REXLOG_INFO("world-load: request path='{}' caller={:08X} object={:08X}",
                    path, uint32_t(ctx.lr), ctx.r3.u32);
      }
    }
  }
  __imp__sub_82A87508(ctx, base);
}

bool skate3::world_loading::OriginalPedestriansActive() { return OriginalPedestrians(); }

// New San Vanelona sky choice (skate3_skate2_sky=false). Skate 2's sky dome is
// Skate 3's DIST_skybox dome (Attrib world/default, University's sky) scaled
// 1.25 with the same topology and per-vertex UVs (log149), so the native
// renderer draws that one Skate 2 dome with Skate 3's two sky textures. No
// second sky model enters the world: build148's extra world-model instance
// left a freed draw context behind on New San Van stream changes. The
// textures are the dome's own diffuse and specular channels, read from the
// game's miscload.big at startup: the sky_gradient_university panorama (Skate
// 3's clouds are painted into it) and the sun gradient. Each pixel buffer is
// copied unchanged, still in its tiled GPU layout, into the 0xA0000000
// physical heap behind a copy of its 52-byte D3D texture header whose fetch
// base address points at it. No guest code references either.
// Night (skate3_skate2_night): the Sanitarium download's DIST_skyboxnightdlc
// is the same dome mesh at Skate 2's own scale with the same UVs (log150), so
// the dome draws its night panorama (sky_sanitariumdlc_night, 2048x512, stars
// over clouds) and moon gradient the same way, read from the installed
// Sanitarium package. The night light is the native renderer's (NightSky()).
namespace {
constexpr uint64_t kSkate3SkyPanorama = 0x3931CD069FD77291ull;  // diffuse
constexpr uint64_t kSkate3SkySun = 0x154156F99C2CF59Dull;       // specular
constexpr uint64_t kNightSkyPanorama = 0x247024E43336E7E7ull;   // diffuse
constexpr uint64_t kNightSkyMoon = 0x08004ED0309060ECull;       // specular
std::atomic<uint32_t> dome_sky_diffuse{0}, dome_sky_specular{0};
std::atomic<bool> night_sky{false};

uint32_t BigEndian32(const uint8_t* p) {
  return uint32_t(p[0]) << 24 | uint32_t(p[1]) << 16 | uint32_t(p[2]) << 8 | p[3];
}

// EA RefPack, as tools/inspect_sfil.py unpack.
bool RefPackExpand(const std::vector<uint8_t>& in, std::vector<uint8_t>& out) {
  if (in.size() < 5 || in[0] != 0x10 || in[1] != 0xFB) return false;
  const size_t size = size_t(in[2]) << 16 | size_t(in[3]) << 8 | in[4];
  out.clear();
  out.reserve(size);
  size_t pos = 5;
  while (pos < in.size()) {
    const uint32_t c = in[pos++];
    size_t literal = 0, length = 0, offset = 0;
    if (c >= 252) {
      literal = c & 3;
    } else if (c >= 224) {
      literal = ((c & 31) << 2) + 4;
    } else if (c >= 192) {
      if (pos + 3 > in.size()) return false;
      const uint32_t a = in[pos], b = in[pos + 1], e = in[pos + 2];
      pos += 3;
      literal = c & 3;
      length = ((c & 12) << 6) + e + 5;
      offset = ((c & 16) << 12) + (a << 8) + b + 1;
    } else if (c >= 128) {
      if (pos + 2 > in.size()) return false;
      const uint32_t a = in[pos], b = in[pos + 1];
      pos += 2;
      literal = a >> 6;
      length = (c & 63) + 4;
      offset = ((a & 63) << 8) + b + 1;
    } else {
      if (pos + 1 > in.size()) return false;
      const uint32_t a = in[pos++];
      literal = c & 3;
      length = ((c & 28) >> 2) + 3;
      offset = ((c & 96) << 3) + a + 1;
    }
    if (pos + literal > in.size() || out.size() + literal + length > size) return false;
    out.insert(out.end(), in.begin() + pos, in.begin() + pos + literal);
    pos += literal;
    if (length && offset > out.size()) return false;
    for (size_t i = 0; i < length; ++i) out.push_back(out[out.size() - offset]);
    if (c >= 252) break;
  }
  return out.size() == size;
}

// One entry of an EB3 archive (tools/world_archive.py eb_entries): 16-byte
// index records {block, stored size when RefPack-compressed, size, djb2 path
// hash}; the entry's name slot (directory index, leaf) confirms the match.
// Download packages use family 0x00500600: the same index and name slots,
// plus a directory tree after the names that this lookup does not need.
bool ReadEb3Entry(const std::filesystem::path& archive, std::string_view name,
                  std::vector<uint8_t>& out) {
  std::ifstream file(archive, std::ios::binary);
  uint8_t header[48];
  if (!file.read(reinterpret_cast<char*>(header), sizeof(header)) ||
      std::memcmp(header, "EB\0\3", 4) != 0) {
    return false;
  }
  const uint32_t count = BigEndian32(header + 4), family = BigEndian32(header + 8);
  const uint32_t names_at = BigEndian32(header + 12), width = BigEndian32(header + 20) >> 24;
  if ((family != 0x00100400 && family != 0x00100600 && family != 0x00500600) || width < 4 ||
      count > 0x100000) {
    return false;
  }
  uint32_t hash = 5381;
  for (const char c : name) hash = hash * 33 + uint8_t(c);
  const std::string_view leaf = name.substr(name.rfind('/') + 1);
  std::vector<uint8_t> index(size_t(count) * 16);
  if (!file.read(reinterpret_cast<char*>(index.data()), std::streamsize(index.size()))) {
    return false;
  }
  for (uint32_t i = 0; i < count; ++i) {
    const uint8_t* entry = index.data() + size_t(i) * 16;
    if (BigEndian32(entry + 12) != hash) continue;
    std::vector<char> slot(width);
    file.seekg(std::streamoff(names_at) + std::streamoff(i) * width);
    if (!file.read(slot.data(), width) ||
        std::string_view(slot.data() + 2, strnlen(slot.data() + 2, width - 2)) != leaf) {
      return false;
    }
    const uint32_t packed = BigEndian32(entry + 4), size = BigEndian32(entry + 8);
    std::vector<uint8_t> raw(packed ? packed : size);
    file.seekg(std::streamoff(BigEndian32(entry)) << ((family >> 8) & 0xFF));
    if (!file.read(reinterpret_cast<char*>(raw.data()), std::streamsize(raw.size()))) {
      return false;
    }
    if (!packed) {
      out = std::move(raw);
      return true;
    }
    return RefPackExpand(raw, out) && out.size() == size;
  }
  return false;
}

// A texture of an RW4 arena by its 64-bit export ID: the export record
// (9B0F1678, ID, AC462E4A, object index) names its 52-byte D3D texture header
// (kind 000200E8), whose fetch base field holds the dictionary index of its
// pixel buffer (kind 00010031) in the resource block after the dictionary.
struct ArenaTexture {
  std::array<uint8_t, 52> header{};
  const uint8_t* pixels = nullptr;
  uint32_t size = 0;
};

bool FindArenaTexture(const std::vector<uint8_t>& arena, uint64_t id, ArenaTexture& out) {
  if (arena.size() < 64 || std::memcmp(arena.data(), "\x89RW4xb2\0", 8) != 0) return false;
  const uint32_t count = BigEndian32(&arena[32]), dictionary = BigEndian32(&arena[48]);
  if (count == 0 || dictionary > arena.size() || size_t(count) * 24 > arena.size() - dictionary) {
    return false;
  }
  const size_t resources = size_t(dictionary) + size_t(count) * 24;
  struct Object {
    uint32_t pointer, size, kind;
  };
  const auto object = [&](uint32_t i) {
    const uint8_t* e = &arena[dictionary + size_t(i) * 24];
    return Object{BigEndian32(e), BigEndian32(e + 8), BigEndian32(e + 20)};
  };
  uint8_t pattern[16] = {0x9B, 0x0F, 0x16, 0x78, 0, 0, 0, 0, 0, 0, 0, 0, 0xAC, 0x46, 0x2E, 0x4A};
  for (int i = 0; i < 8; ++i) pattern[4 + i] = uint8_t(id >> (56 - 8 * i));
  for (size_t at = 0; at + 24 <= arena.size(); at += 4) {
    if (std::memcmp(&arena[at], pattern, sizeof(pattern)) != 0) continue;
    const uint32_t header_index = BigEndian32(&arena[at + 16]);
    if (header_index >= count) return false;
    const Object header = object(header_index);
    if (header.kind != 0x000200E8 || header.size != 52 || header.pointer > arena.size() - 52) {
      return false;
    }
    std::memcpy(out.header.data(), &arena[header.pointer], 52);
    if ((BigEndian32(&out.header[28]) & 3) != 2) return false;  // texture fetch constant
    const uint32_t pixels_index = BigEndian32(&out.header[32]) >> 12;
    if (pixels_index >= count) return false;
    const Object pixels = object(pixels_index);
    if (pixels.kind != 0x00010031 || pixels.size == 0 ||
        pixels.pointer > arena.size() - resources ||
        pixels.size > arena.size() - resources - pixels.pointer) {
      return false;
    }
    out.pixels = &arena[resources + pixels.pointer];
    out.size = pixels.size;
    return true;
  }
  return false;
}

// Pixels go to the 0xA0000000 physical heap (no host offset, so the
// renderer's 0xA0000000|physical reads see them); the header, with its fetch
// base pointed at them, to the system heap. Returns the header address.
uint32_t InstallGuestTexture(const ArenaTexture& texture) {
  auto* memory = rex::system::kernel_memory();
  auto* heap = memory ? memory->LookupHeapByType(true, 64 * 1024) : nullptr;
  uint32_t pixels = 0;
  if (!heap || !heap->AllocSystemHeap(
          texture.size, 64 * 1024,
          rex::memory::kMemoryAllocationReserve | rex::memory::kMemoryAllocationCommit,
          rex::memory::kMemoryProtectRead | rex::memory::kMemoryProtectWrite, false, &pixels)) {
    return 0;
  }
  const uint32_t physical = memory->GetPhysicalAddress(pixels);
  uint8_t* host = memory->TranslateVirtual(pixels);
  if (physical == UINT32_MAX || (physical & 0xFFF) != 0 || (0xA0000000u | physical) != pixels ||
      host != memory->virtual_membase() + pixels) {
    REXLOG_ERROR("skate2-sky: texture memory {:08X} is not on the renderer's physical mirror", pixels);
    return 0;
  }
  std::memcpy(host, texture.pixels, texture.size);
  const uint32_t header = memory->SystemHeapAlloc(52, 32);
  if (!header) return 0;
  std::array<uint8_t, 52> bytes = texture.header;
  const uint32_t fetch1 = (BigEndian32(&bytes[32]) & 0xFFFu) | physical;
  for (int i = 0; i < 4; ++i) bytes[32 + i] = uint8_t(fetch1 >> (24 - 8 * i));
  std::memcpy(memory->TranslateVirtual(header), bytes.data(), bytes.size());
  return header;
}

// The entry from whichever installed download package carries it
// (<content root>/0000000000000000/454108E6/00000002/<package>/*.big).
bool ReadContentEntry(const std::filesystem::path& content_root, std::string_view name,
                      std::vector<uint8_t>& out, std::filesystem::path& found) {
  std::error_code ec;
  std::vector<std::filesystem::path> archives;
  const auto packages = content_root / "0000000000000000" / "454108E6" / "00000002";
  for (const auto& package : std::filesystem::directory_iterator(packages, ec)) {
    if (!package.is_directory(ec)) continue;
    for (const auto& file : std::filesystem::directory_iterator(package.path(), ec)) {
      if (file.is_regular_file(ec) && file.path().extension() == ".big") {
        archives.push_back(file.path());
      }
    }
  }
  std::sort(archives.begin(), archives.end());
  for (const auto& archive : archives) {
    if (ReadEb3Entry(archive, name, out)) {
      found = archive;
      return true;
    }
  }
  return false;
}
}  // namespace

void skate3::world_loading::PrepareSky(const std::filesystem::path& game_data_root,
                                       const std::filesystem::path& content_root) {
  if (!bam_skate3_sky && !bam_night_sky) return;
  const char* sky = bam_night_sky ? "Sanitarium night sky" : "Skate 3 sky";
  std::vector<uint8_t> arena;
  std::filesystem::path archive;
  ArenaTexture panorama, glow;
  bool read = false, found = false;
  if (bam_night_sky) {
    read = ReadContentEntry(content_root,
                            "data/content/world/models/DIST_skyboxnightdlc_Textures.rx2", arena,
                            archive);
    found = read && FindArenaTexture(arena, kNightSkyPanorama, panorama) &&
            FindArenaTexture(arena, kNightSkyMoon, glow);
    if (!read) archive = content_root / "0000000000000000" / "454108E6" / "00000002";
  } else {
    archive = game_data_root / "data" / "big" / "miscload.big";
    read = ReadEb3Entry(archive, "data/content/world/models/DIST_skybox_Textures.rx2", arena);
    found = read && FindArenaTexture(arena, kSkate3SkyPanorama, panorama) &&
            FindArenaTexture(arena, kSkate3SkySun, glow);
  }
  const uint32_t diffuse = found ? InstallGuestTexture(panorama) : 0;
  const uint32_t specular = diffuse ? InstallGuestTexture(glow) : 0;
  if (!specular) {
    REXLOG_WARN("skate2-sky: {} textures unavailable (archive='{}' read={} found={}); "
                "New San Van keeps Skate 2's sky{}", sky, archive.string(), read, found,
                bam_night_sky ? " and daylight" : "");
    return;
  }
  dome_sky_diffuse.store(diffuse, std::memory_order_release);
  dome_sky_specular.store(specular, std::memory_order_release);
  night_sky.store(bam_night_sky, std::memory_order_release);
  REXLOG_INFO("skate2-sky: {} textures ready: panorama header={:08X} ({} bytes), {} header={:08X} "
              "({} bytes) archive='{}'", sky, diffuse, panorama.size,
              bam_night_sky ? "moon" : "sun", specular, glow.size, archive.string());
}

bool skate3::world_loading::DomeSkyTextures(uint32_t* diffuse, uint32_t* specular) {
  *diffuse = dome_sky_diffuse.load(std::memory_order_acquire);
  *specular = dome_sky_specular.load(std::memory_order_acquire);
  return *diffuse != 0 && *specular != 0;
}

bool skate3::world_loading::NightSky() { return night_sky.load(std::memory_order_acquire); }

// Only emitted during a debug freeze capture, after every sampled thread was
// resumed. These guarded, bounded reads may race workers; record their values
// without treating them as authoritative or changing native readiness.
void skate3::world_loading::LogFreezeSnapshot() {
  uint8_t* base = freeze_base.load();
  if (!base || !IsSkate2Gameplay() || !skate3::freeze_capture::Enabled()) return;
  const uint32_t self = freeze_gameplay.load(), manager = freeze_stream_manager.load();
  const int stream = loaded_stream.load();
  REXLOG_WARN("sim-freeze: world stream={} gameplay={:08X} world={:016X} loading={:016X} state_bytes={:08X},{:08X} manager={:08X} native_wait={} snapshot=racy",
              stream >= 0 && stream < int(skate2_streams.size()) ? skate2_streams[stream] : "unknown",
              self, StreamId(base, kWorldState, 48), StreamId(base, kWorldState, 40),
              StreamWord(base, self, 44), StreamWord(base, self, 48), manager, freeze_pause_result.load());
  if (manager < 0x10000 || manager > 0xfffc0000) return;
  const uint32_t sys = manager + 61008;
  const auto release = ReadReleaseSnapshot(base, manager);
  REXLOG_WARN("sim-freeze: streaming sim_loads={} sim_unloads={} operation={:016X} load={:016X} unload={:016X} release_target={} submitted={} processed={} retired={} epoch={} oldest_epoch={}",
              StreamVectorCount(base, sys, 124, 32), StreamVectorCount(base, sys, 172, 32),
              StreamId(base, sys, 71408), StreamId(base, sys, 71416), StreamId(base, sys, 71424),
              StreamWord(base, sys, 71468), release.submitted, release.processed,
              release.retired, release.epoch, release.oldest_epoch);
  for (uint32_t expected = 0; expected < 3; ++expected) {
    const uint32_t monitor = StreamWord(base, manager, 133000 + 4 * expected);
    if (monitor < 0x10000 || monitor > 0xffff0000 || StreamWord(base, monitor, 32) != expected) continue;
    const uint32_t count = StreamWord(base, monitor, 1400);
    REXLOG_WARN("sim-freeze: monitor kind={} wait={} cells={} ready={} bytes={}",
                expected, StreamWord(base, monitor, 28), count,
                StreamWord(base, monitor, 340), StreamWord(base, monitor, 348));
    if (count > 64) continue;
    for (uint32_t i = 0; i < count; ++i) {
      const uint32_t cell = StreamWord(base, monitor, 384 + 16 * i);
      if (cell < 0x10000 || cell > 0xffffff00) continue;
      const uint32_t flags = StreamWord(base, cell, 116);
      REXLOG_WARN("sim-freeze: cell kind={} id={:016X} state={} category={} bytes={}",
                  expected, StreamId(base, cell, 64), (flags >> 8) & 255,
                  flags >> 24, StreamWord(base, cell, 104));
    }
  }
}

// Round 453 (user 452: Spillway Sesh is the only follow-the-leader goal with no blue trail behind its leader, and a
// retry sometimes takes a totally different route; ACTIVE LIST ftl6). Diagnostic only: goals log
// (skate3_skate2_goals_log), 60 lines a goal. The trail is the objective's indicator effect. Lua
// Leader.AddFollowIndicator(n) (sub_82C6CC00) takes its objective from the closure (sub_828575A8, then [[ud]]),
// creates the effect when the objective has none (+0xF84) and allows one (byte +0xF89, the objective factory's 10th
// argument) from the effect set +0x620 through the owner's manager ([+0x634]+0x18, sub_82D4ECC8), then sends it
// 'follow leader n' (sub_82D4F470). The objective constructor (sub_82C726E8) creates the same effect for an
// objective whose record (+0x610) has VisualIndicators mode 1 (attribute 16F350C53880EAA9). A state change
// (sub_82C73FC8) and the indicator toggle (sub_82C74158) add or remove the record's VisualIndicators on that effect;
// states 2 / 4 and the toggle first ask whether the effect set is loaded (sub_82DD4C88).
// Logged: each AddFollowIndicator (the objective's effect before -> after, create flag, effect set, owner, manager,
// VisualIndicators count and mode), then the state changes, toggles and effect-set checks of those objectives.
// StartPath logs the route key the AI is sent down: the AI manager's current path ([[[0x830CFD94]+0xDC]+0x180]
// +0x20, 16 bytes: 01, district, type, index, an 8-byte tag ('St' street, 'Vert', 'C' on Spillway's route), path).
namespace {
std::mutex g_trail_mutex;
std::unordered_set<uint32_t> g_trail_objectives;
uint32_t g_trail_epoch = ~0u;
int g_trail_lines = 0;
constexpr int kTrailLinesPerGoal = 60;

// Caller holds g_trail_mutex. A new goal (SetupObjectiveHUDData) starts a new budget and objective set.
void TrailEpoch() {
  const uint32_t epoch = goal_trace_epoch.load(std::memory_order_relaxed);
  if (epoch == g_trail_epoch) return;
  g_trail_epoch = epoch;
  g_trail_lines = 0;
  g_trail_objectives.clear();
}

bool TrailTracked(uint32_t objective) {
  std::lock_guard lock(g_trail_mutex);
  TrailEpoch();
  return g_trail_lines < kTrailLinesPerGoal && g_trail_objectives.count(objective) != 0;
}

const char* TrailWorld() { return skate3::world_loading::IsSkate2Gameplay() ? "nsv" : "s3"; }

// The objective record's VisualIndicators count (sub_82849B08) and indicator mode (sub_82C5FD08; ~0 = no record),
// read through the game's own Attrib lookups on a scratch frame below the caller's.
void TrailRecord(const PPCContext& ctx, uint8_t* base, uint32_t objective, uint32_t& count, uint32_t& mode) {
  PPCContext call = ctx;
  call.r1.u64 = (ctx.r1.u32 - 512u) & ~15u;
  REX_STORE_U32(call.r1.u32, ctx.r1.u32);
  call.r3.u64 = objective + 0x610;
  sub_82849B08(call, base);
  count = call.r3.u32;
  call.r3.u64 = objective + 0x610;
  sub_82C5FD08(call, base);
  mode = ~0u;
  if (call.r3.u32 >= 0x10000) GuestU32(base, call.r3.u32, mode);
}
}  // namespace

// Round 454 FIX (user, log 542: Spillway Sesh, owned since log 541, had no trail; Navarrette, not yet owned, had
// one). The create flag comes from Lua Objectives.MakeObjectivesFromGroup's 5th argument (sub_82C60CC0 passes it
// to the objective factory sub_82C6D070; the other makers pass 1). Skate 3's objectives_shared make_objectives
// passes true for 'ObjectivesOwned' only while the goal is not yet completed (StoredCompletionType Abandoned); on
// a replay of an owned goal it makes 'ObjectivesOwned' with (false, false) and 'ObjectivesKilledIt' with (true,
// true), so the Kill It objectives carry the indicators. Our six follow-the-leader goals have no Kill It group
// (Skate 2 has none for them; five of Skate 3's seven FTL templates neither): an owned replay ran with no trail
// and no finish marker. Skate 2's race_shared run_heat adds the follow indicator at every FollowMe heat start
// (VisualIndicators.AddFollowIndicator(VisualIndicatorGroup, LeaderID)), owned or not. So in New San Van an
// objective asking for the trail may create it, as on a first play. Only AddFollowIndicator and the constructor
// read the flag; the constructor has run by now. Skate 3's own maps keep their behaviour.
extern "C" REX_FUNC(sub_82C6CC00) {  // Lua Leader.AddFollowIndicator(n)
  const bool log = REXCVAR_GET(skate3_skate2_goals_log);
  const bool nsv = skate3::world_loading::IsSkate2Gameplay();
  if (!log && !nsv) {
    __imp__sub_82C6CC00(ctx, base);
    return;
  }
  if (log) TraceGoalScript("Leader.AddFollowIndicator", uint32_t(ctx.lr), base, ctx.r3.u32);
  uint32_t objective = 0;
  {
    PPCContext call = ctx;
    call.r1.u64 = (ctx.r1.u32 - 512u) & ~15u;
    REX_STORE_U32(call.r1.u32, ctx.r1.u32);
    sub_828575A8(call, base);  // r3 = the lua_State: the closure's objective userdata
    uint32_t holder = 0;
    if (call.r3.u32 >= 0x10000 && GuestU32(base, call.r3.u32, holder) && holder >= 0x10000)
      GuestU32(base, holder, objective);
  }
  const bool valid = objective >= 0x10000;
  uint32_t before = 0, owner = 0, manager = 0, count = 0, mode = ~0u;
  uint8_t allowed = 0;
  uint64_t set = 0;
  bool kept = false;
  if (valid) {
    GuestU32(base, objective + 0xF84, before);
    GuestU8(base, objective + 0xF89, allowed);
    if (nsv && !allowed && !before) {
      REX_STORE_U8(objective + 0xF89, 1);
      kept = true;
    }
    if (log) {
      GuestU64(base, objective + 0x620, set);
      if (GuestU32(base, objective + 0x634, owner)) GuestU32(base, owner + 0x18, manager);
      TrailRecord(ctx, base, objective, count, mode);
    }
  }
  __imp__sub_82C6CC00(ctx, base);
  if (!log) return;
  uint32_t after = 0, state = 0;
  if (valid) {
    GuestU32(base, objective + 0xF84, after);
    GuestU32(base, objective + 0x4F8, state);
  }
  std::lock_guard lock(g_trail_mutex);
  TrailEpoch();
  if (valid) g_trail_objectives.insert(objective);
  if (g_trail_lines++ >= kTrailLinesPerGoal) return;
  REXLOG_INFO("skate2-goals: follow trail [{}] AddFollowIndicator objective {:08X} state {}: effect {:08X} -> {:08X} "
              "(create allowed {}, effect set {:016X}, owner {:08X} manager {:08X}); VisualIndicators {} mode {}{}",
              TrailWorld(), objective, state, before, after, allowed, set, owner, manager, count,
              mode == ~0u ? std::string("none") : std::to_string(mode),
              !valid ? " (no objective)" : after == 0 ? " -> NO EFFECT: no trail"
              : kept ? " (owned replay: created as on a first play, Skate 2's follow mode)" : "");
}

extern "C" REX_FUNC(sub_82C73FC8) {  // objective state change (objective, state)
  const uint32_t objective = ctx.r3.u32, state = ctx.r4.u32;
  uint32_t old = 0;
  const bool trace = REXCVAR_GET(skate3_skate2_goals_log) && TrailTracked(objective) &&
                     GuestU32(base, objective + 0x4F8, old) && old != state;
  __imp__sub_82C73FC8(ctx, base);
  if (!trace) return;
  uint32_t effect = 0;
  GuestU32(base, objective + 0xF84, effect);
  std::lock_guard lock(g_trail_mutex);
  if (g_trail_lines++ >= kTrailLinesPerGoal) return;
  REXLOG_INFO("skate2-goals: follow trail [{}] objective {:08X} state {} -> {} (effect {:08X}; from {:08X})",
              TrailWorld(), objective, old, state, effect, uint32_t(ctx.lr));
}

extern "C" REX_FUNC(sub_82C74158) {  // objective indicator toggle (objective, on)
  const uint32_t objective = ctx.r3.u32, on = ctx.r4.u32 & 0xFF;
  const bool trace = REXCVAR_GET(skate3_skate2_goals_log) && TrailTracked(objective);
  __imp__sub_82C74158(ctx, base);
  if (!trace) return;
  uint32_t effect = 0;
  GuestU32(base, objective + 0xF84, effect);
  std::lock_guard lock(g_trail_mutex);
  if (g_trail_lines++ >= kTrailLinesPerGoal) return;
  REXLOG_INFO("skate2-goals: follow trail [{}] objective {:08X} indicators {} (effect {:08X}; from {:08X})",
              TrailWorld(), objective, on ? "on" : "off", effect, uint32_t(ctx.lr));
}

extern "C" REX_FUNC(sub_82DD4C88) {  // effect set loaded? (manager, set)
  const uint32_t lr = uint32_t(ctx.lr);
  // the state change keeps its objective in r31, the toggle in r29
  const uint32_t objective = lr == 0x82C740E0 ? ctx.r31.u32 : lr == 0x82C741A8 ? ctx.r29.u32 : 0;
  const bool trace = objective && REXCVAR_GET(skate3_skate2_goals_log) && TrailTracked(objective);
  __imp__sub_82DD4C88(ctx, base);
  if (!trace) return;
  uint64_t set = 0;
  GuestU64(base, objective + 0x620, set);
  std::lock_guard lock(g_trail_mutex);
  if (g_trail_lines++ >= kTrailLinesPerGoal) return;
  REXLOG_INFO("skate2-goals: follow trail [{}] objective {:08X} effect set {:016X} loaded {}",
              TrailWorld(), objective, set, (ctx.r3.u32 & 0xFF) ? "yes" : "NO");
}

extern "C" REX_FUNC(sub_8284A708) {  // Lua StartPath(ai, ...)
  TraceGoalScript("StartPath", uint32_t(ctx.lr), base, ctx.r3.u32);
  GoalBlackOnScript("StartPath");
  if (REXCVAR_GET(skate3_skate2_goals_log)) {
    uint32_t global = 0, ai = 0, path = 0;
    uint8_t key[16] = {};
    if (GuestU32(base, 0x830CFD94, global) && GuestU32(base, global + 0xDC, ai) &&
        GuestU32(base, ai + 0x180, path) && path >= 0x10000 &&
        skate3::native_scene::GuestTryCopy(key, base + path + 0x20, sizeof(key))) {
      std::string hex, tag;
      for (uint8_t b : key) hex += fmt::format("{:02X}", b);
      for (int i = 7; i < 15; ++i) tag.push_back(key[i] >= 32 && key[i] < 127 ? char(key[i]) : key[i] ? '?' : '.');
      std::lock_guard lock(g_trail_mutex);
      TrailEpoch();
      if (g_trail_lines++ < kTrailLinesPerGoal)
        REXLOG_INFO("skate2-goals: AI route [{}] StartPath key {} (type {:02X} index {} tag '{}' path {})",
                    TrailWorld(), hex, key[5], key[6], tag, key[15]);
    }
  }
  __imp__sub_8284A708(ctx, base);
}
