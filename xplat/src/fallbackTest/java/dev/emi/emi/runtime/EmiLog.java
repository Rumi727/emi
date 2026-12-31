package dev.emi.emi.runtime;

import java.util.ArrayList;
import java.util.List;

public final class EmiLog {
    public static final List<String> infoMessages = new ArrayList<>();
    public static final List<String> warnMessages = new ArrayList<>();

    private EmiLog() {}

    public static void info(String message) {
        infoMessages.add(message);
    }

    public static void warn(String message) {
        warnMessages.add(message);
    }

    public static void reset() {
        infoMessages.clear();
        warnMessages.clear();
    }
}
