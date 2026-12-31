package net.minecraft.text;

public interface Text extends StringVisitable {
	OrderedText asOrderedText();

	static MutableText literal(String value) {
		return new MutableText(value);
	}

	static MutableText empty() {
		return new MutableText("");
	}
}
