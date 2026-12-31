package mezz.jei.api.ingredients;

import mezz.jei.api.gui.builder.ITooltipBuilder;
import net.minecraft.client.gui.DrawContext;

public interface IIngredientRenderer<T> {
	default int getWidth() {
		return 16;
	}

	default int getHeight() {
		return 16;
	}

	default void render(DrawContext raw, T ingredient) {
	}

	void getTooltip(ITooltipBuilder tooltip, T ingredient);
}
