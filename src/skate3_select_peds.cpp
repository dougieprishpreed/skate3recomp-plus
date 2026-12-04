// The character select's Pedestrians section (round 383).
//
// The select screen (sub_8264D958) lists characters from the spawnable skater manager (cSpawnableSkaterManager,
// [[[0x830CFD94]+220]+552]); its constructor sub_82558438 fills an eastl map at +4 from slot to listing source:
// 0 (vtable 0x822FEFCC), 1 teammates (0x822FEF5C, label ID_CIC_TEAMMATES), 2 community (0x822FEEB4,
// ID_CIC_COMMUNITY_SKATERS), 3 pro (0x822FEF24: the children of characters_marquee 'pro_skaters',
// ID_CIC_PRO_SKATERS), 4 Other (0x822FEEEC: the children of 'ip', ID_CIC_IP_SKATERS), 5 presets (0x822FEF94,
// ID_PRESET_LISTING_TITLE). A source holds its header label ID at +4 and its characters_marquee keys in a
// fixed_vector (+8 begin, +12 end, +16 capacity, +24 inline buffer from +32). sub_825588A0(manager, bits, notify,
// filter) clears every source and refills slot k when bit k is set (order 1, 3, 2, 4, 5, 0) through the source's
// enumerate (vtable +36, e.g. sub_82559560 for Other) and the tab's filter; only the select screen passes bit 6
// (all bits but 0 and 5); its other callers pass 1, 2, 32 and 36. The screen shows the slots in order 0..5, each
// non-empty one as a header row and its keys: sub_8264E2F8 counts the rows, sub_8264E498 maps a row to (source,
// index), sub_825B8FE8 builds the row text arrays (sized by that count); sub_825C3E20 (sized by a walk of the
// whole map) and sub_82654F10 do the same for other screens. Choosing, previewing and the help line go through
// the source's own virtuals.
//
// The Pedestrians section is slot 6: an Other-class source (same vtable, so choosing and previewing work as for
// Cuz or Reda) with the label ID_NSV_PEDS ("Pedestrians:", tools/build_nsv_dlc.py) and room for 512 keys inline,
// made after the manager (sub_82558438 hook) with the allocator and name the manager uses for Other. Bit 6 fills it
// after the retail slots from characters_marquee group 'nsv_peds' (the package's ped records). Below are copies of
// the five recompiled slot loops with the loop running to 7 (round 383b: the first build copied only the two row
// functions, so sub_825B8FE8 left the Pedestrians rows' text unset and the game called through garbage, log 467),
// and of sub_82559560 with the group key replaced; tools/test_select_peds.py checks each against generated/
// (exactly one line differs) and that no other function loops over the manager's six slots. Without slot 6 in the
// live manager the originals run.

#include "generated/skate3_init.h"

#include <atomic>
#include <cstring>

#include <rex/cvar.h>
#include <rex/logging.h>
#include <rex/system/kernel_state.h>

REXCVAR_DECLARE(bool, skate3_extra_skaters);

namespace {
constexpr uint64_t kPedGroup = 0xE034945F9D57A5C9ull;  // h64("nsv_peds"), tools/build_nsv_dlc.py PED_GROUP
constexpr char kPedLabel[] = "ID_NSV_PEDS";           // tools/build_nsv_dlc.py PED_SECTION_LABEL
constexpr uint32_t kPedSlot = 6;
constexpr uint32_t kOtherSlot = 4;
constexpr uint32_t kOtherVtable = 0x822FEEECu;
constexpr uint32_t kSkaterManagerRoot = 0x830CFD94u;  // [[root]+220]+552 = the manager
constexpr uint32_t kListingHeap = 0x83036238u;        // the manager constructor's heap word
constexpr uint32_t kListingName = 0x82234D04u;        // "cSpawnableSkaterManager::SkaterListing"
constexpr uint32_t kPedCapacity = 512;               // keys held inline: the fixed_vector never grows

std::atomic<uint32_t> g_label{0};    // guest copy of kPedLabel (never freed)
std::atomic<uint32_t> g_manager{0};  // the manager whose slot 6 holds the Pedestrians source

// select screen: row count into +60
// BEGIN copy of generated sub_8264E2F8
void SelectRowCount([[maybe_unused]] PPCContext& __restrict ctx, uint8_t* base) {
	REX_FUNC_PROLOGUE();
	uint32_t ea{};
	// mflr r12
	ctx.r12.u64 = ctx.lr;
	// bl 0x82f52118
	ctx.lr = 0x8264E300;
	__savegprlr_28(ctx, base);
	// stwu r1,-128(r1)
	ea = -128 + ctx.r1.u32;
	REX_STORE_U32(ea, ctx.r1.u32);
	ctx.r1.u32 = ea;
	// li r11,0
	ctx.r11.s64 = 0;
	// mr r28,r3
	ctx.r28.u64 = ctx.r3.u64;
	// li r30,0
	ctx.r30.s64 = 0;
	// stw r11,60(r3)
	REX_STORE_U32(ctx.r3.u32 + 60, ctx.r11.u32);
	// lis r29,-31987
	ctx.r29.s64 = -2096300032;
loc_8264E318:
	// stw r30,80(r1)
	REX_STORE_U32(ctx.r1.u32 + 80, ctx.r30.u32);
	// addi r5,r1,80
	ctx.r5.s64 = ctx.r1.s64 + 80;
	// lwz r11,-620(r29)
	ctx.r11.u64 = REX_LOAD_U32(ctx.r29.u32 + -620);
	// addi r3,r1,84
	ctx.r3.s64 = ctx.r1.s64 + 84;
	// lwz r11,220(r11)
	ctx.r11.u64 = REX_LOAD_U32(ctx.r11.u32 + 220);
	// lwz r31,552(r11)
	ctx.r31.u64 = REX_LOAD_U32(ctx.r11.u32 + 552);
	// addi r4,r31,4
	ctx.r4.s64 = ctx.r31.s64 + 4;
	// bl 0x82657938
	ctx.lr = 0x8264E338;
	sub_82657938(ctx, base);
	// lwz r11,0(r3)
	ctx.r11.u64 = REX_LOAD_U32(ctx.r3.u32 + 0);
	// addi r10,r31,8
	ctx.r10.s64 = ctx.r31.s64 + 8;
	// li r31,0
	ctx.r31.s64 = 0;
	// cmplw cr6,r11,r10
	ctx.cr6.compare<uint32_t>(ctx.r11.u32, ctx.r10.u32, ctx.xer);
	// beq cr6,0x8264e350
	if (ctx.cr6.eq) goto loc_8264E350;
	// lwz r31,20(r11)
	ctx.r31.u64 = REX_LOAD_U32(ctx.r11.u32 + 20);
loc_8264E350:
	// lwz r11,0(r31)
	ctx.r11.u64 = REX_LOAD_U32(ctx.r31.u32 + 0);
	// mr r3,r31
	ctx.r3.u64 = ctx.r31.u64;
	// lwz r10,8(r11)
	ctx.r10.u64 = REX_LOAD_U32(ctx.r11.u32 + 8);
	// mtctr r10
	ctx.ctr.u64 = ctx.r10.u64;
	// bctrl 
	ctx.lr = 0x8264E364;
	REX_CALL_INDIRECT_FUNC(ctx.ctr.u32);
	// cmplwi cr6,r3,0
	ctx.cr6.compare<uint32_t>(ctx.r3.u32, 0, ctx.xer);
	// beq cr6,0x8264e390
	if (ctx.cr6.eq) goto loc_8264E390;
	// lwz r11,0(r31)
	ctx.r11.u64 = REX_LOAD_U32(ctx.r31.u32 + 0);
	// mr r3,r31
	ctx.r3.u64 = ctx.r31.u64;
	// lwz r10,8(r11)
	ctx.r10.u64 = REX_LOAD_U32(ctx.r11.u32 + 8);
	// mtctr r10
	ctx.ctr.u64 = ctx.r10.u64;
	// bctrl 
	ctx.lr = 0x8264E380;
	REX_CALL_INDIRECT_FUNC(ctx.ctr.u32);
	// lwz r9,60(r28)
	ctx.r9.u64 = REX_LOAD_U32(ctx.r28.u32 + 60);
	// add r11,r3,r9
	ctx.r11.u64 = ctx.r3.u64 + ctx.r9.u64;
	// addi r8,r11,1
	ctx.r8.s64 = ctx.r11.s64 + 1;
	// stw r8,60(r28)
	REX_STORE_U32(ctx.r28.u32 + 60, ctx.r8.u32);
loc_8264E390:
	// addi r30,r30,1
	ctx.r30.s64 = ctx.r30.s64 + 1;
	// cmpwi cr6,r30,6
	ctx.cr6.compare<int32_t>(ctx.r30.s32, 7, ctx.xer);  // was 6: slots 0..5, now 0..6 (Pedestrians)
	// blt cr6,0x8264e318
	if (ctx.cr6.lt) goto loc_8264E318;
	// addi r1,r1,128
	ctx.r1.s64 = ctx.r1.s64 + 128;
	// b 0x82f52168
	__restgprlr_28(ctx, base);
	return;
}
// END copy of generated sub_8264E2F8

// select screen: row -> (source, index)
// BEGIN copy of generated sub_8264E498
void SelectRowSource([[maybe_unused]] PPCContext& __restrict ctx, uint8_t* base) {
	REX_FUNC_PROLOGUE();
	uint32_t ea{};
	// mflr r12
	ctx.r12.u64 = ctx.lr;
	// bl 0x82f52108
	ctx.lr = 0x8264E4A0;
	__savegprlr_24(ctx, base);
	// stwu r1,-160(r1)
	ea = -160 + ctx.r1.u32;
	REX_STORE_U32(ea, ctx.r1.u32);
	ctx.r1.u32 = ea;
	// lis r11,-31987
	ctx.r11.s64 = -2096300032;
	// mr r28,r3
	ctx.r28.u64 = ctx.r3.u64;
	// mr r25,r4
	ctx.r25.u64 = ctx.r4.u64;
	// mr r24,r5
	ctx.r24.u64 = ctx.r5.u64;
	// li r30,0
	ctx.r30.s64 = 0;
	// lwz r11,-620(r11)
	ctx.r11.u64 = REX_LOAD_U32(ctx.r11.u32 + -620);
	// li r29,0
	ctx.r29.s64 = 0;
	// lwz r10,220(r11)
	ctx.r10.u64 = REX_LOAD_U32(ctx.r11.u32 + 220);
	// lwz r11,552(r10)
	ctx.r11.u64 = REX_LOAD_U32(ctx.r10.u32 + 552);
	// addi r27,r11,4
	ctx.r27.s64 = ctx.r11.s64 + 4;
	// addi r26,r11,8
	ctx.r26.s64 = ctx.r11.s64 + 8;
loc_8264E4D0:
	// stw r29,80(r1)
	REX_STORE_U32(ctx.r1.u32 + 80, ctx.r29.u32);
	// addi r5,r1,80
	ctx.r5.s64 = ctx.r1.s64 + 80;
	// mr r4,r27
	ctx.r4.u64 = ctx.r27.u64;
	// addi r3,r1,84
	ctx.r3.s64 = ctx.r1.s64 + 84;
	// bl 0x82657938
	ctx.lr = 0x8264E4E4;
	sub_82657938(ctx, base);
	// lwz r11,0(r3)
	ctx.r11.u64 = REX_LOAD_U32(ctx.r3.u32 + 0);
	// li r31,0
	ctx.r31.s64 = 0;
	// cmplw cr6,r11,r26
	ctx.cr6.compare<uint32_t>(ctx.r11.u32, ctx.r26.u32, ctx.xer);
	// beq cr6,0x8264e4f8
	if (ctx.cr6.eq) goto loc_8264E4F8;
	// lwz r31,20(r11)
	ctx.r31.u64 = REX_LOAD_U32(ctx.r11.u32 + 20);
loc_8264E4F8:
	// lwz r11,0(r31)
	ctx.r11.u64 = REX_LOAD_U32(ctx.r31.u32 + 0);
	// mr r3,r31
	ctx.r3.u64 = ctx.r31.u64;
	// lwz r10,8(r11)
	ctx.r10.u64 = REX_LOAD_U32(ctx.r11.u32 + 8);
	// mtctr r10
	ctx.ctr.u64 = ctx.r10.u64;
	// bctrl 
	ctx.lr = 0x8264E50C;
	REX_CALL_INDIRECT_FUNC(ctx.ctr.u32);
	// cmplwi cr6,r3,0
	ctx.cr6.compare<uint32_t>(ctx.r3.u32, 0, ctx.xer);
	// beq cr6,0x8264e53c
	if (ctx.cr6.eq) goto loc_8264E53C;
	// lwz r11,0(r31)
	ctx.r11.u64 = REX_LOAD_U32(ctx.r31.u32 + 0);
	// mr r3,r31
	ctx.r3.u64 = ctx.r31.u64;
	// lwz r10,8(r11)
	ctx.r10.u64 = REX_LOAD_U32(ctx.r11.u32 + 8);
	// mtctr r10
	ctx.ctr.u64 = ctx.r10.u64;
	// bctrl 
	ctx.lr = 0x8264E528;
	REX_CALL_INDIRECT_FUNC(ctx.ctr.u32);
	// addi r11,r3,1
	ctx.r11.s64 = ctx.r3.s64 + 1;
	// add r11,r11,r30
	ctx.r11.u64 = ctx.r11.u64 + ctx.r30.u64;
	// cmplw cr6,r11,r28
	ctx.cr6.compare<uint32_t>(ctx.r11.u32, ctx.r28.u32, ctx.xer);
	// bgt cr6,0x8264e550
	if (ctx.cr6.gt) goto loc_8264E550;
	// mr r30,r11
	ctx.r30.u64 = ctx.r11.u64;
loc_8264E53C:
	// addi r29,r29,1
	ctx.r29.s64 = ctx.r29.s64 + 1;
	// cmpwi cr6,r29,6
	ctx.cr6.compare<int32_t>(ctx.r29.s32, 7, ctx.xer);  // was 6: slots 0..5, now 0..6 (Pedestrians)
	// blt cr6,0x8264e4d0
	if (ctx.cr6.lt) goto loc_8264E4D0;
	// addi r1,r1,160
	ctx.r1.s64 = ctx.r1.s64 + 160;
	// b 0x82f52158
	__restgprlr_24(ctx, base);
	return;
loc_8264E550:
	// subf r11,r30,r28
	ctx.r11.u64 = ctx.r28.u64 - ctx.r30.u64;
	// stw r31,0(r25)
	REX_STORE_U32(ctx.r25.u32 + 0, ctx.r31.u32);
	// addi r11,r11,-1
	ctx.r11.s64 = ctx.r11.s64 + -1;
	// stw r11,0(r24)
	REX_STORE_U32(ctx.r24.u32 + 0, ctx.r11.u32);
	// addi r1,r1,160
	ctx.r1.s64 = ctx.r1.s64 + 160;
	// b 0x82f52158
	__restgprlr_24(ctx, base);
	return;
}
// END copy of generated sub_8264E498

// row text arrays for the screen, sized by its +60 count
// BEGIN copy of generated sub_825B8FE8
void SelectRowText([[maybe_unused]] PPCContext& __restrict ctx, uint8_t* base) {
	REX_FUNC_PROLOGUE();
	uint32_t ea{};
	// mflr r12
	ctx.r12.u64 = ctx.lr;
	// bl 0x82f520e0
	ctx.lr = 0x825B8FF0;
	__savegprlr_14(ctx, base);
	// stwu r1,-544(r1)
	ea = -544 + ctx.r1.u32;
	REX_STORE_U32(ea, ctx.r1.u32);
	ctx.r1.u32 = ea;
	// bl 0x824ad240
	ctx.lr = 0x825B8FF8;
	sub_824AD240(ctx, base);
	// lwz r10,8(r3)
	ctx.r10.u64 = REX_LOAD_U32(ctx.r3.u32 + 8);
	// lis r11,-32222
	ctx.r11.s64 = -2111700992;
	// lis r30,-31997
	ctx.r30.s64 = -2096955392;
	// addi r16,r11,1772
	ctx.r16.s64 = ctx.r11.s64 + 1772;
	// li r6,1
	ctx.r6.s64 = 1;
	// lwz r9,248(r10)
	ctx.r9.u64 = REX_LOAD_U32(ctx.r10.u32 + 248);
	// li r3,16
	ctx.r3.s64 = 16;
	// addi r5,r16,-48
	ctx.r5.s64 = ctx.r16.s64 + -48;
	// lwz r4,25188(r30)
	ctx.r4.u64 = REX_LOAD_U32(ctx.r30.u32 + 25188);
	// lwz r15,60(r9)
	ctx.r15.u64 = REX_LOAD_U32(ctx.r9.u32 + 60);
	// bl 0x828aac28
	ctx.lr = 0x825B9024;
	sub_828AAC28(ctx, base);
	// mr r26,r3
	ctx.r26.u64 = ctx.r3.u64;
	// stw r3,112(r1)
	REX_STORE_U32(ctx.r1.u32 + 112, ctx.r3.u32);
	// lis r29,-31988
	ctx.r29.s64 = -2096365568;
	// lis r28,-31987
	ctx.r28.s64 = -2096300032;
	// cmplwi cr6,r15,0
	ctx.cr6.compare<uint32_t>(ctx.r15.u32, 0, ctx.xer);
	// beq cr6,0x825b93d0
	if (ctx.cr6.eq) goto loc_825B93D0;
	// lis r11,16383
	ctx.r11.s64 = 1073676288;
	// li r29,-1
	ctx.r29.s64 = -1;
	// ori r31,r11,65535
	ctx.r31.u64 = ctx.r11.u64 | 65535;
	// rlwinm r3,r15,2,0,29
	ctx.r3.u64 = __builtin_rotateleft64(ctx.r15.u32 | (ctx.r15.u64 << 32), 2) & 0xFFFFFFFC;
	// cmplw cr6,r15,r31
	ctx.cr6.compare<uint32_t>(ctx.r15.u32, ctx.r31.u32, ctx.xer);
	// ble cr6,0x825b9058
	if (!ctx.cr6.gt) goto loc_825B9058;
	// mr r3,r29
	ctx.r3.u64 = ctx.r29.u64;
loc_825B9058:
	// addi r5,r16,-36
	ctx.r5.s64 = ctx.r16.s64 + -36;
	// lwz r4,25188(r30)
	ctx.r4.u64 = REX_LOAD_U32(ctx.r30.u32 + 25188);
	// li r6,1
	ctx.r6.s64 = 1;
	// bl 0x828aac28
	ctx.lr = 0x825B9068;
	sub_828AAC28(ctx, base);
	// mr r21,r3
	ctx.r21.u64 = ctx.r3.u64;
	// cmplw cr6,r15,r31
	ctx.cr6.compare<uint32_t>(ctx.r15.u32, ctx.r31.u32, ctx.xer);
	// rlwinm r3,r15,2,0,29
	ctx.r3.u64 = __builtin_rotateleft64(ctx.r15.u32 | (ctx.r15.u64 << 32), 2) & 0xFFFFFFFC;
	// ble cr6,0x825b907c
	if (!ctx.cr6.gt) goto loc_825B907C;
	// mr r3,r29
	ctx.r3.u64 = ctx.r29.u64;
loc_825B907C:
	// addi r5,r16,-24
	ctx.r5.s64 = ctx.r16.s64 + -24;
	// lwz r4,25188(r30)
	ctx.r4.u64 = REX_LOAD_U32(ctx.r30.u32 + 25188);
	// li r6,1
	ctx.r6.s64 = 1;
	// bl 0x828aac28
	ctx.lr = 0x825B908C;
	sub_828AAC28(ctx, base);
	// mr r18,r3
	ctx.r18.u64 = ctx.r3.u64;
	// cmplw cr6,r15,r31
	ctx.cr6.compare<uint32_t>(ctx.r15.u32, ctx.r31.u32, ctx.xer);
	// rlwinm r3,r15,2,0,29
	ctx.r3.u64 = __builtin_rotateleft64(ctx.r15.u32 | (ctx.r15.u64 << 32), 2) & 0xFFFFFFFC;
	// ble cr6,0x825b90a0
	if (!ctx.cr6.gt) goto loc_825B90A0;
	// mr r3,r29
	ctx.r3.u64 = ctx.r29.u64;
loc_825B90A0:
	// addi r5,r16,-12
	ctx.r5.s64 = ctx.r16.s64 + -12;
	// lwz r4,25188(r30)
	ctx.r4.u64 = REX_LOAD_U32(ctx.r30.u32 + 25188);
	// li r6,1
	ctx.r6.s64 = 1;
	// bl 0x828aac28
	ctx.lr = 0x825B90B0;
	sub_828AAC28(ctx, base);
	// li r19,0
	ctx.r19.s64 = 0;
	// lis r10,-31992
	ctx.r10.s64 = -2096627712;
	// lis r11,-31987
	ctx.r11.s64 = -2096300032;
	// mr r17,r3
	ctx.r17.u64 = ctx.r3.u64;
	// stw r10,120(r1)
	REX_STORE_U32(ctx.r1.u32 + 120, ctx.r10.u32);
	// mr r24,r19
	ctx.r24.u64 = ctx.r19.u64;
	// mr r14,r19
	ctx.r14.u64 = ctx.r19.u64;
	// lis r20,-31992
	ctx.r20.s64 = -2096627712;
	// addi r31,r11,-6160
	ctx.r31.s64 = ctx.r11.s64 + -6160;
loc_825B90D4:
	// lis r11,-31987
	ctx.r11.s64 = -2096300032;
	// stw r14,116(r1)
	REX_STORE_U32(ctx.r1.u32 + 116, ctx.r14.u32);
	// addi r5,r1,116
	ctx.r5.s64 = ctx.r1.s64 + 116;
	// addi r3,r1,124
	ctx.r3.s64 = ctx.r1.s64 + 124;
	// lwz r11,-620(r11)
	ctx.r11.u64 = REX_LOAD_U32(ctx.r11.u32 + -620);
	// lwz r11,220(r11)
	ctx.r11.u64 = REX_LOAD_U32(ctx.r11.u32 + 220);
	// lwz r30,552(r11)
	ctx.r30.u64 = REX_LOAD_U32(ctx.r11.u32 + 552);
	// addi r4,r30,4
	ctx.r4.s64 = ctx.r30.s64 + 4;
	// bl 0x82657938
	ctx.lr = 0x825B90F8;
	sub_82657938(ctx, base);
	// lwz r11,0(r3)
	ctx.r11.u64 = REX_LOAD_U32(ctx.r3.u32 + 0);
	// addi r10,r30,8
	ctx.r10.s64 = ctx.r30.s64 + 8;
	// mr r27,r19
	ctx.r27.u64 = ctx.r19.u64;
	// cmplw cr6,r11,r10
	ctx.cr6.compare<uint32_t>(ctx.r11.u32, ctx.r10.u32, ctx.xer);
	// beq cr6,0x825b9110
	if (ctx.cr6.eq) goto loc_825B9110;
	// lwz r27,20(r11)
	ctx.r27.u64 = REX_LOAD_U32(ctx.r11.u32 + 20);
loc_825B9110:
	// lwz r11,0(r27)
	ctx.r11.u64 = REX_LOAD_U32(ctx.r27.u32 + 0);
	// mr r3,r27
	ctx.r3.u64 = ctx.r27.u64;
	// lwz r10,8(r11)
	ctx.r10.u64 = REX_LOAD_U32(ctx.r11.u32 + 8);
	// mtctr r10
	ctx.ctr.u64 = ctx.r10.u64;
	// bctrl 
	ctx.lr = 0x825B9124;
	REX_CALL_INDIRECT_FUNC(ctx.ctr.u32);
	// mr r25,r3
	ctx.r25.u64 = ctx.r3.u64;
	// cmplwi cr6,r3,0
	ctx.cr6.compare<uint32_t>(ctx.r3.u32, 0, ctx.xer);
	// beq cr6,0x825b9294
	if (ctx.cr6.eq) goto loc_825B9294;
	// mr r3,r31
	ctx.r3.u64 = ctx.r31.u64;
	// lwz r30,4(r27)
	ctx.r30.u64 = REX_LOAD_U32(ctx.r27.u32 + 4);
	// bl 0x82f9cb44
	ctx.lr = 0x825B913C;
	__imp__RtlEnterCriticalSection(ctx, base);
	// mr r3,r30
	ctx.r3.u64 = ctx.r30.u64;
	// bl 0x82e5e958
	ctx.lr = 0x825B9144;
	sub_82E5E958(ctx, base);
	// mr r30,r3
	ctx.r30.u64 = ctx.r3.u64;
	// mr r3,r31
	ctx.r3.u64 = ctx.r31.u64;
	// bl 0x82f9cb54
	ctx.lr = 0x825B9150;
	__imp__RtlLeaveCriticalSection(ctx, base);
	// rlwinm r29,r24,2,0,29
	ctx.r29.u64 = __builtin_rotateleft64(ctx.r24.u32 | (ctx.r24.u64 << 32), 2) & 0xFFFFFFFC;
	// li r3,1
	ctx.r3.s64 = 1;
	// stwx r30,r29,r21
	REX_STORE_U32(ctx.r29.u32 + ctx.r21.u32, ctx.r30.u32);
	// bl 0x82e86608
	ctx.lr = 0x825B9160;
	sub_82E86608(ctx, base);
	// stwx r3,r29,r18
	REX_STORE_U32(ctx.r29.u32 + ctx.r18.u32, ctx.r3.u32);
	// li r3,0
	ctx.r3.s64 = 0;
	// bl 0x82e86608
	ctx.lr = 0x825B916C;
	sub_82E86608(ctx, base);
	// stwx r3,r29,r17
	REX_STORE_U32(ctx.r29.u32 + ctx.r17.u32, ctx.r3.u32);
	// addi r24,r24,1
	ctx.r24.s64 = ctx.r24.s64 + 1;
	// mr r29,r19
	ctx.r29.u64 = ctx.r19.u64;
	// cmplwi cr6,r25,0
	ctx.cr6.compare<uint32_t>(ctx.r25.u32, 0, ctx.xer);
	// beq cr6,0x825b9294
	if (ctx.cr6.eq) goto loc_825B9294;
	// rlwinm r11,r24,2,0,29
	ctx.r11.u64 = __builtin_rotateleft64(ctx.r24.u32 | (ctx.r24.u64 << 32), 2) & 0xFFFFFFFC;
	// subf r23,r21,r18
	ctx.r23.u64 = ctx.r18.u64 - ctx.r21.u64;
	// add r30,r11,r21
	ctx.r30.u64 = ctx.r11.u64 + ctx.r21.u64;
	// subf r22,r21,r17
	ctx.r22.u64 = ctx.r17.u64 - ctx.r21.u64;
	// add r24,r25,r24
	ctx.r24.u64 = ctx.r25.u64 + ctx.r24.u64;
loc_825B9194:
	// lwz r11,0(r27)
	ctx.r11.u64 = REX_LOAD_U32(ctx.r27.u32 + 0);
	// mr r4,r29
	ctx.r4.u64 = ctx.r29.u64;
	// mr r3,r27
	ctx.r3.u64 = ctx.r27.u64;
	// lwz r10,12(r11)
	ctx.r10.u64 = REX_LOAD_U32(ctx.r11.u32 + 12);
	// mtctr r10
	ctx.ctr.u64 = ctx.r10.u64;
	// bctrl 
	ctx.lr = 0x825B91AC;
	REX_CALL_INDIRECT_FUNC(ctx.ctr.u32);
	// lwz r9,0(r27)
	ctx.r9.u64 = REX_LOAD_U32(ctx.r27.u32 + 0);
	// mr r28,r3
	ctx.r28.u64 = ctx.r3.u64;
	// mr r4,r29
	ctx.r4.u64 = ctx.r29.u64;
	// mr r3,r27
	ctx.r3.u64 = ctx.r27.u64;
	// lwz r8,20(r9)
	ctx.r8.u64 = REX_LOAD_U32(ctx.r9.u32 + 20);
	// mtctr r8
	ctx.ctr.u64 = ctx.r8.u64;
	// bctrl 
	ctx.lr = 0x825B91C8;
	REX_CALL_INDIRECT_FUNC(ctx.ctr.u32);
	// lwz r7,0(r27)
	ctx.r7.u64 = REX_LOAD_U32(ctx.r27.u32 + 0);
	// mr r26,r3
	ctx.r26.u64 = ctx.r3.u64;
	// mr r4,r29
	ctx.r4.u64 = ctx.r29.u64;
	// mr r3,r27
	ctx.r3.u64 = ctx.r27.u64;
	// lwz r6,40(r7)
	ctx.r6.u64 = REX_LOAD_U32(ctx.r7.u32 + 40);
	// mtctr r6
	ctx.ctr.u64 = ctx.r6.u64;
	// bctrl 
	ctx.lr = 0x825B91E4;
	REX_CALL_INDIRECT_FUNC(ctx.ctr.u32);
	// clrlwi r5,r3,24
	ctx.r5.u64 = ctx.r3.u32 & 0xFF;
	// cmplwi cr6,r5,0
	ctx.cr6.compare<uint32_t>(ctx.r5.u32, 0, ctx.xer);
	// bne cr6,0x825b9218
	if (!ctx.cr6.eq) goto loc_825B9218;
	// stb r19,128(r1)
	REX_STORE_U8(ctx.r1.u32 + 128, ctx.r19.u8);
	// mr r5,r16
	ctx.r5.u64 = ctx.r16.u64;
	// mr r6,r28
	ctx.r6.u64 = ctx.r28.u64;
	// li r4,256
	ctx.r4.s64 = 256;
	// addi r3,r1,128
	ctx.r3.s64 = ctx.r1.s64 + 128;
	// bl 0x82aeabb0
	ctx.lr = 0x825B9208;
	sub_82AEABB0(ctx, base);
	// mr r3,r31
	ctx.r3.u64 = ctx.r31.u64;
	// bl 0x82f9cb44
	ctx.lr = 0x825B9210;
	__imp__RtlEnterCriticalSection(ctx, base);
	// addi r3,r1,128
	ctx.r3.s64 = ctx.r1.s64 + 128;
	// b 0x825b9224
	goto loc_825B9224;
loc_825B9218:
	// mr r3,r31
	ctx.r3.u64 = ctx.r31.u64;
	// bl 0x82f9cb44
	ctx.lr = 0x825B9220;
	__imp__RtlEnterCriticalSection(ctx, base);
	// mr r3,r28
	ctx.r3.u64 = ctx.r28.u64;
loc_825B9224:
	// bl 0x82e5e958
	ctx.lr = 0x825B9228;
	sub_82E5E958(ctx, base);
	// mr r28,r3
	ctx.r28.u64 = ctx.r3.u64;
	// mr r3,r31
	ctx.r3.u64 = ctx.r31.u64;
	// bl 0x82f9cb54
	ctx.lr = 0x825B9234;
	__imp__RtlLeaveCriticalSection(ctx, base);
	// stw r28,0(r30)
	REX_STORE_U32(ctx.r30.u32 + 0, ctx.r28.u32);
	// mr r3,r31
	ctx.r3.u64 = ctx.r31.u64;
	// bl 0x82f9cb44
	ctx.lr = 0x825B9240;
	__imp__RtlEnterCriticalSection(ctx, base);
	// mr r3,r31
	ctx.r3.u64 = ctx.r31.u64;
	// lwz r28,21948(r20)
	ctx.r28.u64 = REX_LOAD_U32(ctx.r20.u32 + 21948);
	// bl 0x82f9cb54
	ctx.lr = 0x825B924C;
	__imp__RtlLeaveCriticalSection(ctx, base);
	// stwx r28,r23,r30
	REX_STORE_U32(ctx.r23.u32 + ctx.r30.u32, ctx.r28.u32);
	// mr r3,r31
	ctx.r3.u64 = ctx.r31.u64;
	// bl 0x82f9cb44
	ctx.lr = 0x825B9258;
	__imp__RtlEnterCriticalSection(ctx, base);
	// clrlwi r11,r26,24
	ctx.r11.u64 = ctx.r26.u32 & 0xFF;
	// cmplwi cr6,r11,0
	ctx.cr6.compare<uint32_t>(ctx.r11.u32, 0, ctx.xer);
	// beq cr6,0x825b9270
	if (ctx.cr6.eq) goto loc_825B9270;
	// lwz r11,120(r1)
	ctx.r11.u64 = REX_LOAD_U32(ctx.r1.u32 + 120);
	// lwz r28,21952(r11)
	ctx.r28.u64 = REX_LOAD_U32(ctx.r11.u32 + 21952);
	// b 0x825b9274
	goto loc_825B9274;
loc_825B9270:
	// lwz r28,21948(r20)
	ctx.r28.u64 = REX_LOAD_U32(ctx.r20.u32 + 21948);
loc_825B9274:
	// mr r3,r31
	ctx.r3.u64 = ctx.r31.u64;
	// bl 0x82f9cb54
	ctx.lr = 0x825B927C;
	__imp__RtlLeaveCriticalSection(ctx, base);
	// addi r29,r29,1
	ctx.r29.s64 = ctx.r29.s64 + 1;
	// stwx r28,r22,r30
	REX_STORE_U32(ctx.r22.u32 + ctx.r30.u32, ctx.r28.u32);
	// addi r30,r30,4
	ctx.r30.s64 = ctx.r30.s64 + 4;
	// cmplw cr6,r29,r25
	ctx.cr6.compare<uint32_t>(ctx.r29.u32, ctx.r25.u32, ctx.xer);
	// blt cr6,0x825b9194
	if (ctx.cr6.lt) goto loc_825B9194;
	// lwz r26,112(r1)
	ctx.r26.u64 = REX_LOAD_U32(ctx.r1.u32 + 112);
loc_825B9294:
	// addi r14,r14,1
	ctx.r14.s64 = ctx.r14.s64 + 1;
	// cmpwi cr6,r14,6
	ctx.cr6.compare<int32_t>(ctx.r14.s32, 7, ctx.xer);  // was 6: slots 0..5, now 0..6 (Pedestrians)
	// blt cr6,0x825b90d4
	if (ctx.cr6.lt) goto loc_825B90D4;
	// mr r3,r31
	ctx.r3.u64 = ctx.r31.u64;
	// bl 0x82f9cb44
	ctx.lr = 0x825B92A8;
	__imp__RtlEnterCriticalSection(ctx, base);
	// mr r3,r15
	ctx.r3.u64 = ctx.r15.u64;
	// bl 0x82e5c7d8
	ctx.lr = 0x825B92B0;
	sub_82E5C7D8(ctx, base);
	// mr r30,r3
	ctx.r30.u64 = ctx.r3.u64;
	// mr r3,r31
	ctx.r3.u64 = ctx.r31.u64;
	// bl 0x82f9cb54
	ctx.lr = 0x825B92BC;
	__imp__RtlLeaveCriticalSection(ctx, base);
	// stw r30,0(r26)
	REX_STORE_U32(ctx.r26.u32 + 0, ctx.r30.u32);
	// mr r4,r21
	ctx.r4.u64 = ctx.r21.u64;
	// mr r3,r15
	ctx.r3.u64 = ctx.r15.u64;
	// bl 0x82e86678
	ctx.lr = 0x825B92CC;
	sub_82E86678(ctx, base);
	// stw r3,4(r26)
	REX_STORE_U32(ctx.r26.u32 + 4, ctx.r3.u32);
	// mr r4,r18
	ctx.r4.u64 = ctx.r18.u64;
	// mr r3,r15
	ctx.r3.u64 = ctx.r15.u64;
	// bl 0x82e86678
	ctx.lr = 0x825B92DC;
	sub_82E86678(ctx, base);
	// stw r3,8(r26)
	REX_STORE_U32(ctx.r26.u32 + 8, ctx.r3.u32);
	// mr r4,r17
	ctx.r4.u64 = ctx.r17.u64;
	// mr r3,r15
	ctx.r3.u64 = ctx.r15.u64;
	// bl 0x82e86678
	ctx.lr = 0x825B92EC;
	sub_82E86678(ctx, base);
	// lis r28,-31987
	ctx.r28.s64 = -2096300032;
	// stw r3,12(r26)
	REX_STORE_U32(ctx.r26.u32 + 12, ctx.r3.u32);
	// lwz r11,-276(r28)
	ctx.r11.u64 = REX_LOAD_U32(ctx.r28.u32 + -276);
	// cmplwi cr6,r11,0
	ctx.cr6.compare<uint32_t>(ctx.r11.u32, 0, ctx.xer);
	// bne cr6,0x825b9308
	if (!ctx.cr6.eq) goto loc_825B9308;
	// bl 0x828ab0e8
	ctx.lr = 0x825B9304;
	sub_828AB0E8(ctx, base);
	// lwz r11,-276(r28)
	ctx.r11.u64 = REX_LOAD_U32(ctx.r28.u32 + -276);
loc_825B9308:
	// lis r29,-31988
	ctx.r29.s64 = -2096365568;
	// lwz r9,4(r11)
	ctx.r9.u64 = REX_LOAD_U32(ctx.r11.u32 + 4);
	// lis r8,0
	ctx.r8.s64 = 0;
	// li r5,0
	ctx.r5.s64 = 0;
	// ori r30,r8,49588
	ctx.r30.u64 = ctx.r8.u64 | 49588;
	// mr r4,r21
	ctx.r4.u64 = ctx.r21.u64;
	// lwz r11,-10752(r29)
	ctx.r11.u64 = REX_LOAD_U32(ctx.r29.u32 + -10752);
	// mulli r10,r11,108
	ctx.r10.s64 = static_cast<int64_t>(ctx.r11.u64 * static_cast<uint64_t>(108));
	// lwzx r11,r9,r30
	ctx.r11.u64 = REX_LOAD_U32(ctx.r9.u32 + ctx.r30.u32);
	// add r11,r11,r10
	ctx.r11.u64 = ctx.r11.u64 + ctx.r10.u64;
	// addi r3,r11,12
	ctx.r3.s64 = ctx.r11.s64 + 12;
	// lwz r7,12(r11)
	ctx.r7.u64 = REX_LOAD_U32(ctx.r11.u32 + 12);
	// lwz r6,12(r7)
	ctx.r6.u64 = REX_LOAD_U32(ctx.r7.u32 + 12);
	// mtctr r6
	ctx.ctr.u64 = ctx.r6.u64;
	// bctrl 
	ctx.lr = 0x825B9344;
	REX_CALL_INDIRECT_FUNC(ctx.ctr.u32);
	// lwz r11,-276(r28)
	ctx.r11.u64 = REX_LOAD_U32(ctx.r28.u32 + -276);
	// cmplwi cr6,r11,0
	ctx.cr6.compare<uint32_t>(ctx.r11.u32, 0, ctx.xer);
	// bne cr6,0x825b9358
	if (!ctx.cr6.eq) goto loc_825B9358;
	// bl 0x828ab0e8
	ctx.lr = 0x825B9354;
	sub_828AB0E8(ctx, base);
	// lwz r11,-276(r28)
	ctx.r11.u64 = REX_LOAD_U32(ctx.r28.u32 + -276);
loc_825B9358:
	// lwz r9,4(r11)
	ctx.r9.u64 = REX_LOAD_U32(ctx.r11.u32 + 4);
	// li r5,0
	ctx.r5.s64 = 0;
	// lwz r11,-10752(r29)
	ctx.r11.u64 = REX_LOAD_U32(ctx.r29.u32 + -10752);
	// mr r4,r18
	ctx.r4.u64 = ctx.r18.u64;
	// mulli r10,r11,108
	ctx.r10.s64 = static_cast<int64_t>(ctx.r11.u64 * static_cast<uint64_t>(108));
	// lwzx r11,r9,r30
	ctx.r11.u64 = REX_LOAD_U32(ctx.r9.u32 + ctx.r30.u32);
	// add r11,r11,r10
	ctx.r11.u64 = ctx.r11.u64 + ctx.r10.u64;
	// addi r3,r11,12
	ctx.r3.s64 = ctx.r11.s64 + 12;
	// lwz r8,12(r11)
	ctx.r8.u64 = REX_LOAD_U32(ctx.r11.u32 + 12);
	// lwz r7,12(r8)
	ctx.r7.u64 = REX_LOAD_U32(ctx.r8.u32 + 12);
	// mtctr r7
	ctx.ctr.u64 = ctx.r7.u64;
	// bctrl 
	ctx.lr = 0x825B9388;
	REX_CALL_INDIRECT_FUNC(ctx.ctr.u32);
	// lwz r11,-276(r28)
	ctx.r11.u64 = REX_LOAD_U32(ctx.r28.u32 + -276);
	// cmplwi cr6,r11,0
	ctx.cr6.compare<uint32_t>(ctx.r11.u32, 0, ctx.xer);
	// bne cr6,0x825b939c
	if (!ctx.cr6.eq) goto loc_825B939C;
	// bl 0x828ab0e8
	ctx.lr = 0x825B9398;
	sub_828AB0E8(ctx, base);
	// lwz r11,-276(r28)
	ctx.r11.u64 = REX_LOAD_U32(ctx.r28.u32 + -276);
loc_825B939C:
	// lwz r9,4(r11)
	ctx.r9.u64 = REX_LOAD_U32(ctx.r11.u32 + 4);
	// li r5,0
	ctx.r5.s64 = 0;
	// lwz r11,-10752(r29)
	ctx.r11.u64 = REX_LOAD_U32(ctx.r29.u32 + -10752);
	// mr r4,r17
	ctx.r4.u64 = ctx.r17.u64;
	// mulli r10,r11,108
	ctx.r10.s64 = static_cast<int64_t>(ctx.r11.u64 * static_cast<uint64_t>(108));
	// lwzx r11,r9,r30
	ctx.r11.u64 = REX_LOAD_U32(ctx.r9.u32 + ctx.r30.u32);
	// add r11,r11,r10
	ctx.r11.u64 = ctx.r11.u64 + ctx.r10.u64;
	// addi r3,r11,12
	ctx.r3.s64 = ctx.r11.s64 + 12;
	// lwz r8,12(r11)
	ctx.r8.u64 = REX_LOAD_U32(ctx.r11.u32 + 12);
	// lwz r7,12(r8)
	ctx.r7.u64 = REX_LOAD_U32(ctx.r8.u32 + 12);
	// mtctr r7
	ctx.ctr.u64 = ctx.r7.u64;
	// bctrl 
	ctx.lr = 0x825B93CC;
	REX_CALL_INDIRECT_FUNC(ctx.ctr.u32);
	// b 0x825b9408
	goto loc_825B9408;
loc_825B93D0:
	// mr r3,r15
	ctx.r3.u64 = ctx.r15.u64;
	// bl 0x82e86550
	ctx.lr = 0x825B93D8;
	sub_82E86550(ctx, base);
	// stw r3,0(r26)
	REX_STORE_U32(ctx.r26.u32 + 0, ctx.r3.u32);
	// li r3,0
	ctx.r3.s64 = 0;
	// bl 0x82e86608
	ctx.lr = 0x825B93E4;
	sub_82E86608(ctx, base);
	// stw r3,4(r26)
	REX_STORE_U32(ctx.r26.u32 + 4, ctx.r3.u32);
	// li r3,0
	ctx.r3.s64 = 0;
	// bl 0x82e86608
	ctx.lr = 0x825B93F0;
	sub_82E86608(ctx, base);
	// stw r3,8(r26)
	REX_STORE_U32(ctx.r26.u32 + 8, ctx.r3.u32);
	// li r3,0
	ctx.r3.s64 = 0;
	// bl 0x82e86608
	ctx.lr = 0x825B93FC;
	sub_82E86608(ctx, base);
	// lis r11,0
	ctx.r11.s64 = 0;
	// stw r3,12(r26)
	REX_STORE_U32(ctx.r26.u32 + 12, ctx.r3.u32);
	// ori r30,r11,49588
	ctx.r30.u64 = ctx.r11.u64 | 49588;
loc_825B9408:
	// mr r4,r26
	ctx.r4.u64 = ctx.r26.u64;
	// li r3,4
	ctx.r3.s64 = 4;
	// bl 0x82e86678
	ctx.lr = 0x825B9414;
	sub_82E86678(ctx, base);
	// lwz r11,-276(r28)
	ctx.r11.u64 = REX_LOAD_U32(ctx.r28.u32 + -276);
	// mr r31,r3
	ctx.r31.u64 = ctx.r3.u64;
	// cmplwi cr6,r11,0
	ctx.cr6.compare<uint32_t>(ctx.r11.u32, 0, ctx.xer);
	// bne cr6,0x825b942c
	if (!ctx.cr6.eq) goto loc_825B942C;
	// bl 0x828ab0e8
	ctx.lr = 0x825B9428;
	sub_828AB0E8(ctx, base);
	// lwz r11,-276(r28)
	ctx.r11.u64 = REX_LOAD_U32(ctx.r28.u32 + -276);
loc_825B942C:
	// lwz r9,4(r11)
	ctx.r9.u64 = REX_LOAD_U32(ctx.r11.u32 + 4);
	// li r5,0
	ctx.r5.s64 = 0;
	// lwz r11,-10752(r29)
	ctx.r11.u64 = REX_LOAD_U32(ctx.r29.u32 + -10752);
	// mr r4,r26
	ctx.r4.u64 = ctx.r26.u64;
	// mulli r10,r11,108
	ctx.r10.s64 = static_cast<int64_t>(ctx.r11.u64 * static_cast<uint64_t>(108));
	// lwzx r11,r9,r30
	ctx.r11.u64 = REX_LOAD_U32(ctx.r9.u32 + ctx.r30.u32);
	// add r11,r11,r10
	ctx.r11.u64 = ctx.r11.u64 + ctx.r10.u64;
	// addi r3,r11,12
	ctx.r3.s64 = ctx.r11.s64 + 12;
	// lwz r8,12(r11)
	ctx.r8.u64 = REX_LOAD_U32(ctx.r11.u32 + 12);
	// lwz r7,12(r8)
	ctx.r7.u64 = REX_LOAD_U32(ctx.r8.u32 + 12);
	// mtctr r7
	ctx.ctr.u64 = ctx.r7.u64;
	// bctrl 
	ctx.lr = 0x825B945C;
	REX_CALL_INDIRECT_FUNC(ctx.ctr.u32);
	// mr r3,r31
	ctx.r3.u64 = ctx.r31.u64;
	// addi r1,r1,544
	ctx.r1.s64 = ctx.r1.s64 + 544;
	// b 0x82f52130
	__restgprlr_14(ctx, base);
	return;
}
// END copy of generated sub_825B8FE8

// row text arrays sized by a walk of the whole map
// BEGIN copy of generated sub_825C3E20
void ListingRowText([[maybe_unused]] PPCContext& __restrict ctx, uint8_t* base) {
	REX_FUNC_PROLOGUE();
	uint32_t ea{};
	// mflr r12
	ctx.r12.u64 = ctx.lr;
	// bl 0x82f520e0
	ctx.lr = 0x825C3E28;
	__savegprlr_14(ctx, base);
	// stwu r1,-544(r1)
	ea = -544 + ctx.r1.u32;
	REX_STORE_U32(ea, ctx.r1.u32);
	ctx.r1.u32 = ea;
	// bl 0x824ad240
	ctx.lr = 0x825C3E30;
	sub_824AD240(ctx, base);
	// lis r11,-31987
	ctx.r11.s64 = -2096300032;
	// li r16,0
	ctx.r16.s64 = 0;
	// mr r17,r16
	ctx.r17.u64 = ctx.r16.u64;
	// lwz r11,-620(r11)
	ctx.r11.u64 = REX_LOAD_U32(ctx.r11.u32 + -620);
	// lwz r10,220(r11)
	ctx.r10.u64 = REX_LOAD_U32(ctx.r11.u32 + 220);
	// lwz r28,552(r10)
	ctx.r28.u64 = REX_LOAD_U32(ctx.r10.u32 + 552);
	// addi r14,r28,8
	ctx.r14.s64 = ctx.r28.s64 + 8;
	// lwz r30,12(r28)
	ctx.r30.u64 = REX_LOAD_U32(ctx.r28.u32 + 12);
	// cmplw cr6,r30,r14
	ctx.cr6.compare<uint32_t>(ctx.r30.u32, ctx.r14.u32, ctx.xer);
	// beq cr6,0x825c3ea8
	if (ctx.cr6.eq) goto loc_825C3EA8;
loc_825C3E58:
	// lwz r31,20(r30)
	ctx.r31.u64 = REX_LOAD_U32(ctx.r30.u32 + 20);
	// mr r3,r31
	ctx.r3.u64 = ctx.r31.u64;
	// lwz r11,0(r31)
	ctx.r11.u64 = REX_LOAD_U32(ctx.r31.u32 + 0);
	// lwz r10,8(r11)
	ctx.r10.u64 = REX_LOAD_U32(ctx.r11.u32 + 8);
	// mtctr r10
	ctx.ctr.u64 = ctx.r10.u64;
	// bctrl 
	ctx.lr = 0x825C3E70;
	REX_CALL_INDIRECT_FUNC(ctx.ctr.u32);
	// cmplwi cr6,r3,0
	ctx.cr6.compare<uint32_t>(ctx.r3.u32, 0, ctx.xer);
	// beq cr6,0x825c3e94
	if (ctx.cr6.eq) goto loc_825C3E94;
	// lwz r11,0(r31)
	ctx.r11.u64 = REX_LOAD_U32(ctx.r31.u32 + 0);
	// mr r3,r31
	ctx.r3.u64 = ctx.r31.u64;
	// lwz r10,8(r11)
	ctx.r10.u64 = REX_LOAD_U32(ctx.r11.u32 + 8);
	// mtctr r10
	ctx.ctr.u64 = ctx.r10.u64;
	// bctrl 
	ctx.lr = 0x825C3E8C;
	REX_CALL_INDIRECT_FUNC(ctx.ctr.u32);
	// add r11,r3,r17
	ctx.r11.u64 = ctx.r3.u64 + ctx.r17.u64;
	// addi r17,r11,1
	ctx.r17.s64 = ctx.r11.s64 + 1;
loc_825C3E94:
	// mr r3,r30
	ctx.r3.u64 = ctx.r30.u64;
	// bl 0x82b0ebf0
	ctx.lr = 0x825C3E9C;
	sub_82B0EBF0(ctx, base);
	// mr r30,r3
	ctx.r30.u64 = ctx.r3.u64;
	// cmplw cr6,r3,r14
	ctx.cr6.compare<uint32_t>(ctx.r3.u32, ctx.r14.u32, ctx.xer);
	// bne cr6,0x825c3e58
	if (!ctx.cr6.eq) goto loc_825C3E58;
loc_825C3EA8:
	// lis r11,-32222
	ctx.r11.s64 = -2111700992;
	// lis r31,-31997
	ctx.r31.s64 = -2096955392;
	// addi r21,r11,9752
	ctx.r21.s64 = ctx.r11.s64 + 9752;
	// li r6,1
	ctx.r6.s64 = 1;
	// li r3,12
	ctx.r3.s64 = 12;
	// addi r5,r21,-80
	ctx.r5.s64 = ctx.r21.s64 + -80;
	// lwz r4,25188(r31)
	ctx.r4.u64 = REX_LOAD_U32(ctx.r31.u32 + 25188);
	// bl 0x828aac28
	ctx.lr = 0x825C3EC8;
	sub_828AAC28(ctx, base);
	// mr r15,r3
	ctx.r15.u64 = ctx.r3.u64;
	// cmplwi cr6,r17,0
	ctx.cr6.compare<uint32_t>(ctx.r17.u32, 0, ctx.xer);
	// beq cr6,0x825c40d0
	if (ctx.cr6.eq) goto loc_825C40D0;
	// lis r11,16383
	ctx.r11.s64 = 1073676288;
	// li r29,-1
	ctx.r29.s64 = -1;
	// ori r30,r11,65535
	ctx.r30.u64 = ctx.r11.u64 | 65535;
	// rlwinm r3,r17,2,0,29
	ctx.r3.u64 = __builtin_rotateleft64(ctx.r17.u32 | (ctx.r17.u64 << 32), 2) & 0xFFFFFFFC;
	// cmplw cr6,r17,r30
	ctx.cr6.compare<uint32_t>(ctx.r17.u32, ctx.r30.u32, ctx.xer);
	// ble cr6,0x825c3ef0
	if (!ctx.cr6.gt) goto loc_825C3EF0;
	// mr r3,r29
	ctx.r3.u64 = ctx.r29.u64;
loc_825C3EF0:
	// addi r5,r21,-68
	ctx.r5.s64 = ctx.r21.s64 + -68;
	// lwz r4,25188(r31)
	ctx.r4.u64 = REX_LOAD_U32(ctx.r31.u32 + 25188);
	// li r6,1
	ctx.r6.s64 = 1;
	// bl 0x828aac28
	ctx.lr = 0x825C3F00;
	sub_828AAC28(ctx, base);
	// mr r23,r3
	ctx.r23.u64 = ctx.r3.u64;
	// cmplw cr6,r17,r30
	ctx.cr6.compare<uint32_t>(ctx.r17.u32, ctx.r30.u32, ctx.xer);
	// rlwinm r3,r17,2,0,29
	ctx.r3.u64 = __builtin_rotateleft64(ctx.r17.u32 | (ctx.r17.u64 << 32), 2) & 0xFFFFFFFC;
	// ble cr6,0x825c3f14
	if (!ctx.cr6.gt) goto loc_825C3F14;
	// mr r3,r29
	ctx.r3.u64 = ctx.r29.u64;
loc_825C3F14:
	// addi r5,r21,-56
	ctx.r5.s64 = ctx.r21.s64 + -56;
	// lwz r4,25188(r31)
	ctx.r4.u64 = REX_LOAD_U32(ctx.r31.u32 + 25188);
	// li r6,1
	ctx.r6.s64 = 1;
	// bl 0x828aac28
	ctx.lr = 0x825C3F24;
	sub_828AAC28(ctx, base);
	// lis r11,-31987
	ctx.r11.s64 = -2096300032;
	// mr r22,r3
	ctx.r22.u64 = ctx.r3.u64;
	// mr r25,r16
	ctx.r25.u64 = ctx.r16.u64;
	// mr r19,r16
	ctx.r19.u64 = ctx.r16.u64;
	// addi r18,r28,4
	ctx.r18.s64 = ctx.r28.s64 + 4;
	// lis r20,-31992
	ctx.r20.s64 = -2096627712;
	// addi r30,r11,-6160
	ctx.r30.s64 = ctx.r11.s64 + -6160;
loc_825C3F40:
	// stw r19,112(r1)
	REX_STORE_U32(ctx.r1.u32 + 112, ctx.r19.u32);
	// addi r5,r1,112
	ctx.r5.s64 = ctx.r1.s64 + 112;
	// mr r4,r18
	ctx.r4.u64 = ctx.r18.u64;
	// addi r3,r1,116
	ctx.r3.s64 = ctx.r1.s64 + 116;
	// bl 0x82657938
	ctx.lr = 0x825C3F54;
	sub_82657938(ctx, base);
	// lwz r11,0(r3)
	ctx.r11.u64 = REX_LOAD_U32(ctx.r3.u32 + 0);
	// mr r26,r16
	ctx.r26.u64 = ctx.r16.u64;
	// cmplw cr6,r11,r14
	ctx.cr6.compare<uint32_t>(ctx.r11.u32, ctx.r14.u32, ctx.xer);
	// beq cr6,0x825c3f68
	if (ctx.cr6.eq) goto loc_825C3F68;
	// lwz r26,20(r11)
	ctx.r26.u64 = REX_LOAD_U32(ctx.r11.u32 + 20);
loc_825C3F68:
	// lwz r11,0(r26)
	ctx.r11.u64 = REX_LOAD_U32(ctx.r26.u32 + 0);
	// mr r3,r26
	ctx.r3.u64 = ctx.r26.u64;
	// lwz r10,8(r11)
	ctx.r10.u64 = REX_LOAD_U32(ctx.r11.u32 + 8);
	// mtctr r10
	ctx.ctr.u64 = ctx.r10.u64;
	// bctrl 
	ctx.lr = 0x825C3F7C;
	REX_CALL_INDIRECT_FUNC(ctx.ctr.u32);
	// mr r27,r3
	ctx.r27.u64 = ctx.r3.u64;
	// cmplwi cr6,r3,0
	ctx.cr6.compare<uint32_t>(ctx.r3.u32, 0, ctx.xer);
	// beq cr6,0x825c408c
	if (ctx.cr6.eq) goto loc_825C408C;
	// mr r3,r30
	ctx.r3.u64 = ctx.r30.u64;
	// lwz r31,4(r26)
	ctx.r31.u64 = REX_LOAD_U32(ctx.r26.u32 + 4);
	// bl 0x82f9cb44
	ctx.lr = 0x825C3F94;
	__imp__RtlEnterCriticalSection(ctx, base);
	// mr r3,r31
	ctx.r3.u64 = ctx.r31.u64;
	// bl 0x82e5e958
	ctx.lr = 0x825C3F9C;
	sub_82E5E958(ctx, base);
	// mr r31,r3
	ctx.r31.u64 = ctx.r3.u64;
	// mr r3,r30
	ctx.r3.u64 = ctx.r30.u64;
	// bl 0x82f9cb54
	ctx.lr = 0x825C3FA8;
	__imp__RtlLeaveCriticalSection(ctx, base);
	// rlwinm r29,r25,2,0,29
	ctx.r29.u64 = __builtin_rotateleft64(ctx.r25.u32 | (ctx.r25.u64 << 32), 2) & 0xFFFFFFFC;
	// li r3,1
	ctx.r3.s64 = 1;
	// stwx r31,r29,r23
	REX_STORE_U32(ctx.r29.u32 + ctx.r23.u32, ctx.r31.u32);
	// bl 0x82e86608
	ctx.lr = 0x825C3FB8;
	sub_82E86608(ctx, base);
	// stwx r3,r29,r22
	REX_STORE_U32(ctx.r29.u32 + ctx.r22.u32, ctx.r3.u32);
	// addi r25,r25,1
	ctx.r25.s64 = ctx.r25.s64 + 1;
	// mr r29,r16
	ctx.r29.u64 = ctx.r16.u64;
	// cmplwi cr6,r27,0
	ctx.cr6.compare<uint32_t>(ctx.r27.u32, 0, ctx.xer);
	// beq cr6,0x825c408c
	if (ctx.cr6.eq) goto loc_825C408C;
	// rlwinm r11,r25,2,0,29
	ctx.r11.u64 = __builtin_rotateleft64(ctx.r25.u32 | (ctx.r25.u64 << 32), 2) & 0xFFFFFFFC;
	// subf r24,r23,r22
	ctx.r24.u64 = ctx.r22.u64 - ctx.r23.u64;
	// add r31,r11,r23
	ctx.r31.u64 = ctx.r11.u64 + ctx.r23.u64;
	// add r25,r27,r25
	ctx.r25.u64 = ctx.r27.u64 + ctx.r25.u64;
loc_825C3FDC:
	// lwz r11,0(r26)
	ctx.r11.u64 = REX_LOAD_U32(ctx.r26.u32 + 0);
	// mr r4,r29
	ctx.r4.u64 = ctx.r29.u64;
	// mr r3,r26
	ctx.r3.u64 = ctx.r26.u64;
	// lwz r10,12(r11)
	ctx.r10.u64 = REX_LOAD_U32(ctx.r11.u32 + 12);
	// mtctr r10
	ctx.ctr.u64 = ctx.r10.u64;
	// bctrl 
	ctx.lr = 0x825C3FF4;
	REX_CALL_INDIRECT_FUNC(ctx.ctr.u32);
	// lwz r9,0(r26)
	ctx.r9.u64 = REX_LOAD_U32(ctx.r26.u32 + 0);
	// mr r28,r3
	ctx.r28.u64 = ctx.r3.u64;
	// mr r4,r29
	ctx.r4.u64 = ctx.r29.u64;
	// mr r3,r26
	ctx.r3.u64 = ctx.r26.u64;
	// lwz r8,40(r9)
	ctx.r8.u64 = REX_LOAD_U32(ctx.r9.u32 + 40);
	// mtctr r8
	ctx.ctr.u64 = ctx.r8.u64;
	// bctrl 
	ctx.lr = 0x825C4010;
	REX_CALL_INDIRECT_FUNC(ctx.ctr.u32);
	// clrlwi r7,r3,24
	ctx.r7.u64 = ctx.r3.u32 & 0xFF;
	// cmplwi cr6,r7,0
	ctx.cr6.compare<uint32_t>(ctx.r7.u32, 0, ctx.xer);
	// bne cr6,0x825c4044
	if (!ctx.cr6.eq) goto loc_825C4044;
	// stb r16,128(r1)
	REX_STORE_U8(ctx.r1.u32 + 128, ctx.r16.u8);
	// addi r5,r21,-44
	ctx.r5.s64 = ctx.r21.s64 + -44;
	// mr r6,r28
	ctx.r6.u64 = ctx.r28.u64;
	// li r4,256
	ctx.r4.s64 = 256;
	// addi r3,r1,128
	ctx.r3.s64 = ctx.r1.s64 + 128;
	// bl 0x82aeabb0
	ctx.lr = 0x825C4034;
	sub_82AEABB0(ctx, base);
	// mr r3,r30
	ctx.r3.u64 = ctx.r30.u64;
	// bl 0x82f9cb44
	ctx.lr = 0x825C403C;
	__imp__RtlEnterCriticalSection(ctx, base);
	// addi r3,r1,128
	ctx.r3.s64 = ctx.r1.s64 + 128;
	// b 0x825c4050
	goto loc_825C4050;
loc_825C4044:
	// mr r3,r30
	ctx.r3.u64 = ctx.r30.u64;
	// bl 0x82f9cb44
	ctx.lr = 0x825C404C;
	__imp__RtlEnterCriticalSection(ctx, base);
	// mr r3,r28
	ctx.r3.u64 = ctx.r28.u64;
loc_825C4050:
	// bl 0x82e5e958
	ctx.lr = 0x825C4054;
	sub_82E5E958(ctx, base);
	// mr r28,r3
	ctx.r28.u64 = ctx.r3.u64;
	// mr r3,r30
	ctx.r3.u64 = ctx.r30.u64;
	// bl 0x82f9cb54
	ctx.lr = 0x825C4060;
	__imp__RtlLeaveCriticalSection(ctx, base);
	// stw r28,0(r31)
	REX_STORE_U32(ctx.r31.u32 + 0, ctx.r28.u32);
	// mr r3,r30
	ctx.r3.u64 = ctx.r30.u64;
	// bl 0x82f9cb44
	ctx.lr = 0x825C406C;
	__imp__RtlEnterCriticalSection(ctx, base);
	// mr r3,r30
	ctx.r3.u64 = ctx.r30.u64;
	// lwz r28,21948(r20)
	ctx.r28.u64 = REX_LOAD_U32(ctx.r20.u32 + 21948);
	// bl 0x82f9cb54
	ctx.lr = 0x825C4078;
	__imp__RtlLeaveCriticalSection(ctx, base);
	// addi r29,r29,1
	ctx.r29.s64 = ctx.r29.s64 + 1;
	// stwx r28,r24,r31
	REX_STORE_U32(ctx.r24.u32 + ctx.r31.u32, ctx.r28.u32);
	// addi r31,r31,4
	ctx.r31.s64 = ctx.r31.s64 + 4;
	// cmplw cr6,r29,r27
	ctx.cr6.compare<uint32_t>(ctx.r29.u32, ctx.r27.u32, ctx.xer);
	// blt cr6,0x825c3fdc
	if (ctx.cr6.lt) goto loc_825C3FDC;
loc_825C408C:
	// addi r19,r19,1
	ctx.r19.s64 = ctx.r19.s64 + 1;
	// cmpwi cr6,r19,6
	ctx.cr6.compare<int32_t>(ctx.r19.s32, 7, ctx.xer);  // was 6: slots 0..5, now 0..6 (Pedestrians)
	// blt cr6,0x825c3f40
	if (ctx.cr6.lt) goto loc_825C3F40;
	// mr r3,r30
	ctx.r3.u64 = ctx.r30.u64;
	// bl 0x82f9cb44
	ctx.lr = 0x825C40A0;
	__imp__RtlEnterCriticalSection(ctx, base);
	// mr r3,r17
	ctx.r3.u64 = ctx.r17.u64;
	// bl 0x82e5c7d8
	ctx.lr = 0x825C40A8;
	sub_82E5C7D8(ctx, base);
	// mr r31,r3
	ctx.r31.u64 = ctx.r3.u64;
	// mr r3,r30
	ctx.r3.u64 = ctx.r30.u64;
	// bl 0x82f9cb54
	ctx.lr = 0x825C40B4;
	__imp__RtlLeaveCriticalSection(ctx, base);
	// stw r31,0(r15)
	REX_STORE_U32(ctx.r15.u32 + 0, ctx.r31.u32);
	// mr r4,r23
	ctx.r4.u64 = ctx.r23.u64;
	// mr r3,r17
	ctx.r3.u64 = ctx.r17.u64;
	// bl 0x82e86678
	ctx.lr = 0x825C40C4;
	sub_82E86678(ctx, base);
	// stw r3,4(r15)
	REX_STORE_U32(ctx.r15.u32 + 4, ctx.r3.u32);
	// mr r3,r17
	ctx.r3.u64 = ctx.r17.u64;
	// b 0x825c4154
	goto loc_825C4154;
loc_825C40D0:
	// addi r5,r21,-36
	ctx.r5.s64 = ctx.r21.s64 + -36;
	// lwz r4,25188(r31)
	ctx.r4.u64 = REX_LOAD_U32(ctx.r31.u32 + 25188);
	// li r6,1
	ctx.r6.s64 = 1;
	// li r3,8
	ctx.r3.s64 = 8;
	// bl 0x828aac28
	ctx.lr = 0x825C40E4;
	sub_828AAC28(ctx, base);
	// mr r23,r3
	ctx.r23.u64 = ctx.r3.u64;
	// addi r5,r21,-24
	ctx.r5.s64 = ctx.r21.s64 + -24;
	// lwz r4,25188(r31)
	ctx.r4.u64 = REX_LOAD_U32(ctx.r31.u32 + 25188);
	// li r6,1
	ctx.r6.s64 = 1;
	// li r3,8
	ctx.r3.s64 = 8;
	// bl 0x828aac28
	ctx.lr = 0x825C40FC;
	sub_828AAC28(ctx, base);
	// addi r11,r21,-12
	ctx.r11.s64 = ctx.r21.s64 + -12;
	// mr r22,r3
	ctx.r22.u64 = ctx.r3.u64;
	// mr r3,r11
	ctx.r3.u64 = ctx.r11.u64;
	// bl 0x82e864f8
	ctx.lr = 0x825C410C;
	sub_82E864F8(ctx, base);
	// stw r3,0(r23)
	REX_STORE_U32(ctx.r23.u32 + 0, ctx.r3.u32);
	// li r3,1
	ctx.r3.s64 = 1;
	// bl 0x82e86608
	ctx.lr = 0x825C4118;
	sub_82E86608(ctx, base);
	// stw r3,0(r22)
	REX_STORE_U32(ctx.r22.u32 + 0, ctx.r3.u32);
	// mr r3,r21
	ctx.r3.u64 = ctx.r21.u64;
	// bl 0x82e864f8
	ctx.lr = 0x825C4124;
	sub_82E864F8(ctx, base);
	// stw r3,4(r23)
	REX_STORE_U32(ctx.r23.u32 + 4, ctx.r3.u32);
	// li r3,0
	ctx.r3.s64 = 0;
	// bl 0x82e86608
	ctx.lr = 0x825C4130;
	sub_82E86608(ctx, base);
	// stw r3,4(r22)
	REX_STORE_U32(ctx.r22.u32 + 4, ctx.r3.u32);
	// li r3,2
	ctx.r3.s64 = 2;
	// bl 0x82e86550
	ctx.lr = 0x825C413C;
	sub_82E86550(ctx, base);
	// stw r3,0(r15)
	REX_STORE_U32(ctx.r15.u32 + 0, ctx.r3.u32);
	// mr r4,r23
	ctx.r4.u64 = ctx.r23.u64;
	// li r3,2
	ctx.r3.s64 = 2;
	// bl 0x82e86678
	ctx.lr = 0x825C414C;
	sub_82E86678(ctx, base);
	// stw r3,4(r15)
	REX_STORE_U32(ctx.r15.u32 + 4, ctx.r3.u32);
	// li r3,2
	ctx.r3.s64 = 2;
loc_825C4154:
	// mr r4,r22
	ctx.r4.u64 = ctx.r22.u64;
	// bl 0x82e86678
	ctx.lr = 0x825C415C;
	sub_82E86678(ctx, base);
	// stw r3,8(r15)
	REX_STORE_U32(ctx.r15.u32 + 8, ctx.r3.u32);
	// mr r4,r15
	ctx.r4.u64 = ctx.r15.u64;
	// li r3,3
	ctx.r3.s64 = 3;
	// bl 0x82e86678
	ctx.lr = 0x825C416C;
	sub_82E86678(ctx, base);
	// lis r29,-31987
	ctx.r29.s64 = -2096300032;
	// mr r28,r3
	ctx.r28.u64 = ctx.r3.u64;
	// lwz r11,-276(r29)
	ctx.r11.u64 = REX_LOAD_U32(ctx.r29.u32 + -276);
	// cmplwi cr6,r11,0
	ctx.cr6.compare<uint32_t>(ctx.r11.u32, 0, ctx.xer);
	// bne cr6,0x825c4188
	if (!ctx.cr6.eq) goto loc_825C4188;
	// bl 0x828ab0e8
	ctx.lr = 0x825C4184;
	sub_828AB0E8(ctx, base);
	// lwz r11,-276(r29)
	ctx.r11.u64 = REX_LOAD_U32(ctx.r29.u32 + -276);
loc_825C4188:
	// lis r9,0
	ctx.r9.s64 = 0;
	// lwz r10,4(r11)
	ctx.r10.u64 = REX_LOAD_U32(ctx.r11.u32 + 4);
	// lis r30,-31988
	ctx.r30.s64 = -2096365568;
	// ori r31,r9,49588
	ctx.r31.u64 = ctx.r9.u64 | 49588;
	// li r5,0
	ctx.r5.s64 = 0;
	// mr r4,r23
	ctx.r4.u64 = ctx.r23.u64;
	// lwz r11,-10752(r30)
	ctx.r11.u64 = REX_LOAD_U32(ctx.r30.u32 + -10752);
	// lwzx r10,r10,r31
	ctx.r10.u64 = REX_LOAD_U32(ctx.r10.u32 + ctx.r31.u32);
	// mulli r11,r11,108
	ctx.r11.s64 = static_cast<int64_t>(ctx.r11.u64 * static_cast<uint64_t>(108));
	// add r11,r10,r11
	ctx.r11.u64 = ctx.r10.u64 + ctx.r11.u64;
	// addi r3,r11,12
	ctx.r3.s64 = ctx.r11.s64 + 12;
	// lwz r8,12(r11)
	ctx.r8.u64 = REX_LOAD_U32(ctx.r11.u32 + 12);
	// lwz r7,12(r8)
	ctx.r7.u64 = REX_LOAD_U32(ctx.r8.u32 + 12);
	// mtctr r7
	ctx.ctr.u64 = ctx.r7.u64;
	// bctrl 
	ctx.lr = 0x825C41C4;
	REX_CALL_INDIRECT_FUNC(ctx.ctr.u32);
	// lwz r11,-276(r29)
	ctx.r11.u64 = REX_LOAD_U32(ctx.r29.u32 + -276);
	// cmplwi cr6,r11,0
	ctx.cr6.compare<uint32_t>(ctx.r11.u32, 0, ctx.xer);
	// bne cr6,0x825c41d8
	if (!ctx.cr6.eq) goto loc_825C41D8;
	// bl 0x828ab0e8
	ctx.lr = 0x825C41D4;
	sub_828AB0E8(ctx, base);
	// lwz r11,-276(r29)
	ctx.r11.u64 = REX_LOAD_U32(ctx.r29.u32 + -276);
loc_825C41D8:
	// lwz r9,4(r11)
	ctx.r9.u64 = REX_LOAD_U32(ctx.r11.u32 + 4);
	// li r5,0
	ctx.r5.s64 = 0;
	// lwz r11,-10752(r30)
	ctx.r11.u64 = REX_LOAD_U32(ctx.r30.u32 + -10752);
	// mr r4,r22
	ctx.r4.u64 = ctx.r22.u64;
	// mulli r10,r11,108
	ctx.r10.s64 = static_cast<int64_t>(ctx.r11.u64 * static_cast<uint64_t>(108));
	// lwzx r11,r9,r31
	ctx.r11.u64 = REX_LOAD_U32(ctx.r9.u32 + ctx.r31.u32);
	// add r11,r11,r10
	ctx.r11.u64 = ctx.r11.u64 + ctx.r10.u64;
	// addi r3,r11,12
	ctx.r3.s64 = ctx.r11.s64 + 12;
	// lwz r8,12(r11)
	ctx.r8.u64 = REX_LOAD_U32(ctx.r11.u32 + 12);
	// lwz r7,12(r8)
	ctx.r7.u64 = REX_LOAD_U32(ctx.r8.u32 + 12);
	// mtctr r7
	ctx.ctr.u64 = ctx.r7.u64;
	// bctrl 
	ctx.lr = 0x825C4208;
	REX_CALL_INDIRECT_FUNC(ctx.ctr.u32);
	// lwz r11,-276(r29)
	ctx.r11.u64 = REX_LOAD_U32(ctx.r29.u32 + -276);
	// cmplwi cr6,r11,0
	ctx.cr6.compare<uint32_t>(ctx.r11.u32, 0, ctx.xer);
	// bne cr6,0x825c421c
	if (!ctx.cr6.eq) goto loc_825C421C;
	// bl 0x828ab0e8
	ctx.lr = 0x825C4218;
	sub_828AB0E8(ctx, base);
	// lwz r11,-276(r29)
	ctx.r11.u64 = REX_LOAD_U32(ctx.r29.u32 + -276);
loc_825C421C:
	// lwz r9,4(r11)
	ctx.r9.u64 = REX_LOAD_U32(ctx.r11.u32 + 4);
	// li r5,0
	ctx.r5.s64 = 0;
	// lwz r11,-10752(r30)
	ctx.r11.u64 = REX_LOAD_U32(ctx.r30.u32 + -10752);
	// mr r4,r15
	ctx.r4.u64 = ctx.r15.u64;
	// mulli r10,r11,108
	ctx.r10.s64 = static_cast<int64_t>(ctx.r11.u64 * static_cast<uint64_t>(108));
	// lwzx r11,r9,r31
	ctx.r11.u64 = REX_LOAD_U32(ctx.r9.u32 + ctx.r31.u32);
	// add r11,r11,r10
	ctx.r11.u64 = ctx.r11.u64 + ctx.r10.u64;
	// addi r3,r11,12
	ctx.r3.s64 = ctx.r11.s64 + 12;
	// lwz r8,12(r11)
	ctx.r8.u64 = REX_LOAD_U32(ctx.r11.u32 + 12);
	// lwz r7,12(r8)
	ctx.r7.u64 = REX_LOAD_U32(ctx.r8.u32 + 12);
	// mtctr r7
	ctx.ctr.u64 = ctx.r7.u64;
	// bctrl 
	ctx.lr = 0x825C424C;
	REX_CALL_INDIRECT_FUNC(ctx.ctr.u32);
	// mr r3,r28
	ctx.r3.u64 = ctx.r28.u64;
	// addi r1,r1,544
	ctx.r1.s64 = ctx.r1.s64 + 544;
	// b 0x82f52130
	__restgprlr_14(ctx, base);
	return;
}
// END copy of generated sub_825C3E20

// another screen: row -> (source, index)
// BEGIN copy of generated sub_82654F10
void ListingRowSource([[maybe_unused]] PPCContext& __restrict ctx, uint8_t* base) {
	REX_FUNC_PROLOGUE();
	uint32_t ea{};
	// mflr r12
	ctx.r12.u64 = ctx.lr;
	// bl 0x82f5210c
	ctx.lr = 0x82654F18;
	__savegprlr_25(ctx, base);
	// stwu r1,-160(r1)
	ea = -160 + ctx.r1.u32;
	REX_STORE_U32(ea, ctx.r1.u32);
	ctx.r1.u32 = ea;
	// lis r11,-31987
	ctx.r11.s64 = -2096300032;
	// mr r28,r3
	ctx.r28.u64 = ctx.r3.u64;
	// mr r25,r4
	ctx.r25.u64 = ctx.r4.u64;
	// li r30,0
	ctx.r30.s64 = 0;
	// li r29,0
	ctx.r29.s64 = 0;
	// lwz r11,-620(r11)
	ctx.r11.u64 = REX_LOAD_U32(ctx.r11.u32 + -620);
	// lwz r10,220(r11)
	ctx.r10.u64 = REX_LOAD_U32(ctx.r11.u32 + 220);
	// lwz r11,552(r10)
	ctx.r11.u64 = REX_LOAD_U32(ctx.r10.u32 + 552);
	// addi r27,r11,4
	ctx.r27.s64 = ctx.r11.s64 + 4;
	// addi r26,r11,8
	ctx.r26.s64 = ctx.r11.s64 + 8;
loc_82654F44:
	// stw r29,80(r1)
	REX_STORE_U32(ctx.r1.u32 + 80, ctx.r29.u32);
	// addi r5,r1,80
	ctx.r5.s64 = ctx.r1.s64 + 80;
	// mr r4,r27
	ctx.r4.u64 = ctx.r27.u64;
	// addi r3,r1,84
	ctx.r3.s64 = ctx.r1.s64 + 84;
	// bl 0x82657938
	ctx.lr = 0x82654F58;
	sub_82657938(ctx, base);
	// lwz r11,0(r3)
	ctx.r11.u64 = REX_LOAD_U32(ctx.r3.u32 + 0);
	// li r31,0
	ctx.r31.s64 = 0;
	// cmplw cr6,r11,r26
	ctx.cr6.compare<uint32_t>(ctx.r11.u32, ctx.r26.u32, ctx.xer);
	// beq cr6,0x82654f6c
	if (ctx.cr6.eq) goto loc_82654F6C;
	// lwz r31,20(r11)
	ctx.r31.u64 = REX_LOAD_U32(ctx.r11.u32 + 20);
loc_82654F6C:
	// lwz r11,0(r31)
	ctx.r11.u64 = REX_LOAD_U32(ctx.r31.u32 + 0);
	// mr r3,r31
	ctx.r3.u64 = ctx.r31.u64;
	// lwz r10,8(r11)
	ctx.r10.u64 = REX_LOAD_U32(ctx.r11.u32 + 8);
	// mtctr r10
	ctx.ctr.u64 = ctx.r10.u64;
	// bctrl 
	ctx.lr = 0x82654F80;
	REX_CALL_INDIRECT_FUNC(ctx.ctr.u32);
	// cmplwi cr6,r3,0
	ctx.cr6.compare<uint32_t>(ctx.r3.u32, 0, ctx.xer);
	// beq cr6,0x82654fb0
	if (ctx.cr6.eq) goto loc_82654FB0;
	// lwz r11,0(r31)
	ctx.r11.u64 = REX_LOAD_U32(ctx.r31.u32 + 0);
	// mr r3,r31
	ctx.r3.u64 = ctx.r31.u64;
	// lwz r10,8(r11)
	ctx.r10.u64 = REX_LOAD_U32(ctx.r11.u32 + 8);
	// mtctr r10
	ctx.ctr.u64 = ctx.r10.u64;
	// bctrl 
	ctx.lr = 0x82654F9C;
	REX_CALL_INDIRECT_FUNC(ctx.ctr.u32);
	// addi r11,r3,1
	ctx.r11.s64 = ctx.r3.s64 + 1;
	// add r11,r11,r30
	ctx.r11.u64 = ctx.r11.u64 + ctx.r30.u64;
	// cmplw cr6,r11,r28
	ctx.cr6.compare<uint32_t>(ctx.r11.u32, ctx.r28.u32, ctx.xer);
	// bgt cr6,0x82654fc8
	if (ctx.cr6.gt) goto loc_82654FC8;
	// mr r30,r11
	ctx.r30.u64 = ctx.r11.u64;
loc_82654FB0:
	// addi r29,r29,1
	ctx.r29.s64 = ctx.r29.s64 + 1;
	// cmpwi cr6,r29,6
	ctx.cr6.compare<int32_t>(ctx.r29.s32, 7, ctx.xer);  // was 6: slots 0..5, now 0..6 (Pedestrians)
	// blt cr6,0x82654f44
	if (ctx.cr6.lt) goto loc_82654F44;
	// li r3,0
	ctx.r3.s64 = 0;
	// addi r1,r1,160
	ctx.r1.s64 = ctx.r1.s64 + 160;
	// b 0x82f5215c
	__restgprlr_25(ctx, base);
	return;
loc_82654FC8:
	// subf r11,r30,r28
	ctx.r11.u64 = ctx.r28.u64 - ctx.r30.u64;
	// mr r3,r31
	ctx.r3.u64 = ctx.r31.u64;
	// addi r11,r11,-1
	ctx.r11.s64 = ctx.r11.s64 + -1;
	// stw r11,0(r25)
	REX_STORE_U32(ctx.r25.u32 + 0, ctx.r11.u32);
	// addi r1,r1,160
	ctx.r1.s64 = ctx.r1.s64 + 160;
	// b 0x82f5215c
	__restgprlr_25(ctx, base);
	return;
}
// END copy of generated sub_82654F10

// BEGIN copy of generated sub_82559560
void FillListing([[maybe_unused]] PPCContext& __restrict ctx, uint8_t* base, uint64_t group) {
	REX_FUNC_PROLOGUE();
	uint32_t ea{};
	// mflr r12
	ctx.r12.u64 = ctx.lr;
	// bl 0x82f520f8
	ctx.lr = 0x82559568;
	__savegprlr_20(ctx, base);
	// stwu r1,-224(r1)
	ea = -224 + ctx.r1.u32;
	REX_STORE_U32(ea, ctx.r1.u32);
	ctx.r1.u32 = ea;
	// li r28,0
	ctx.r28.s64 = 0;
	// lis r11,-12420
	ctx.r11.s64 = -813957120;
	// stw r28,96(r1)
	REX_STORE_U32(ctx.r1.u32 + 96, ctx.r28.u32);
	// lis r10,-651
	ctx.r10.s64 = -42663936;
	// stw r28,100(r1)
	REX_STORE_U32(ctx.r1.u32 + 100, ctx.r28.u32);
	// lis r9,16124
	ctx.r9.s64 = 1056702464;
	// stw r28,104(r1)
	REX_STORE_U32(ctx.r1.u32 + 104, ctx.r28.u32);
	// lis r8,-28228
	ctx.r8.s64 = -1849950208;
	// mr r27,r3
	ctx.r27.u64 = ctx.r3.u64;
	// mr r21,r4
	ctx.r21.u64 = ctx.r4.u64;
	// ori r4,r11,21354
	ctx.r4.u64 = ctx.r11.u64 | 21354;
	// ori r7,r10,14770
	ctx.r7.u64 = ctx.r10.u64 | 14770;
	// ori r3,r9,39591
	ctx.r3.u64 = ctx.r9.u64 | 39591;
	// ori r6,r8,42601
	ctx.r6.u64 = ctx.r8.u64 | 42601;
	// mr r26,r5
	ctx.r26.u64 = ctx.r5.u64;
	// rldimi r4,r7,32,0
	ctx.r4.u64 = group;  // was rldimi r4,r7,32,0: the 'ip' group FD7539B2CF7C536A
	// rldimi r3,r6,32,0
	ctx.r3.u64 = (__builtin_rotateleft64(ctx.r6.u64, 32) & 0xFFFFFFFF00000000) | (ctx.r3.u64 & 0xFFFFFFFF);
	// addi r5,r1,96
	ctx.r5.s64 = ctx.r1.s64 + 96;
	// bl 0x828d9fc0
	ctx.lr = 0x825595B8;
	sub_828D9FC0(ctx, base);
	// lwz r24,96(r1)
	ctx.r24.u64 = REX_LOAD_U32(ctx.r1.u32 + 96);
	// lwz r23,100(r1)
	ctx.r23.u64 = REX_LOAD_U32(ctx.r1.u32 + 100);
	// mr r29,r24
	ctx.r29.u64 = ctx.r24.u64;
	// cmplw cr6,r24,r23
	ctx.cr6.compare<uint32_t>(ctx.r24.u32, ctx.r23.u32, ctx.xer);
	// beq cr6,0x825596fc
	if (ctx.cr6.eq) goto loc_825596FC;
	// lis r11,-31987
	ctx.r11.s64 = -2096300032;
	// li r20,1
	ctx.r20.s64 = 1;
	// lis r25,-31992
	ctx.r25.s64 = -2096627712;
	// addi r22,r11,2128
	ctx.r22.s64 = ctx.r11.s64 + 2128;
loc_825595DC:
	// ld r31,0(r29)
	ctx.r31.u64 = REX_LOAD_U64(ctx.r29.u32 + 0);
	// cmplwi cr6,r26,0
	ctx.cr6.compare<uint32_t>(ctx.r26.u32, 0, ctx.xer);
	// beq cr6,0x825595fc
	if (ctx.cr6.eq) goto loc_825595FC;
	// mr r3,r31
	ctx.r3.u64 = ctx.r31.u64;
	// mtctr r26
	ctx.ctr.u64 = ctx.r26.u64;
	// bctrl 
	ctx.lr = 0x825595F4;
	REX_CALL_INDIRECT_FUNC(ctx.ctr.u32);
	// clrlwi r11,r3,24
	ctx.r11.u64 = ctx.r3.u32 & 0xFF;
	// b 0x825596b0
	goto loc_825596B0;
loc_825595FC:
	// lis r11,16124
	ctx.r11.s64 = 1056702464;
	// lwz r3,17940(r25)
	ctx.r3.u64 = REX_LOAD_U32(ctx.r25.u32 + 17940);
	// lis r10,-28228
	ctx.r10.s64 = -1849950208;
	// ori r4,r11,39591
	ctx.r4.u64 = ctx.r11.u64 | 39591;
	// ori r9,r10,42601
	ctx.r9.u64 = ctx.r10.u64 | 42601;
	// rldimi r4,r9,32,0
	ctx.r4.u64 = (__builtin_rotateleft64(ctx.r9.u64, 32) & 0xFFFFFFFF00000000) | (ctx.r4.u64 & 0xFFFFFFFF);
	// bl 0x82b6bc30
	ctx.lr = 0x82559618;
	sub_82B6BC30(ctx, base);
	// cmplwi cr6,r3,0
	ctx.cr6.compare<uint32_t>(ctx.r3.u32, 0, ctx.xer);
	// beq cr6,0x82559630
	if (ctx.cr6.eq) goto loc_82559630;
	// mr r4,r31
	ctx.r4.u64 = ctx.r31.u64;
	// bl 0x82b6de10
	ctx.lr = 0x82559628;
	sub_82B6DE10(ctx, base);
	// mr r31,r3
	ctx.r31.u64 = ctx.r3.u64;
	// b 0x82559634
	goto loc_82559634;
loc_82559630:
	// mr r31,r28
	ctx.r31.u64 = ctx.r28.u64;
loc_82559634:
	// stw r31,80(r1)
	REX_STORE_U32(ctx.r1.u32 + 80, ctx.r31.u32);
	// cmplwi cr6,r31,0
	ctx.cr6.compare<uint32_t>(ctx.r31.u32, 0, ctx.xer);
	// stw r28,88(r1)
	REX_STORE_U32(ctx.r1.u32 + 88, ctx.r28.u32);
	// stw r28,92(r1)
	REX_STORE_U32(ctx.r1.u32 + 92, ctx.r28.u32);
	// beq cr6,0x82559688
	if (ctx.cr6.eq) goto loc_82559688;
	// lwz r11,40(r31)
	ctx.r11.u64 = REX_LOAD_U32(ctx.r31.u32 + 40);
	// cmplwi cr6,r11,0
	ctx.cr6.compare<uint32_t>(ctx.r11.u32, 0, ctx.xer);
	// bne cr6,0x82559658
	if (!ctx.cr6.eq) goto loc_82559658;
	// stw r20,92(r1)
	REX_STORE_U32(ctx.r1.u32 + 92, ctx.r20.u32);
loc_82559658:
	// lwz r11,36(r31)
	ctx.r11.u64 = REX_LOAD_U32(ctx.r31.u32 + 36);
	// addi r10,r31,4
	ctx.r10.s64 = ctx.r31.s64 + 4;
	// stw r11,84(r1)
	REX_STORE_U32(ctx.r1.u32 + 84, ctx.r11.u32);
loc_82559664:
	// mfmsr r8
	std::atomic_thread_fence(std::memory_order_seq_cst);
	ctx.r8.u64 = REX_CHECK_GLOBAL_LOCK();
	// mtmsrd r13,1
	std::atomic_thread_fence(std::memory_order_seq_cst);
	ctx.msr = (ctx.r13.u32 & 0x8020) | (ctx.msr & ~0x8020);
	REX_ENTER_GLOBAL_LOCK();
	// lwarx r9,0,r10
	ea = ctx.r10.u32;
	rex::ppc::AcquireReservation(ctx, ea, sizeof(uint32_t));
	ctx.reserved.u32 = *(volatile uint32_t*)REX_RAW_ADDR(ea);
	ctx.r9.u64 = __builtin_bswap32(ctx.reserved.u32);
	// addi r9,r9,1
	ctx.r9.s64 = ctx.r9.s64 + 1;
	// stwcx. r9,0,r10
	ea = ctx.r10.u32;
	ctx.cr0.lt = 0;
	ctx.cr0.gt = 0;
	ctx.cr0.eq = rex::ppc::ReservationMatches(ctx, ea) && __sync_bool_compare_and_swap(reinterpret_cast<uint32_t*>(REX_RAW_ADDR(ea)), ctx.reserved.s32, __builtin_bswap32(ctx.r9.s32));
	rex::ppc::ReleaseReservation(ctx);
	ctx.cr0.so = ctx.xer.so;
	// mtmsrd r8,1
	std::atomic_thread_fence(std::memory_order_seq_cst);
	ctx.msr = (ctx.r8.u32 & 0x8020) | (ctx.msr & ~0x8020);
	REX_LEAVE_GLOBAL_LOCK();
	// bne 0x82559664
	if (!ctx.cr0.eq) goto loc_82559664;
	// cmplwi cr6,r11,0
	ctx.cr6.compare<uint32_t>(ctx.r11.u32, 0, ctx.xer);
	// bne cr6,0x8255968c
	if (!ctx.cr6.eq) goto loc_8255968C;
loc_82559688:
	// stw r22,84(r1)
	REX_STORE_U32(ctx.r1.u32 + 84, ctx.r22.u32);
loc_8255968C:
	// li r4,1
	ctx.r4.s64 = 1;
	// addi r3,r1,80
	ctx.r3.s64 = ctx.r1.s64 + 80;
	// bl 0x82461550
	ctx.lr = 0x82559698;
	sub_82461550(ctx, base);
	// mr r30,r3
	ctx.r30.u64 = ctx.r3.u64;
	// cmplwi cr6,r31,0
	ctx.cr6.compare<uint32_t>(ctx.r31.u32, 0, ctx.xer);
	// beq cr6,0x825596ac
	if (ctx.cr6.eq) goto loc_825596AC;
	// mr r3,r31
	ctx.r3.u64 = ctx.r31.u64;
	// bl 0x82b69978
	ctx.lr = 0x825596AC;
	sub_82B69978(ctx, base);
loc_825596AC:
	// clrlwi r11,r30,24
	ctx.r11.u64 = ctx.r30.u32 & 0xFF;
loc_825596B0:
	// cmplwi cr6,r11,0
	ctx.cr6.compare<uint32_t>(ctx.r11.u32, 0, ctx.xer);
	// beq cr6,0x825596f0
	if (ctx.cr6.eq) goto loc_825596F0;
	// lwz r11,16(r27)
	ctx.r11.u64 = REX_LOAD_U32(ctx.r27.u32 + 16);
	// addi r3,r27,8
	ctx.r3.s64 = ctx.r27.s64 + 8;
	// lwz r4,12(r27)
	ctx.r4.u64 = REX_LOAD_U32(ctx.r27.u32 + 12);
	// cmplw cr6,r4,r11
	ctx.cr6.compare<uint32_t>(ctx.r4.u32, ctx.r11.u32, ctx.xer);
	// bge cr6,0x825596e8
	if (!ctx.cr6.lt) goto loc_825596E8;
	// addi r11,r4,8
	ctx.r11.s64 = ctx.r4.s64 + 8;
	// cmplwi cr6,r4,0
	ctx.cr6.compare<uint32_t>(ctx.r4.u32, 0, ctx.xer);
	// stw r11,4(r3)
	REX_STORE_U32(ctx.r3.u32 + 4, ctx.r11.u32);
	// beq cr6,0x825596f0
	if (ctx.cr6.eq) goto loc_825596F0;
	// ld r11,0(r29)
	ctx.r11.u64 = REX_LOAD_U64(ctx.r29.u32 + 0);
	// std r11,0(r4)
	REX_STORE_U64(ctx.r4.u32 + 0, ctx.r11.u64);
	// b 0x825596f0
	goto loc_825596F0;
loc_825596E8:
	// mr r5,r29
	ctx.r5.u64 = ctx.r29.u64;
	// bl 0x8256f7c0
	ctx.lr = 0x825596F0;
	sub_8256F7C0(ctx, base);
loc_825596F0:
	// addi r29,r29,8
	ctx.r29.s64 = ctx.r29.s64 + 8;
	// cmplw cr6,r29,r23
	ctx.cr6.compare<uint32_t>(ctx.r29.u32, ctx.r23.u32, ctx.xer);
	// bne cr6,0x825595dc
	if (!ctx.cr6.eq) goto loc_825595DC;
loc_825596FC:
	// clrlwi r11,r21,24
	ctx.r11.u64 = ctx.r21.u32 & 0xFF;
	// cmplwi cr6,r11,0
	ctx.cr6.compare<uint32_t>(ctx.r11.u32, 0, ctx.xer);
	// beq cr6,0x8255971c
	if (ctx.cr6.eq) goto loc_8255971C;
	// lwz r11,0(r27)
	ctx.r11.u64 = REX_LOAD_U32(ctx.r27.u32 + 0);
	// mr r3,r27
	ctx.r3.u64 = ctx.r27.u64;
	// lwz r10,52(r11)
	ctx.r10.u64 = REX_LOAD_U32(ctx.r11.u32 + 52);
	// mtctr r10
	ctx.ctr.u64 = ctx.r10.u64;
	// bctrl 
	ctx.lr = 0x8255971C;
	REX_CALL_INDIRECT_FUNC(ctx.ctr.u32);
loc_8255971C:
	// cmplwi cr6,r24,0
	ctx.cr6.compare<uint32_t>(ctx.r24.u32, 0, ctx.xer);
	// beq cr6,0x82559764
	if (ctx.cr6.eq) goto loc_82559764;
	// lis r11,-31987
	ctx.r11.s64 = -2096300032;
	// lwz r10,104(r1)
	ctx.r10.u64 = REX_LOAD_U32(ctx.r1.u32 + 104);
	// lis r9,0
	ctx.r9.s64 = 0;
	// subf r8,r24,r10
	ctx.r8.u64 = ctx.r10.u64 - ctx.r24.u64;
	// ori r7,r9,49588
	ctx.r7.u64 = ctx.r9.u64 | 49588;
	// srawi r6,r8,3
	ctx.xer.ca = (ctx.r8.s32 < 0) & ((ctx.r8.u32 & 0x7) != 0);
	ctx.r6.s64 = ctx.r8.s32 >> 3;
	// lwz r11,-276(r11)
	ctx.r11.u64 = REX_LOAD_U32(ctx.r11.u32 + -276);
	// mr r4,r24
	ctx.r4.u64 = ctx.r24.u64;
	// rlwinm r5,r6,3,0,28
	ctx.r5.u64 = __builtin_rotateleft64(ctx.r6.u32 | (ctx.r6.u64 << 32), 3) & 0xFFFFFFF8;
	// lwz r3,4(r11)
	ctx.r3.u64 = REX_LOAD_U32(ctx.r11.u32 + 4);
	// lwzx r11,r3,r7
	ctx.r11.u64 = REX_LOAD_U32(ctx.r3.u32 + ctx.r7.u32);
	// addi r3,r11,1416
	ctx.r3.s64 = ctx.r11.s64 + 1416;
	// lwz r11,1416(r11)
	ctx.r11.u64 = REX_LOAD_U32(ctx.r11.u32 + 1416);
	// lwz r10,12(r11)
	ctx.r10.u64 = REX_LOAD_U32(ctx.r11.u32 + 12);
	// mtctr r10
	ctx.ctr.u64 = ctx.r10.u64;
	// bctrl 
	ctx.lr = 0x82559764;
	REX_CALL_INDIRECT_FUNC(ctx.ctr.u32);
loc_82559764:
	// addi r1,r1,224
	ctx.r1.s64 = ctx.r1.s64 + 224;
	// b 0x82f52148
	__restgprlr_20(ctx, base);
	return;
}
// END copy of generated sub_82559560

// A copy of the caller's registers on a fresh frame 512 bytes below its stack pointer (free once the hooked
// function returned), with a back chain to it; scratch words live at frame + 80.
PPCContext Scratch(const PPCContext& ctx, uint8_t* base) {
  PPCContext call = ctx;
  call.r1.u64 = (ctx.r1.u32 - 512u) & ~15u;
  REX_STORE_U32(call.r1.u32, ctx.r1.u32);
  return call;
}

uint32_t Source(const PPCContext& ctx, uint8_t* base, uint32_t manager, uint32_t slot) {
  PPCContext call = Scratch(ctx, base);
  call.r3.u64 = manager;
  call.r4.u64 = slot;
  sub_82558A68(call, base);  // map lookup: the source or 0
  return call.r3.u32;
}

uint32_t LiveManager(uint8_t* base) {
  uint32_t at = REX_LOAD_U32(kSkaterManagerRoot);
  if (at < 0x10000) return 0;
  at = REX_LOAD_U32(at + 220);
  return at < 0x10000 ? 0 : REX_LOAD_U32(at + 552);
}

bool PedSlotLive(uint8_t* base) {
  const uint32_t manager = g_manager.load(std::memory_order_acquire);
  return manager && LiveManager(base) == manager;
}

bool IsPedSource(uint8_t* base, uint32_t source) {
  const uint32_t label = g_label.load(std::memory_order_acquire);
  return label && source >= 0x10000 && REX_LOAD_U32(source + 4) == label;
}

void AddPedSource(const PPCContext& ctx, uint8_t* base, uint32_t manager) {
  if (Source(ctx, base, manager, kPedSlot)) return;
  const uint32_t other = Source(ctx, base, manager, kOtherSlot);
  if (!other || REX_LOAD_U32(other) != kOtherVtable) {
    REXLOG_WARN("select-peds: manager {:08X} has no Other source in slot {} (found {:08X}); no Pedestrians section",
                manager, kOtherSlot, other);
    return;
  }
  uint32_t label = g_label.load();
  if (!label) {
    label = rex::system::kernel_memory()->SystemHeapAlloc(sizeof(kPedLabel), 16);
    if (!label) return;
    std::memcpy(base + label, kPedLabel, sizeof(kPedLabel));
    g_label.store(label, std::memory_order_release);
  }
  PPCContext call = Scratch(ctx, base);
  call.r3.u64 = 32 + 8 * kPedCapacity;
  call.r4.u64 = REX_LOAD_U32(kListingHeap);
  call.r5.u64 = kListingName;
  call.r6.u64 = 1;
  sub_828AAE90(call, base);  // the allocator the manager constructor uses for its sources
  const uint32_t source = call.r3.u32;
  if (!source) {
    REXLOG_WARN("select-peds: no memory for the Pedestrians source ({} bytes)", 32 + 8 * kPedCapacity);
    return;
  }
  for (uint32_t o = 0; o < 32; o += 4) REX_STORE_U32(source + o, REX_LOAD_U32(other + o));
  REX_STORE_U32(source + 4, label);
  REX_STORE_U32(source + 8, source + 32);
  REX_STORE_U32(source + 12, source + 32);
  REX_STORE_U32(source + 16, source + 32 + 8 * kPedCapacity);
  REX_STORE_U32(source + 24, source + 32);
  call = Scratch(ctx, base);
  REX_STORE_U32(call.r1.u32 + 80, kPedSlot);
  REX_STORE_U32(call.r1.u32 + 84, source);
  call.r3.u64 = call.r1.u32 + 88;
  call.r4.u64 = manager + 4;
  call.r5.u64 = call.r1.u32 + 80;
  sub_8256F560(call, base);  // map insert, as the constructor adds slots 0..5
  if (Source(ctx, base, manager, kPedSlot) != source) {
    REXLOG_WARN("select-peds: slot {} insert into manager {:08X} did not hold", kPedSlot, manager);
    return;
  }
  g_manager.store(manager, std::memory_order_release);
  REXLOG_INFO("select-peds: Pedestrians source {:08X} (label {:08X}, {} keys inline) in slot {} of manager {:08X}",
              source, label, kPedCapacity, kPedSlot, manager);
}
}  // namespace

// Spawnable skater manager constructor: add the Pedestrians source as slot 6.
extern "C" REX_FUNC(sub_82558438) {
  const PPCContext entry = ctx;
  __imp__sub_82558438(ctx, base);
  AddPedSource(entry, base, entry.r3.u32);
}

// List builder: after the retail slots, bit 6 (the select screen) fills the Pedestrians source.
extern "C" REX_FUNC(sub_825588A0) {
  const PPCContext entry = ctx;
  __imp__sub_825588A0(ctx, base);
  if (!(entry.r4.u32 & (1u << kPedSlot)) || entry.r3.u32 != g_manager.load() || !REXCVAR_GET(skate3_extra_skaters))
    return;
  const uint32_t source = Source(entry, base, entry.r3.u32, kPedSlot);
  if (!IsPedSource(base, source)) return;
  PPCContext call = Scratch(entry, base);
  call.r3.u64 = source;
  call.r4.u64 = entry.r5.u64;  // notify
  call.r5.u64 = entry.r6.u64;  // the tab's filter
  FillListing(call, base, kPedGroup);
  static std::atomic<uint32_t> logged{~0u};
  const uint32_t listed = (REX_LOAD_U32(source + 12) - REX_LOAD_U32(source + 8)) / 8;
  if (logged.exchange(listed) != listed)
    REXLOG_INFO("select-peds: {} pedestrians listed (filter {:08X})", listed, entry.r6.u32);
}

// Other's enumerate, should anything call it on the Pedestrians source.
extern "C" REX_FUNC(sub_82559560) {
  if (IsPedSource(base, ctx.r3.u32)) {
    FillListing(ctx, base, kPedGroup);
    return;
  }
  __imp__sub_82559560(ctx, base);
}


extern "C" REX_FUNC(sub_8264E2F8) {
  if (PedSlotLive(base)) {
    SelectRowCount(ctx, base);
    return;
  }
  __imp__sub_8264E2F8(ctx, base);
}

extern "C" REX_FUNC(sub_8264E498) {
  if (PedSlotLive(base)) {
    SelectRowSource(ctx, base);
    return;
  }
  __imp__sub_8264E498(ctx, base);
}

extern "C" REX_FUNC(sub_825B8FE8) {
  if (PedSlotLive(base)) {
    SelectRowText(ctx, base);
    return;
  }
  __imp__sub_825B8FE8(ctx, base);
}

extern "C" REX_FUNC(sub_825C3E20) {
  if (PedSlotLive(base)) {
    ListingRowText(ctx, base);
    return;
  }
  __imp__sub_825C3E20(ctx, base);
}

extern "C" REX_FUNC(sub_82654F10) {
  if (PedSlotLive(base)) {
    ListingRowSource(ctx, base);
    return;
  }
  __imp__sub_82654F10(ctx, base);
}
