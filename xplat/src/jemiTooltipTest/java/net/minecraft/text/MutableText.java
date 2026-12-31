package net.minecraft.text;

public final class MutableText implements Text {
	private final StringBuilder content;
	private Style style = Style.EMPTY;

	public MutableText(String initial) {
		this.content = new StringBuilder(initial);
	}

	public MutableText append(Text other) {
		this.content.append(other.getString());
		return this;
	}

	public MutableText setStyle(Style style) {
		this.style = style;
		return this;
	}

	public Style getStyle() {
		return style;
	}

	@Override
	public String getString() {
		return content.toString();
	}

	@Override
	public OrderedText asOrderedText() {
		String snapshot = content.toString();
		return () -> snapshot;
	}

	@Override
	public String toString() {
		return content.toString();
	}
}
