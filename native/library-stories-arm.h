// The 3.7.1 Android and Switch players execute ARM64 directly. Only replace
// Library calls, never the shared quest/ownership methods themselves.
#pragma once

#include <stdint.h>
#include <stdio.h>
#include <string.h>

static int library_stories_enabled(const char *path) {
    FILE *file = fopen(path, "r");
    if (!file) return 0;
    char line[128];
    int enabled = 0;
    while (fgets(line, sizeof line, file)) {
        line[strcspn(line, "\r\n")] = 0;
        if (!strcmp(line, "unlock_all_stories=on")) {
            enabled = 1;
            break;
        }
    }
    fclose(file);
    return enabled;
}

// BL instruction and its expected destination in each edition, as RVAs.
// These are the return PCs in library-stories.h minus one instruction.
typedef struct { uint32_t at, target; } LibraryCall;
static const LibraryCall library_calls[][2] = {
    {{0x294d638, 0x2739194}, {0x29142ec, 0x26efd8c}}, // IsClearQuest
    {{0x294d6e8, 0x2739194}, {0x291439c, 0x26efd8c}}, // IsClearQuest
    {{0x294da28, 0x2df90c4}, {0x29146dc, 0x2d32ad0}}, // EvaluateCondition
    {{0x294908c, 0x2df90c4}, {0x290fd40, 0x2d32ad0}}, // EvaluateCondition
    {{0x2dc9260, 0x294b87c}, {0x2daa78c, 0x2912530}}, // IsUnlockSecondStill
    {{0x2948e10, 0x271e854}, {0x290fac4, 0x26d544c}}, // IsReleasedMovie
    {{0x294910c, 0x29cf124}, {0x290fdc0, 0x294d6a8}}, // IsUnlock
    {{0x294dbf8, 0x294cc7c}, {0x29148ac, 0x2913930}}, // IsUnlockCharacter
    {{0x294e1f4, 0x294cc7c}, {0x2914ea8, 0x2913930}}, // IsUnlockCharacter
    {{0x294b830, 0x294e858}, {0x29124e4, 0x291550c}}, // IsUnlockEvent
    {{0x294fc58, 0x2950360}, {0x291690c, 0x2917014}}, // IsUnlockEventStory
    {{0x28b8aa4, 0x294b95c}, {0x28a8724, 0x2912610}}, // IsUnlockEndContentsLibrary
    {{0x2f366d0, 0x294b95c}, {0x30c0f5c, 0x2912610}}, // IsUnlockEndContentsLibrary
    {{0x294e370, 0x294e3b4}, {0x2915024, 0x2915068}}, // IsUnlockEndCharacter
    {{0x294feb4, 0x2950484}, {0x2916b68, 0x2917138}}, // IsUnlockEndStory
    {{0x28b8ab0, 0x294b964}, {0x28a8730, 0x2912618}}, // IsUnlockLimitContentLibrary
    {{0x2f366f4, 0x294b964}, {0x30c0f80, 0x2912618}}, // IsUnlockLimitContentLibrary
    {{0x294b0f4, 0x294e678}, {0x2911da8, 0x291532c}}, // IsCompleteClearLevel
    {{0x2950104, 0x294e678}, {0x2916db8, 0x291532c}}, // IsCompleteClearLevel
    {{0x27250e0, 0x2724e58}, {0x26dbcd8, 0x26dba50}}, // IsUnlockPanel
    {{0x2724928, 0x2724a9c}, {0x26db520, 0x26db694}}, // IsUnlockPanelPage
    {{0x294be80, 0x2730c04}, {0x2912b34, 0x26e77fc}}, // IsPlayedSeasonId
    {{0x294c2d0, 0x2879a14}, {0x2912f84, 0x286a470}}, // IsAcquiredCostume (report headings)
    {{0x2863734, 0x294788c}, {0x28267b4, 0x290e540}}, // HasReport
    {{0x2dc70f8, 0x294788c}, {0x2da8624, 0x290e540}}, // HasReport
    {{0x2f323c8, 0x29f8920}, {0x30bcc54, 0x29c9484}}, // HasCageMemory (tab)
    {{0x28b81dc, 0x29475a4}, {0x28a7e5c, 0x290e258}}, // HasCageMemory (entries)
    {{0x29f88d4, 0x29475a4}, {0x29c9438, 0x290e258}}, // HasCageMemory (entries)
    {{0x2f32404, 0x2b51364}, {0x30bcc90, 0x2afad48}}, // HasStainedGlass
    {{0x2f34dc4, 0x2b511ac}, {0x30bf650, 0x2afab90}}, // HasTargetStainedGlass
};

static uint32_t library_branch(LibraryCall call) {
    return 0x94000000u | (((call.target - call.at) >> 2) & 0x03ffffffu);
}

static int library_stories_apply(uint8_t *base, int japanese, int (*write)(uint32_t *, uint32_t)) {
    const unsigned count = sizeof library_calls / sizeof library_calls[0];
    const uint32_t yes = 0x52800020u; // mov w0, #1
    for (unsigned i = 0; i < count; ++i) {
        LibraryCall call = library_calls[i][!!japanese];
        if (*(const uint32_t *)(base + call.at) != library_branch(call)) return -1;
    }
    for (unsigned i = 0; i < count; ++i) {
        LibraryCall call = library_calls[i][!!japanese];
        if (write((uint32_t *)(base + call.at), yes)) {
            // A partial unlock can leave a visible chapter with no pages.
            while (i) {
                call = library_calls[--i][!!japanese];
                write((uint32_t *)(base + call.at), library_branch(call));
            }
            return -1;
        }
    }
    return 0;
}
