package dev.emi.emi.runtime;

import java.util.function.Supplier;

import net.minecraft.world.item.crafting.RecipeMap;

public final class VanillaClientRecipeLoader {
    public static Supplier<RecipeMap> loader = () -> null;
    public static int loadCount;

    private VanillaClientRecipeLoader() {}

    public static RecipeMap load(Object registryAccess) {
        loadCount++;
        VanillaRecipeTags.markLoaded();
        return loader.get();
    }

    public static void reset() {
        loader = () -> null;
        loadCount = 0;
    }
}
