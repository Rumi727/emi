package net.minecraft.client.gui.tooltip;

import net.minecraft.item.tooltip.TooltipData;
import net.minecraft.text.OrderedText;

public final class TooltipComponent {
	private final String text;
	private final TooltipData data;
	private final String marker;

	private TooltipComponent(String text, TooltipData data, String marker) {
		this.text = text;
		this.data = data;
		this.marker = marker;
	}

	public static TooltipComponent of(OrderedText orderedText) {
		return new TooltipComponent(orderedText.text(), null, null);
	}

	public static TooltipComponent of(TooltipData data) {
		return new TooltipComponent(null, data, null);
	}

	public static TooltipComponent customRenderedTitle(String label) {
		return new TooltipComponent(label, null, "rendered-title");
	}

	public String text() {
		return text;
	}

	public TooltipData data() {
		return data;
	}

	public String marker() {
		return marker;
	}

	@Override
	public String toString() {
		if (data != null) {
			return "TooltipData(" + data + ")";
		}
		return marker == null ? text : marker + ":" + text;
	}
}
