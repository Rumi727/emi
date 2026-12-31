package dev.emi.emi.jemi.impl;

import java.util.ArrayList;
import java.util.List;
import java.util.Optional;

import org.jetbrains.annotations.Nullable;

import dev.emi.emi.api.stack.EmiIngredient;
import dev.emi.emi.api.stack.EmiStack;
import mezz.jei.api.ingredients.IIngredientType;
import mezz.jei.api.ingredients.ITypedIngredient;
import mezz.jei.api.recipe.RecipeIngredientRole;
import net.minecraft.component.ComponentChanges;
import net.minecraft.fluid.Fluid;
import net.minecraft.recipe.Ingredient;
import net.minecraft.recipe.display.SlotDisplay;

public class JemiIngredientAcceptor {
	public final RecipeIngredientRole role;
	public final List<EmiStack> stacks = new ArrayList<>();

	public JemiIngredientAcceptor(RecipeIngredientRole role) {
		this.role = role;
	}

	public void addTestStack(EmiStack stack) {
		stacks.add(stack);
	}

	public EmiIngredient build() {
		return EmiIngredient.of(stacks);
	}

	public JemiIngredientAcceptor add(SlotDisplay slotDisplay) { return this; }
	public JemiIngredientAcceptor add(Fluid fluid) { return this; }
	public JemiIngredientAcceptor add(Fluid fluid, long l) { return this; }
	public JemiIngredientAcceptor add(Fluid fluid, long l, ComponentChanges componentChanges) { return this; }
	public JemiIngredientAcceptor add(Ingredient ingredient) { return this; }
	public <I> JemiIngredientAcceptor add(IIngredientType<I> type, I i) { return this; }
	public <I> JemiIngredientAcceptor addIngredients(IIngredientType<I> type, List<@Nullable I> ingredients) { return this; }
	public <I> JemiIngredientAcceptor addIngredient(IIngredientType<I> type, I ingredient) { return this; }
	public JemiIngredientAcceptor addIngredientsUnsafe(List<?> ingredients) { return this; }
	public JemiIngredientAcceptor addFluidStack(Fluid fluid) { return this; }
	public JemiIngredientAcceptor addFluidStack(Fluid fluid, long amount) { return this; }
	public JemiIngredientAcceptor addFluidStack(Fluid fluid, long amount, ComponentChanges componentChanges) { return this; }
	public JemiIngredientAcceptor addTypedIngredients(List<ITypedIngredient<?>> ingredients) { return this; }
	public JemiIngredientAcceptor addOptionalTypedIngredients(List<Optional<ITypedIngredient<?>>> ingredients) { return this; }
}
