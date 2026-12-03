// Ghidra headless script (sandbox İÇİNDE çalışır). Argümanlar: <çıktı dosyası> <list|decompile> [hedef...]
//   list       fonksiyon listesi (adres, ad, boyut, çağıranlar sayısı)
//   decompile  hedef = adres (0x401000) ya da fonksiyon adı; her biri için C pseudocode + çağırdıkları
// Çıktının sonunda "coverage:" satırı: neyin tam, neyin eksik olduğu (yokluk kanıtı sayılmasın).
import ghidra.app.script.GhidraScript;
import ghidra.app.decompiler.DecompInterface;
import ghidra.app.decompiler.DecompileResults;
import ghidra.program.model.address.Address;
import ghidra.program.model.listing.Function;
import ghidra.program.model.listing.FunctionIterator;
import java.io.PrintWriter;
import java.util.ArrayList;
import java.util.List;

public class AgentGhidra extends GhidraScript {
    static final int MAX_LIST = 400;
    static final int MAX_C = 9000;

    public void run() throws Exception {
        String[] a = getScriptArgs();
        PrintWriter out = new PrintWriter(a[0], "UTF-8");
        String mode = a.length > 1 ? a[1] : "list";
        out.println("ghidra " + getGhidraVersion() + ": " + currentProgram.getName() + " ("
                + currentProgram.getLanguageID() + ", image base " + currentProgram.getImageBase() + ")");
        if (mode.equals("list")) {
            list(out);
        } else {
            List<String> partial = new ArrayList<>();
            for (int i = 2; i < a.length; i++) {
                decompile(out, a[i], partial);
            }
            out.println(partial.isEmpty()
                    ? "coverage: complete for the requested functions (Ghidra's decompiler output; types and names are guesses)"
                    : "coverage: PARTIAL: " + String.join("; ", partial));
        }
        out.close();
    }

    void list(PrintWriter out) {
        FunctionIterator it = currentProgram.getFunctionManager().getFunctions(true);
        int total = 0, shown = 0, thunks = 0;
        while (it.hasNext()) {
            Function f = it.next();
            total++;
            if (f.isThunk() || f.isExternal()) {
                thunks++;
                continue;
            }
            if (shown < MAX_LIST) {
                int callers = f.getCallingFunctions(monitor).size();
                out.println("  " + f.getEntryPoint() + "  " + f.getName() + "  size=" + f.getBody().getNumAddresses()
                        + "  callers=" + callers);
                shown++;
            }
        }
        out.println("functions: " + total + " total, " + thunks + " thunks/external not listed, " + shown + " shown");
        out.println(shown < total - thunks
                ? "coverage: PARTIAL list (first " + MAX_LIST + " by address). Functions Ghidra did not discover are not listed either."
                : "coverage: every function Ghidra's auto-analysis discovered. Code it did not discover (e.g. reached only through "
                + "computed jumps, packed or decrypted at runtime) is not listed: absence here is not proof.");
    }

    void decompile(PrintWriter out, String target, List<String> partial) {
        Function f = null;
        try {
            Address ad = toAddr(target);
            if (ad != null) {
                f = getFunctionContaining(ad);
            }
        } catch (Exception e) {
            // ad değil
        }
        if (f == null) {
            List<Function> fs = getGlobalFunctions(target);
            if (fs != null && !fs.isEmpty()) {
                f = fs.get(0);
            }
        }
        out.println("\n=== " + target + " ===");
        if (f == null) {
            out.println("not found: no function at that address or with that name");
            partial.add(target + " not found");
            return;
        }
        out.println("function " + f.getName() + " @ " + f.getEntryPoint() + " (" + f.getBody().getNumAddresses() + " bytes)");
        DecompInterface ifc = new DecompInterface();
        ifc.openProgram(currentProgram);
        DecompileResults r = ifc.decompileFunction(f, 60, monitor);
        if (r == null || !r.decompileCompleted()) {
            out.println("decompile failed: " + (r == null ? "?" : r.getErrorMessage()));
            partial.add(target + " decompile failed");
        } else {
            String c = r.getDecompiledFunction().getC();
            if (c.length() > MAX_C) {
                out.println(c.substring(0, MAX_C));
                out.println("... [truncated: " + (c.length() - MAX_C) + " more characters]");
                partial.add(target + " output truncated");
            } else {
                out.println(c);
            }
        }
        ifc.dispose();
        List<String> callees = new ArrayList<>();
        for (Function g : f.getCalledFunctions(monitor)) {
            callees.add(g.getName() + "@" + g.getEntryPoint());
        }
        out.println("calls: " + (callees.isEmpty() ? "-" : String.join(", ", callees)));
    }
}
