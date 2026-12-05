#include "../src/skate3_stream_heap.h"
#include <cassert>
#include <iostream>

template <typename Rule>
void CheckRule(Rule rule, const std::array<uint32_t, 5>& original, uint32_t expanded) {
  auto row = original;
  assert(!rule(false, row) && row == original);
  assert(rule(true, row) && row[4] == expanded);
  for (unsigned i = 0; i < 4; ++i) assert(row[i] == original[i]);
  assert(!rule(true, row)); // No repeated growth.
  for (unsigned i = 0; i < 5; ++i) {
    row = original;
    row[i] ^= 1; // Unknown build, heap, allocator type, parent or size.
    const auto changed = row;
    assert(!rule(true, row) && row == changed);
  }
}

int main() {
  using namespace skate3::world_loading;
  const std::array<uint32_t, 5> streamer{0x82175E68, 16, 0, 1, 39 * 1024 * 1024};
  const std::array<uint32_t, 5> audio{0x82175EBC, 0x17, 0, 1, 30 * 1024 * 1024};
  CheckRule(ExpandStreamerHeapConfig, streamer, 64 * 1024 * 1024);
  CheckRule(ExpandAudioHeapConfig, audio, 34 * 1024 * 1024);
  const std::array<uint32_t, 5> system{0x82175E5C, 15, 0, 1, 10 * 1024 * 1024};
  CheckRule(ExpandSystemHeapConfig, system, 16 * 1024 * 1024);
  const std::array<uint32_t, 5> living_world{0x82175E98, 0x14, 0, 1, 5 * 1024 * 1024};
  CheckRule(ExpandLivingWorldHeapConfig, living_world, 8 * 1024 * 1024);
  // RenderHeap (0x16) has LWHeap's size but is not LWHeap.
  const std::array<uint32_t, 5> render{0x82175EB0, 0x16, 0, 1, 5 * 1024 * 1024};
  // Each rule accepts only its own row.
  auto row = audio;
  assert(!ExpandStreamerHeapConfig(true, row) && row == audio);
  assert(!ExpandSystemHeapConfig(true, row) && row == audio);
  assert(!ExpandLivingWorldHeapConfig(true, row) && row == audio);
  row = streamer;
  assert(!ExpandAudioHeapConfig(true, row) && row == streamer);
  assert(!ExpandSystemHeapConfig(true, row) && row == streamer);
  assert(!ExpandLivingWorldHeapConfig(true, row) && row == streamer);
  row = system;
  assert(!ExpandStreamerHeapConfig(true, row) && row == system);
  assert(!ExpandAudioHeapConfig(true, row) && row == system);
  assert(!ExpandLivingWorldHeapConfig(true, row) && row == system);
  row = render;
  assert(!ExpandLivingWorldHeapConfig(true, row) && row == render);
  row = living_world;
  assert(!ExpandSystemHeapConfig(true, row) && row == living_world);
  // FullHandFace presentation stores: each sized for 8, only from its retail count, only when enabled.
  assert(FullHandFaceStoreCount(true, 0x821A9F50, 3) == 8);
  assert(FullHandFaceStoreCount(true, 0x821A9F74, 8) == 18);
  assert(FullHandFaceStoreCount(true, 0x821A9FA4, 11) == 26);
  assert(FullHandFaceStoreCount(false, 0x821A9F50, 3) == 3);
  assert(FullHandFaceStoreCount(true, 0x821A9F50, 8) == 8);    // Already grown or another build: unchanged.
  assert(FullHandFaceStoreCount(true, 0x821A9F74, 3) == 3);
  assert(FullHandFaceStoreCount(true, 0x821A9EEC, 31) == 31);  // PresPedestrian: not ours.
  // The render object grows to the same count, only from Skate 3's 3.
  assert(FullHandFaceRenderCount(true, 3) == 8 && FullHandFaceRenderCount(false, 3) == 3);
  assert(FullHandFaceRenderCount(true, 24) == 24 && FullHandFaceRenderCount(true, 8) == 8);
  std::cout << "Streaming, audio, system and living-world heap config scope and repeat guards passed; "
               "FullHandFace stores sized for 8.\n";
}
