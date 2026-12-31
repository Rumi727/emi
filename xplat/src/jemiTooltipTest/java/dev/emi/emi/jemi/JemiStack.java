package dev.emi.emi.jemi;

import java.util.ArrayList;
import java.util.List;

import dev.emi.emi.api.stack.EmiStack;
import dev.emi.emi.jemi.impl.JemiTooltipBuilder;
import mezz.jei.api.ingredients.IIngredientRenderer;
import net.minecraft.client.gui.tooltip.TooltipComponent;
import net.minecraft.text.Text;

public class JemiStack<T> extends EmiStack {
	public final T ingredient;
	public IIngredientRenderer<T> renderer;
	private final List<TooltipComponent> trailing;

	public JemiStack(Text name, T ingredient, IIngredientRenderer<T> renderer, List<TooltipComponent> trailing) {
		super(name, List.of());
		this.ingredient = ingredient;
		this.renderer = renderer;
		this.trailing = List.copyOf(trailing);
	}

	public JemiStack<T> copy() {
		return new JemiStack<>(getName(), ingredient, renderer, trailing);
	}

	@Override
	public List<TooltipComponent> getTooltip() {
		List<TooltipComponent> list = new ArrayList<>();
		JemiTooltipBuilder builder = new JemiTooltipBuilder();
		if (renderer != null) {
			renderer.getTooltip(builder, ingredient);
		}
		list.addAll(builder.toClientComponents());
		list.addAll(trailing);
		return list;
	}
}
