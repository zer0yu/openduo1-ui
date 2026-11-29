#version 100
//_DEFINES_
#if defined(EXTERNAL)
#extension GL_OES_EGL_image_external : require
#endif
precision highp float;
#if defined(EXTERNAL)
uniform samplerExternalOES tex;
#else
uniform sampler2D tex;
#endif
uniform float alpha;
varying vec2 v_coords;
#if defined(DEBUG_FLAGS)
uniform float tint;
#endif
uniform vec2 texel;
uniform float spread;
void main() {
    vec2 offset_step = texel * spread;
    vec4 sum = vec4(0.0);
    sum += texture2D(tex, clamp(v_coords + vec2(-2.0 * offset_step.x, -2.0 * offset_step.y), vec2(0.0), vec2(1.0))) * 1.0;
    sum += texture2D(tex, clamp(v_coords + vec2(-1.0 * offset_step.x, -2.0 * offset_step.y), vec2(0.0), vec2(1.0))) * 4.0;
    sum += texture2D(tex, clamp(v_coords + vec2(0.0 * offset_step.x, -2.0 * offset_step.y), vec2(0.0), vec2(1.0))) * 6.0;
    sum += texture2D(tex, clamp(v_coords + vec2(1.0 * offset_step.x, -2.0 * offset_step.y), vec2(0.0), vec2(1.0))) * 4.0;
    sum += texture2D(tex, clamp(v_coords + vec2(2.0 * offset_step.x, -2.0 * offset_step.y), vec2(0.0), vec2(1.0))) * 1.0;
    sum += texture2D(tex, clamp(v_coords + vec2(-2.0 * offset_step.x, -1.0 * offset_step.y), vec2(0.0), vec2(1.0))) * 4.0;
    sum += texture2D(tex, clamp(v_coords + vec2(-1.0 * offset_step.x, -1.0 * offset_step.y), vec2(0.0), vec2(1.0))) * 16.0;
    sum += texture2D(tex, clamp(v_coords + vec2(0.0 * offset_step.x, -1.0 * offset_step.y), vec2(0.0), vec2(1.0))) * 24.0;
    sum += texture2D(tex, clamp(v_coords + vec2(1.0 * offset_step.x, -1.0 * offset_step.y), vec2(0.0), vec2(1.0))) * 16.0;
    sum += texture2D(tex, clamp(v_coords + vec2(2.0 * offset_step.x, -1.0 * offset_step.y), vec2(0.0), vec2(1.0))) * 4.0;
    sum += texture2D(tex, clamp(v_coords + vec2(-2.0 * offset_step.x, 0.0 * offset_step.y), vec2(0.0), vec2(1.0))) * 6.0;
    sum += texture2D(tex, clamp(v_coords + vec2(-1.0 * offset_step.x, 0.0 * offset_step.y), vec2(0.0), vec2(1.0))) * 24.0;
    sum += texture2D(tex, clamp(v_coords + vec2(0.0 * offset_step.x, 0.0 * offset_step.y), vec2(0.0), vec2(1.0))) * 36.0;
    sum += texture2D(tex, clamp(v_coords + vec2(1.0 * offset_step.x, 0.0 * offset_step.y), vec2(0.0), vec2(1.0))) * 24.0;
    sum += texture2D(tex, clamp(v_coords + vec2(2.0 * offset_step.x, 0.0 * offset_step.y), vec2(0.0), vec2(1.0))) * 6.0;
    sum += texture2D(tex, clamp(v_coords + vec2(-2.0 * offset_step.x, 1.0 * offset_step.y), vec2(0.0), vec2(1.0))) * 4.0;
    sum += texture2D(tex, clamp(v_coords + vec2(-1.0 * offset_step.x, 1.0 * offset_step.y), vec2(0.0), vec2(1.0))) * 16.0;
    sum += texture2D(tex, clamp(v_coords + vec2(0.0 * offset_step.x, 1.0 * offset_step.y), vec2(0.0), vec2(1.0))) * 24.0;
    sum += texture2D(tex, clamp(v_coords + vec2(1.0 * offset_step.x, 1.0 * offset_step.y), vec2(0.0), vec2(1.0))) * 16.0;
    sum += texture2D(tex, clamp(v_coords + vec2(2.0 * offset_step.x, 1.0 * offset_step.y), vec2(0.0), vec2(1.0))) * 4.0;
    sum += texture2D(tex, clamp(v_coords + vec2(-2.0 * offset_step.x, 2.0 * offset_step.y), vec2(0.0), vec2(1.0))) * 1.0;
    sum += texture2D(tex, clamp(v_coords + vec2(-1.0 * offset_step.x, 2.0 * offset_step.y), vec2(0.0), vec2(1.0))) * 4.0;
    sum += texture2D(tex, clamp(v_coords + vec2(0.0 * offset_step.x, 2.0 * offset_step.y), vec2(0.0), vec2(1.0))) * 6.0;
    sum += texture2D(tex, clamp(v_coords + vec2(1.0 * offset_step.x, 2.0 * offset_step.y), vec2(0.0), vec2(1.0))) * 4.0;
    sum += texture2D(tex, clamp(v_coords + vec2(2.0 * offset_step.x, 2.0 * offset_step.y), vec2(0.0), vec2(1.0))) * 1.0;
    gl_FragColor = vec4(sum.rgb / 256.0, 1.0) * alpha;
}

