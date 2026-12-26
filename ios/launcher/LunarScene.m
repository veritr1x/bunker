// Scene color and iOS extended dynamic range (EDR). The scene texture is
// Unity's final image, after optional MetalFX. Never reinterpret the game's
// BGRA texture as floating point or ask it to render with a new pixel format.
#import "LunarScene.h"
#include "render/scene_grade.h"
#include "render/scene_lighting.h"
#include <stdatomic.h>

void LTDisplayLog(NSString *line);
CGSize LTUpscaleOutput(void);

// bunker-text: code
static const char start[] =
    "#include <metal_stdlib>\n"
    "using namespace metal;\n"
    "#define vec2 float2\n#define vec3 float3\n#define vec4 float4\n";

static const char finish[] =
    "struct Uniforms { float4 nits, wheel, tone, frame; };\n"
    "struct Raster { float4 position [[position]]; float2 uv; };\n"
    "vertex Raster sceneTriangle(uint i [[vertex_id]]) {\n"
    "    float2 uv = float2((i << 1) & 2, i & 2);\n"
    "    return { float4(uv * float2(2, -2) + float2(-1, 1), 0, 1), uv };\n"
    "}\n"
    "fragment float4 sceneColor(Raster in [[stage_in]], constant Uniforms &u [[buffer(0)]],\n"
    "        texture2d<float> image [[texture(0)]], texture2d<float> camera [[texture(1)]],\n"
    "        texture2d<float> unscaled [[texture(2)]], texture2d<float> graded [[texture(3)]],\n"
    "        texture2d<float> linearLight [[texture(4)]], constant uint &exposure [[buffer(1)]]) {\n"
    "    constexpr sampler s(coord::normalized, address::clamp_to_edge, filter::linear);\n"
    "    float3 rgb = image.sample(s, in.uv).rgb;\n"
    "    float3 composite = u.frame.z > 1.5 ? unscaled.sample(s, in.uv).rgb : rgb;\n"
    "    float3 delta = u.frame.z > 0.5 ? composite - camera.sample(s, in.uv).rgb : float3(0.0);\n"
    "    float3 nearby = rgb;\n"
    "    if (u.nits.w > 0.0 && u.tone.w > 0.5) {\n"
    "        float2 dx = float2(8.0 * u.frame.x, 0), dy = float2(0, 8.0 * u.frame.y);\n"
    "        nearby = (image.sample(s, in.uv + dx).rgb + image.sample(s, in.uv - dx).rgb\n"
    "                + image.sample(s, in.uv + dy).rgb + image.sample(s, in.uv - dy).rgb) * 0.25;\n"
    "    }\n"
    "    float4 light = float4(0.0, 0.0, 0.0, -1.0);\n"
    "    if (exposure) light = float4(graded.sample(s, in.uv).rgb, largest(linearLight.sample(s, in.uv).rgb));\n"
    "    float3 c = sceneGrade(rgb, delta, nearby, light, u.nits, u.wheel, u.tone, u.frame);\n"
    "    if (u.nits.w > 0.0) c /= u.nits.w;\n"
    "    else if (u.frame.w < 0.5) c = encodeRGB(c);\n"
    "    return float4(c, 1.0);\n"
    "}\n";

// bunker-text: end

// UIKit owns the layers. The render thread takes a strong reference per
// frame. Replacement during an external display move is safe.
@interface LTSceneScreen : NSObject
@property (atomic, strong) CAMetalLayer *output;
@property (atomic) float headroom;
@property (nonatomic, weak) CAMetalLayer *game;
@end
@implementation LTSceneScreen
@end
static LTSceneScreen *screen;
static atomic_int showing;

BOOL LTSceneRequested(void) {
    const SceneProfile *p = scene_lighting_profile();
    return p->peak && (p->hdr || scene_needs_color(p));
}

void LTSceneAttach(CAMetalLayer *game) {
    if (!LTSceneRequested() || !game) return;
    screen = [LTSceneScreen new];
    screen.game = game;
    // A readable drawable lets a failed shader, resize or unavailable EDR
    // surface leave Unity's own SDR image in place.
    game.framebufferOnly = NO;
    LTSceneUpdate();
}

void LTSceneUpdate(void) {
    if (!screen || !scene_lighting_profile()->hdr) return;
    if (@available(iOS 16.0, *)) {
        CAMetalLayer *game = screen.game;
        UIView *view = [(id)game.delegate isKindOfClass:UIView.class] ? (UIView *)game.delegate : nil;
        UIScreen *display = view.window.screen;
        CAMetalLayer *output = screen.output;
        if (!display || !game.device || display.potentialEDRHeadroom <= 1.0) {
            if (output) {
                screen.output = nil;
                [output removeFromSuperlayer];
                atomic_store(&showing, 0);
            }
            return;
        }
        CGSize size = LTUpscaleOutput();
        if (size.width < 1 || size.height < 1) size = game.drawableSize;
        if (size.width < 1 || size.height < 1) return;
        screen.headroom = MAX(1.f, (float)display.currentEDRHeadroom);
        if (output && CGRectEqualToRect(output.frame, game.bounds) && CGSizeEqualToSize(output.drawableSize, size)
            && [output.contentsGravity isEqual:game.contentsGravity]) return;
        [CATransaction begin];
        [CATransaction setDisableActions:YES];
        if (!output) {
            output = [CAMetalLayer layer];
            output.name = @"LunarTear.EDR";
            output.device = game.device;
            output.pixelFormat = MTLPixelFormatRGBA16Float;
            CGColorSpaceRef space = CGColorSpaceCreateWithName(kCGColorSpaceExtendedLinearSRGB);
            output.colorspace = space;
            CGColorSpaceRelease(space);
            output.wantsExtendedDynamicRangeContent = YES;
            output.framebufferOnly = YES;
            output.allowsNextDrawableTimeout = YES;
            output.hidden = YES;
            [game insertSublayer:output atIndex:0];
            LTDisplayLog(@"Display supports EDR, using extended linear sRGB");
        }
        output.frame = game.bounds;
        output.contentsGravity = game.contentsGravity;
        output.drawableSize = size;
        screen.output = output;
        [CATransaction commit];
    }
}

BOOL LTSceneShowing(void) { return atomic_load(&showing); }

static void Show(CAMetalLayer *layer, BOOL show) {
    if (atomic_exchange(&showing, show) == show) return;
    dispatch_async(dispatch_get_main_queue(), ^{
        if (screen.output != layer || atomic_load(&showing) != show) return;
        [CATransaction begin];
        [CATransaction setDisableActions:YES];
        layer.hidden = !show;
        [CATransaction commit];
    });
}

// No readback. The render queue reuses the two private textures in command
// order. A changed size or format gets a fresh allocation.
static id<MTLTexture> Copy(id<MTLCommandBuffer> buffer, id<MTLTexture> source, id<MTLTexture> previous) {
    if (!source || source.framebufferOnly || source.sampleCount != 1 || source.textureType != MTLTextureType2D) return nil;
    if (!previous || previous.width != source.width || previous.height != source.height ||
        previous.pixelFormat != source.pixelFormat || previous.device != source.device) {
        MTLTextureDescriptor *desc = [MTLTextureDescriptor texture2DDescriptorWithPixelFormat:source.pixelFormat
                                      width:source.width height:source.height mipmapped:NO];
        desc.storageMode = MTLStorageModePrivate;
        desc.usage = MTLTextureUsageShaderRead;
        previous = [source.device newTextureWithDescriptor:desc];
        if (!previous) return nil;
    }
    id<MTLBlitCommandEncoder> blit = [buffer blitCommandEncoder];
    if (!blit) return nil;
    [blit copyFromTexture:source toTexture:previous];
    [blit endEncoding];
    return previous;
}

// Unity's render queue owns these snapshots. Only observe bindings for
// the game drawable and its full-size floating point passes. Neither a
// bloom mip nor a different draw's texture slot is a lighting source.
static _Thread_local const void *frameTexture;
static _Thread_local NSUInteger frameWidth, frameHeight;
static _Thread_local BOOL requested, captured, seekLight, matched, haveLight, ambiguous;
static _Thread_local enum { NoPass, GradePass, ScreenPass } observing;
static id<MTLTexture> cameraImage, gameCopy, gradeImage, lightImage;
static id<MTLTexture> gradeTarget, lightingInput;

void LTSceneBegin(id<MTLTexture> frame) {
    frameTexture = (__bridge const void *)frame;
    requested = captured = matched = haveLight = ambiguous = NO;
    observing = NoPass;
    gradeTarget = lightingInput = nil;
    seekLight = frame && scene_lighting_world() && screen.output;
    if (seekLight) {
        frameWidth = frame.width;
        frameHeight = frame.height;
    }
}

static BOOL Floating(id<MTLTexture> texture) {
    return texture && (texture.pixelFormat == MTLPixelFormatRGBA16Float ||
        texture.pixelFormat == MTLPixelFormatRG11B10Float) && texture.textureType == MTLTextureType2D &&
        texture.width == frameWidth && texture.height == frameHeight && texture.sampleCount == 1 &&
        !texture.framebufferOnly && texture.storageMode != MTLStorageModeMemoryless && ![texture isAliasable];
}

void LTSceneObserveTexture(id<MTLTexture> texture) {
    if (observing == ScreenPass) {
        // The final blit must actually sample the preceding color target.
        if (texture == gradeTarget) matched = YES;
    } else if (observing == GradePass && texture != gradeTarget && Floating(texture)) {
        if (lightingInput && lightingInput != texture) ambiguous = YES;
        lightingInput = texture;
    }
}

void LTSceneCapture(int event) {
    (void)event;
    observing = NoPass;
    requested = YES;
}

BOOL LTSceneBeforePass(id<MTLCommandBuffer> buffer, MTLRenderPassDescriptor *pass) {
    observing = NoPass;
    if (!frameTexture || (!requested && !seekLight)) return NO;
    MTLRenderPassColorAttachmentDescriptor *color = pass.colorAttachments[0];
    id<MTLTexture> target = color.texture;
    if ((__bridge const void *)target != frameTexture) {
        if (!requested && seekLight && !matched && color.storeAction == MTLStoreActionStore && Floating(target)) {
            if (gradeTarget != target || color.loadAction != MTLLoadActionLoad) {
                gradeTarget = target;
                lightingInput = nil;
                ambiguous = NO;
            }
            observing = GradePass;
            return YES;
        }
        return NO;
    }
    if (!requested) {
        if (seekLight && gradeTarget && lightingInput && !ambiguous && !matched) {
            observing = ScreenPass;
            return YES;
        }
        return NO;
    }
    // The render event marks the camera boundary. Wait until a new pass
    // loads this drawable so no active render encoder is interrupted.
    seekLight = requested = NO;
    if (color.loadAction == MTLLoadActionLoad && scene_lighting_world()) {
        cameraImage = Copy(buffer, target, cameraImage);
        captured = cameraImage != nil;
        if (captured && matched && Floating(gradeTarget) && Floating(lightingInput)) {
            gradeImage = Copy(buffer, gradeTarget, gradeImage);
            lightImage = Copy(buffer, lightingInput, lightImage);
            haveLight = gradeImage && lightImage;
        }
    }
    gradeTarget = lightingInput = nil;
    return NO;
}

// Pipelines are created only for output formats actually used, including
// sRGB attachments where Metal handles the transfer function itself.
static id<MTLRenderPipelineState> Pipeline(id<MTLDevice> device, MTLPixelFormat format) {
    static id<MTLLibrary> library;
    static NSMutableDictionary<NSNumber *, id<MTLRenderPipelineState>> *pipelines;
    static BOOL failed;
    if (failed) return nil;
    NSError *error = nil;
    if (!library) {
        NSString *source = [NSString stringWithFormat:@"%s%s%s", start, kSceneGrade, finish];
        library = [device newLibraryWithSource:source options:nil error:&error];
        if (!library) {
            LTDisplayLog([NSString stringWithFormat:@"Scene shader unavailable: %@", error]);
            failed = YES;
            return nil;
        }
        pipelines = [NSMutableDictionary dictionary];
    }
    if (!pipelines[@(format)]) {
        MTLRenderPipelineDescriptor *desc = [MTLRenderPipelineDescriptor new];
        desc.vertexFunction = [library newFunctionWithName:@"sceneTriangle"];
        desc.fragmentFunction = [library newFunctionWithName:@"sceneColor"];
        desc.colorAttachments[0].pixelFormat = format;
        id<MTLRenderPipelineState> state = [device newRenderPipelineStateWithDescriptor:desc error:&error];
        if (!state) {
            LTDisplayLog([NSString stringWithFormat:@"Scene format unavailable: %@", error]);
            return nil;
        }
        pipelines[@(format)] = state;
    }
    return pipelines[@(format)];
}

static BOOL Draw(id<MTLCommandBuffer> buffer, id<MTLTexture> image, id<MTLTexture> target,
                 id<MTLTexture> camera, id<MTLTexture> unscaled, BOOL world, BOOL lighting, float white, float maximum) {
    if (!image || !target || target == image || image.framebufferOnly) return NO;
    id<MTLRenderPipelineState> pipeline = Pipeline(target.device, target.pixelFormat);
    if (!pipeline) return NO;
    BOOL linear = image.pixelFormat == MTLPixelFormatBGRA8Unorm_sRGB ||
                  image.pixelFormat == MTLPixelFormatRGBA8Unorm_sRGB || image.pixelFormat == MTLPixelFormatRGBA16Float;
    // Compare the two Unity-size textures. MetalFX can change a scene edge
    // enough to look like a new HUD element if compared against its input.
    id<MTLTexture> composite = unscaled ?: image;
    if (camera.pixelFormat != composite.pixelFormat || camera.width != composite.width ||
        camera.height != composite.height || composite.framebufferOnly) camera = nil;
    SceneUniforms u = scene_uniforms(scene_lighting_profile(), world, (int)image.width, (int)image.height,
                                     camera && unscaled ? 2 : (camera != nil), linear, white, maximum);
    MTLRenderPassDescriptor *pass = [MTLRenderPassDescriptor renderPassDescriptor];
    pass.colorAttachments[0].texture = target;
    pass.colorAttachments[0].loadAction = MTLLoadActionDontCare;
    pass.colorAttachments[0].storeAction = MTLStoreActionStore;
    id<MTLRenderCommandEncoder> enc = [buffer renderCommandEncoderWithDescriptor:pass];
    if (!enc) return NO;
    [enc setRenderPipelineState:pipeline];
    [enc setFragmentBytes:&u length:sizeof u atIndex:0];
    uint32_t exposure = lighting && camera && world && white > 0;
    [enc setFragmentBytes:&exposure length:sizeof exposure atIndex:1];
    [enc setFragmentTexture:image atIndex:0];
    [enc setFragmentTexture:camera ?: image atIndex:1];
    [enc setFragmentTexture:camera && unscaled ? unscaled : image atIndex:2];
    [enc setFragmentTexture:exposure ? gradeImage : image atIndex:3];
    [enc setFragmentTexture:exposure ? lightImage : image atIndex:4];
    [enc drawPrimitives:MTLPrimitiveTypeTriangle vertexStart:0 vertexCount:3];
    [enc endEncoding];
    return YES;
}

id<CAMetalDrawable> LTSceneEncode(id<MTLCommandBuffer> buffer, id<MTLTexture> input, id<CAMetalDrawable> game) {
    id<MTLTexture> image = game.texture;
    id<MTLTexture> camera = captured && frameTexture == (__bridge const void *)input ? cameraImage : nil;
    id<MTLTexture> unscaled = input != image ? input : nil;
    BOOL lighting = haveLight;
    LTSceneBegin(nil);
    BOOL world = scene_lighting_world();
    CAMetalLayer *output = screen.output;
    if (output) {
        // EDR is relative to SDR white and headroom varies with brightness,
        // other displays and power state. Limit the highlight range each frame.
        const float white = 203.f;
        id<CAMetalDrawable> hdr = !image.framebufferOnly ? output.nextDrawable : nil;
        if (hdr && Draw(buffer, image, hdr.texture, camera, unscaled, world, lighting, white, screen.headroom * white)) {
            [buffer addCompletedHandler:^(id<MTLCommandBuffer> done) {
                if (screen.output == output) Show(output, done.status == MTLCommandBufferStatusCompleted);
            }];
            return hdr;
        }
        Show(output, NO);
    }
    if (world && scene_needs_color(scene_lighting_profile())) {
        gameCopy = Copy(buffer, image, gameCopy);
        Draw(buffer, gameCopy, image, camera, unscaled, YES, NO, 0.f, 1.f);
    }
    return nil;
}
