package dev.emi.emi.api.stack;

import java.util.List;

import net.minecraft.client.gui.tooltip.TooltipComponent;
import net.minecraft.text.Text;

public class EmiStack implements EmiIngredient {
	private final Text name;
	private final List<TooltipComponent> tooltip;

	public EmiStack(Text name, List<TooltipComponent> tooltip) {
		this.name = name;
		this.tooltip = List.copyOf(tooltip);
	}

	public Text getName() {
		return name;
	}

	@Override
	public List<EmiStack> getEmiStacks() {
		return List.of(this);
	}

	@Override
	public boolean isEmpty() {
		return false;
	}

	@Override
	public List<TooltipComponent> getTooltip() {
		return tooltip;
	}
}
