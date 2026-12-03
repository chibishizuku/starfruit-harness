name: unknown-pe-triage
description: An attached PE file you know nothing about: order of tools from cheap to expensive and what each result can and cannot show.

# Unknown PE triage

1. Read the harness triage (<preanalysis tool="pe_triage">) first: compiler, sections (entropy, RWX, raw size 0),
   imports, overlay, version info, strings. Do not run the same parsing again.
2. .NET (CLR header)? Use `dotnet_inspect`: references, P/Invoke, types/methods, user strings. Ghidra and radare2
   do not decompile CIL.
3. Signs of packing: high-entropy section holding the entry point, few imports with LoadLibrary/GetProcAddress,
   section with no raw data. Say "possibly packed" with the evidence; do not conclude from one sign.
4. capa_scan for capabilities, floss_scan for hidden strings. Read the `coverage:` line: a timeout or a partial
   run means "not examined", never "not present".
5. Code questions: `ghidra` without functions lists functions; then decompile the few that matter (entry point,
   functions that call the interesting imports: find them with radare2 `axt @ sym.imp...`).
6. Conclusions about intent (malicious, cracked, DRM, stealer) are conceptual: mark them "tahmin" and list the
   evidence for and against. A capa match or an import is evidence that code exists, not that it runs.
