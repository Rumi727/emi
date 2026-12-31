package dev.emi.emi.api.widget;

import java.util.ArrayList;
import java.util.List;

import dev.emi.emi.api.recipe.EmiRecipe;
import dev.emi.emi.api.stack.EmiIngredient;
import net.minecraft.client.gui.DrawContext;
import net.minecraft.client.gui.tooltip.TooltipComponent;

public class SlotWidget {
	protected final EmiIngredient stack;
	protected final int x;
	protected final int y;
	protected int width = 18;
	protected int height = 18;
	private final List<TooltipComponent> slotSuffixTooltips = new ArrayList<>();

	public SlotWidget(EmiIngredient stack, int x, int y) {
		this.stack = stack;
		this.x = x;
		this.y = y;
	}

	public EmiIngredient getStack() {
		return stack;
	}

	public Bounds getBounds() {
		return new Bounds(x, y, width, height);
	}

	public SlotWidget recipeContext(EmiRecipe recipe) {
		return this;
	}

	public SlotWidget drawBack(boolean drawBack) {
		return this;
	}

	public SlotWidget customBackground(Object id, int u, int v, int width, int height) {
		this.width = width;
		this.height = height;
		return this;
	}

	public SlotWidget large(boolean large) {
		if (large) {
			this.width = 26;
			this.height = 26;
		}
		return this;
	}

	public void render(DrawContext raw, int mouseX, int mouseY, float delta) {
	}

	public void drawStack(DrawContext raw, int mouseX, int mouseY, float delta) {
	}

	public void drawOverlay(DrawContext raw, int mouseX, int mouseY, float delta) {
	}

	public void addSlotSuffixTooltip(TooltipComponent component) {
		slotSuffixTooltips.add(component);
	}

	protected void addSlotTooltip(List<TooltipComponent> list) {
		list.addAll(slotSuffixTooltips);
	}

	public List<TooltipComponent> getTooltip(int mouseX, int mouseY) {
		List<TooltipComponent> list = new ArrayList<>(stack.getTooltip());
		addSlotTooltip(list);
		return list;
	}
}
