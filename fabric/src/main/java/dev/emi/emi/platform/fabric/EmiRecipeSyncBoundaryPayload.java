package dev.emi.emi.platform.fabric;

import dev.emi.emi.EmiPort;
import net.minecraft.network.RegistryFriendlyByteBuf;
import net.minecraft.network.codec.StreamCodec;
import net.minecraft.network.protocol.common.custom.CustomPacketPayload;

public record EmiRecipeSyncBoundaryPayload(boolean end) implements CustomPacketPayload {
	public static final CustomPacketPayload.Type<EmiRecipeSyncBoundaryPayload> TYPE =
			new CustomPacketPayload.Type<>(EmiPort.id("emi:recipe_sync_boundary"));
	public static final StreamCodec<RegistryFriendlyByteBuf, EmiRecipeSyncBoundaryPayload> CODEC =
			StreamCodec.of(
					(buf, payload) -> buf.writeBoolean(payload.end()),
					buf -> new EmiRecipeSyncBoundaryPayload(buf.readBoolean())
			);
	public static final EmiRecipeSyncBoundaryPayload START = new EmiRecipeSyncBoundaryPayload(false);
	public static final EmiRecipeSyncBoundaryPayload END = new EmiRecipeSyncBoundaryPayload(true);

	@Override
	public CustomPacketPayload.Type<EmiRecipeSyncBoundaryPayload> type() {
		return TYPE;
	}
}
