package dev.emi.emi.runtime;

public final class EmiReloadManager {
    public static int reloadCount;

    private EmiReloadManager() {}

    public static void reload() {
        reloadCount++;
    }

    public static void reset() {
        reloadCount = 0;
    }
}
