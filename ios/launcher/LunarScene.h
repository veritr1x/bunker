#pragma once
#import <Metal/Metal.h>
#import <QuartzCore/QuartzCore.h>
#import <UIKit/UIKit.h>

// Unity keeps its own drawable and pixel format. On EDR screens a second
// Metal layer can present extended linear light above that SDR fallback.
BOOL LTSceneRequested(void);
// YES while the HDR picture is the one on screen, for the frame rate overlay.
BOOL LTSceneShowing(void);
void LTSceneAttach(CAMetalLayer *game);
void LTSceneUpdate(void);
void LTSceneBegin(id<MTLTexture> frame);
void LTSceneCapture(int event);
void LTSceneObserveTexture(id<MTLTexture> texture);
BOOL LTSceneBeforePass(id<MTLCommandBuffer> buffer, MTLRenderPassDescriptor *pass);
id<CAMetalDrawable> LTSceneEncode(id<MTLCommandBuffer> buffer, id<MTLTexture> input, id<CAMetalDrawable> game);
