#pragma once

#include <cstdint>

// Diagnostics: hardware write watch on guest words (x64 debug registers, every
// thread), switch skate3_debug_ice_write_watch. Windows only; a no-op elsewhere.
namespace skate3::write_watch {
// Starts the watcher thread (idle while the switch is off). From OnPostSetup.
void Start();

// Watches one more guest word (DR0) while skate3_debug_cutscene_proj_watch is on, replacing the previous
// request: every write is logged like the animation runtime watch, labelled with `label` (a string literal).
void WatchGuestWord(uint32_t address, const char* label);

// Watches up to two guest words (DR0, and DR1 when `second` is not 0) for a diagnostic its caller gates on its own
// switch, replacing the previous request: every write is logged with `label` (a string literal), the writer and the
// guest caller chain. The watcher picks the request up at once.
void WatchGuestWords(uint32_t first, uint32_t second, const char* label);

// Crash report (round 380): an unhandled-exception filter that, before Windows writes its minidump (which holds no
// guest memory), writes logs/crash_guest_<tick>.txt next to the executable: the fault, the host registers, the
// crashing guest thread's registers and call chain (back chain from r1, saved lr at caller sp - 8), and the guest
// memory around the fault and around every register that points into guest memory. No cost until a crash.
void InstallCrashReport();
}  // namespace skate3::write_watch
