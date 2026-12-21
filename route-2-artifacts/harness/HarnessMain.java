import dev.semaweave.program.*;
import java.lang.reflect.RecordComponent;
import java.util.*;

/**
 * Minimal pure-Java probe against the Semaweave engine JAR (no Minecraft, no fastutil on classpath).
 * Goal: exercise the PortableProgram codec round-trip and enumerate node kinds reachable from the public API.
 */
public class HarnessMain {

    static String hex(byte[] b) {
        StringBuilder sb = new StringBuilder();
        for (byte x : b) sb.append(String.format("%02x ", x));
        return sb.toString().trim();
    }

    static Object access(Object n, RecordComponent rc) throws Exception {
        return n.getClass().getMethod(rc.getName()).invoke(n);
    }

    static void dump(ProgramNode n, int depth) {
        if (n == null) { System.out.println("  ".repeat(depth) + "<null>"); return; }
        String t = n.getClass().getSimpleName();
        StringBuilder sb = new StringBuilder("  ".repeat(depth)).append(t);
        for (RecordComponent rc : n.getClass().getRecordComponents()) {
            try {
                Object v = access(n, rc);
                if (v instanceof ProgramNode || v instanceof List<?>) continue;
                sb.append(" ").append(rc.getName()).append("=").append(v);
            } catch (Exception e) {
                sb.append(" <err ").append(e.getClass().getSimpleName()).append(">");
            }
        }
        System.out.println(sb);
        for (RecordComponent rc : n.getClass().getRecordComponents()) {
            try {
                Object v = access(n, rc);
                if (v instanceof ProgramNode) dump((ProgramNode) v, depth + 1);
                else if (v instanceof List<?>) {
                    for (Object o : (List<?>) v) if (o instanceof ProgramNode) dump((ProgramNode) o, depth + 1);
                }
            } catch (Exception ignored) {}
        }
    }

    public static void main(String[] args) throws Exception {
        PortableProgramCodec codec = PortableProgramCodecs.v1();
        System.out.println("[1] codec=" + codec.getClass().getName());

        // Build:  (v.wa == 2) ? 1 : unset
        ProgramNode.SymbolRef wa = new ProgramNode.SymbolRef(ProgramNode.SymbolDomain.INSTANCE, "wa");
        ProgramNode.Symbol waSym = new ProgramNode.Symbol(wa, ProgramNode.AccessForm.READ, List.of());
        ProgramNode.Binary eq = new ProgramNode.Binary(ProgramNode.BinaryOperator.EQ, waSym, ProgramNode.F32.of(2f));
        ProgramNode.Conditional cond = new ProgramNode.Conditional(eq, ProgramNode.F32.of(1f), new ProgramNode.Unset());

        PortableProgram prog = PortablePrograms.ofRoots(List.of(cond));
        EncodedProgram encoded = codec.encode(prog);
        System.out.println("[2] encoded formatId=" + encoded.formatId()
                + " payloadBytes=" + encoded.payload().size());
        System.out.println("    hex=" + hex(encoded.payload().toByteArray()));

        PortableProgram decoded = codec.decode(encoded);
        System.out.println("[3] decoded roots=" + decoded.roots().size());
        dump(decoded.roots().get(0), 0);

        EncodedProgram zero = codec.canonicalZero();
        System.out.println("[4] canonicalZero formatId=" + zero.formatId() + " payloadBytes=" + zero.payload().size());
        PortableProgram dz = codec.decode(zero);
        System.out.println("    decoded roots=" + dz.roots().size());

        // Validate a deliberately corrupt payload
        try {
            codec.validate(encoded.formatId(), new byte[]{0x01, 0x02, 0x03, (byte) 0xff, 0x7f});
            System.out.println("[5] corrupt payload: accepted (no exception)");
        } catch (Exception e) {
            System.out.println("[5] corrupt payload rejected: " + e.getClass().getName() + " : " + e.getMessage());
        }

        // Enumerate all public ProgramNode record components (node catalog)
        System.out.println("[6] ProgramNode record types on classpath:");
        for (Class<?> c : ProgramNode.class.getNestMembers()) {
            if (c.isRecord()) {
                List<String> comps = new ArrayList<>();
                for (var rc : c.getRecordComponents()) comps.add(rc.getType().getSimpleName() + " " + rc.getName());
                System.out.println("    " + c.getSimpleName() + "(" + String.join(", ", comps) + ")");
            }
        }
    }
}
