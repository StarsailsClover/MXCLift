package com.elfmcys.ysm.model.resource.client.render;

import com.elfmcys.ysm.expression.aot.BooleanProgram;
import com.elfmcys.ysm.expression.aot.FloatExpression;
import com.elfmcys.ysm.expression.aot.VoidProgram;
import com.elfmcys.ysm.expression.inventory.ProgramRole;
import com.elfmcys.ysm.format.schema.model.physics.PhysicsBindPose;
import com.elfmcys.ysm.format.schema.model.physics.PhysicsDefinitionValidator;
import com.elfmcys.ysm.geckolib3.geo.render.built.GeoBone;
import com.elfmcys.ysm.proto.mixel.asset.model.ModelDataProto;
import com.elfmcys.ysm.proto.mixel.asset.model.data.GeoModelProto;
import com.elfmcys.ysm.proto.mixel.asset.model.data.PhysicsModelProto;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.ArrayList;

public class JoltSpecProbe {
    public static void main(String[] args) throws Exception {
        var data = ModelDataProto.parseFrom(Files.readAllBytes(Path.of(args[0])));
        var geometryBuffer = data.geoModels().get("main");
        var geometryBytes = new byte[geometryBuffer.remaining()];
        geometryBuffer.get(geometryBytes);
        var geometry = GeoModelProto.parseFrom(geometryBytes);
        var physics = data.physics().get("main");
        if (physics == null) throw new IllegalStateException("physics.main missing");
        var pose = PhysicsBindPose.from(geometry);
        var admitted = PhysicsDefinitionValidator.validate(physics, pose);
        var defined = admitted.definition();
        var bakedOrder = new ArrayList<GeoBone>(pose.size());
        for (int idx : pose.preorder()) {
            var bone = geometry.bones().get(idx);
            bakedOrder.add(new GeoBone(bone, null));
        }
        var binding = PhysicsParameterPlan.bind(defined, new AnimationProtoMapper.ProgramBinder() {
            @Override public FloatExpression.Program bindFloat(String location, ProgramRole role, String discriminator,
                com.elfmcys.ysm.proto.mixel.common.ProgramProto source) { return null; }
            @Override public BooleanProgram bindBoolean(String location, ProgramRole role, String discriminator,
                com.elfmcys.ysm.proto.mixel.common.ProgramProto source) { return null; }
            @Override public VoidProgram bindVoid(String location, ProgramRole role, String discriminator,
                com.elfmcys.ysm.proto.mixel.common.ProgramProto source) { return null; }
        });
        var spec = PhysicsSpecCompiler.compileSpec(defined, pose, bakedOrder, binding);
        var out = new StringBuilder();
        out.append("{\n");
        out.append("  \"bones\": ").append(geometry.bones().size()).append(",\n");
        out.append("  \"dynamicBones\": ").append(spec.dynamicBoneCount()).append(",\n");
        out.append("  \"bodies\": ").append(spec.bodies().size()).append(",\n");
        out.append("  \"joints\": ").append(spec.joints().size()).append(",\n");
        out.append("  \"distanceJoints\": ").append(spec.distanceJoints().size()).append(",\n");
        out.append("  \"parameterSlots\": ").append(spec.slots().size()).append(",\n");
        out.append("  \"initialSlots\": ").append(spec.initialSlots().size()).append(",\n");
        out.append("  \"gravity\": [").append(spec.gravity().x()).append(", ").append(spec.gravity().y()).append(", ")
            .append(spec.gravity().z()).append("],\n");
        out.append("  \"unanchoredMode2Bodies\": ").append(admitted.unanchoredMode2Bodies().size()).append(",\n");
        out.append("  \"specBytes\": ").append(spec.toByteArray().length).append(",\n");
        out.append("  \"slotFields\": [");
        for (int i = 0; i < spec.slots().size(); i++) {
            if (i > 0) out.append(", ");
            var s = spec.slots().get(i);
            out.append("\"").append(s.field()).append("#").append(s.index()).append(":").append(s.axis()).append("\"");
        }
        out.append("]\n}\n");
        System.out.print(out);
    }
}
