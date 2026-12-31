package net.minecraft.text;

import java.util.Optional;

public interface StringVisitable {
	String getString();

	default <T> Optional<T> visit(StyledVisitor<T> styledVisitor, Style style) {
		return styledVisitor.accept(style, getString());
	}

	static StringVisitable plain(String value) {
		return () -> value;
	}

	@FunctionalInterface
	interface StyledVisitor<T> {
		Optional<T> accept(Style style, String asString);
	}
}
