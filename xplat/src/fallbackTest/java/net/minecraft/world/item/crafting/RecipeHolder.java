package net.minecraft.world.item.crafting;

import net.minecraft.resources.Identifier;

public record RecipeHolder<T>(RecipeKey id, T value) {
    public record RecipeKey(Identifier identifier) {
    }

    public static RecipeHolder<String> of(String id, String payload) {
        return new RecipeHolder<>(new RecipeKey(Identifier.parse(id)), payload);
    }
}
