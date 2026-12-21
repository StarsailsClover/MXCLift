import com.elfmcys.ysm.expression.frontend.MolangFrontend;
import com.elfmcys.ysm.expression.frontend.MolangFrontendException;
import dev.semaweave.program.EncodedProgram;
import dev.semaweave.program.PortableProgram;
import dev.semaweave.program.PortableProgramCodec;
import dev.semaweave.program.PortableProgramCodecs;
import dev.semaweave.program.PortablePrograms;
import dev.semaweave.program.ProgramNode;

import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.ArrayList;
import java.util.List;
import java.util.Optional;

/**
 * Semaweave harness: pure Molang source -> engine PortableProgram bytecode.
 *
 * Modes:
 *   compile    <cases.json> <out.json>   cases: [{id, source, mode}]
 *   recompile  <decompiled.json> <out.json>  recompiles decompiled Molang texts
 *   synthetic  <out.json>                builds synthetic IR nodes directly (opcode coverage)
 *
 * The engine codec used is PortableProgramCodecs.v1(). Every encoded payload is also
 * decoded back through the same codec to confirm structural validity.
 */
public final class SemaweaveHarness {

    private static final PortableProgramCodec CODEC = PortableProgramCodecs.v1();

    public static void main(String[] args) throws Exception {
        if (args.length < 2) {
            System.err.println("usage: SemaweaveHarness <compile|recompile|synthetic> <in.json|-> <out.json>");
            System.exit(2);
        }
        String mode = args[0];
        String inPath = args[1];
        String outPath = args.length >= 3 ? args[2] : null;

        List<Case> cases;
        if (mode.equals("synthetic")) {
            cases = List.of();
        } else {
            String raw = new String(Files.readAllBytes(Path.of(inPath)), StandardCharsets.UTF_8);
            cases = parseCases(raw);
        }

        List<String> records = new ArrayList<>();
        if (mode.equals("reencode")) {
            records.addAll(reencodeCases(cases));
        } else {
            for (Case c : cases) {
                records.add(compileCase(c));
            }
            if (mode.equals("synthetic")) {
                records.addAll(syntheticCases());
            }
        }

        StringBuilder out = new StringBuilder();
        out.append("{\n  \"engine\": \"semaweave-engine-0.1.0-SNAPSHOT\",\n");
        out.append("  \"codec\": \"PortableProgramCodecs.v1\",\n");
        out.append("  \"mode\": ").append(jsonStr(mode)).append(",\n");
        out.append("  \"results\": [\n");
        for (int i = 0; i < records.size(); i++) {
            out.append("    ").append(records.get(i));
            if (i < records.size() - 1) out.append(",");
            out.append("\n");
        }
        out.append("  ]\n}\n");

        if (outPath != null) {
            Files.writeString(Path.of(outPath), out.toString(), StandardCharsets.UTF_8);
        } else {
            System.out.print(out);
        }
    }

    private static String compileCase(Case c) {
        MolangFrontend frontend = new MolangFrontend();
        MolangFrontend.SourceLocation location = new MolangFrontend.SourceLocation("harness:" + c.id);
        try {
            MolangFrontend.SourceMode sourceMode = MolangFrontend.SourceMode.valueOf(c.mode == null ? "EXPRESSION" : c.mode);
            MolangFrontend.Result result = frontend.compile(c.source, sourceMode, location);
            EncodedProgram program = result.program();
            byte[] payload = program.payload().toByteArray();

            // structural validation through the official codec: decode bytes back to AST.
            List<String> ast = new ArrayList<>();
            PortableProgram decoded = CODEC.decode(program.formatId(), payload);
            for (ProgramNode root : decoded.roots()) {
                ast.add(root.toString());
            }

            List<String> refs = new ArrayList<>();
            for (MolangFrontend.ReferencedSymbol ref : result.referencedSymbols()) {
                refs.add(ref.domain().numericId() + ":" + ref.name() + ":" + ref.accessForm().numericId());
            }

            StringBuilder rec = new StringBuilder();
            rec.append("{\n      \"id\": ").append(jsonStr(c.id)).append(",\n");
            rec.append("      \"source\": ").append(jsonStr(c.source)).append(",\n");
            rec.append("      \"mode\": ").append(jsonStr(sourceMode.name())).append(",\n");
            rec.append("      \"ok\": true,\n");
            rec.append("      \"formatId\": ").append(program.formatId()).append(",\n");
            rec.append("      \"payloadBytes\": ").append(payload.length).append(",\n");
            rec.append("      \"hex\": ").append(jsonStr(hex(payload))).append(",\n");
            rec.append("      \"tokens\": ").append(result.statistics().tokens()).append(",\n");
            rec.append("      \"nodes\": ").append(result.statistics().nodes()).append(",\n");
            rec.append("      \"depth\": ").append(result.statistics().maximumDepth()).append(",\n");
            rec.append("      \"locals\": ").append(result.statistics().locals()).append(",\n");
            rec.append("      \"references\": ").append(jsonList(refs)).append(",\n");
            rec.append("      \"ast\": ").append(jsonList(ast)).append("\n    }");
            return rec.toString();
        } catch (MolangFrontendException e) {
            return errorRecord(c.id, c.source, c.mode, "frontend: " + e.getMessage());
        } catch (Exception e) {
            return errorRecord(c.id, c.source, c.mode, e.getClass().getSimpleName() + ": " + e.getMessage());
        }
    }

    /** Synthetic IR nodes built straight against the engine API, to exercise codecs opcodes
     *  that the pure Molang frontend in this snapshot does not emit (e.g. ProgramNode.Math). */
    private static List<String> syntheticCases() {
        List<String> out = new ArrayList<>();
        ProgramNode unaryNeg = new ProgramNode.Unary(ProgramNode.UnaryOperator.NEGATE, ProgramNode.F32.of(3.5f));
        out.add(synthetic("math_abs", List.of(
            new ProgramNode.Math(ProgramNode.MathOperator.ABS, List.of(unaryNeg)))));
        out.add(synthetic("math_clamp", List.of(
            new ProgramNode.Math(ProgramNode.MathOperator.CLAMP,
                List.of(ProgramNode.F32.of(0.7f), ProgramNode.F32.of(0f), ProgramNode.F32.of(1f))))));
        ProgramNode symbolTime = new ProgramNode.Symbol(
            new ProgramNode.SymbolRef(ProgramNode.SymbolDomain.EXTERNAL, "query:anim_time"),
            ProgramNode.AccessForm.READ, List.of());
        ProgramNode mulTime90 = new ProgramNode.Binary(ProgramNode.BinaryOperator.MUL, symbolTime, ProgramNode.F32.of(90f));
        out.add(synthetic("math_sin_deg", List.of(
            new ProgramNode.Math(ProgramNode.MathOperator.SIN_DEGREES, List.of(mulTime90)))));
        out.add(synthetic("math_lerp", List.of(
            new ProgramNode.Math(ProgramNode.MathOperator.LERP,
                List.of(ProgramNode.F32.of(0f), ProgramNode.F32.of(1f), ProgramNode.F32.of(0.5f))))));
        ProgramNode symbolList = new ProgramNode.Symbol(
            new ProgramNode.SymbolRef(ProgramNode.SymbolDomain.INSTANCE, "list"),
            ProgramNode.AccessForm.READ, List.of());
        ProgramNode symbolItem = new ProgramNode.Symbol(
            new ProgramNode.SymbolRef(ProgramNode.SymbolDomain.LOCAL, "item"),
            ProgramNode.AccessForm.READ, List.of());
        out.add(synthetic("synthetic_foreach", List.of(
            new ProgramNode.ForEach(new ProgramNode.SymbolRef(ProgramNode.SymbolDomain.LOCAL, "item"), symbolList, symbolItem))));
        ProgramNode symbolA = new ProgramNode.Symbol(
            new ProgramNode.SymbolRef(ProgramNode.SymbolDomain.INSTANCE, "a"),
            ProgramNode.AccessForm.READ, List.of());
        ProgramNode symbolB = new ProgramNode.Symbol(
            new ProgramNode.SymbolRef(ProgramNode.SymbolDomain.INSTANCE, "b"),
            ProgramNode.AccessForm.READ, List.of());
        out.add(synthetic("with_context", List.of(new ProgramNode.WithContext(symbolA, symbolB))));
        out.add(synthetic("control_return", List.of(
            new ProgramNode.Control(ProgramNode.ControlOperator.RETURN, Optional.of(ProgramNode.F32.of(1f))))));
        out.add(synthetic("control_break", List.of(
            new ProgramNode.Control(ProgramNode.ControlOperator.BREAK, Optional.empty()))));
        return out;
    }

    private static String synthetic(String id, List<ProgramNode> roots) {
        try {
            EncodedProgram encoded = CODEC.encode(PortablePrograms.ofRoots(roots));
            byte[] payload = encoded.payload().toByteArray();
            PortableProgram decoded = CODEC.decode(encoded.formatId(), payload);
            List<String> ast = new ArrayList<>();
            for (ProgramNode root : decoded.roots()) ast.add(root.toString());
            StringBuilder rec = new StringBuilder();
            rec.append("{\n      \"id\": ").append(jsonStr(id)).append(",\n");
            rec.append("      \"source\": ").append(jsonStr("<synthetic IR>")).append(",\n");
            rec.append("      \"mode\": \"SYNTHETIC\",\n");
            rec.append("      \"ok\": true,\n");
            rec.append("      \"formatId\": ").append(encoded.formatId()).append(",\n");
            rec.append("      \"payloadBytes\": ").append(payload.length).append(",\n");
            rec.append("      \"hex\": ").append(jsonStr(hex(payload))).append(",\n");
            rec.append("      \"ast\": ").append(jsonList(ast)).append("\n    }");
            return rec.toString();
        } catch (Exception e) {
            return errorRecord(id, "<synthetic IR>", "SYNTHETIC", e.getClass().getSimpleName() + ": " + e.getMessage());
        }
    }

    private static String errorRecord(String id, String source, String mode, String message) {
        return "{\n      \"id\": " + jsonStr(id) + ",\n"
            + "      \"source\": " + jsonStr(source) + ",\n"
            + "      \"mode\": " + jsonStr(mode == null ? "EXPRESSION" : mode) + ",\n"
            + "      \"ok\": false,\n"
            + "      \"error\": " + jsonStr(message) + "\n    }";
    }

    // ---- tiny JSON parser for the cases list (no external dependency) ----

    private static List<Case> parseCases(String raw) {
        List<Case> out = new ArrayList<>();
        int i = skipWs(raw, 0);
        expect(raw, i, '[');
        i++;
        while (true) {
            i = skipWs(raw, i);
            if (raw.charAt(i) == ']') break;
            Case c = parseCase(raw, i);
            out.add(c);
            i = c.next();
            i = skipWs(raw, i);
            if (raw.charAt(i) == ',') { i++; continue; }
            if (raw.charAt(i) == ']') break;
        }
        return out;
    }

    private static Case parseCase(String raw, int i) {
        String id = "", source = "", mode = "EXPRESSION", hex = "";
        i = skipWs(raw, i);
        expect(raw, i, '{'); i++;
        while (true) {
            i = skipWs(raw, i);
            if (raw.charAt(i) == '}') { i++; break; }
            KeyValue kv = parseKeyValue(raw, i);
            switch (kv.key()) {
                case "id": id = kv.value(); break;
                case "source": source = kv.value(); break;
                case "mode": mode = kv.value(); break;
                case "hex": hex = kv.value(); break;
                default: break;
            }
            i = kv.next();
            i = skipWs(raw, i);
            if (raw.charAt(i) == ',') { i++; continue; }
            if (raw.charAt(i) == '}') { i++; break; }
        }
        return new Case(id, source, mode, hex, i);
    }

    private record KeyValue(String key, String value, int next) {}

    private static KeyValue parseKeyValue(String raw, int i) {
        i = skipWs(raw, i);
        Str keyStr = parseJsonString(raw, i);
        i = skipWs(raw, keyStr.next());
        expect(raw, i, ':'); i++;
        i = skipWs(raw, i);
        String value;
        if (raw.charAt(i) == '"') {
            Str s = parseJsonString(raw, i);
            value = s.value(); i = s.next();
        } else {
            int start = i;
            while (i < raw.length() && ",}]".indexOf(raw.charAt(i)) < 0) i++;
            value = raw.substring(start, i).trim();
        }
        return new KeyValue(keyStr.value(), value, i);
    }

    private static Str parseJsonString(String raw, int i) {
        expect(raw, i, '"'); i++;
        StringBuilder sb = new StringBuilder();
        while (i < raw.length()) {
            char ch = raw.charAt(i++);
            if (ch == '"') break;
            if (ch == '\\' && i < raw.length()) {
                char esc = raw.charAt(i++);
                switch (esc) {
                    case '"': sb.append('"'); break;
                    case '\\': sb.append('\\'); break;
                    case '/': sb.append('/'); break;
                    case 'n': sb.append('\n'); break;
                    case 't': sb.append('\t'); break;
                    case 'r': sb.append('\r'); break;
                    case 'u': {
                        String hex = raw.substring(i, i + 4);
                        sb.append((char) Integer.parseInt(hex, 16));
                        i += 4;
                        break;
                    }
                    default: sb.append(esc);
                }
            } else {
                sb.append(ch);
            }
        }
        return new Str(sb.toString(), i);
    }

    private record Str(String value, int next) {}

    private static int skipWs(String s, int i) {
        while (i < s.length() && Character.isWhitespace(s.charAt(i))) i++;
        return i;
    }

    private static void expect(String s, int i, char ch) {
        if (s.charAt(i) != ch) throw new IllegalArgumentException("expected '" + ch + "' at " + i);
    }

    private record Case(String id, String source, String mode, String hex, int next) {
        Case(String id, String source, String mode) { this(id, source, mode, "", -1); }
    }

    /** Codec round-trip: decode existing payload bytes, re-encode through the official codec,
     *  report whether the bytes are stable. */
    private static List<String> reencodeCases(List<Case> cases) {
        List<String> out = new ArrayList<>();
        for (Case c : cases) {
            try {
                byte[] original = unhex(c.hex());
                PortableProgram decoded = CODEC.decode(1, original);
                EncodedProgram encoded = CODEC.encode(decoded);
                byte[] again = encoded.payload().toByteArray();
                boolean stable = java.util.Arrays.equals(original, again);
                StringBuilder rec = new StringBuilder();
                rec.append("{\n      \"id\": ").append(jsonStr(c.id)).append(",\n");
                rec.append("      \"ok\": true,\n");
                rec.append("      \"stable\": ").append(stable).append(",\n");
                rec.append("      \"originalHex\": ").append(jsonStr(c.hex())).append(",\n");
                rec.append("      \"reencodedHex\": ").append(jsonStr(hex(again))).append("\n    }");
                out.add(rec.toString());
            } catch (Exception e) {
                out.add(errorRecord(c.id, c.source, c.mode, e.getClass().getSimpleName() + ": " + e.getMessage()));
            }
        }
        return out;
    }

    // ---- JSON escaping helpers ----

    private static byte[] unhex(String hex) {
        int len = hex.length() / 2;
        byte[] out = new byte[len];
        for (int i = 0; i < len; i++) {
            out[i] = (byte) Integer.parseInt(hex.substring(i * 2, i * 2 + 2), 16);
        }
        return out;
    }

    private static String hex(byte[] bytes) {
        StringBuilder sb = new StringBuilder();
        for (byte b : bytes) sb.append(String.format("%02x", b & 0xFF));
        return sb.toString();
    }

    private static String jsonStr(String value) {
        StringBuilder sb = new StringBuilder("\"");
        for (int i = 0; i < value.length(); i++) {
            char ch = value.charAt(i);
            switch (ch) {
                case '"': sb.append("\\\""); break;
                case '\\': sb.append("\\\\"); break;
                case '\n': sb.append("\\n"); break;
                case '\t': sb.append("\\t"); break;
                case '\r': sb.append("\\r"); break;
                default:
                    if (ch < 0x20) sb.append(String.format("\\u%04x", (int) ch));
                    else sb.append(ch);
            }
        }
        return sb.append('"').toString();
    }

    private static String jsonList(List<String> values) {
        StringBuilder sb = new StringBuilder("[");
        for (int i = 0; i < values.size(); i++) {
            if (i != 0) sb.append(", ");
            sb.append(jsonStr(values.get(i)));
        }
        return sb.append(']').toString();
    }
}
