name: decode-routine
description: A pasted string/buffer decode or crypto routine (C, Hex-Rays pseudocode or asm): get the decoded output from the code itself, not from mental arithmetic.

# Decode routine

1. Pseudocode or C: `run_pseudocode`. The routine is compiled verbatim; you only write `declarations` (the input
   arrays and variables the paste uses but does not define, often given in comments) and `after` (call + `dump`).
   Copy input bytes exactly; a wrong input gives a wrong but confident output.
2. Assembly: `emulate_x86` with the input in `memory` and a `dump` of the output buffer. Check the `inputs:` line:
   NOT closed means the result depends on values you assumed.
3. Watch the classic traps: call length differs from array length, signed char sign extension, order of
   operations (xor then subtract vs subtract then xor), index modulo key length.
4. Final answer: the exact output, in a `Result:` line. If the user pushes back, re-run; change the answer only if
   your inputs were wrong.
