package dev.emi.emi.api.stack;

import java.util.List;

import net.minecraft.client.gui.tooltip.TooltipComponent;

public interface EmiIngredient {
	List<EmiStack> getEmiStacks();

	boolean isEmpty();

	List<TooltipComponent> getTooltip();

	static EmiIngredient of(List<EmiStack> stacks) {
		if (stacks.size() == 1) {
			return stacks.get(0);
		}
		List<EmiStack> copy = List.copyOf(stacks);
		return new EmiIngredient() {
			@Override
			public List<EmiStack> getEmiStacks() {
				return copy;
			}

			@Override
			public boolean isEmpty() {
				return copy.isEmpty();
			}

			@Override
			public List<TooltipComponent> getTooltip() {
				return copy.isEmpty() ? List.of() : copy.get(0).getTooltip();
			}
		};
	}
}
