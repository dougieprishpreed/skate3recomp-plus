// Hardware write watch on guest words (skate3_write_watch.h).
//
// Log 398: starting the race Cougar Mtn. Massacre crashed on the render thread
// in the animation runtime: sub_828F4D10 calls slot 11 of the object at
// [0x830840F4] (the ICELITE input handler, created once at boot by
// sub_82829188, vtable 0x82306F68) and the slot held 0x3CA3D70A = 0.02f: the
// object's first word had been overwritten with a pointer into float data
// (or freed and reused). The minidump has no guest memory, so the writer is
// unknown. With skate3_debug_ice_write_watch on, a watcher thread arms x64
// debug registers on every thread (DR0 = the guest pointer, DR1 = the
// object's vtable word, write, 4 bytes) and a vectored handler records every
// write: host code address (skate3.exe offset, for llvm-symbolizer against the
// build's PDB), the guest thread's lr, r1 and back chain, the new value. The
// watcher logs the hits. Nothing runs on the guest's side until a write hits.
#include "skate3_write_watch.h"

#include <rex/cvar.h>
#include <rex/logging.h>

REXCVAR_DEFINE_BOOL(skate3_debug_ice_write_watch, false, "Skate 3",
                    "Diagnostics (log 398 crash starting Cougar Mtn. Massacre): hardware write breakpoints on "
                    "the animation runtime's main object (guest pointer 0x830840F4 and the object's vtable "
                    "word) on every thread; each write is logged with the writing code (skate3.exe offset), "
                    "the guest caller chain and the new value. No cost until a write hits. Windows only")
    .lifecycle(rex::cvar::Lifecycle::kHotReload);

REXCVAR_DEFINE_BOOL(skate3_debug_cutscene_proj_watch, false, "Skate 3",
                    "Diagnostics (log 405, Appleyard's intro opening on a 0.36 degree field of view): at each "
                    "cutscene start (goals log) a hardware write breakpoint on the main camera's projection m11; "
                    "the code that writes it is logged with the guest caller chain and the new value (32 writes "
                    "per cutscene). Windows only")
    .lifecycle(rex::cvar::Lifecycle::kHotReload);

#if defined(_WIN32)
#ifndef NOMINMAX
#define NOMINMAX
#endif
#ifndef WIN32_LEAN_AND_MEAN
#define WIN32_LEAN_AND_MEAN
#endif
#include <windows.h>
#include <tlhelp32.h>

#include <rex/system/kernel_state.h>
#include <rex/system/thread_state.h>

#include <algorithm>
#include <atomic>
#include <cstdint>
#include <cstdio>
#include <cstring>
#include <string>
#include <thread>
#include <unordered_map>
#include <vector>
#endif

namespace skate3::write_watch {
#if defined(_WIN32)
namespace {
constexpr uint32_t kIceGlobal = 0x830840F4u;  // ICELITE input handler (sub_82829188 creates it)
constexpr uint32_t kIceVtable = 0x82306F68u;
constexpr int kMaxHits = 32;
constexpr int kCallers = 8;

struct Hit {
  std::atomic<uint32_t> ready{0};
  uint32_t slot = 0;  // 0 = the pointer, 1 = the object's vtable word
  uint32_t tid = 0;
  uint64_t rip = 0;
  uint32_t value = 0;
  uint32_t guest_lr = 0, guest_r1 = 0;
  uint32_t callers[kCallers] = {};
};
Hit g_hits[kMaxHits];
std::atomic<uint32_t> g_hit_count{0};
uint8_t* g_base = nullptr;          // guest membase, set before any thread is armed
uint64_t g_host[2] = {};            // DR0, DR1
uint32_t g_guest[2] = {};
DWORD g_watcher_tid = 0;
// WatchGuestWord: the requested word and its label (taken by the watcher thread).
std::atomic<uint32_t> g_request{0};
std::atomic<uint32_t> g_request_second{0};    // WatchGuestWords: DR1's word (0 = DR0 alone)
std::atomic<bool> g_requested{false};         // a caller-gated WatchGuestWords request was made
std::atomic<const char*> g_request_label{nullptr};
const char* g_label = nullptr;
HANDLE g_wake = nullptr;                      // set by a request: the watcher arms at once

uint32_t ReadGuest(uint32_t address) {
  if (!g_base || address < 0x10000 || address > 0xFFFFFFFCu) return 0;
  uint32_t value = 0;
  std::memcpy(&value, g_base + address, sizeof(value));
  return _byteswap_ulong(value);
}

// Runs on the writing thread right after the write (data breakpoints trap
// after the instruction): no locks, no allocation.
LONG CALLBACK OnException(PEXCEPTION_POINTERS info) {
  if (info->ExceptionRecord->ExceptionCode != EXCEPTION_SINGLE_STEP) return EXCEPTION_CONTINUE_SEARCH;
  CONTEXT* c = info->ContextRecord;
  const uint64_t dr6 = c->Dr6;
  if (!(dr6 & 0x3)) return EXCEPTION_CONTINUE_SEARCH;
  c->Dr6 = 0;
  const uint32_t index = g_hit_count.fetch_add(1, std::memory_order_relaxed);
  if (index >= kMaxHits) {
    // Past the record: this thread stops trapping (a hot writer would pay an exception per write); a new
    // request re-arms every thread.
    c->Dr7 &= ~0x00FF000Full;
    return EXCEPTION_CONTINUE_EXECUTION;
  }
  Hit& hit = g_hits[index];
  hit.slot = (dr6 & 1) ? 0 : 1;
  hit.tid = GetCurrentThreadId();
  hit.rip = c->Rip;
  hit.value = ReadGuest(g_guest[hit.slot]);
  if (auto* state = rex::runtime::ThreadState::Get()) {
    if (const auto* guest = state->context()) {
      hit.guest_lr = uint32_t(guest->lr);
      hit.guest_r1 = guest->r1.u32;
      // Back chain: 0(r1) -> the caller's frame, its saved LR at -8. Guest
      // stack frames are small; a step outside 64 KB ends the walk.
      uint32_t frame = hit.guest_r1;
      for (int i = 0; i < kCallers; ++i) {
        const uint32_t next = ReadGuest(frame);
        if (next <= frame || next - frame > 0x10000) break;
        hit.callers[i] = ReadGuest(next - 8);
        frame = next;
      }
    }
  }
  hit.ready.store(1, std::memory_order_release);
  return EXCEPTION_CONTINUE_EXECUTION;
}

// Suspends the thread only around Get/SetThreadContext (no allocation while
// it is suspended: it may hold the heap lock).
bool ArmThread(DWORD tid) {
  HANDLE thread = OpenThread(THREAD_SUSPEND_RESUME | THREAD_GET_CONTEXT | THREAD_SET_CONTEXT, FALSE, tid);
  if (!thread) return false;
  bool ok = false;
  if (SuspendThread(thread) != DWORD(-1)) {
    CONTEXT c{};
    c.ContextFlags = CONTEXT_DEBUG_REGISTERS;
    if (GetThreadContext(thread, &c)) {
      c.Dr0 = g_host[0];
      c.Dr1 = g_host[1];
      uint64_t dr7 = c.Dr7 & ~0x00FF000Full;     // DR0/DR1 enable, kind and length bits
      dr7 |= 0x1 | (0x1ull << 16) | (0x3ull << 18);   // DR0: local, on write, 4 bytes
      if (g_host[1]) dr7 |= 0x4 | (0x1ull << 20) | (0x3ull << 22);  // DR1 likewise
      c.Dr7 = dr7;
      ok = SetThreadContext(thread, &c) != 0;
    }
    ResumeThread(thread);
  }
  CloseHandle(thread);
  return ok;
}

void Run() {
  SetThreadDescription(GetCurrentThread(), L"Write watch");
  g_watcher_tid = GetCurrentThreadId();
  const uint64_t module = reinterpret_cast<uint64_t>(GetModuleHandleW(nullptr));
  std::unordered_map<DWORD, uint32_t> armed;  // thread -> generation armed
  uint32_t generation = 0, object = 0, logged = 0;
  bool handler = false, vtable_reported = false;
  for (;;) {
    if (g_request.load(std::memory_order_relaxed)) Sleep(50);
    else if (g_wake) WaitForSingleObject(g_wake, 500);
    else Sleep(500);
    const bool ice = REXCVAR_GET(skate3_debug_ice_write_watch);
    const bool proj = REXCVAR_GET(skate3_debug_cutscene_proj_watch);
    const bool requested = g_requested.load(std::memory_order_relaxed);
    if (!ice && !proj && !requested) continue;
    if (!g_base) {
      auto* state = rex::system::kernel_state();
      if (!state || !state->memory()) continue;
      g_base = state->memory()->virtual_membase();
    }
    if (!handler) {
      handler = AddVectoredExceptionHandler(1, OnException) != nullptr;
      if (!handler) continue;
    }
    // A requested word (cutscene projection, save table) takes DR0 (and DR1 for a second word); the hit log
    // restarts with it. The request functions check their own switches.
    if (const uint32_t request = g_request.exchange(0, std::memory_order_acq_rel); request >= 0x10000) {
      const uint32_t second = g_request_second.exchange(0, std::memory_order_acq_rel);
      g_label = g_request_label.load(std::memory_order_relaxed);
      g_guest[0] = request;
      g_guest[1] = second >= 0x10000 ? second : 0;
      g_host[0] = reinterpret_cast<uint64_t>(g_base + request);
      g_host[1] = g_guest[1] ? reinterpret_cast<uint64_t>(g_base + g_guest[1]) : 0;
      object = request;
      for (Hit& hit : g_hits) hit.ready.store(0, std::memory_order_relaxed);
      g_hit_count.store(0, std::memory_order_relaxed);
      logged = 0;
      ++generation;
      vtable_reported = true;
      if (g_guest[1])
        REXLOG_INFO("write-watch: watching {} at {:08X} and {:08X}", g_label ? g_label : "guest words", request,
                    g_guest[1]);
      else
        REXLOG_INFO("write-watch: watching {} at {:08X}", g_label ? g_label : "guest word", request);
    }
    const uint32_t current = ice && !g_label ? ReadGuest(kIceGlobal) : 0;
    if (current >= 0x10000 && current != object && ReadGuest(current) == kIceVtable) {
      object = current;
      g_guest[0] = kIceGlobal;
      g_guest[1] = object;
      g_host[0] = reinterpret_cast<uint64_t>(g_base + kIceGlobal);
      g_host[1] = reinterpret_cast<uint64_t>(g_base + object);
      ++generation;
      vtable_reported = false;
      REXLOG_INFO("write-watch: watching the animation runtime object {:08X} (pointer at {:08X}, vtable {:08X})",
                  object, kIceGlobal, kIceVtable);
    }
    if (!object) continue;
    if (!vtable_reported && ReadGuest(object) != kIceVtable) {
      vtable_reported = true;
      std::string words;
      for (uint32_t i = 0; i < 8; ++i) words += fmt::format(" {:08X}", ReadGuest(object + i * 4));
      REXLOG_WARN("write-watch: animation runtime object {:08X} no longer starts with its vtable (pointer now "
                  "{:08X}); words{}", object, ReadGuest(kIceGlobal), words);
    }
    std::vector<DWORD> threads;
    HANDLE snapshot = CreateToolhelp32Snapshot(TH32CS_SNAPTHREAD, 0);
    if (snapshot != INVALID_HANDLE_VALUE) {
      THREADENTRY32 entry{};
      entry.dwSize = sizeof(entry);
      for (BOOL ok = Thread32First(snapshot, &entry); ok; ok = Thread32Next(snapshot, &entry)) {
        if (entry.th32OwnerProcessID == GetCurrentProcessId() && entry.th32ThreadID != g_watcher_tid)
          threads.push_back(entry.th32ThreadID);
      }
      CloseHandle(snapshot);
    }
    uint32_t newly = 0;
    for (const DWORD tid : threads) {
      auto it = armed.find(tid);
      if (it != armed.end() && it->second == generation) continue;
      if (ArmThread(tid)) ++newly;
      armed[tid] = generation;
    }
    if (newly && generation == 1 && armed.size() == newly)
      REXLOG_INFO("write-watch: {} threads armed", newly);
    const uint32_t count = std::min<uint32_t>(g_hit_count.load(std::memory_order_relaxed), kMaxHits);
    for (; logged < count; ++logged) {
      const Hit& hit = g_hits[logged];
      if (!hit.ready.load(std::memory_order_acquire)) break;
      std::string callers;
      for (const uint32_t caller : hit.callers) {
        if (!caller) break;
        callers += fmt::format(" {:08X}", caller);
      }
      const bool own = hit.rip >= module && hit.rip - module < 0x10000000ull;
      REXLOG_WARN("write-watch: {} at {:08X} written by {}{:X} on thread {} (now {:08X}); guest lr {:08X} r1 {:08X} "
                  "callers{}",
                  g_label ? g_label : hit.slot == 0 ? "animation runtime pointer" : "animation runtime vtable word",
                  g_guest[hit.slot],
                  own ? "skate3.exe+" : "host ", own ? hit.rip - module : hit.rip, hit.tid, hit.value,
                  hit.guest_lr, hit.guest_r1, callers.empty() ? " (none)" : callers);
    }
    if (g_hit_count.load(std::memory_order_relaxed) > kMaxHits && logged == kMaxHits) {
      static bool once = false;
      if (!once) REXLOG_WARN("write-watch: more than {} writes; later ones not recorded", kMaxHits);
      once = true;
    }
  }
}
}  // namespace

void Start() {
  static std::atomic<bool> started{false};
  if (started.exchange(true)) return;
  g_wake = CreateEventW(nullptr, FALSE, FALSE, nullptr);
  std::thread(Run).detach();
}

void WatchGuestWord(uint32_t address, const char* label) {
  if (!REXCVAR_GET(skate3_debug_cutscene_proj_watch)) return;
  g_request_label.store(label, std::memory_order_relaxed);
  g_request_second.store(0, std::memory_order_relaxed);
  g_request.store(address, std::memory_order_release);
  if (g_wake) SetEvent(g_wake);
}

void WatchGuestWords(uint32_t first, uint32_t second, const char* label) {
  g_request_label.store(label, std::memory_order_relaxed);
  g_request_second.store(second, std::memory_order_relaxed);
  g_requested.store(true, std::memory_order_relaxed);
  g_request.store(first, std::memory_order_release);
  if (g_wake) SetEvent(g_wake);
}
namespace {
LPTOP_LEVEL_EXCEPTION_FILTER g_previous_filter = nullptr;
uint8_t* g_crash_base = nullptr;

bool HostReadable(const void* p, size_t n) {
  MEMORY_BASIC_INFORMATION mbi{};
  if (!VirtualQuery(p, &mbi, sizeof(mbi)) || mbi.State != MEM_COMMIT) return false;
  if (mbi.Protect & (PAGE_NOACCESS | PAGE_GUARD)) return false;
  const auto end = reinterpret_cast<uintptr_t>(mbi.BaseAddress) + mbi.RegionSize;
  return reinterpret_cast<uintptr_t>(p) + n <= end;
}

bool GuestWord(uint32_t address, uint32_t& value) {
  const uint8_t* p = g_crash_base + address;
  if (!HostReadable(p, 4)) return false;
  value = (uint32_t(p[0]) << 24) | (uint32_t(p[1]) << 16) | (uint32_t(p[2]) << 8) | p[3];
  return true;
}

bool IsGuest(uint64_t host) {
  const auto b = reinterpret_cast<uint64_t>(g_crash_base);
  return g_crash_base && host >= b && host < b + 0x100000000ull;
}

void DumpGuest(FILE* f, const char* what, uint32_t address, int before, int after) {
  const uint32_t start = (address - uint32_t(before)) & ~15u;
  fprintf(f, "-- %s: guest %08X (%08X..%08X)\n", what, address, start, address + uint32_t(after));
  for (uint32_t line = start; line < address + uint32_t(after); line += 16) {
    const uint8_t* p = g_crash_base + line;
    if (!HostReadable(p, 16)) {
      fprintf(f, "%08X  (unreadable)\n", line);
      continue;
    }
    fprintf(f, "%08X ", line);
    for (int i = 0; i < 16; i += 4) fprintf(f, " %02X%02X%02X%02X", p[i], p[i + 1], p[i + 2], p[i + 3]);
    fprintf(f, "  ");
    for (int i = 0; i < 16; ++i) fputc(p[i] >= 32 && p[i] < 127 ? p[i] : '.', f);
    fputc('\n', f);
  }
}

void WriteCrashReport(EXCEPTION_POINTERS* info) {
  if (!g_crash_base) {
    auto* state = rex::system::kernel_state();
    if (state && state->memory()) g_crash_base = state->memory()->virtual_membase();
  }
  wchar_t exe[MAX_PATH] = {};
  if (!GetModuleFileNameW(nullptr, exe, MAX_PATH)) return;
  std::wstring dir(exe);
  dir.resize(dir.find_last_of(L"\\/") + 1);
  wchar_t name[64];
  swprintf(name, 64, L"logs\\crash_guest_%llu.txt", static_cast<unsigned long long>(GetTickCount64()));
  FILE* f = _wfopen((dir + name).c_str(), L"w");
  if (!f) return;
  const EXCEPTION_RECORD* rec = info->ExceptionRecord;
  const CONTEXT* c = info->ContextRecord;
  const auto exe_base = reinterpret_cast<uint64_t>(GetModuleHandleW(nullptr));
  fprintf(f, "Skate 3 crash report (src/skate3_write_watch.cpp). Code %08lX at host %016llX (skate3.exe image "
             "address %016llX for llvm-symbolizer), thread %lu\n",
          rec->ExceptionCode, reinterpret_cast<unsigned long long>(rec->ExceptionAddress),
          static_cast<unsigned long long>(reinterpret_cast<uint64_t>(rec->ExceptionAddress) - exe_base +
                                          0x140000000ull),
          GetCurrentThreadId());
  uint64_t fault = 0;
  if (rec->ExceptionCode == EXCEPTION_ACCESS_VIOLATION && rec->NumberParameters >= 2) {
    fault = rec->ExceptionInformation[1];
    fprintf(f, "%s of %016llX%s\n", rec->ExceptionInformation[0] == 1 ? "write" : "read",
            static_cast<unsigned long long>(fault), IsGuest(fault) ? " (guest memory)" : "");
  }
  const std::pair<const char*, uint64_t> host[] = {
      {"rax", c->Rax}, {"rbx", c->Rbx}, {"rcx", c->Rcx}, {"rdx", c->Rdx}, {"rsi", c->Rsi}, {"rdi", c->Rdi},
      {"rbp", c->Rbp}, {"rsp", c->Rsp}, {"r8", c->R8},   {"r9", c->R9},   {"r10", c->R10}, {"r11", c->R11},
      {"r12", c->R12}, {"r13", c->R13}, {"r14", c->R14}, {"r15", c->R15}};
  for (const auto& [n, v] : host)
    fprintf(f, "  %-3s %016llX%s\n", n, static_cast<unsigned long long>(v), IsGuest(v) ? "  guest" : "");
  if (!g_crash_base) {
    fclose(f);
    return;
  }
  std::vector<std::pair<std::string, uint32_t>> dumps;
  if (IsGuest(fault))
    dumps.emplace_back("fault address", uint32_t(fault - reinterpret_cast<uint64_t>(g_crash_base)));
  for (const auto& [n, v] : host)
    if (IsGuest(v)) dumps.emplace_back(std::string("host ") + n, uint32_t(v - reinterpret_cast<uint64_t>(g_crash_base)));
  auto* ts = rex::runtime::ThreadState::Get();
  const PPCContext* ctx = ts ? ts->context() : nullptr;
  if (ctx && HostReadable(ctx, sizeof(PPCContext))) {
    const uint32_t r[32] = {ctx->r0.u32,  ctx->r1.u32,  ctx->r2.u32,  ctx->r3.u32,  ctx->r4.u32,  ctx->r5.u32,
                            ctx->r6.u32,  ctx->r7.u32,  ctx->r8.u32,  ctx->r9.u32,  ctx->r10.u32, ctx->r11.u32,
                            ctx->r12.u32, ctx->r13.u32, ctx->r14.u32, ctx->r15.u32, ctx->r16.u32, ctx->r17.u32,
                            ctx->r18.u32, ctx->r19.u32, ctx->r20.u32, ctx->r21.u32, ctx->r22.u32, ctx->r23.u32,
                            ctx->r24.u32, ctx->r25.u32, ctx->r26.u32, ctx->r27.u32, ctx->r28.u32, ctx->r29.u32,
                            ctx->r30.u32, ctx->r31.u32};
    fprintf(f, "guest thread %u: lr %08X ctr %08X\n", rex::runtime::ThreadState::GetThreadID(), uint32_t(ctx->lr),
            ctx->ctr.u32);
    for (int i = 0; i < 32; ++i) {
      const uint32_t v = r[i];
      fprintf(f, "  r%-2d %08X%s", i, v, i % 4 == 3 ? "\n" : "");
      if (i >= 3 && v >= 0x40000000u && v < 0xA0000000u) dumps.emplace_back("guest r" + std::to_string(i), v);
    }
    fprintf(f, "guest call chain (lr, then saved lr per frame from r1's back chain):\n  %08X\n",
            uint32_t(ctx->lr));
    uint32_t sp = ctx->r1.u32;
    for (int frame = 0; frame < 48 && sp >= 0x10000; ++frame) {
      uint32_t caller_sp = 0, saved_lr = 0;
      if (!GuestWord(sp, caller_sp) || caller_sp <= sp || caller_sp - sp > 0x100000) break;
      if (GuestWord(caller_sp - 8, saved_lr)) fprintf(f, "  %08X  (frame sp %08X)\n", saved_lr, caller_sp);
      sp = caller_sp;
    }
  } else {
    fprintf(f, "no guest thread state on this thread\n");
  }
  // Round 458 (log 546: the career photo save's chunk table held a foreign pointer; the report showed the save
  // object but not the table it points to): one level of pointees, the heap pointers (0x40000000..0x7FFFFFFF) in
  // the first 8 words of each object a guest register points to, unless an earlier dump already covers them.
  const size_t direct = dumps.size();
  for (size_t i = 0; i < direct; ++i) {
    if (dumps[i].first.rfind("guest r", 0) != 0) continue;
    for (uint32_t off = 0; off < 32; off += 4) {
      uint32_t word = 0;
      if (!GuestWord(dumps[i].second + off, word) || word < 0x40000000u || word >= 0x80000000u) continue;
      bool covered = false;
      for (const auto& d : dumps) covered |= word + 64 >= d.second && word < d.second + 192;
      if (!covered) dumps.emplace_back(dumps[i].first + fmt::format(" +{:X} ->", off), word);
    }
  }
  for (size_t i = 0; i < dumps.size() && i < 96; ++i)
    DumpGuest(f, dumps[i].first.c_str(), dumps[i].second, i == 0 && IsGuest(fault) ? 512 : 64,
              i == 0 && IsGuest(fault) ? 512 : 192);
  fclose(f);
}

LONG WINAPI CrashFilter(EXCEPTION_POINTERS* info) {
  static std::atomic<bool> written{false};
  if (!written.exchange(true)) WriteCrashReport(info);
  return g_previous_filter ? g_previous_filter(info) : EXCEPTION_CONTINUE_SEARCH;
}
}  // namespace

void InstallCrashReport() {
  static std::atomic<bool> installed{false};
  if (installed.exchange(true)) return;
  g_previous_filter = SetUnhandledExceptionFilter(CrashFilter);
}
#else
void Start() {}
void WatchGuestWord(uint32_t, const char*) {}
void WatchGuestWords(uint32_t, uint32_t, const char*) {}
void InstallCrashReport() {}
#endif
}  // namespace skate3::write_watch
