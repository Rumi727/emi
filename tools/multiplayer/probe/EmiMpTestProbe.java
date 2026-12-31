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
import dev.emi.emi.platform.EmiClient;
import net.minecraft.client.MinecraftClient;
import net.minecraft.item.Items;
import net.minecraft.util.Identifier;

/**
 * Test-only client probe injected exclusively into the temporary 1.21.11 Yarn
 * multiplayer integration fixture by tools/multiplayer/run_mp_test.py (Fabric & NeoForge).
 */
public final class EmiMpTestProbe {
	private static final Identifier TARGET_ID = EmiPort.id("emi_test", "dirt_to_diamond");
	private static final AtomicInteger BAKE_SEQ = new AtomicInteger(0);
	private static volatile boolean stopTriggered = false;

	private EmiMpTestProbe() {
	}

	public static void onBakeComplete() {
		int seq = BAKE_SEQ.incrementAndGet();
		EmiRecipeManager manager = EmiApi.getRecipeManager();
		int totalRecipes = manager != null ? manager.getRecipes().size() : -1;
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

		String line = "[EMI-MP-PROBE] event=bake seq=" + seq
				+ " totalRecipes=" + totalRecipes
				+ " onServer=" + onServer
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
				+ " onServer=" + EmiClient.onServer;
		emit(line);
	}

	public static void onDisconnect() {
		String line = "[EMI-MP-PROBE] event=disconnect"
				+ " onServer=" + EmiClient.onServer;
		emit(line);
	}

	public static void onClientTick(MinecraftClient client) {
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
			client.scheduleStop();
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
