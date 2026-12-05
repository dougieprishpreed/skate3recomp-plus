#pragma once
#include <array>
#include <cstdint>

namespace skate3::world_loading {
// Startup experiment: original allocator still owns, allocates and frees the
// backing region. Never enlarge the size field of an already-created heap.
inline bool ExpandStreamerHeapConfig(bool enabled, std::array<uint32_t, 5>& row) {
  constexpr std::array<uint32_t, 5> original{
      0x82175E68, 16, 0, 1, 39 * 1024 * 1024};
  if (!enabled || row != original) return false;
  row[4] = 64 * 1024 * 1024;
  return true;
}
// Same startup rule for AudioHeap (allocator 0x17, memory category 14
// "Audio"). Run142 entered New San Van with 29.6 of 30 MiB in use and then
// failed audio-voice allocations; the pool routes have no separate budget.
inline bool ExpandAudioHeapConfig(bool enabled, std::array<uint32_t, 5>& row) {
  constexpr std::array<uint32_t, 5> original{
      0x82175EBC, 0x17, 0, 1, 30 * 1024 * 1024};
  if (!enabled || row != original) return false;
  row[4] = 34 * 1024 * 1024;
  return true;
}
// Same startup rule for SystemHeap (allocator 15; memory categories such as ChallengeStatic). Log 453: New
// San Van sits at 8.8-9.0 of 10 MiB at every goal start (no growth from goal to goal); Slappy's Deathrace's
// AI route (ch_race_dwtn_18, 470 KB, one RW arena section) found no 481 KB block in the ~1 MiB left, the arena
// loader copied the route into the null section and the game crashed (twice, logs 452 and 453). Skate 2's
// race and contest routes reach 478 KB (Skate 3's own at most 331 KB). 16 MiB keeps about 7 MiB free.
inline bool ExpandSystemHeapConfig(bool enabled, std::array<uint32_t, 5>& row) {
  constexpr std::array<uint32_t, 5> original{
      0x82175E5C, 15, 0, 1, 10 * 1024 * 1024};
  if (!enabled || row != original) return false;
  row[4] = 16 * 1024 * 1024;
  return true;
}
// Same startup rule for LWHeap (allocator 0x14: the main memory of the CharLW, CharVehicle and LivingWorld
// categories, i.e. pedestrians, traffic and goal givers). Log 493: New San Van keeps it at 4.05-4.97 of 5 MiB by
// area (not a leak: it falls again elsewhere); a traffic car's model arena then got no 10 KB block (4 failures in
// 3 ms on the file thread) and the game thread crashed looking for its wheel bone 'LeftFront_wheel'
// (sub_82C37018 read the bone-name table at 0x0C000000). 8 MiB keeps about 3 MiB free.
inline bool ExpandLivingWorldHeapConfig(bool enabled, std::array<uint32_t, 5>& row) {
  constexpr std::array<uint32_t, 5> original{
      0x82175E98, 0x14, 0, 1, 5 * 1024 * 1024};
  if (!enabled || row != original) return false;
  row[4] = 8 * 1024 * 1024;
  return true;
}
// Living-world presentation stores. sub_827B8238 builds them once through sub_82970810 (store, element size,
// count, memory category, name). A face-animated character (the pros, every goal giver) is presented from the
// PresFullHandFacePedestrian stores (sub_827BB978, store 6): 3 presentations; matrices 8 = 2 reserved at
// init (sub_827B96A0) + 2 per presentation; SQTs 11 = 2 + 3 per presentation. Log 458: New San Van's goal
// givers stand 4 together (Busenitz's FTL with the 3 Urban Downhill Freeways, Atiba with Terry Kennedy and
// both Dyrdeks); the 4th got no presentation (invisible) until another giver despawned and freed one (Atiba's
// started 21 ms after Dyrdek's despawn). The giver spawner holds 8 (sub_82554B38), so the stores hold 8.
// Returns the count to build with; any other store, count or name keeps its own.
// The presentations are drawn through one render object per family, created just before the stores
// (sub_827BA570 -> the renderer's factory, [[0x83083C38] + 0x3CFC4] vtable slot 0, returning to 0x827BA6FC,
// count 3; the vehicles' twin in sub_827BA970 has 24, the PresVehicle count). Its buffers hold that many
// characters' data: log 459 (first build sizing only the stores) crashed as Busenitz, the 4th, was drawn
// (sub_827BD258 -> sub_828D1890 found float data where the object's buffer pointers live). So the stores
// grow only when the render object grew with them (FullHandFaceRenderCount).
constexpr uint32_t kFullHandFacePresentations = 8;
inline uint32_t FullHandFaceRenderCount(bool enabled, uint32_t count) {
  return enabled && count == 3 ? kFullHandFacePresentations : count;
}
inline uint32_t FullHandFaceStoreCount(bool enabled, uint32_t name, uint32_t count) {
  constexpr uint32_t kPresentations = kFullHandFacePresentations;
  if (!enabled) return count;
  if (name == 0x821A9F50 && count == 3) return kPresentations;          // PresFullHandFacePedestrian MemStore
  if (name == 0x821A9F74 && count == 8) return 2 + 2 * kPresentations;  // ... Matrices MemStore
  if (name == 0x821A9FA4 && count == 11) return 2 + 3 * kPresentations; // ... SQTs MemStore
  return count;
}
}  // namespace skate3::world_loading
