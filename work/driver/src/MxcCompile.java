import com.elfmcys.ysm.format.parser.DefaultAnimationFilter;
import com.elfmcys.ysm.format.parser.ModelParser;
import com.elfmcys.ysm.format.parser.RawCompileResult;
import com.elfmcys.ysm.format.vfs.Directory;
import java.nio.file.*;

public class MxcCompile {
    public static void main(String[] args) throws Exception {
        if (args.length > 2) {
            com.elfmcys.ysm.natives.NativeRuntime.load(Paths.get(args[2]).toAbsolutePath().normalize().toString());
            System.out.println("native loaded: " + args[2]);
        }
        Path src = Paths.get(args[0]).toAbsolutePath().normalize();
        Path out = Paths.get(args[1]).toAbsolutePath().normalize();
        Files.createDirectories(out);
        long t0 = System.currentTimeMillis();
        try (Directory dir = new Directory(src)) {
            RawCompileResult res = ModelParser.compile(dir, out, DefaultAnimationFilter.keepAll());
            System.out.println("modelId=" + res.modelHash());
            System.out.println("staged=" + res.stagedContainer());
            System.out.println("diagnostics=" + res.diagnostics().size());
            for (Object d : res.diagnostics()) System.out.println("  diag: " + d);
            System.out.println("ms=" + (System.currentTimeMillis() - t0));
        }
    }
}
