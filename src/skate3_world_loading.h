#pragma once

#include <array>
#include <filesystem>
#include <cstdint>
#include <string>

namespace rex::filesystem { class VirtualFileSystem; }
struct PPCContext;
namespace skate3::world_loading {
// cLivingWorldPresEntity::Update exit (sub_827C1188, sim thread): goal-giver trace pairing
// (skate3_skate2_goal_giver_trace); no-op unless a created giver is being watched.
void GiverPresTick(PPCContext& ctx, uint8_t* base, uint32_t pres);
// The face-animated characters' draw pass (sub_827BD258, src/skate3_face_draw_pass.cpp): guest address of a table
// of 8 face pose buffer pointers for this presentation manager, or 0 when Skate 3's three apply.
uint32_t FaceAnimatedPoseTable(uint8_t* base, uint32_t manager);
// After that draw pass: checks the pose buffers' guards, logs and clears an overrun.
void FaceAnimatedPoseCheck(uint8_t* base);
// Before Install: the user data root holding the career saves
// (<XUID>/454108E6/00000001/ALIAS_SKATER/SKATER.P), for New San Van resume.
void SetCareerSaveRoot(const std::filesystem::path& user_data_root);
void Install(rex::filesystem::VirtualFileSystem* vfs, const std::filesystem::path& app_root);
void RequestLoad();
// Locations-menu New San Van pick: the world key to hand the retail teleport
// (loaded key inside New San Van on the same stream, else an armed BAM
// template district). stream: the Skate 2 world stream to run (BAM or an
// installed DLC map).
bool ArmMenuSpawn(uint8_t* base, const std::string& label, const std::string& stream,
                  uint64_t& world_key);
// Before the retail location teleport: leaving New San Van must reload; the
// goals package's own teleports (destination locator listed in goals.txt)
// stay in the city. Returns the world key the teleport should name (a goal start inside New San Van names the
// loaded template district so the game does not reload).
uint64_t BeforeRetailTeleport(uint8_t* base, uint64_t world, const std::string& locator);
// A goals-package teleport exit (goals.txt place=): 0 = not one (or not in New San Van), 1 = on the loaded
// stream, 2 = on another Skate 2 stream (the Training Facility pair; the caller reloads into `stream` through
// ArmMenuSpawn). teleport = its nsv_ name, matrix = the exit locator's matrix (rows; row 3 = position).
int PackageTeleportExit(const std::string& locator, std::string& teleport, std::string& stream,
                        std::array<float, 16>& matrix);
// A Challenge Map start of a goals-package goal on another Skate 2 stream than the loaded one (round 396): true with
// the goal's nsv_ name, its stream and the start locator's matrix (goals.txt place=); the caller reloads into that
// stream through ArmMenuSpawn.
bool PackageGoalStartElsewhere(const std::string& locator, std::string& goal, std::string& stream,
                               std::array<float, 16>& matrix);
bool IsSkate2Gameplay();
// Round 411 intro camera trace: the Skate 2 scene's camera as last sampled from its ICE channels (eye = channels
// 1, 2, 0; look = 4, 5, 3, the order the ICE camera hands them on; shake = SHAKE_AMPLITUDE 23 and
// SHAKE_FREQUENCY 24). False unless `scene` is the Skate 2 scene playing and a camera object sampled all six;
// samples counts that object's EYE_X samples (it stops moving once the scene's camera is no longer evaluated).
bool Skate2SceneCameraSample(uint32_t scene, float eye[3], float look[3], float shake[2], uint32_t& samples);
// Round 412 intro camera trace (goals log): Skate 3's ICE camera update for the playing Skate 2 scene, stage by
// stage (guest 4x4 matrices, rows, in ICE axes: row 3 = the position as channels 0, 1, 2; row 0 = look - eye
// normalised): built = sub_828F3450's output (from the keys), shaken = after sub_828F2410 (camera shake),
// final_matrix = after sub_828F2B58 (collision avoidance); eye / look = the vectors handed to the builder (after
// the space transform); calls = builder calls (stops growing once the scene's camera is no longer updated).
struct Skate2IceCameraStages {
  float built[16] = {}, shaken[16] = {}, final_matrix[16] = {}, eye[3] = {}, look[3] = {};
  uint32_t scene = 0, calls = 0;
};
bool Skate2SceneCameraStages(uint32_t scene, Skate2IceCameraStages& out);
// New San Van goal start black screen (round 371, skate3_skate2_goal_start_black): true while the native frame
// shows black under its 2D UI instead of the world: from an in-city goal start until its sign-up screen is up
// (ui_up: 2D UI drawn without the popup blur), and from gameplay resuming after the sign-up until the renderer
// draws the intro's first published scene (scene_generation: FrameScene::generation being drawn). Render
// thread, once per frame.
bool GoalStartBlack(uint64_t scene_generation, bool ui_up);
// Guest render thread, at each published scene (BuildFrameScene): ends the wait for the intro's first frame.
void GoalStartScenePublished(uint64_t generation);
// The living-world population gates (manager +0xA8 high byte: 0x20 ped spawning, 0x10 ped census, 0x08
// vehicles), 0x100 when no population manager was seen; for diagnostics.
uint32_t PopulationGatesForLog(uint8_t* base);
// Ped spawning since the last call (census samples and targets, selections, ped factory), for the 15 s line.
std::string PedSpawnWindowForLog();
// Inside a ped spawn request (sub_826B8038) on this thread, its living-world record lookup (which 0,
// sub_8254ED30) or census slot (which 1, sub_8269A6E8) reports whether it found one; no-op otherwise.
void NotePedRequestLookup(int which, bool found);
// New San Van's Skate 2 no-skate paint (goals package no_skate_areas.bin, 1 m): 0 none, 1 NoSkateZone_Area,
// 2 NoSkateZone_Buffer, 3 HighAlert_Area, 4 HighAlert_Buffer at world (x, z).
int NoSkateAreaAt(float x, float z);
// Skate 2's per-area colour grading (mods/skate2/area-looks-v1/area_looks.bin, tools/build_skate2_area_looks.py):
// the colour cube Skate 2 paints at world (x, z) (WorldPainter layer 0x13; unpainted = the class default
// cc_financial), or -1 outside New San Van's painted tiles. Each cube is 32^3 RGBA8 in the postfx uber's LUT
// layout (x = green, y = red flipped, z = blue).
int AreaColourCubeAt(float x, float z);
int AreaColourCubeCount();
const uint8_t* AreaColourCube(int index);
const char* AreaColourCubeName(int index);
// Skate 2's other per-area render layers (same file): fog (material_fog: rgba, exponent, start, strength,
// end), sky (material_sky: tint rgb, saturation, pre-tone multiplier, sun glow scale, 0), exposure (auto-
// exposure tuning: target, min, max, rate) and bloom (the five post_fx floats), each crossfaded over
// fade_seconds as the camera at world (x, z) crosses into another painted area. Returns false (and
// publishes no exposure) when off, outside New San Van, without data or before every layer has a value.
struct AreaLookValues {
  float fog[8];
  float sky[7];
  float exposure[4];
  float bloom[5];
};
bool UpdateAreaLooks(float x, float z, bool enabled, double fade_seconds, bool log, AreaLookValues* out);
// The exposure UpdateAreaLooks published last (the auto-exposure pin holds the world at it), 0 = none.
float AreaLookExposure();
// Native shadow lifetime: changes for EVERY configured map, including a
// reload of the same district. Bit 0 identifies the loaded Skate 2 world
// before the gameplay flag is enabled; upper bits are a monotonic serial.
uint64_t RenderWorldIdentity();
// Lighting lookup paired with that exact map identity: 0 none, 1 BAM,
// 2 Community Center, 3 Fantasy Factory, 4 Oliver. Returns0 during handoff.
uint32_t NativeIndoorLightingMap(uint64_t world_identity);
// Rare debug capture: guarded read-only state/streaming snapshots, no guest calls.
void LogFreezeSnapshot();
bool OriginalPedestriansActive();
// New San Vanelona sky choice: after Install, copies the selected sky's two
// dome textures into guest memory for the native renderer: Skate 3's
// (skate3_skate2_sky=false; miscload.big DIST_skybox_Textures: panorama and
// sun gradient) or the night sky (skate3_skate2_night; the Sanitarium
// download's DIST_skyboxnightdlc_Textures: night panorama and moon gradient,
// found among the content packages under content_root).
void PrepareSky(const std::filesystem::path& game_data_root,
                const std::filesystem::path& content_root);
// The two prepared texture headers (guest addresses) the native renderer
// draws the Skate 2 sky dome with; false when Skate 2's sky is selected or
// the textures are unavailable.
bool DomeSkyTextures(uint32_t* diffuse, uint32_t* specular);
// The night sky is prepared: New San Van runs the native renderer's night
// light (its world's baked light at the Sanitarium's night levels).
bool NightSky();
// Verified in Danny Way DLC material records (log058): trees, mountains, mist.
// Keep sky dome0964DD9C85BDC24E and every BAM texture untouched.
constexpr bool IsDannyWayBackdrop(uint64_t guid) {
  return guid == 0x0964DD9C85AAC1D3ull || guid == 0x0964DD9C85AAC1D4ull ||
         guid == 0x0964DD9C85B2886Dull;
}
// Original district proxy SFIL material inventories also contain tree,
// animated.tree, alphatest and bark materials. Exact source IDs, not a
// blanket foliage-family filter; native gameplay gating is at every caller.
constexpr bool IsNativeProxyFoliage(uint64_t guid) {
  switch (guid) {
    case 0x80007DC203E3870Aull:
    case 0x80007DF003E3870Aull:
    case 0x80007E3003E3870Aull:
    case 0x80007E3203E3870Aull:
    case 0x80007E3503E3870Aull:
    case 0x80007E3A03E3870Aull:
    case 0xAC70170A000505BFull:
    case 0xAC70170A00054B14ull:
    case 0xAC70170A00054B15ull:
    case 0xAC70170A00054B16ull:
    case 0xAC70170A00054B17ull:
    case 0xAC70170A00054B18ull:
    case 0xAC70170A00054B19ull:
    case 0xAC70170A00054B1Aull:
    case 0xAC70170A00054B1Bull:
    case 0xAC70170A00054B1Cull:
    case 0xAC70170A00054B23ull:
    case 0xAC70170A00054B24ull:
    case 0xAC70170A00054B25ull:
    case 0xAC70170A00054B26ull:
    case 0xAC70170A00054B43ull:
    case 0xAC70170A00054B44ull:
    case 0xAC70170A00054B5Dull:
    case 0xAC70170A000700DFull:
      return true;
    default: return false;
  }
}
// Skate 2 world art (material texture references): the base game's
// 0000xxxx03E3870A/B (bit0 = min-mip, log053) and its DLC maps'
// 4000xxxx03E3870A (bit62 marks the DLC namespace; no min-mip variants).
// Skate3 worlds export 4000xxxx03E3870A only as cPres min-mips of cTex
// 0000xxxx03E3870A details, which is what their materials reference.
constexpr bool IsSkate2TextureNamespace(uint64_t guid) {
  return ((guid >> 48) == 0 && (uint32_t(guid) & ~1u) == 0x03E3870A) ||
      ((guid >> 48) == 0x4000 && uint32_t(guid) == 0x03E3870A);
}
// Native proxyworld materials use non-Skate-2 texture identities: all 145
// unique source PROXY texture IDs in Skate2 are 0000xxxx03E3870A/B, and the
// Rob Dyrdek plaza's DLC freeways (proxyworld.default) are 4000xxxx03E3870A;
// none of the 1400 exports in Skate3's three district proxy archives use
// either form (hashed, or 8000xxxx03E3870A).
constexpr bool IsInheritedBackdrop(uint64_t guid, uint8_t env_family) {
  return IsDannyWayBackdrop(guid) || IsNativeProxyFoliage(guid) ||
      (env_family == 11 && !IsSkate2TextureNamespace(guid));
}
}
