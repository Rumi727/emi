package dev.emi.emi.runtime;

import java.util.ArrayList;
import java.util.List;

public final class EmiLog {
	public static final List<String> errors = new ArrayList<>();

	private EmiLog() {}

	public static void error(String message, Throwable t) {
		errors.add(message + ": " + t.getMessage());
	}

	public static void reset() {
		errors.clear();
	}
}
