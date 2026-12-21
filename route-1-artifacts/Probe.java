import java.lang.reflect.Constructor;
import java.lang.reflect.Method;
import java.nio.file.Path;
import java.nio.file.Paths;

/**
 * Minimal headless probe: try to drive the official YSM 3.0 parser pipeline directly,
 * without Minecraft / Forge / Blockbench. Reports every missing-class / link error
 * stage by stage so the blocker can be recorded honestly.
 *
 * Usage: java Probe <sourceDir> <outDir>
 */
public final class Probe {
    public static void main(String[] args) throws Exception {
        Path source = Paths.get(args[0]);
        Path out = Paths.get(args[1]);
        System.out.println("[probe] source=" + source.toAbsolutePath());
        System.out.println("[probe] out=" + out.toAbsolutePath());

        // Stage 1: load parser classes.
        Class<?> modelParser = load("com.elfmcys.ysm.format.parser.ModelParser");
        Class<?> dirClass = load("com.elfmcys.ysm.format.vfs.Directory");
        Class<?> filterClass = load("com.elfmcys.ysm.format.parser.DefaultAnimationFilter");
        System.out.println("[probe] stage1 classload OK");

        // Stage 2: build filter = DefaultAnimationFilter.keepAll()
        Method keepAll = filterClass.getMethod("keepAll");
        Object filter = keepAll.invoke(null);
        System.out.println("[probe] stage2 keepAll OK");

        // Stage 3: new Directory(source)
        Constructor<?> dirCtor = dirClass.getConstructor(Path.class);
        Object vfs = dirCtor.newInstance(source);
        System.out.println("[probe] stage3 Directory OK");

        // Stage 4: ModelParser.compile(vfs, outDir, filter)
        Method compile = modelParser.getMethod("compile",
            Class.forName("com.elfmcys.ysm.format.vfs.VirtualFileSystem"),
            Path.class, filterClass);
        Object result = compile.invoke(null, vfs, out, filter);
        System.out.println("[probe] stage4 compile OK -> " + result);
    }

    static Class<?> load(String name) {
        try {
            Class<?> c = Class.forName(name, false, Probe.class.getClassLoader());
            System.out.println("[probe] loaded (no init) " + name);
            return c;
        } catch (Throwable t) {
            fail("load " + name, t);
            return null;
        }
    }

    static void fail(String stage, Throwable t) {
        System.out.println("[probe] FAIL at " + stage + " : " + t.getClass().getName() + " : " + t.getMessage());
        Throwable c = t.getCause();
        int depth = 0;
        while (c != null && depth < 10) {
            System.out.println("        caused by " + c.getClass().getName() + " : " + c.getMessage());
            c = c.getCause();
            depth++;
        }
        if (t instanceof Error) throw (Error) t;
        throw new RuntimeException(t);
    }
}
