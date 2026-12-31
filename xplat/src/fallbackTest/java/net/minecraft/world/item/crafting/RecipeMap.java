package net.minecraft.world.item.crafting;

import java.util.Collection;
import java.util.Collections;
import java.util.LinkedHashMap;
import java.util.Map;

import net.minecraft.resources.Identifier;

public final class RecipeMap {
    private final Map<Identifier, RecipeHolder<?>> byId;

    public RecipeMap(Collection<RecipeHolder<?>> holders) {
        Map<Identifier, RecipeHolder<?>> map = new LinkedHashMap<>();
        for (RecipeHolder<?> holder : holders) {
            map.put(holder.id().identifier(), holder);
        }
        this.byId = Collections.unmodifiableMap(map);
    }

    public Collection<RecipeHolder<?>> values() {
        return byId.values();
    }

    public RecipeHolder<?> get(String id) {
        return byId.get(Identifier.parse(id));
    }
}
