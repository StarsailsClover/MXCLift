import dev.semaweave.ProgramKey;
import dev.semaweave.SymbolKey;
import dev.semaweave.ContextTypes;
import dev.semaweave.compilation.BindingPlan;
import dev.semaweave.compilation.CompilerOptions;
import dev.semaweave.identity.*;
import dev.semaweave.program.ReadOnlyBytes;
import dev.semaweave.registry.ExpressionRegistry;
import dev.semaweave.registry.RegistrySnapshot;
import dev.semaweave.interpreter.*;
import java.security.MessageDigest;

/** Probe 2: can an interpreter environment be constructed in pure Java (no MC, no fastutil)? */
public class Harness2Main {

    static final IdentityHashAlgorithm SHA256 = new IdentityHashAlgorithm() {
        private final HashAlgorithmDescriptor desc = new HashAlgorithmDescriptor("ysm:sha-256", 1);
        public HashAlgorithmDescriptor descriptor() { return desc; }
        public Hash256 hashCanonicalPreimage(ReadOnlyBytes preimage) {
            try {
                return Hash256.copyOf(MessageDigest.getInstance("SHA-256").digest(preimage.toByteArray()));
            } catch (Exception e) { throw new RuntimeException(e); }
        }
    };

    public static void main(String[] args) {
        Throwable last = null;
        try {
            var ctx = ContextTypes.create("route2:probe", 1, Object.class, SHA256);
            RegistrySnapshot<Object> snapshot = ExpressionRegistry.builder(ctx, SHA256).freeze();
            System.out.println("[A] snapshot frozen: providers=" + snapshot.providers().size()
                    + " functions=" + snapshot.functions().size() + " types=" + snapshot.types().size());
            var functions = new InterpreterFunctions() {
                public Reference bind(ProgramKey caller, SymbolKey name, int arity) { return new Missing(); }
                public Result acquire(Known k) { return new Absent(); }
            };
            InterpreterEnvironment<Object> env = new InterpreterEnvironment<>(
                    snapshot, BindingPlan.identity(), CompilerOptions.DEFAULT, functions);
            System.out.println("[B] InterpreterEnvironment constructed: " + env.getClass().getName());
            env.close();
        } catch (Throwable t) {
            last = t;
            System.out.println("[B] environment construction failed: " + t.getClass().getName()
                    + " : " + t.getMessage());
        }
        if (last != null) last.printStackTrace(System.out);
    }
}
