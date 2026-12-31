package dev.emi.emi.runtime;

import java.lang.reflect.Field;
import java.lang.reflect.Modifier;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.List;
import java.util.regex.Matcher;
import java.util.regex.Pattern;

import dev.emi.emi.network.PingS2CPacket;
import dev.emi.emi.platform.EmiAgnos;
import dev.emi.emi.platform.EmiClient;
import net.minecraft.ChatFormatting;
import net.minecraft.client.Minecraft;
import net.minecraft.client.multiplayer.ClientPacketListener;
import net.minecraft.network.chat.Component;
import net.minecraft.world.entity.player.Player;
import net.minecraft.world.item.crafting.RecipeHolder;
import net.minecraft.world.item.crafting.RecipeMap;

/**
 * Executable regression harness compiled directly against production
 * EmiClient, EmiPacket, PingS2CPacket, and EmiClientRecipeFallback.
 */
public final class EmiClientRecipeFallbackRegressionTest {
    private static int passed = 0;

    public static void main(String[] args) throws Exception {
        Path langDir = args.length > 0 ? Path.of(args[0]) : Path.of("src/main/resources/assets/emi/lang");

        run("testOnServerIsVolatile", EmiClientRecipeFallbackRegressionTest::testOnServerIsVolatile);
        run("testSingleplayerNeverActivatesFallback", EmiClientRecipeFallbackRegressionTest::testSingleplayerNeverActivatesFallback);
        run("testGracePeriodAndTranslatableWarningAndSameIdOverride", EmiClientRecipeFallbackRegressionTest::testGracePeriodAndTranslatableWarningAndSameIdOverride);
        run("testLatePingInvalidatesImmediatelyAndReloadsOnce", EmiClientRecipeFallbackRegressionTest::testLatePingInvalidatesImmediatelyAndReloadsOnce);
        run("testDuplicatePingDoesNotReloadAgain", EmiClientRecipeFallbackRegressionTest::testDuplicatePingDoesNotReloadAgain);
        run("testGetFallbackMapGatedOnNotOnServerBeforeCleanup", EmiClientRecipeFallbackRegressionTest::testGetFallbackMapGatedOnNotOnServerBeforeCleanup);
        run("testResetAndReconnectRestartsGracePeriod", EmiClientRecipeFallbackRegressionTest::testResetAndReconnectRestartsGracePeriod);
        run("testPingDuringVanillaLoadClearsVanillaTags", EmiClientRecipeFallbackRegressionTest::testPingDuringVanillaLoadClearsVanillaTags);
        run("testTranslationFilesContainEmiWarning", () -> testTranslationFilesContainEmiWarning(langDir));

        System.out.println("ALL " + passed + " FALLBACK REGRESSION TESTS PASSED");
    }

    private interface TestCase {
        void run() throws Exception;
    }

    private static void run(String name, TestCase test) throws Exception {
        resetWorld();
        test.run();
        passed++;
        System.out.println("[PASS] " + name);
    }

    private static void resetWorld() {
        EmiClientRecipeFallback.reset();
        EmiClient.onServer = false;
        EmiAgnos.serverMap = null;
        EmiReloadManager.reset();
        EmiLog.reset();
        VanillaClientRecipeLoader.reset();
        VanillaRecipeTags.resetCounters();
        Minecraft.resetInstance();
    }

    private static Minecraft connectRemote(RecipeMap vanilla, RecipeMap server) {
        Minecraft client = Minecraft.getInstance();
        client.connection = new ClientPacketListener();
        client.level = new Minecraft.ClientLevel();
        client.singleplayerServer = null;
        client.player = new Player();
        EmiAgnos.serverMap = server;
        VanillaClientRecipeLoader.loader = () -> vanilla;
        return client;
    }

    private static RecipeMap defaultVanillaMap() {
        return new RecipeMap(List.of(
                RecipeHolder.of("minecraft:stick", "vanilla:stick"),
                RecipeHolder.of("minecraft:torch", "vanilla:torch")
        ));
    }

    private static RecipeMap defaultServerMap() {
        return new RecipeMap(List.of(
                RecipeHolder.of("minecraft:stick", "server:stick"),
                RecipeHolder.of("custom:gear", "server:gear")
        ));
    }

    private static void tick(int count) {
        for (int i = 0; i < count; i++) {
            EmiClientRecipeFallback.tick();
        }
    }

    private static void testOnServerIsVolatile() throws Exception {
        Field onServer = EmiClient.class.getField("onServer");
        assertTrue(Modifier.isVolatile(onServer.getModifiers()), "EmiClient.onServer must be volatile");
    }

    private static void testSingleplayerNeverActivatesFallback() {
        Minecraft client = connectRemote(defaultVanillaMap(), defaultServerMap());
        client.singleplayerServer = new Object();

        tick(100);

        assertNull(EmiClientRecipeFallback.getFallbackMap(), "singleplayer must not create fallback map");
        assertFalse(EmiClientRecipeFallback.isUsingFallback(), "singleplayer must not use fallback");
        assertEquals(0, VanillaClientRecipeLoader.loadCount, "singleplayer must not load vanilla recipes");
        assertEquals(0, EmiReloadManager.reloadCount, "singleplayer must not trigger fallback reload");
        assertEquals(0, client.gui.hud.getChat().messages.size(), "singleplayer must not emit warning chat");
    }

    private static void testGracePeriodAndTranslatableWarningAndSameIdOverride() {
        Minecraft client = connectRemote(defaultVanillaMap(), defaultServerMap());

        tick(59);
        assertNull(EmiClientRecipeFallback.getFallbackMap(), "fallback must not activate before grace period");
        assertFalse(EmiClientRecipeFallback.isUsingFallback(), "isUsingFallback must be false during grace period");
        assertEquals(0, EmiReloadManager.reloadCount, "no reload during grace period");

        tick(1);
        RecipeMap fallback = EmiClientRecipeFallback.getFallbackMap();
        assertNotNull(fallback, "fallback must activate on tick 60");
        assertTrue(EmiClientRecipeFallback.isUsingFallback(), "isUsingFallback must be true after activation");
        assertTrue(VanillaRecipeTags.isPopulated(), "vanilla tags should be loaded when fallback activates");
        assertEquals(1, EmiReloadManager.reloadCount, "fallback activation must reload once");

        // Verify same-ID override: server entry wins over vanilla entry with identical ID.
        assertEquals(3, fallback.values().size(), "combined map must have 3 recipes");
        assertEquals("server:stick", fallback.get("minecraft:stick").value(), "server recipe must override same-ID vanilla recipe");
        assertEquals("vanilla:torch", fallback.get("minecraft:torch").value(), "non-overridden vanilla recipe must remain");
        assertEquals("server:gear", fallback.get("custom:gear").value(), "server-only recipe must be included");

        // Verify translatable [EMI] warning chat message.
        assertEquals(1, client.gui.hud.getChat().messages.size(), "exactly one fallback warning message expected");
        Component message = client.gui.hud.getChat().messages.get(0);
        assertTrue(message.isTranslatable(), "fallback warning must be translatable, not literal");
        assertEquals("emi.message.vanilla_recipe_fallback", message.getValue(), "unexpected translation key");
        assertEquals(ChatFormatting.YELLOW, message.getStyle(), "fallback warning must be yellow");

        // Server recipe update while fallback is active rebuilds once and preserves same-ID override.
        EmiAgnos.serverMap = new RecipeMap(List.of(
                RecipeHolder.of("minecraft:stick", "server:stick_v2"),
                RecipeHolder.of("custom:gear", "server:gear")
        ));
        tick(1);
        assertEquals(2, EmiReloadManager.reloadCount, "server map update must trigger one rebuild reload");
        assertEquals("server:stick_v2", EmiClientRecipeFallback.getFallbackMap().get("minecraft:stick").value(),
                "updated server recipe must still override vanilla recipe");
        tick(5);
        assertEquals(2, EmiReloadManager.reloadCount, "unchanged server map must not reload again");
    }

    private static void testLatePingInvalidatesImmediatelyAndReloadsOnce() {
        Minecraft client = connectRemote(defaultVanillaMap(), defaultServerMap());
        tick(60);
        assertNotNull(EmiClientRecipeFallback.getFallbackMap(), "precondition: fallback active");
        assertTrue(VanillaRecipeTags.isPopulated(), "precondition: vanilla tags populated");
        int reloadsBeforePing = EmiReloadManager.reloadCount;
        int clearsBeforePing = VanillaRecipeTags.clearCount;

        // Client-thread receipt of late PingS2CPacket.
        new PingS2CPacket().apply(client.player);

        // Immediately invalidated without waiting for next tick.
        assertTrue(EmiClient.onServer, "late ping must set EmiClient.onServer = true");
        assertNull(EmiClientRecipeFallback.getFallbackMap(), "late ping must immediately clear fallbackMap");
        assertFalse(EmiClientRecipeFallback.isUsingFallback(), "late ping must immediately disable isUsingFallback");
        assertFalse(VanillaRecipeTags.isPopulated(), "late ping must immediately clear vanilla tags");
        assertTrue(VanillaRecipeTags.clearCount > clearsBeforePing, "VanillaRecipeTags.clear() must be invoked");
        assertEquals(reloadsBeforePing + 1, EmiReloadManager.reloadCount, "late ping must reload exactly once");

        // Next tick must not trigger another reload or repeated tag clear.
        int clearsAfterPing = VanillaRecipeTags.clearCount;
        tick(5);
        assertEquals(reloadsBeforePing + 1, EmiReloadManager.reloadCount, "subsequent ticks must not reload again");
        assertEquals(clearsAfterPing, VanillaRecipeTags.clearCount, "idle ticks on EMI server must not repeat tag clear");
    }

    private static void testDuplicatePingDoesNotReloadAgain() {
        Minecraft client = connectRemote(defaultVanillaMap(), defaultServerMap());
        tick(60);
        int reloadsBeforePing = EmiReloadManager.reloadCount;

        new PingS2CPacket().apply(client.player);
        assertEquals(reloadsBeforePing + 1, EmiReloadManager.reloadCount, "first late ping reloads once");
        int clearsAfterFirstPing = VanillaRecipeTags.clearCount;

        new PingS2CPacket().apply(client.player);
        new PingS2CPacket().apply(client.player);
        assertEquals(reloadsBeforePing + 1, EmiReloadManager.reloadCount, "duplicate pings must not reload again");
        assertEquals(clearsAfterFirstPing, VanillaRecipeTags.clearCount, "duplicate pings must not repeat tag clear");
        assertNull(EmiClientRecipeFallback.getFallbackMap(), "fallback must remain cleared after duplicate pings");
        assertFalse(VanillaRecipeTags.isPopulated(), "vanilla tags must remain cleared after duplicate pings");

        // Early ping during grace period (fallback never active): zero reloads and zero tag clears.
        resetWorld();
        client = connectRemote(defaultVanillaMap(), defaultServerMap());
        tick(10);
        int clearsBeforeEarlyPing = VanillaRecipeTags.clearCount;
        new PingS2CPacket().apply(client.player);
        new PingS2CPacket().apply(client.player);
        assertEquals(0, EmiReloadManager.reloadCount, "early ping when fallback was inactive must not reload");
        assertEquals(clearsBeforeEarlyPing, VanillaRecipeTags.clearCount, "early pings without active fallback must not clear tags");
        tick(100);
        assertEquals(0, EmiReloadManager.reloadCount, "ticks after early ping must not activate fallback or reload");
        assertEquals(clearsBeforeEarlyPing, VanillaRecipeTags.clearCount, "idle ticks after early ping must not clear tags");
        assertNull(EmiClientRecipeFallback.getFallbackMap(), "fallback must stay null after early ping");
    }

    private static void testGetFallbackMapGatedOnNotOnServerBeforeCleanup() {
        connectRemote(defaultVanillaMap(), defaultServerMap());
        tick(60);
        assertNotNull(EmiClientRecipeFallback.getFallbackMap(), "precondition: fallback active");
        int reloadsBefore = EmiReloadManager.reloadCount;

        // Simulate EmiClient.onServer flipping true before client-thread cleanup runs.
        EmiClient.onServer = true;

        assertNull(EmiClientRecipeFallback.getFallbackMap(),
                "getFallbackMap() must return null as soon as onServer is true, even before cleanup");
        assertFalse(EmiClientRecipeFallback.isUsingFallback(),
                "isUsingFallback() must return false as soon as onServer is true");

        // Client-thread cleanup via tick() clears vanilla tags and reloads once.
        tick(1);
        assertFalse(VanillaRecipeTags.isPopulated(), "cleanup must clear vanilla tags");
        assertEquals(reloadsBefore + 1, EmiReloadManager.reloadCount, "cleanup must reload once");
        int clearsAfterCleanup = VanillaRecipeTags.clearCount;
        tick(5);
        assertEquals(reloadsBefore + 1, EmiReloadManager.reloadCount, "subsequent tick must not reload again");
        assertEquals(clearsAfterCleanup, VanillaRecipeTags.clearCount, "idle ticks after cleanup must not repeat tag clear");
    }

    private static void testResetAndReconnectRestartsGracePeriod() {
        Minecraft client = connectRemote(defaultVanillaMap(), defaultServerMap());
        tick(60);
        assertNotNull(EmiClientRecipeFallback.getFallbackMap(), "precondition: fallback active on connection 1");
        assertTrue(VanillaRecipeTags.isPopulated(), "precondition: vanilla tags loaded on connection 1");

        // Simulate loader disconnect hook + MinecraftClientMixin disconnect.
        EmiClientRecipeFallback.reset();
        EmiClient.onServer = false;
        assertNull(EmiClientRecipeFallback.getFallbackMap(), "reset must clear fallbackMap");
        assertFalse(EmiClientRecipeFallback.isUsingFallback(), "reset must clear isUsingFallback");
        assertFalse(VanillaRecipeTags.isPopulated(), "reset must clear vanilla tags");

        // Reconnect with a new connection: grace period must restart from 0.
        client.connection = new ClientPacketListener();
        int reloadsAfterDisconnect = EmiReloadManager.reloadCount;
        tick(59);
        assertNull(EmiClientRecipeFallback.getFallbackMap(), "reconnected server must wait full grace period");
        assertEquals(reloadsAfterDisconnect, EmiReloadManager.reloadCount, "no reload before reconnect grace expires");
        tick(1);
        assertNotNull(EmiClientRecipeFallback.getFallbackMap(), "fallback must activate after reconnect grace period");
        assertEquals(reloadsAfterDisconnect + 1, EmiReloadManager.reloadCount, "reconnect fallback must reload once");

        // Direct connection swap without explicit disconnect must also reset and restart grace.
        client.connection = new ClientPacketListener();
        tick(1);
        assertNull(EmiClientRecipeFallback.getFallbackMap(), "connection change must reset previous fallback");
        assertFalse(VanillaRecipeTags.isPopulated(), "connection change must clear vanilla tags");
        tick(58);
        assertNull(EmiClientRecipeFallback.getFallbackMap(), "connection change must honor full grace period");
        tick(1);
        assertNotNull(EmiClientRecipeFallback.getFallbackMap(), "fallback must activate on tick 60 of new connection");
    }

    private static void testPingDuringVanillaLoadClearsVanillaTags() {
        Minecraft client = connectRemote(defaultVanillaMap(), defaultServerMap());
        VanillaClientRecipeLoader.loader = () -> {
            // Simulate a PingS2CPacket arriving while vanilla recipes are loading.
            new PingS2CPacket().apply(client.player);
            return defaultVanillaMap();
        };

        tick(60);

        assertNull(EmiClientRecipeFallback.getFallbackMap(), "fallback must not activate if onServer turned true during load");
        assertFalse(VanillaRecipeTags.isPopulated(), "vanilla tags must be cleared if onServer turned true during load");
        assertEquals(0, EmiReloadManager.reloadCount, "must not reload fallback if onServer turned true during load");
        int clearsAfterLoad = VanillaRecipeTags.clearCount;
        assertTrue(clearsAfterLoad > 0, "ping during load must clear vanilla tags");
        tick(5);
        assertEquals(clearsAfterLoad, VanillaRecipeTags.clearCount, "idle ticks after ping-during-load must not repeat tag clear");
    }

    private static void testTranslationFilesContainEmiWarning(Path langDir) throws Exception {
        String enValue = readLangKey(langDir.resolve("en_us.json"), "emi.message.vanilla_recipe_fallback");
        assertNotNull(enValue, "en_us.json must define emi.message.vanilla_recipe_fallback");
        assertTrue(enValue.startsWith("[EMI]"), "en_us warning must start with [EMI]");
        assertFalse(enValue.contains("[PF-EMI]"), "en_us warning must not contain [PF-EMI]");
        String enLower = enValue.toLowerCase();
        assertTrue(enLower.contains("missing") && enLower.contains("deleted"),
                "en_us warning must mention missing and deleted recipes: " + enValue);

        String koValue = readLangKey(langDir.resolve("ko_kr.json"), "emi.message.vanilla_recipe_fallback");
        assertNotNull(koValue, "ko_kr.json must define emi.message.vanilla_recipe_fallback");
        assertTrue(koValue.startsWith("[EMI]"), "ko_kr warning must start with [EMI]");
        assertFalse(koValue.contains("[PF-EMI]"), "ko_kr warning must not contain [PF-EMI]");
        assertTrue(koValue.contains("누락") && koValue.contains("삭제"),
                "ko_kr warning must mention missing and deleted recipes: " + koValue);
    }

    private static String readLangKey(Path file, String key) throws Exception {
        String content = Files.readString(file, StandardCharsets.UTF_8);
        Pattern pattern = Pattern.compile("\"" + Pattern.quote(key) + "\"\\s*:\\s*\"((?:[^\"\\\\]|\\\\.)*)\"");
        Matcher matcher = pattern.matcher(content);
        return matcher.find() ? matcher.group(1) : null;
    }

    private static void assertTrue(boolean condition, String message) {
        if (!condition) {
            throw new AssertionError(message);
        }
    }

    private static void assertFalse(boolean condition, String message) {
        if (condition) {
            throw new AssertionError(message);
        }
    }

    private static void assertNull(Object value, String message) {
        if (value != null) {
            throw new AssertionError(message + " (was: " + value + ")");
        }
    }

    private static void assertNotNull(Object value, String message) {
        if (value == null) {
            throw new AssertionError(message);
        }
    }

    private static void assertEquals(Object expected, Object actual, String message) {
        if (expected == null ? actual != null : !expected.equals(actual)) {
            throw new AssertionError(message + " (expected: " + expected + ", actual: " + actual + ")");
        }
    }
}
