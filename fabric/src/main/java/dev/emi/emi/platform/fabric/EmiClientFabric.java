package dev.emi.emi.platform.fabric;

import java.util.List;
import java.util.concurrent.CompletableFuture;
import java.util.concurrent.Executor;

import dev.emi.emi.EmiSyncedRecipeMaps;
import dev.emi.emi.data.EmiData;
import dev.emi.emi.network.CommandS2CPacket;
import dev.emi.emi.network.EmiChessPacket;
import dev.emi.emi.network.EmiNetwork;
import dev.emi.emi.network.EmiPacket;
import dev.emi.emi.network.PingS2CPacket;
import dev.emi.emi.platform.EmiClient;
import dev.emi.emi.runtime.EmiClientRecipeFallback;
import dev.emi.emi.runtime.EmiReloadManager;
import net.fabricmc.api.ClientModInitializer;
import net.fabricmc.fabric.api.client.networking.v1.ClientPlayConnectionEvents;
import net.fabricmc.fabric.api.client.networking.v1.ClientPlayNetworking;
import net.fabricmc.fabric.api.client.recipe.v1.sync.ClientRecipeSynchronizedEvent;
import net.fabricmc.fabric.api.recipe.v1.sync.RecipeSynchronization;
import net.fabricmc.fabric.api.resource.IdentifiableResourceReloadListener;
import net.fabricmc.fabric.api.resource.ResourceManagerHelper;
import net.minecraft.client.multiplayer.ClientPacketListener;
import net.minecraft.core.registries.BuiltInRegistries;
import net.minecraft.network.RegistryFriendlyByteBuf;
import net.minecraft.network.codec.StreamDecoder;
import net.minecraft.network.protocol.common.custom.CustomPacketPayload;
import net.minecraft.resources.Identifier;
import net.minecraft.server.packs.PackType;
import net.minecraft.server.packs.resources.PreparableReloadListener;
import net.minecraft.world.item.crafting.RecipeSerializer;

public class EmiClientFabric implements ClientModInitializer {
	private static final FabricRecipeSyncBoundaryTracker RECIPE_SYNC_BOUNDARY = new FabricRecipeSyncBoundaryTracker();

	@Override
	public void onInitializeClient() {
		EmiClient.init();
		EmiData.init(reloader -> {
			ResourceManagerHelper.get(PackType.CLIENT_RESOURCES).registerReloadListener(new IdentifiableResourceReloadListener() {

				@Override
				public CompletableFuture<Void> reload(PreparableReloadListener.SharedState var1,
						Executor var5, PreparableReloadListener.PreparationBarrier var7, Executor var6) {
					return reloader.reload(var1, var5, var7, var6);
				}

				@Override
				public String getName() {
					return reloader.getName();
				}

				@Override
				public Identifier getFabricId() {
					return reloader.getEmiId();
				}
			});
		});

		EmiNetwork.initClient(packet -> {
			if (ClientPlayNetworking.canSend(packet.type())) {
				ClientPlayNetworking.send(packet);
			}
		});

		registerPacketReader(EmiNetwork.PING, PingS2CPacket::new);
		registerPacketReader(EmiNetwork.COMMAND, CommandS2CPacket::new);
		registerPacketReader(EmiNetwork.CHESS, EmiChessPacket.S2C::new);
		ClientPlayNetworking.registerGlobalReceiver(EmiRecipeSyncBoundaryPayload.TYPE, (payload, context) -> {
			ClientPacketListener connection = context.player() != null
				? context.player().connection
				: context.client().getConnection();
			if (!payload.end()) {
				RECIPE_SYNC_BOUNDARY.onSyncStart(connection);
			} else if (RECIPE_SYNC_BOUNDARY.onSyncEnd(connection)) {
				EmiAgnosFabric.setReceivedRecipeMap(EmiSyncedRecipeMaps.fromHolders(List.of()));
				EmiReloadManager.reloadRecipes();
			}
		});

		registerVanillaRecipeSerializers();

		ClientRecipeSynchronizedEvent.EVENT.register((client, recipes) -> {
			RECIPE_SYNC_BOUNDARY.onRecipesSynchronized();
            // Recipe registries are reloadable and not present in the ordinary
            // client connection RegistryAccess on Minecraft 26.3.  Use the
            // Fabric-synchronized RecipeHolders, not a nonexistent registry.
            EmiAgnosFabric.setReceivedRecipeMap(dev.emi.emi.EmiSyncedRecipeMaps.fromHolders(recipes.recipes()));
            // The recipe-sync callback is authoritative. Tags are signalled
            // separately by the client configuration/play tag listeners.
            // Marking both resources here caused two overlapping EMI reloads.
            EmiReloadManager.reloadRecipes();
        });

		ClientPlayConnectionEvents.DISCONNECT.register((handler, client) -> {
			RECIPE_SYNC_BOUNDARY.onDisconnect();
			EmiAgnosFabric.setReceivedRecipeMap(null);
			EmiClientRecipeFallback.reset();
		});
	}

	private void registerVanillaRecipeSerializers() {
		for (RecipeSerializer<?> serializer : BuiltInRegistries.RECIPE_SERIALIZER) {
			RecipeSynchronization.synchronizeRecipeSerializer(serializer);
		}
	}

	private <T extends EmiPacket> void registerPacketReader(CustomPacketPayload.Type<T> id, StreamDecoder<RegistryFriendlyByteBuf, T> decode) {
		ClientPlayNetworking.registerGlobalReceiver(id, (payload, context) -> {
			context.client().execute(() -> {
				payload.apply(context.client().player);
			});
		});
	}
}
