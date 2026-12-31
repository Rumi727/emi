package mezz.jei.api.gui.ingredient;

import java.util.List;
import java.util.Optional;
import java.util.stream.Stream;

import org.jetbrains.annotations.Nullable;
import org.jetbrains.annotations.Unmodifiable;

import mezz.jei.api.ingredients.IIngredientType;
import mezz.jei.api.ingredients.ITypedIngredient;
import mezz.jei.api.recipe.RecipeIngredientRole;
import net.minecraft.client.gui.DrawContext;

public interface IRecipeSlotView {
	<T> Stream<T> getIngredients(IIngredientType<T> ingredientType);
	@Unmodifiable List<@Nullable ITypedIngredient<?>> getAllIngredientsList();
	Stream<ITypedIngredient<?>> getAllIngredients();
	boolean isEmpty();
	<T> Optional<T> getDisplayedIngredient(IIngredientType<T> ingredientType);
	Optional<ITypedIngredient<?>> getDisplayedIngredient();
	Optional<String> getSlotName();
	RecipeIngredientRole getRole();
	void drawHighlight(DrawContext raw, int color);
}
