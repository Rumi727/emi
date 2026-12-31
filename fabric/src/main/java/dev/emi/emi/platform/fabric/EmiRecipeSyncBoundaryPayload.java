package dev.emi.emi.platform.fabric;

import dev.emi.emi.EmiPort;
import net.minecraft.network.RegistryByteBuf;
import net.minecraft.network.codec.PacketCodec;
import net.minecraft.network.packet.CustomPayload;

public record EmiRecipeSyncBoundaryPayload(boolean end) implements CustomPayload {
	public static final CustomPayload.Id<EmiRecipeSyncBoundaryPayload> ID =
			new CustomPayload.Id<>(EmiPort.id("emi:recipe_sync_boundary"));
	public static final PacketCodec<RegistryByteBuf, EmiRecipeSyncBoundaryPayload> CODEC =
			PacketCodec.ofStatic(
					(buf, payload) -> buf.writeBoolean(payload.end()),
					buf -> new EmiRecipeSyncBoundaryPayload(buf.readBoolean())
			);
	public static final EmiRecipeSyncBoundaryPayload START = new EmiRecipeSyncBoundaryPayload(false);
	public static final EmiRecipeSyncBoundaryPayload END = new EmiRecipeSyncBoundaryPayload(true);

	@Override
	public CustomPayload.Id<EmiRecipeSyncBoundaryPayload> getId() {
		return ID;
	}
}
