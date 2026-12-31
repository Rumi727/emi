package dev.emi.emi.runtime;

import java.util.ArrayList;
import java.util.List;

public final class EmiLog {
	public static final List<String> ERRORS = new ArrayList<>();

	private EmiLog() {
	}

	public static void reset() {
		ERRORS.clear();
	}

	public static void error(String message, Throwable t) {
		ERRORS.add(message + ": " + (t == null ? "null" : t.getMessage()));
	}
}
