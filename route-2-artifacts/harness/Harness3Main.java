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

/** Probe 3: prepare + execute a constant-only (host-free) expression through the interpreter. */
public class Harness3Main {

    static final IdentityHashAlgorithm SHA256 = new IdentityHashAlgorithm() {
        private final HashAlgorithmDescriptor desc = new HashAlgorithmDescriptor("ysm:sha-256", 1);
        public HashAlgorithmDescriptor descriptor() { return desc; }
        public Hash256 hashCanonicalPreimage(ReadOnlyBytes preimage) {
            try { return Hash256.copyOf(MessageDigest.getInstance("SHA-256").digest(preimage.toByteArray())); }
            catch (Exception e) { throw new RuntimeException(e); }
        }
    };

    static final ExecutionFrame FRAME = new ExecutionFrame() {
        public boolean actionAllowed() { return true; }
        public void beginTopLevel(boolean v) {}
        public void endTopLevel() {}
        public void enterUserFunction() {}
        public void exitUserFunction() {}
    };

    public static void main(String[] args) {
        try {
            var ctx = ContextTypes.create("route2:probe", 1, Object.class, SHA256);
            RegistrySnapshot<Object> snapshot = ExpressionRegistry.builder(ctx, SHA256).freeze();
            var functions = new InterpreterFunctions() {
                public Reference bind(ProgramKey caller, SymbolKey name, int arity) { return new Missing(); }
                public Result acquire(Known k) { return new Absent(); }
            };
            var env = new InterpreterEnvironment<Object>(snapshot, BindingPlan.identity(), CompilerOptions.DEFAULT, functions);

            // constant-only: 1 + 2
            ProgramNode add = new ProgramNode.Binary(ProgramNode.BinaryOperator.ADD,
                    ProgramNode.F32.of(1f), ProgramNode.F32.of(2f));
            PortableProgram prog = PortablePrograms.ofRoots(List.of(add));
            EncodedProgram encoded = PortableProgramCodecs.v1().encode(prog);
            System.out.println("[1] encoded payloadBytes=" + encoded.payload().size());

            var signature = new TopLevelEntrySignature(ProgramShape.F32,
                    new EntryResult.Value(BuiltinType.F32), List.of(), List.of());
            ProgramKey key = new ProgramKey(ReadOnlyBytes.copyOf(new byte[]{1}));
            InterpreterSource source = new InterpreterSource(key, encoded, signature,
                    new DiagnosticLocation("route2:probe"), EntryPermissions.CONTEXT, Map.of());

            InterpreterProgram prepared = env.prepare(source);
            System.out.println("[2] prepared program: " + prepared.getClass().getName()
                    + " warnings=" + prepared.warnings().size());

            var table = ProviderInstanceTable.create(snapshot, BindingPlan.identity(), Map.of());
            var roaming = env.newRoamingState(RoamingRole.CONSUMER);
            InterpreterInstance<Object> instance = env.newInstance(table, roaming, InterpreterDiagnostics.NONE);
            float value = instance.executeFloat(prepared, null, null, FRAME, List.of());
            System.out.println("[3] executeFloat result = " + value);
            instance.close();
            env.close();
        } catch (Throwable t) {
            System.out.println("[X] failed: " + t.getClass().getName() + " : " + t.getMessage());
            t.printStackTrace(System.out);
        }
    }
}
