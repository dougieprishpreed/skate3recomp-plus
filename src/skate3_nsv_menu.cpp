// New San Vanelona entries in the pause-menu Locations list.
//
// tools/build_nsv_dlc.py installs a DLC-style content package whose
// fe_locations entries belong to the world "dist_newsanvan" and each borrow a
// distinct retail locator; it also writes mods/skate2/nsv_spawns.txt mapping
// every borrowed locator to a Skate 2 spawn transform. Choosing an entry runs
// the retail teleport step sub_828646E0(manager, &world key, locator name,
// matrix, ...) (reports/log099_nsv_locations_menu.md), which stores the key
// in 830B7AE8+48 and teleports in-world when it equals +40, else posts the
// event3 world reload. For New San Van's key the same call runs with the
// entry's Skate 2 spawn matrix and the key chosen by ArmMenuSpawn, so the
// game's own teleport flow loads (or moves inside) New San Van. An entry's
// optional `stream=` (the Skate 2 DLC maps) names the world stream to run in
// BAM's place; a pick on another stream than the running one reloads.
//
// The same package adds playable characters (round 374): characters_marquee
// records for Skate 3's marquee characters that have no playable record
// (tools/build_nsv_dlc.py EXTRA_SKATERS), under the character select's Other
// group ('ip', with Cuz and Reda) or, for Jake Brown, Alex Chalmers and Marc
// Johnson, Pro Skaters ('pro_skaters'; the unlock check below would hide them
// there too). The select screen (sub_8264D958) builds its
// list (sub_825588A0) through a filter per tab, called with the
// characters_marquee key in r3: 100 -> sub_8264D4C8 (a pro once unlocked, any
// other character whose CABC362B1B05CA19 Bool is set: Cuz, Seb, the extras),
// 200 -> sub_8264D6C8 (a pro or 'ip' character only once the unlock store
// sub_82503AE0 holds the FNV-1 hash of its model name), 300 -> sub_8264D8B8
// (the ambient skaters). Nothing ever unlocks the extras' names, so both
// character filters pass them while skate3_extra_skaters is on.

#include "generated/skate3_init.h"
#include "native/skate3_native_guest_read.h"
#include "skate3_nsv_menu.h"
#include "skate3_world_loading.h"

#include <algorithm>
#include <array>
#include <atomic>
#include <cstdlib>
#include <cstring>
#include <fstream>
#include <sstream>
#include <string>
#include <unordered_map>
#include <unordered_set>
#include <vector>

#include <rex/cvar.h>
#include <rex/logging.h>

REXCVAR_DEFINE_BOOL(skate3_nsv_menu, true, "Skate 3",
                    "Load New San Van when one of its pause-menu Locations entries is chosen "
                    "(package from tools/build_nsv_dlc.py)");
REXCVAR_DEFINE_BOOL(skate3_extra_skaters, true, "Skate 3",
                    "List the extra playable characters the New San Van package adds (Marc Johnson, Jake "
                    "Brown, Alex Chalmers, Big Black, Sammy, Mike) in the character select's Other section")
    .lifecycle(rex::cvar::Lifecycle::kHotReload);

namespace {

constexpr uint64_t kNewSanVanWorld = 0xF715A377BE05BD01ull;  // h64("dist_newsanvan")
constexpr uint32_t kWorldState = 0x830B7AE8;

struct Spawn {
  std::string locator;
  std::string title;
  std::array<float, 16> transform{};
  std::string stream = "BAM";  // Skate 2 world stream (DLC maps name theirs)
};
std::vector<Spawn> spawns;  // Loaded during Install before guest execution.
// Every playable character the package adds (mods/skate2/extra_skaters.txt, written by tools/build_nsv_dlc.py:
// the extras plus the peds), read at Install before guest execution; the unlock filter passes them.
std::unordered_set<uint64_t> package_skaters;
// Ped clothing tints (mods/skate2/ped_tints.txt): diffuse texture id -> red-mask rgba, blue-mask rgba. Filled at
// Install, read-only afterwards (render threads).
std::unordered_map<uint64_t, std::array<float, 8>> ped_tints;

bool U64(uint8_t* base, uint32_t address, uint64_t& value) {
  if (address < 0x10000 || address > 0xfffffff7 ||
      !skate3::native_scene::GuestTryCopy(&value, base + address, sizeof(value))) {
    return false;
  }
  value = __builtin_bswap64(value);
  return true;
}

// Guest C string (printable ASCII, at most 63 characters), or empty.
std::string CStr(uint8_t* base, uint32_t address) {
  if (address < 0x10000 || address > 0xffffff00) return {};
  char buf[64] = {};
  if (!skate3::native_scene::GuestTryCopy(buf, base + address, sizeof(buf) - 1)) return {};
  size_t len = 0;
  while (len < sizeof(buf) - 1 && buf[len] >= 32 && buf[len] < 127) ++len;
  return buf[len] == 0 ? std::string(buf, len) : std::string{};
}

// Translation of a guest row-major matrix (floats 12..14), for logs.
std::array<float, 3> Position(uint8_t* base, uint32_t matrix) {
  std::array<float, 3> xyz{};
  std::array<uint32_t, 3> bits{};
  if (matrix >= 0x10000 &&
      skate3::native_scene::GuestTryCopy(bits.data(), base + matrix + 48, sizeof(bits))) {
    for (size_t i = 0; i < 3; ++i) {
      const uint32_t v = __builtin_bswap32(bits[i]);
      std::memcpy(&xyz[i], &v, 4);
    }
  }
  return xyz;
}

}  // namespace

void skate3::nsv_menu::Install(const std::filesystem::path& app_root) {
  spawns.clear();
  package_skaters.clear();
  {
    std::ifstream list(app_root / "mods" / "skate2" / "extra_skaters.txt");
    std::string entry;
    while (std::getline(list, entry)) {
      if (entry.empty() || entry[0] == '#') continue;
      package_skaters.insert(std::strtoull(entry.c_str(), nullptr, 16));
    }
    REXLOG_INFO("nsv-menu: {} playable characters listed by the package", package_skaters.size());
  }
  ped_tints.clear();
  {
    std::ifstream list(app_root / "mods" / "skate2" / "ped_tints.txt");
    std::string line;
    while (std::getline(list, line)) {
      if (line.empty() || line[0] == '#') continue;
      std::istringstream fields(line.substr(0, line.find('#')));
      std::string id;
      std::array<float, 8> rgba{};
      bool complete = static_cast<bool>(fields >> id);
      for (float& v : rgba) complete = complete && static_cast<bool>(fields >> v);
      if (complete) ped_tints[std::strtoull(id.c_str(), nullptr, 16)] = rgba;
    }
    REXLOG_INFO("nsv-menu: {} ped clothing tints listed by the package", ped_tints.size());
  }
  const auto path = app_root / "mods" / "skate2" / "nsv_spawns.txt";
  std::ifstream in(path);
  if (!in) {
    REXLOG_INFO("nsv-menu: no spawn table at {}; run tools/build_nsv_dlc.py", path.string());
    return;
  }
  std::string line;
  while (std::getline(in, line)) {
    const auto hash = line.find('#');
    std::istringstream fields(line.substr(0, hash));
    Spawn spawn;
    if (!(fields >> spawn.locator)) continue;
    bool complete = true;
    for (float& value : spawn.transform) complete = complete && static_cast<bool>(fields >> value);
    if (!complete) {
      REXLOG_WARN("nsv-menu: skipping malformed spawn line '{}'", line);
      continue;
    }
    std::string option;
    while (fields >> option) {
      if (option.starts_with("stream=") && option.size() > 7) spawn.stream = option.substr(7);
    }
    if (hash != std::string::npos) {
      spawn.title = line.substr(hash + 1);
      spawn.title.erase(0, spawn.title.find_first_not_of(' '));
    }
    if (spawn.title.empty()) spawn.title = spawn.locator;
    spawns.push_back(std::move(spawn));
  }
  REXLOG_INFO("nsv-menu: {} New San Van spawns from {}", spawns.size(), path.string());
}

namespace {
// h64(model) of tools/build_nsv_dlc.py EXTRA_SKATERS (tools/test_extra_skaters.py checks they match).
constexpr std::array<uint64_t, 6> kExtraSkaters{
    0x1DBB21454C94A9C5ull,  // marc_johnson
    0x576CBB5FB2964406ull,  // jake_brown
    0x9B2C188B0F9C4913ull,  // alex_chalmers
    0x0376A7B6E3AADC5Cull,  // big_black
    0xD7AFD22C72BC07B0ull,  // sammy
    0xE7B8ADCF0A6FAFEBull,  // mike_prop
};

bool PassExtraSkater(PPCContext& ctx, uint64_t key) {
  if (ctx.r3.u32 != 0 || !REXCVAR_GET(skate3_extra_skaters) ||
      (std::find(kExtraSkaters.begin(), kExtraSkaters.end(), key) == kExtraSkaters.end() &&
       !package_skaters.contains(key)))
    return false;
  ctx.r3.u64 = 1;
  return true;
}
}  // namespace

bool skate3::nsv_menu::PedTint(uint64_t diffuse_texture, float red[4], float blue[4]) {
  if (!REXCVAR_GET(skate3_extra_skaters)) return false;
  const auto it = ped_tints.find(diffuse_texture);
  if (it == ped_tints.end()) return false;
  std::memcpy(red, it->second.data(), 4 * sizeof(float));
  std::memcpy(blue, it->second.data() + 4, 4 * sizeof(float));
  return true;
}

// Character select filters (see the top of this file): r3 = the characters_marquee key.
extern "C" REX_FUNC(sub_8264D4C8) {
  const uint64_t key = ctx.r3.u64;
  __imp__sub_8264D4C8(ctx, base);
  PassExtraSkater(ctx, key);
}

extern "C" REX_FUNC(sub_8264D6C8) {
  const uint64_t key = ctx.r3.u64;
  __imp__sub_8264D6C8(ctx, base);
  PassExtraSkater(ctx, key);
}

extern "C" REX_FUNC(sub_828646E0) {
  uint64_t world = 0;
  const bool have_world = U64(base, ctx.r4.u32, world);
  const std::string locator = CStr(base, ctx.r5.u32);
  const auto xyz = Position(base, ctx.r6.u32);
  static std::atomic<uint32_t> logged{0};
  if (have_world && world == kNewSanVanWorld && REXCVAR_GET(skate3_nsv_menu)) {
    auto it = std::find_if(spawns.begin(), spawns.end(),
                           [&](const Spawn& s) { return s.locator == locator; });
    if (it == spawns.end()) {
      if (spawns.empty()) {
        REXLOG_ERROR("nsv-menu: no New San Van spawn table; run tools/build_nsv_dlc.py");
        return;  // The retail call would load the package's stream-less world.
      }
      REXLOG_WARN("nsv-menu: locator '{}' not in the spawn table; using '{}'", locator,
                  spawns.front().title);
      it = spawns.begin();
    }
    uint64_t key = 0;
    if (!skate3::world_loading::ArmMenuSpawn(base, it->title, it->stream, key)) return;
    // Key and matrix in an aligned scratch frame below the stack pointer; the
    // callee's frames grow below it (the matrix is read with lvx128).
    auto call = ctx;
    const uint32_t frame = (ctx.r1.u32 - 256) & ~15u;
    const uint64_t key_be = __builtin_bswap64(key);
    std::memcpy(base + frame + 80, &key_be, 8);
    for (size_t i = 0; i < it->transform.size(); ++i) {
      uint32_t bits;
      std::memcpy(&bits, &it->transform[i], 4);
      bits = __builtin_bswap32(bits);
      std::memcpy(base + frame + 96 + i * 4, &bits, 4);
    }
    call.r1.u64 = frame;
    call.r4.u64 = frame + 80;
    call.r6.u64 = frame + 96;
    REXLOG_INFO("nsv-menu: Locations entry locator='{}' -> '{}' stream={} ({:.3f},{:.3f},{:.3f}) "
                "key={:016X}",
                locator, it->title, it->stream, it->transform[12], it->transform[13],
                it->transform[14], key);
    __imp__sub_828646E0(call, base);
    return;
  }
  if (logged.fetch_add(1) < 64) {
    uint64_t loaded = 0, target = 0;
    U64(base, kWorldState + 40, loaded);
    U64(base, kWorldState + 48, target);
    REXLOG_INFO("nsv-menu: retail location teleport world={:016X} locator='{}' "
                "pos=({:.3f},{:.3f},{:.3f}) +40={:016X} +48={:016X} caller={:08X}",
                world, locator, xyz[0], xyz[1], xyz[2], loaded, target, uint32_t(ctx.lr));
  }
  // The goals package's teleports (round 393). Their exits' matrices come with goals.txt (place=).
  // (a) An exit on another Skate 2 stream (the Training Facility pair: Skate 2 loads its separate world
  // 'trainingfacility' there): the same world change as a Locations-menu pick of that stream (ArmMenuSpawn: the
  // stream armed, Downtown's template, a full reload, the career autosave held), placed at the exit's matrix;
  // the teleport challenge's matrix (r6, copied into the reload message by sub_825582D0) is replaced.
  // (b) An exit on this stream: the game's own locator lookup places the skater (r6); where it lands more than
  // 5 m from the package's matrix (a lookup that found nothing), the package's matrix is used instead.
  std::string teleport, exit_stream;
  std::array<float, 16> place{};
  const int package_exit =
      have_world ? skate3::world_loading::PackageTeleportExit(locator, teleport, exit_stream, place) : 0;
  const auto with_matrix = [&](auto& call, uint64_t key) {
    // Key and matrix in an aligned scratch frame below the stack pointer, as the Locations pick above.
    const uint32_t frame = (ctx.r1.u32 - 256) & ~15u;
    const uint64_t key_be = __builtin_bswap64(key);
    std::memcpy(base + frame + 80, &key_be, 8);
    for (size_t i = 0; i < place.size(); ++i) {
      uint32_t bits;
      std::memcpy(&bits, &place[i], 4);
      bits = __builtin_bswap32(bits);
      std::memcpy(base + frame + 96 + i * 4, &bits, 4);
    }
    call.r1.u64 = frame;
    call.r4.u64 = frame + 80;
    call.r6.u64 = frame + 96;
  };
  if (package_exit == 2) {
    uint64_t key = 0;
    if (!skate3::world_loading::ArmMenuSpawn(base, teleport, exit_stream, key)) {
      REXLOG_WARN("nsv-menu: teleport {} to '{}' on stream {} declined; the skater stays", teleport, locator,
                  exit_stream);
      return;
    }
    auto call = ctx;
    with_matrix(call, key);
    REXLOG_INFO("nsv-menu: teleport {} to '{}' on stream {} ({:.3f},{:.3f},{:.3f}) key={:016X}: a world change",
                teleport, locator, exit_stream, place[12], place[13], place[14], key);
    __imp__sub_828646E0(call, base);
    return;
  }
  // (c) A Challenge Map start of a goal on another Skate 2 map (round 396: every map's goals are listed): the same
  // world change into the goal's stream, placed at its start locator (goals.txt place=). TeleportAndStartChallenge
  // marks the start before this call; the game starts the goal once the world has loaded, as for a goal in
  // another Skate 3 district.
  std::string goal, goal_stream;
  if (have_world && skate3::world_loading::PackageGoalStartElsewhere(locator, goal, goal_stream, place)) {
    uint64_t key = 0;
    if (!skate3::world_loading::ArmMenuSpawn(base, goal, goal_stream, key)) {
      REXLOG_WARN("nsv-menu: start of {} at '{}' on stream {} declined; the skater stays", goal, locator,
                  goal_stream);
      return;
    }
    auto call = ctx;
    with_matrix(call, key);
    REXLOG_INFO("nsv-menu: Challenge Map start of {} at '{}' on stream {} ({:.3f},{:.3f},{:.3f}) key={:016X}: a "
                "world change",
                goal, locator, goal_stream, place[12], place[13], place[14], key);
    __imp__sub_828646E0(call, base);
    return;
  }
  uint64_t use = world;
  if (have_world) {
    use = skate3::world_loading::BeforeRetailTeleport(base, world, locator);
    if (use != world) {
      const uint64_t be = __builtin_bswap64(use);
      std::memcpy(base + ctx.r4.u32, &be, 8);  // the destination key the retail teleport compares with +40
    }
  }
  if (package_exit == 1) {
    const float dx = xyz[0] - place[12], dy = xyz[1] - place[13], dz = xyz[2] - place[14];
    if (dx * dx + dy * dy + dz * dz > 25.f) {
      REXLOG_WARN("nsv-menu: teleport {} exit '{}': the game's locator lookup gave ({:.3f},{:.3f},{:.3f}); "
                  "placing at the package's ({:.3f},{:.3f},{:.3f})",
                  teleport, locator, xyz[0], xyz[1], xyz[2], place[12], place[13], place[14]);
      auto call = ctx;
      with_matrix(call, use);
      __imp__sub_828646E0(call, base);
      return;
    }
  }
  __imp__sub_828646E0(ctx, base);
}
