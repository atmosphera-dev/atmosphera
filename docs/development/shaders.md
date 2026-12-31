# Shaders

Sources are in `Shaders/frag`; the shell loads the compiled files in `Shaders/qsb`.
After changing a source or `coverage.glsl`, run `Scripts/dev/shaders-compile.sh` in
the test VM and commit the source and the `.qsb` files together. Name files, for
example `graph.frag`, to compile only those. If one can't be read or compiled, the
script fails and leaves every `.qsb` file as it was. `QSB_BIN` selects another `qsb`.

- The uniform block starts with `mat4 qt_Matrix; float qt_Opacity;`. Qt's default
  vertex shader uses the same block, so other members go after these two. Multiply
  the output by `qt_Opacity` once.
- `color` properties and sampled textures are premultiplied, and so is the output.
  Fade them with `attenuatePremultiplied`; don't multiply by `color.a` again.
- `smoothstep` needs its first edge below its second. For coverage that falls from
  inside to outside, use `inverseCoverage(inner, outer, value)`.

`Scripts/dev/shader-contracts-regression.py` renders the compiled files and checks
pixels. `--baseline` also compares opaque output with another tree.
`Scripts/dev/window-disk-regression.py --workspace <fresh-disk-backed-dir>` checks, inside a test VM,
that the three window entry files keep both of Qt's shader disk caches off, with a control for each cache.
