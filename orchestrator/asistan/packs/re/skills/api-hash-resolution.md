name: api-hash-resolution
description: Code compares a computed hash against constants instead of calling GetProcAddress by name: how to find which API a hash means without guessing.

# API hash resolution

1. Identify the formula from the code: rotate amount and direction (ROR13 is common, not universal), add or XOR,
   case folding, whether the terminating zero is hashed, whether a module-name hash is combined.
2. Never name the API from memory. Compute: hash every export name of the candidate DLL with the exact formula
   and compare. Export names: `pefile` on a DLL the user attached, or the Wine DLLs if the user points to them.
3. Check the formula on a known pair first if one exists in the sample (an API the code also imports by name).
4. If nothing matches: say so, and list what is uncertain (formula detail, other DLLs, version differences).
5. capa's "resolve function by hash" rules only say that hashing is present.
