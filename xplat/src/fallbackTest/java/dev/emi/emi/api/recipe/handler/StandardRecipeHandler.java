package dev.emi.emi.api.recipe.handler;

import java.util.List;

import dev.emi.emi.api.recipe.EmiRecipe;
import net.minecraft.world.inventory.AbstractContainerMenu;
import net.minecraft.world.inventory.Slot;

public interface StandardRecipeHandler<T extends AbstractContainerMenu> {
    List<Slot> getCraftingSlots(EmiRecipe recipe, T handler);

    Slot getOutputSlot(T handler);

    List<Slot> getInputSources(T handler);
}
