# T0 sandbox içinde çalışan sabit speakeasy script'i (Windows API emülasyonu). Girdi: /work/se_input.json
# {"code_hex": "...", "arch": "x86"|"amd64"}  ya da  {"file": "ad.exe"}  (+ "max_api": int)
# Gerçek Windows değil: API'ler speakeasy'nin taklit ettiği kadar davranır; taklit edilmeyen API'de durabilir.
import json
import logging

logging.disable(logging.CRITICAL)
import speakeasy  # noqa: E402

inp = json.load(open("/work/se_input.json"))
max_api = int(inp.get("max_api", 150))
se = speakeasy.Speakeasy()
if inp.get("file"):
    mod = se.load_module(path="/work/" + inp["file"])
    se.run_module(mod)
    kind = "module"
else:
    code = bytes.fromhex(inp["code_hex"].replace(" ", "").replace("\n", ""))
    addr = se.load_shellcode(data=code, arch=inp.get("arch", "x86"))
    se.run_shellcode(addr)
    kind = "shellcode"
rep = json.loads(se.get_json_report())
print(f"speakeasy ({kind}, arch={rep.get('arch')}): Windows API emulation, not real Windows. APIs behave only as "
      "far as speakeasy models them.")
for run in rep.get("runs", []):
    print(f"run: type={run.get('type')} start={run.get('start_address')} instructions={run.get('instruction_count')} "
          f"api_calls={run.get('api_call_count')} return={run.get('return_value')}")
    apis = [e for e in run.get("events", []) if e.get("event") == "api"]
    print(f"API calls (in order, first {max_api}):")
    for e in apis[:max_api]:
        args = ", ".join(f"{a.get('name')}={a.get('display', a.get('value'))}" for a in e.get("args", []))
        print(f"  {e.get('pos', {}).get('pc')}: {e.get('api_name')}({args}) -> {e.get('return_value')}")
    if len(apis) > max_api:
        print(f"  ... (+{len(apis) - max_api} more)")
    other = [e for e in run.get("events", []) if e.get("event") != "api"]
    if other:
        print("other events:")
        for e in other[:40]:
            d = {k: v for k, v in e.items() if k not in ("pos", "event")}
            print(f"  {e.get('event')}: {json.dumps(d)[:200]}")
    if run.get("dynamic_code"):
        print(f"dynamic code regions executed: {len(run['dynamic_code'])} (code was written then run: unpacking?)")
    if run.get("dropped_files"):
        print(f"dropped files: {json.dumps(run['dropped_files'])[:400]}")
    err = run.get("error")
    if err:
        print(f"stopped: {err.get('type')} at pc={err.get('pc')} address={err.get('address')}"
              + (f" api={err.get('api_name')}" if err.get("api_name") else ""))
for e in rep.get("errors", [])[:5]:
    print(f"emulator error: {json.dumps(e)[:300]}")
stopped = [r.get("error") for r in rep.get("runs", []) if r.get("error")]
if stopped or rep.get("errors"):
    print("coverage: PARTIAL: emulation stopped early (see 'stopped' above); code after that point and APIs it "
          "would have called were never seen. An API missing from this list is not evidence the code does not call it.")
else:
    print("coverage: the executed path only. Emulation ended normally, but branches not taken (other inputs, "
          "anti-emulation checks, missing files or network) were not run.")
st = rep.get("strings", {}).get("static", {})
s = (st.get("ansi") or []) + (st.get("unicode") or [])
if s:
    print("static strings in code: " + " | ".join(x[:60] for x in s[:30]))
