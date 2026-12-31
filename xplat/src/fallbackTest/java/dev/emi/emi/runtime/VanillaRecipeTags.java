package dev.emi.emi.runtime;

public final class VanillaRecipeTags {
    private static boolean populated;
    public static int clearCount;

    private VanillaRecipeTags() {}

    public static void markLoaded() {
        populated = true;
    }

    public static boolean isPopulated() {
        return populated;
    }

    public static void clear() {
        populated = false;
        clearCount++;
    }

    public static void resetCounters() {
        populated = false;
        clearCount = 0;
    }
}
