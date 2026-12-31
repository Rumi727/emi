package dev.emi.emi.runtime;

import java.util.ArrayList;
import java.util.List;
import net.minecraft.client.gui.GuiGraphicsExtractor;

public final class EmiDrawContext {
	public record FillCall(int x, int y, int width, int height, int color) {}

	public static final List<FillCall> fills = new ArrayList<>();

	private EmiDrawContext() {}

	public static EmiDrawContext wrap(GuiGraphicsExtractor raw) {
		return new EmiDrawContext();
	}

	public void fill(int x, int y, int width, int height, int color) {
		fills.add(new FillCall(x, y, width, height, color));
	}

	public static void reset() {
		fills.clear();
	}
}
