package dev.emi.emi;

import java.util.Collection;

import net.minecraft.world.item.crafting.RecipeHolder;
import net.minecraft.world.item.crafting.RecipeMap;

public final class EmiSyncedRecipeMaps {
    private EmiSyncedRecipeMaps() {}

    public static RecipeMap fromHolders(Collection<RecipeHolder<?>> holders) {
        return new RecipeMap(holders);
    }
}
