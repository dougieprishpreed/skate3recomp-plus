#pragma once
#include <filesystem>
#include <cstdint>
namespace skate3::pedestrian_speech {
// Called after the actor dependency inventory has been verified.
void Install(const std::filesystem::path& folder);
// Called at the native voice-update gain calculation, inside its existing
// audio lock. Reads the current channel bank; no speaker writes/cached handles.
float ScaleVoiceGain(uint8_t* base, uint32_t voice_instance, uint32_t channel, float gain);
// A Skate 2 goal intro handed its Reda line to the cutscene: trace every
// speech channel update for the next milliseconds (skate3_skate2_goals_log).
void WatchCutsceneSpeech(uint32_t milliseconds);
// A Skate 2 goal intro starts: forget the previous intro's lines.
void BeginCutsceneLines();
// A Skate 2 goal intro's line was handed to the cutscene (preloaded and held,
// as Skate 3 holds a cutscene line until its scene's audio cue): speech (its
// speaker) or a post-produced effect (speaker 99). Start it once its channel
// holds it (Skate 2's scenes carry no Skate 3 audio cue, so nothing else ever
// releases it). Up to two lines per intro. skate3_skate2_intro_line_release.
void ReleaseCutsceneLineWhenHeld(uint32_t speaker, uint32_t line);
// The intro's camera has begun (its audio poll reported ready): held lines may play now.
void CutsceneCameraStarted();
// A Skate 2 intro may keep its handed-over lines until this steady-clock time (ms); 0 = no hold.
void HoldIntroUntil(int64_t steady_ms);
bool IntroHoldActive();
// True while an intro holds and this speech channel plays one of its handed-over lines.
bool IntroLineOnChannel(uint8_t* base, uint32_t voice_instance, uint32_t channel);
// True once the intro's camera started and one of its handed-over lines is still playing.
bool IntroLinesStartedPlaying(uint8_t* base);
// True while a line handed over since BeginCutsceneLines is held and about to
// start, or started and still playing (its held slot still names it and its
// channel's playing byte is set).
bool CutsceneLinesPlaying(uint8_t* base);
}
