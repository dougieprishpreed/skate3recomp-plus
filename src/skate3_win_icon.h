#pragma once

#include <filesystem>

namespace skate3 {

// Windows only (no-op elsewhere). Prefer the executable's embedded MAINICON
// for the window/taskbar/Alt-Tab icon; Explorer reads that same resource.
// Builds without an embedded icon fall back to the 64x64 title tile PNG in the
// user's own game/nxeart, applied through WM_SETICON on a background thread.
// Never modifies the executable, writes icon resources or starts a helper
// process (upstream #209: self-patching tripped antivirus heuristics);
// failures only log (the icon stays default).
void ApplyGameIconFromGameData(const std::filesystem::path& game_data_root,
                               void* native_window_handle);

}  // namespace skate3
