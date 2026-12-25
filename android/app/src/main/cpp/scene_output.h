#pragma once
#include <EGL/egl.h>
#include <GLES3/gl3.h>

int scene_output_needed(void);
/** 1 while the HDR picture is the one on screen, for the frame rate overlay. */
int scene_output_hdr(void);
void scene_output_before_screen(GLuint previous);
void scene_output_capture(GLuint framebuffer, int width, int height);
void scene_output_present(EGLDisplay display, EGLSurface surface, GLuint unscaled);
