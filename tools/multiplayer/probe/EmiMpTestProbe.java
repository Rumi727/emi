package dev.emi.emi.runtime;

import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.nio.file.StandardOpenOption;
import java.util.concurrent.atomic.AtomicInteger;

import dev.emi.emi.EmiPort;
import dev.emi.emi.api.EmiApi;
import dev.emi.emi.api.recipe.EmiRecipe;
import dev.emi.emi.api.recipe.EmiRecipeManager;
import dev.emi.emi.api.stack.EmiStack;
import dev.emi.emi.platform.EmiAgnos;
import dev.emi.emi.platform.EmiClient;
import net.minecraft.client.Minecraft;
import net.minecraft.core.registries.Registries;
import net.minecraft.resources.Identifier;
import net.minecraft.resources.ResourceKey;
import net.minecraft.world.item.Items;
import net.minecraft.world.item.crafting.RecipeMap;

/**
 * Test-only client probe injected exclusively into the temporary multiplayer
 * integration fixture by tools/multiplayer/run_mp_test.py (Fabric & NeoForge).
 */
public final class EmiMpTestProbe {
	private static final Identifier TARGET_ID = EmiPort.id("emi_test", "dirt_to_diamond");
	private static final Identifier KNOWN_CRAFTING_RECIPE_ID = EmiPort.id("minecraft", "crafting_table");
	private static final AtomicInteger BAKE_SEQ = new AtomicInteger(0);
	private static volatile boolean stopTriggered = false;

	private EmiMpTestProbe() {
	}

	public static void onBakeComplete() {
		int seq = BAKE_SEQ.incrementAndGet();
		RecipeMap rawRecipeMap = EmiAgnos.getRecipeMap();
		boolean rawRecipeMapNonNull = rawRecipeMap != null;
		int rawRecipeMapSize = rawRecipeMap != null ? rawRecipeMap.values().size() : -1;
		boolean rawHasKnownRecipe = rawRecipeMap != null
				&& rawRecipeMap.byKey(ResourceKey.create(Registries.RECIPE, KNOWN_CRAFTING_RECIPE_ID)) != null;
		EmiRecipeManager manager = EmiApi.getRecipeManager();
		int totalRecipes = manager != null ? manager.getRecipes().size() : -1;
		boolean knownRecipePresent = manager != null && manager.getRecipe(KNOWN_CRAFTING_RECIPE_ID) != null;
		EmiRecipe recipe = manager != null ? manager.getRecipe(TARGET_ID) : null;
		boolean present = recipe != null;
		String recipeId = present ? String.valueOf(recipe.getId()) : "null";
		String outputs = present
				? recipe.getOutputs().stream().map(s -> s.getId() + "*" + s.getAmount()).toList().toString()
				: "[]";
		boolean inDiamondOutputs = manager != null && manager.getRecipesByOutput(EmiStack.of(Items.DIAMOND))
				.stream().anyMatch(r -> TARGET_ID.equals(r.getId()));
		boolean inEmeraldOutputs = manager != null && manager.getRecipesByOutput(EmiStack.of(Items.EMERALD))
				.stream().anyMatch(r -> TARGET_ID.equals(r.getId()));
		boolean onServer = EmiClient.onServer;
		boolean usingFallback = EmiClientRecipeFallback.isUsingFallback();

		String line = "[EMI-MP-PROBE] event=bake seq=" + seq
				+ " totalRecipes=" + totalRecipes
				+ " onServer=" + onServer
				+ " usingFallback=" + usingFallback
				+ " rawRecipeMapNonNull=" + rawRecipeMapNonNull
				+ " rawRecipeMapSize=" + rawRecipeMapSize
				+ " knownRecipeId=" + KNOWN_CRAFTING_RECIPE_ID
				+ " rawHasKnownRecipe=" + rawHasKnownRecipe
				+ " knownRecipePresent=" + knownRecipePresent
				+ " targetId=" + TARGET_ID
				+ " present=" + present
				+ " recipeId=" + recipeId
				+ " outputs=" + outputs
				+ " inDiamondOutputs=" + inDiamondOutputs
				+ " inEmeraldOutputs=" + inEmeraldOutputs;
		emit(line);
	}

	public static void onPingReceived() {
		String line = "[EMI-MP-PROBE] event=ping_received"
				+ " onServer=" + EmiClient.onServer
				+ " usingFallback=" + EmiClientRecipeFallback.isUsingFallback();
		emit(line);
	}

	public static void onDisconnect() {
		String line = "[EMI-MP-PROBE] event=disconnect"
				+ " onServer=" + EmiClient.onServer
				+ " usingFallback=" + EmiClientRecipeFallback.isUsingFallback();
		emit(line);
	}

	public static void onClientTick(Minecraft client) {
		if (stopTriggered) {
			return;
		}
		String stopPath = System.getProperty("emi.mp.stop.file");
		if (stopPath == null || stopPath.isEmpty()) {
			return;
		}
		Path p = Path.of(stopPath);
		if (Files.exists(p)) {
			stopTriggered = true;
			try {
				Files.deleteIfExists(p);
			} catch (Exception ignored) {
			}
			emit("[EMI-MP-PROBE] event=stop_requested");
			client.stop();
		}
	}

	private static synchronized void emit(String line) {
		EmiLog.info(line);
		String logPath = System.getProperty("emi.mp.probe.log");
		if (logPath != null && !logPath.isEmpty()) {
			try {
				Path p = Path.of(logPath);
				Path parent = p.getParent();
				if (parent != null) {
					Files.createDirectories(parent);
				}
				Files.writeString(
						p,
						line + System.lineSeparator(),
						StandardCharsets.UTF_8,
						StandardOpenOption.CREATE,
						StandardOpenOption.APPEND
				);
			} catch (Exception e) {
				EmiLog.error("Failed writing EMI MP probe log", e);
			}
		}
	}
}
