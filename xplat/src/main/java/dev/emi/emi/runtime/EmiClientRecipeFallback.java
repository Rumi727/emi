package dev.emi.emi.runtime;

import java.util.LinkedHashMap;
import java.util.Map;

import dev.emi.emi.platform.EmiAgnos;
import dev.emi.emi.platform.EmiClient;
import net.minecraft.client.MinecraftClient;
import net.minecraft.client.network.ClientPlayNetworkHandler;
import net.minecraft.recipe.PreparedRecipes;
import net.minecraft.recipe.RecipeEntry;
import net.minecraft.text.Text;
import net.minecraft.util.Formatting;
import net.minecraft.util.Identifier;

/**
 * Read-only vanilla recipe browser on remote servers without the EMI protocol.
 * The server's recipes override matching bundled vanilla IDs. A server can
 * legitimately send an empty or incomplete recipe book; that does not mean it
 * contains all vanilla recipes. Never change game-side recipe permissions.
 */
public final class EmiClientRecipeFallback {
	private static final int GRACE_TICKS = 60;
	private static volatile PreparedRecipes fallbackMap;
	private static PreparedRecipes vanillaMap;
	private static PreparedRecipes lastServerMap;
	private static ClientPlayNetworkHandler connection;
	private static int ticksWithoutRecipes;
	private static boolean attempted;

	private EmiClientRecipeFallback() {}

	/** Runs on the Minecraft client thread. */
	public static void tick() {
		MinecraftClient client = MinecraftClient.getInstance();
		ClientPlayNetworkHandler current = client.getNetworkHandler();
		if (current == null || client.world == null || client.getServer() != null) {
			reset();
			return;
		}
		if (current != connection) {
			reset();
			connection = current;
		}

		// A genuine EMI server can synchronize its complete recipe set. Never
		// overlay bundled vanilla recipes on that explicitly modded protocol.
		if (EmiClient.onServer) {
			if (fallbackMap != null || vanillaMap != null) {
				onServerDetected();
			}
			return;
		}

		PreparedRecipes server = EmiAgnos.getServerRecipeMap();
		if (vanillaMap != null) {
			// Recipe-sync callbacks can arrive after fallback loads (or during
			// a server-side reload). Rebuild once per changed map, not per tick.
			if (lastServerMap != server) {
				lastServerMap = server;
				fallbackMap = combine(vanillaMap, server);
				EmiLog.info("Refreshed client vanilla recipe display with updated server recipes");
				EmiReloadManager.reload();
			}
			return;
		}
		if (attempted || ++ticksWithoutRecipes < GRACE_TICKS) {
			return;
		}
		attempted = true;
		PreparedRecipes vanilla = VanillaClientRecipeLoader.load(client.world.getRegistryManager());
		if (connection != current || client.world == null || EmiClient.onServer) {
			VanillaRecipeTags.clear();
			return;
		}
		if (vanilla == null || vanilla.recipes().isEmpty()) {
			VanillaRecipeTags.clear();
			EmiLog.warn("Unable to load bundled vanilla recipes for this remote server");
			return;
		}

		vanillaMap = vanilla;
		lastServerMap = EmiAgnos.getServerRecipeMap();
		fallbackMap = combine(vanilla, lastServerMap);
		EmiLog.warn("Using bundled vanilla recipe browser; server recipes take precedence, but unavailable server data may differ");
		if (client.player != null && client.inGameHud != null) {
			client.inGameHud.getChatHud().addMessage(
					Text.translatable("emi.message.vanilla_recipe_fallback")
							.formatted(Formatting.YELLOW));
		}
		EmiReloadManager.reload();
	}

	private static PreparedRecipes combine(PreparedRecipes vanilla, PreparedRecipes server) {
		if (server == null || server.recipes().isEmpty()) {
			return vanilla;
		}
		Map<Identifier, RecipeEntry<?>> combined = new LinkedHashMap<>();
		for (RecipeEntry<?> entry : vanilla.recipes()) {
			combined.put(entry.id().getValue(), entry);
		}
		for (RecipeEntry<?> entry : server.recipes()) {
			combined.put(entry.id().getValue(), entry);
		}
		EmiLog.info("Serverless browser: " + vanilla.recipes().size() + " vanilla recipes, "
				+ server.recipes().size() + " server recipes, " + combined.size() + " combined; server IDs win");
		return PreparedRecipes.of(combined.values());
	}

	/** Runs on the Minecraft client thread when an EMI server handshake is received. */
	public static void onServerDetected() {
		EmiClient.onServer = true;
		boolean wasActive = fallbackMap != null || vanillaMap != null;
		if (!wasActive) {
			return;
		}
		fallbackMap = null;
		vanillaMap = null;
		lastServerMap = null;
		VanillaRecipeTags.clear();
		EmiLog.info("EMI server detected; switched back to server-authoritative recipes");
		EmiReloadManager.reload();
	}

	public static PreparedRecipes getFallbackMap() {
		return EmiClient.onServer ? null : fallbackMap;
	}

	public static boolean isUsingFallback() {
		return getFallbackMap() != null;
	}

	public static void reset() {
		fallbackMap = null;
		vanillaMap = null;
		lastServerMap = null;
		connection = null;
		ticksWithoutRecipes = 0;
		attempted = false;
		VanillaRecipeTags.clear();
	}
}
