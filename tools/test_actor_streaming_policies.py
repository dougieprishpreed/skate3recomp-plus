"""Production actor fallback, DLC audio and bounded look-back tests; no game."""
import json
import os
from pathlib import Path
import shutil
import struct
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]


class ActorPolicies(unittest.TestCase):
    def compile(self, directory, code, extra=()):
        compiler = os.environ.get('CXX') or shutil.which('clang++-20') or shutil.which('clang++') or shutil.which('c++')
        self.assertIsNotNone(compiler)
        source = directory / 'test.cpp'
        source.write_text(code, encoding='utf8')
        binary = directory / ('test.exe' if os.name == 'nt' else 'test')
        subprocess.run([compiler, '-std=c++20', '-O2', '-pthread', '-I', str(directory),
                        '-I', str(ROOT / 'src'), str(source), *map(str, extra), '-o', str(binary)], check=True)
        subprocess.run([str(binary)], cwd=directory, check=True)

    def test_dlc_bed_selection_and_isolation(self):
        code = r'''
#include "native/skate3_native_world_policy.h"
#include <cassert>
#include <cstdio>
int main(){
 using namespace skate3::native_policy;
 for(auto name:{"DLC_School","DLC_Community_Center","DLC_Parkade","DLC_MaloofMoneyCup","DLC_Rob_Fantasy_Plaza"}){
  assert(AmbienceFallback(0,7,true,true,name,42)==42);
  assert(AmbienceFallback(19,7,true,true,name,42)==19);
  for(unsigned layer:{0u,2u,3u,8u,10u,11u})assert(AmbienceFallback(0,layer,true,true,name,42)==0);
  assert(AmbienceFallback(0,7,false,true,name,42)==0);
  assert(AmbienceFallback(0,7,true,false,name,42)==0);
 }
 for(auto name:{"BAM","Downtown","University","DLC_Unknown",""})assert(AmbienceFallback(0,7,true,true,name,42)==0);
 assert(DlcAmbienceBed("DLC_Parkade",42,99)==99);
 assert(DlcAmbienceBed("DLC_Rob_Fantasy_Plaza",42,99)==99);
 for(auto name:{"DLC_School","DLC_Community_Center","DLC_MaloofMoneyCup"})
   assert(DlcAmbienceBed(name,42,99)==42);
 assert(DlcAmbienceBed("DLC_Parkade",42,0)==0); // unavailable requested bed stays native
 puts("PASS selected DLC ambience, nonzero paint/retail/layer/readiness isolation");
}
'''.replace('#include <cassert>', '#include <cassert>\n#include <algorithm>')
        with tempfile.TemporaryDirectory() as temp:
            self.compile(Path(temp), code)

    def test_actual_publish_fallback(self):
        text = (ROOT / 'src/skate3_native_scene.cpp').read_text(encoding='utf8')
        start = text.index('    struct PubTrack {')
        end = text.index('  trace_capture(scene.items.empty()', start)
        body = text[start:end].rsplit('\n  }', 1)[0]
        code = r'''
#include <atomic>
#include <cassert>
#include <cstdint>
#include <cstdio>
#include <unordered_map>
#include <vector>
bool skate3_native_render_scene_dyn_gap_fill=true;
#define REXCVAR_GET(n) (n)
#define REXLOG_INFO(...) ((void)0)
std::atomic<uint64_t> g_dyn_gap{0};
struct DrawItem {uint32_t mesh=5,ctx=0;bool ropa=false,skinned=true,caster_bank=false,gap_filled=false;uint32_t char_family=2;uint8_t dbg_src=0;std::vector<float> bones=std::vector<float>(12);};
struct FrameScene {uint64_t world_identity=2;std::vector<DrawItem> items;};
uint8_t* base=nullptr;
void ServeCharacterFill(uint8_t*,FrameScene& scene){scene.items.back().gap_filled=true;}
#include <unordered_set>
std::unordered_set<uint32_t> switching;
bool FillOwnerSwitching(uint32_t owner){return switching.count(owner)!=0;}
namespace skate3::native_entity {
struct CtxInfo {uint32_t entity=0;bool view_live=false;};
std::unordered_map<uint32_t,CtxInfo> live;
bool LookupCtx(uint32_t ctx,CtxInfo* out){auto i=live.find(ctx);if(i==live.end())return false;*out=i->second;return true;}
}
size_t tracked=0;
void build(FrameScene& scene){
'''+body+r'''
 tracked=s_last_pub.size();
}
DrawItem item(uint32_t ctx,float x,bool caster=false){DrawItem i;i.ctx=ctx;i.bones[3]=x;i.caster_bank=caster;i.dbg_src=11;return i;}
int main(){
 using namespace skate3::native_entity;
 live[10]={1,true};live[20]={2,true};
 FrameScene f;f.items={item(10,1),item(20,20)};build(f);
 for(int step=1;step<=4;++step){
  f.items={item(10,float(step+1),true),item(20,float(20+step))};build(f);
  assert(f.items.size()==2); // caster reuse cannot also append gap fill
  assert(f.items[0].dbg_src==11); // preserve authoritative producer, no fallback reclassification
  assert(f.items[0].ctx==10&&f.items[0].bones[3]==(step<=2?1.f:float(step+1)));
  assert(f.items[1].ctx==20&&f.items[1].bones[3]==float(20+step));
 }
 f.items={item(10,10),item(20,30)};build(f);
 for(int step=1;step<=3;++step){f.items={item(20,float(30+step))};build(f);assert(f.items.size()==(step<=2?2:1));for(const auto&i:f.items)assert(i.dbg_src==11);if(step<=2)assert(f.items[1].ctx==10&&f.items[1].gap_filled&&!f.items[0].gap_filled);}
 // An owner that switched part sets this frame takes no fill (its old parts stay hidden).
 switching.insert(1);f.items={item(10,80),item(20,80)};build(f);f.items={item(20,81)};build(f);
 assert(f.items.size()==1&&f.items[0].ctx==20);switching.clear();
 f.items={item(10,40),item(20,40)};build(f);
 live[10]={3,true};f.items={item(10,50,true),item(20,41)};build(f);assert(f.items[0].bones[3]==50);
 f.world_identity=4;f.items={item(10,60,true)};build(f);assert(f.items.size()==1&&f.items[0].bones[3]==60);
 f.items={item(10,70)};build(f);live[10].view_live=false;f.items.clear();build(f);assert(f.items.empty());
 for(int i=0;i<10;++i)build(f);assert(tracked==0);
 puts("PASS actual publish fallback: shared mesh clones,2-real-frame cap, no duplicate, missing observations, owner recycle/despawn, world epoch and bounded retirement, part-set switch");
}
'''
        with tempfile.TemporaryDirectory() as temp:
            self.compile(Path(temp), code)

    def test_part_set_switch_tracker(self):
        text = (ROOT / 'src/skate3_native_scene.cpp').read_text(encoding='utf8')
        start = text.index('namespace {\nstruct FillSwitchTracker {')
        end = text.index('\n}\n', text.index('static bool FillOwnerSwitching(')) + 3
        code = r'''
#include <atomic>
#include <cassert>
#include <cstdint>
#include <cstdio>
#include <unordered_map>
#include <vector>
bool skate3_native_render_scene_fill_skip_switch=true;
#define REXCVAR_GET(n) (n)
std::atomic<uint64_t> g_char_fills_switched{0};
struct DrawItem {uint32_t ctx=0,char_family=3;bool ropa=false,skinned=true,gap_filled=false;uint8_t dbg_src=1;std::vector<float> bones=std::vector<float>(12);};
struct FrameScene {std::vector<DrawItem> items;};
namespace skate3::native_entity {
struct CtxInfo {uint32_t entity=0;bool view_live=true;};
std::unordered_map<uint32_t,uint32_t> owner;
bool LookupCtx(uint32_t ctx,CtxInfo* out){auto i=owner.find(ctx);if(i==owner.end())return false;out->entity=i->second;return true;}
}
'''+text[start:end]+r'''
DrawItem part(uint32_t ctx){DrawItem i;i.ctx=ctx;return i;}
int main(){
 using skate3::native_entity::owner;
 owner[100]=1;owner[101]=1;owner[200]=2;owner[201]=2;
 FrameScene s;
 // Frames 1-20: owner 1 draws its low set (100), owner 2 its body (200).
 for(int f=1;f<=20;++f){s.items={part(100),part(200)};TrackPartSetSwitches(s);}
 assert(!FillOwnerSwitching(1)&&!FillOwnerSwitching(2));
 // Frame 21: owner 1 shows its high set (101), 100 vanished: switching for 4 frames.
 s.items={part(101),part(200)};TrackPartSetSwitches(s);assert(FillOwnerSwitching(1));
 for(int f=22;f<=25;++f){s.items={part(101),part(200)};TrackPartSetSwitches(s);assert(FillOwnerSwitching(1));}
 s.items={part(101),part(200)};TrackPartSetSwitches(s);assert(!FillOwnerSwitching(1));
 // Owner 2 missed 2 frames and came back: a capture miss, not a switch.
 s.items={part(101)};TrackPartSetSwitches(s);TrackPartSetSwitches(s);
 s.items={part(101),part(200)};TrackPartSetSwitches(s);assert(!FillOwnerSwitching(2));
 // Fills and fill-tagged items never count as new parts.
 DrawItem fill=part(201);fill.gap_filled=true;s.items={part(101),part(200),fill};TrackPartSetSwitches(s);
 assert(!FillOwnerSwitching(2));
 skate3_native_render_scene_fill_skip_switch=false;s.items={part(101),part(201)};TrackPartSetSwitches(s);
 assert(!FillOwnerSwitching(2));
 puts("PASS part-set switch: a new part set stops the owner's fills for 4 frames; capture misses and fills do not");
}
'''
        with tempfile.TemporaryDirectory() as temp:
            self.compile(Path(temp), code)

    def test_actual_recorder_roundtrip(self):
        with tempfile.TemporaryDirectory(prefix="actor history user's ") as temp:
            work = Path(temp)
            def stub(name, text):
                p = work / name
                p.parent.mkdir(parents=True, exist_ok=True)
                p.write_text(text, encoding='utf8')
            stub('rex/cvar.h', '''#pragma once
namespace rex::cvar {enum class Lifecycle{kHotReload};}
struct TestCvar {TestCvar lifecycle(rex::cvar::Lifecycle){return {};}};
#define REXCVAR_DEFINE_BOOL(n,d,...) bool n=d;auto flag_##n=TestCvar{}
#define REXCVAR_DECLARE(t,n) extern t n
#define REXCVAR_GET(n) (n)
''')
            stub('rex/logging.h', '#pragma once\n#define REXLOG_WARN(...) ((void)0)\n')
            stub('native/skate3_native_entity.h', '''#pragma once
#include <cstdint>
namespace skate3::native_entity {
struct CtxInfo {uint32_t entity=111,instance=222,cls=4;bool view_live=true;};
inline bool LookupCtx(uint32_t,CtxInfo* out){*out={};return true;}
inline bool ReadEntityWorldRows(uint8_t*,uint32_t,float* out){out[0]=out[5]=out[10]=1;return true;}
inline uint32_t ServeInstancePalette(uint8_t*,uint32_t,float*,uint32_t){return 0;}
}
''')
            stub('skate3_native_scene.h', '''#pragma once
#include <cstdint>
#include <vector>
namespace skate3::native_scene {
struct DrawItem {uint32_t mesh=5,ctx=10,vb_obj=11,ib_obj=12,char_family=2;bool ropa=false,skinned=true,caster_bank=false,pending=false,retained=false,gap_filled=false;uint8_t dbg_src=1,rows_src=0;float world[16]{},char_rows[72]{};std::vector<float> bones=std::vector<float>(24);};
struct FrameScene {uint64_t generation=0,world_identity=2;float cam_pos[3]{},view_proj[16]{};std::vector<DrawItem> items;};
}
''')
            code = r'''
#include "native/skate3_native_actor_history.h"
#include "skate3_native_scene.h"
#include <filesystem>
#include <cassert>
extern bool skate3_actor_history_capture;
bool skate3_native_render_scene_smooth_entities=true,skate3_native_render_scene_smooth_camera=true;
int main(){
 using namespace skate3::actor_history;skate3::native_scene::FrameScene f;f.items.push_back({});
 float view[16]{};for(int k=0;k<16;++k)view[k]=float(k)+.5f;
 // Far parts alternate sides: nearest to the camera (x=5000) differs from nearest to the origin.
 for(int j=0;j<49;++j){auto part=f.items[0];part.ctx=100+j;part.mesh=1000+j;part.bones[3]=(j%2?-1.f:1.f)*(10000.f+j*100);f.items.push_back(part);}
 Request();Begin(nullptr,f,0,0);Camera(f,view,0);CameraSample(0,view,view,1,7,8);End(f,0,false,{});
 assert(!std::filesystem::exists("logs"));
 skate3_actor_history_capture=true;
 for(int i=0;i<1400;++i){
  if(i==100)f.world_identity=4;
  // Begin runs before the build reads the game's camera (cam_pos still zero).
  f.generation=i;f.items[0].bones[3]=float(i);f.cam_pos[0]=0;Begin(nullptr,f,double(i)/60,i);
  f.cam_pos[0]=5000;Camera(f,view,double(i)/60-.001);CameraSample(double(i)/60-.005,view,view,1+(i&1),1000+i,50+i);
  Retime(f.items[0],99,7,1./60,double(i)/60-.02);Note(f.items[0],kPartReset,12.5f);f.items[0].bones[3]+=.25f;
  auto fill=f.items[0];fill.ctx=20;fill.mesh=6;fill.dbg_src=12;f.items.push_back(fill);
  FrameState state;state.camera_events=kCameraSmoothed|(i==1300?kCameraClockSnap:0);
  state.render_paused=i==1300;state.stream_loads=i/100;
  if(i==1399)Request();End(f,double(i)/60-.01,true,state);f.items.pop_back();
 }
 Shutdown();
}
'''
            self.compile(work, code, [ROOT / 'src/native/skate3_native_actor_history.cpp'])
            binaries = list((work / 'logs').glob('actor_history_*.bin'))
            self.assertEqual(len(binaries), 1)
            binary = binaries[0]
            schema = json.loads(binary.with_suffix('.json').read_text())
            data = binary.read_bytes()
            self.assertEqual(data[:8], b'S3ACT234')
            self.assertEqual(schema['version'], 234)
            count, frame_size, actor_size, pose_size = struct.unpack_from('<4I', data, 8)
            cams, reads = schema['camera_samples'], schema['tick_reads']
            # Timing trace entries: clock reads with their code site, waits, signals, title events.
            self.assertEqual(reads['size'], 24)
            self.assertEqual(reads['fields'], {'ticks': 0, 'thread': 8, 'serial': 12, 'site': 16, 'kind': 20, 'arg': 22})
            self.assertEqual(reads['kinds']['title'], 5)
            self.assertEqual(reads['title_events']['pace_end'], 5)
            self.assertEqual(cams['offset'], 24 + count * frame_size)
            self.assertEqual(len(data), cams['offset'] + cams['count'] * cams['size'] + reads['count'] * reads['size'])
            # Every frame's camera sample within the saved window (plus half a second before it), in order.
            self.assertGreaterEqual(cams['count'], count)
            sample = cams['offset']
            first_t, = struct.unpack_from('<d', data, sample + cams['fields']['t'])
            ticks, = struct.unpack_from('<Q', data, sample + cams['fields']['guest_ticks'])
            source, = struct.unpack_from('<I', data, sample + cams['fields']['source'])
            self.assertEqual(ticks, 1000 + round((first_t + .005) * 60))
            self.assertEqual(source, 1 + (ticks - 1000) % 2)
            self.assertEqual(struct.unpack_from('<f', data, sample + cams['fields']['view'] + 4)[0], 1.5)
            self.assertLessEqual(count, 2048)
            self.assertLessEqual(frame_size * 2048, 128 * 1024 * 1024)
            first_time = last_time = None
            frame = schema['frame']; actor = schema['actor']; pose = schema['pose']
            def u32(at): return struct.unpack_from('<I', data, at)[0]
            def f32(at): return struct.unpack_from('<f', data, at)[0]
            for i in range(count):
                at = 24 + i * frame_size
                world, = struct.unpack_from('<Q', data, at + frame['world'])
                self.assertEqual(world, 4)
                t, = struct.unpack_from('<d', data, at + frame['time'])
                generation, = struct.unpack_from('<Q', data, at + frame['generation'])
                if first_time is None: first_time = t
                last_time = t
                n = u32(at + frame['count'])
                self.assertEqual(n, 48)
                # The game's camera, read after Begin, is the raw camera and the selection centre.
                self.assertEqual((f32(at + frame['raw_camera']), f32(at + frame['final_camera'])), (5000, 5000))
                self.assertEqual(u32(at + frame['camera_events']), 65 if generation == 1300 else 1)
                self.assertEqual(u32(at + frame['render_paused']), int(generation == 1300))
                self.assertEqual(u32(at + frame['stream_loads']), generation // 100)
                view_t, = struct.unpack_from('<d', data, at + frame['raw_view_t'])
                self.assertAlmostEqual(view_t, generation / 60 - .001)
                self.assertEqual(f32(at + frame['raw_view'] + 8), 2.5)
                a = at + frame['actors']
                parts = {u32(a + k * actor_size + actor['ctx']): a + k * actor_size for k in range(n)}
                self.assertIn(148, parts)  # nearest the camera, not the origin
                self.assertNotIn(147, parts)
                self.assertNotIn(145, parts)
                body = parts[10]
                raw = f32(body + actor['raw'] + pose['bones'] + 12)
                final = f32(body + actor['final'] + pose['bones'] + 12)
                self.assertAlmostEqual(final - raw, .25)
                key, = struct.unpack_from('<Q', data, body + actor['history_key'])
                self.assertEqual(key, 99)
                self.assertEqual(u32(body + actor['events']), 1 | 16)
                self.assertEqual(f32(body + actor['age_ms']), 12.5)
                fill = parts[20]
                self.assertEqual((u32(fill + actor['raw'] + pose['present']), u32(fill + actor['final'] + pose['present'])), (0, 1))
            self.assertLessEqual(last_time - first_time, 20.00001)
            self.assertGreater(last_time - first_time, 19.9)
            parsed = subprocess.run([shutil.which('python') or 'python', str(ROOT / 'tools/analyze_actor_history.py'), str(binary), '--top', '2'], capture_output=True, text=True, check=True)
            summary = json.loads(parsed.stdout)
            self.assertEqual(summary['parts'], count*48)
            self.assertEqual([e['generation'] for e in summary['camera_events']], [1300])
            print('PASS actual recorder: disabled does no I/O, prior 20 seconds, epoch reset, raw camera selects nearest48, '
                  'raw/final/history keys, part and camera events, final-only gap fills, bounded storage, '
                  'asynchronous binary/schema roundtrip')


if __name__ == '__main__':
    unittest.main()
