import dev.semaweave.*;
import dev.semaweave.compilation.BindingPlan;
import dev.semaweave.compilation.CompilerOptions;
import dev.semaweave.compilation.DiagnosticLocation;
import dev.semaweave.identity.*;
import dev.semaweave.program.*;
import dev.semaweave.registry.ExpressionRegistry;
import dev.semaweave.registry.RegistrySnapshot;
import dev.semaweave.interpreter.*;
import java.security.MessageDigest;
import java.util.*;

/** Probe 4: how does an unknown host symbol behave in an empty registry (prepare / execute)? */
public class Harness4Main {

    static final IdentityHashAlgorithm SHA256 = new IdentityHashAlgorithm() {
        private final HashAlgorithmDescriptor desc = new HashAlgorithmDescriptor("ysm:sha-256", 1);
        public HashAlgorithmDescriptor descriptor() { return desc; }
        public Hash256 hashCanonicalPreimage(ReadOnlyBytes p) {
            try { return Hash256.copyOf(MessageDigest.getInstance("SHA-256").digest(p.toByteArray())); }
            catch (Exception e) { throw new RuntimeException(e); }
        }
    };

    public static void main(String[] args) {
        try {
            var ctx = ContextTypes.create("route2:probe", 1, Object.class, SHA256);
            RegistrySnapshot<Object> snapshot = ExpressionRegistry.builder(ctx, SHA256).freeze();
            var functions = new InterpreterFunctions() {
                public Reference bind(ProgramKey c, SymbolKey n, int a) { return new Missing(); }
                public Result acquire(Known k) { return new Absent(); }
            };
            var env = new InterpreterEnvironment<Object>(snapshot, BindingPlan.identity(), CompilerOptions.DEFAULT, functions);

            // unknown instance symbol: v.wa (read)
            ProgramNode.SymbolRef ref = new ProgramNode.SymbolRef(ProgramNode.SymbolDomain.INSTANCE, "wa");
            ProgramNode.Symbol sym = new ProgramNode.Symbol(ref, ProgramNode.AccessForm.READ, List.of());
            EncodedProgram encoded = PortableProgramCodecs.v1().encode(PortablePrograms.ofRoots(List.of(sym)));

            var signature = new TopLevelEntrySignature(ProgramShape.F32,
                    new EntryResult.Value(BuiltinType.F32), List.of(), List.of());
            InterpreterSource source = new InterpreterSource(new ProgramKey(ReadOnlyBytes.copyOf(new byte[]{1})),
                    encoded, signature, new DiagnosticLocation("route2:probe"), EntryPermissions.CONTEXT, Map.of());
            InterpreterProgram prepared = env.prepare(source);
            System.out.println("[2] prepared OK, warnings=" + prepared.warnings().size());

            var table = ProviderInstanceTable.create(snapshot, BindingPlan.identity(), Map.of());
            var roaming = env.newRoamingState(RoamingRole.CONSUMER);
            var instance = env.newInstance(table, roaming, InterpreterDiagnostics.NONE);
            try {
                float v = instance.executeFloat(prepared, null, null, new ExecutionFrame() {
                    public boolean actionAllowed() { return true; }
                    public void beginTopLevel(boolean x) {} public void endTopLevel() {}
                    public void enterUserFunction() {} public void exitUserFunction() {}
                }, List.of());
                System.out.println("[3] executeFloat = " + v);
            } catch (Throwable e) {
                System.out.println("[3] execute threw: " + e.getClass().getName() + " : " + e.getMessage());
            }
            instance.close(); env.close();
        } catch (Throwable t) {
            System.out.println("[X] failed at " + t.getClass().getName() + " : " + t.getMessage());
        }
    }
}
