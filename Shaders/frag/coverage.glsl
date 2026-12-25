#ifndef ATMOSPHERA_COVERAGE_GLSL
#define ATMOSPHERA_COVERAGE_GLSL

// 1 inside, 0 outside, smooth between the edges. smoothstep() is undefined for
// reversed or equal edges, so a ramp without width is a hard edge at "inner".
float inverseCoverage(float inner, float outer, float value) {
    if (outer > inner)
        return 1.0 - smoothstep(inner, outer, value);
    return value <= inner ? 1.0 : 0.0;
}

// Qt passes colors and textures premultiplied: coverage scales every channel once.
vec4 attenuatePremultiplied(vec4 color, float coverage) {
    return color * coverage;
}

#endif
