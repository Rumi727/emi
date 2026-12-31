package dev.emi.emi.platform;

import net.minecraft.world.item.crafting.RecipeMap;

public final class EmiAgnos {
    public static RecipeMap serverMap;

    private EmiAgnos() {}

    public static RecipeMap getRecipeMap() {
        return serverMap;
    }
}
