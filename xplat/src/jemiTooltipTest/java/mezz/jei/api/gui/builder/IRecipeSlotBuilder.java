package mezz.jei.api.gui.builder;

import java.util.List;
import java.util.Optional;

import org.jetbrains.annotations.Nullable;

import mezz.jei.api.gui.drawable.IDrawable;
import mezz.jei.api.gui.ingredient.IRecipeSlotRichTooltipCallback;
import mezz.jei.api.ingredients.IIngredientRenderer;
import mezz.jei.api.ingredients.IIngredientType;
import mezz.jei.api.ingredients.ITypedIngredient;
import net.minecraft.component.ComponentChanges;
import net.minecraft.fluid.Fluid;
import net.minecraft.recipe.Ingredient;
import net.minecraft.recipe.display.SlotDisplay;

public interface IRecipeSlotBuilder {
	IRecipeSlotBuilder add(SlotDisplay slotDisplay);
	IRecipeSlotBuilder add(Fluid fluid);
	IRecipeSlotBuilder add(Fluid fluid, long l);
	IRecipeSlotBuilder add(Fluid fluid, long l, ComponentChanges componentChanges);
	IRecipeSlotBuilder add(Ingredient ingredient);
	<I> IRecipeSlotBuilder add(IIngredientType<I> iIngredientType, I i);
	<I> IRecipeSlotBuilder addIngredients(IIngredientType<I> ingredientType, List<@Nullable I> ingredients);
	<I> IRecipeSlotBuilder addIngredient(IIngredientType<I> ingredientType, I ingredient);
	IRecipeSlotBuilder addIngredientsUnsafe(List<?> ingredients);
	IRecipeSlotBuilder addFluidStack(Fluid fluid, long amount);
	IRecipeSlotBuilder addFluidStack(Fluid fluid, long amount, ComponentChanges componentChanges);
	IRecipeSlotBuilder setSlotName(String slotName);
	IRecipeSlotBuilder setBackground(IDrawable background, int xOffset, int yOffset);
	IRecipeSlotBuilder setOverlay(IDrawable overlay, int xOffset, int yOffset);
	IRecipeSlotBuilder setFluidRenderer(long capacity, boolean showCapacity, int width, int height);
	<T> IRecipeSlotBuilder setCustomRenderer(IIngredientType<T> ingredientType, IIngredientRenderer<T> ingredientRenderer);
	IRecipeSlotBuilder addTypedIngredients(List<ITypedIngredient<?>> ingredients);
	IRecipeSlotBuilder addOptionalTypedIngredients(List<Optional<ITypedIngredient<?>>> ingredients);
	IRecipeSlotBuilder addRichTooltipCallback(IRecipeSlotRichTooltipCallback tooltipCallback);
	IRecipeSlotBuilder addFluidStack(Fluid fluid);
	IRecipeSlotBuilder setPosition(int xPos, int yPos);
	int getWidth();
	int getHeight();
	IRecipeSlotBuilder setStandardSlotBackground();
	IRecipeSlotBuilder setOutputSlotBackground();
}
