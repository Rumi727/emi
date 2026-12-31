package mezz.jei.api.gui.handlers;

import java.util.List;
import java.util.function.Consumer;
import mezz.jei.api.ingredients.ITypedIngredient;
import net.minecraft.client.gui.screens.Screen;
import net.minecraft.client.renderer.Rect2i;

public interface IGhostIngredientHandler<T extends Screen> {
	<I> List<Target<I>> getTargetsTyped(T gui, ITypedIngredient<I> ingredient, boolean doStart);

	void onComplete();

	default boolean shouldHighlightTargets() {
		return true;
	}

	interface Target<I> extends Consumer<I> {
		Rect2i getArea();

		@Override
		void accept(I ingredient);
	}
}
