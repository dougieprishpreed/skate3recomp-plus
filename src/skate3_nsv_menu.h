#pragma once

#include <cstdint>
#include <filesystem>

// New San Vanelona entries in the pause-menu Locations list (see
// skate3_nsv_menu.cpp and tools/build_nsv_dlc.py).
namespace skate3::nsv_menu {

// Reads <app_root>/mods/skate2/nsv_spawns.txt; call before guest execution.
void Install(const std::filesystem::path& app_root);

// Clothing tints for the playable peds (round 383c): the red-mask and blue-mask colours
// (livingworld_models Colors1/Colors2) listed for a diffuse texture id in mods/skate2/ped_tints.txt
// (tools/build_nsv_dlc.py), read at Install. False when the texture is not a packaged ped's or the
// extra skaters are off.
bool PedTint(uint64_t diffuse_texture, float red[4], float blue[4]);

}  // namespace skate3::nsv_menu
