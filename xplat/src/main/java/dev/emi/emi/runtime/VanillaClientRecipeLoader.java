package dev.emi.emi.runtime;

import java.io.Reader;
import java.util.ArrayList;
import java.util.HashMap;
import java.util.List;
import java.util.Map;
import java.util.Optional;
import java.util.SortedMap;
import java.util.TreeMap;
import java.util.stream.Stream;

import com.google.gson.JsonElement;
import com.google.gson.JsonParser;
import com.mojang.serialization.JsonOps;

import net.minecraft.recipe.PreparedRecipes;
import net.minecraft.recipe.Recipe;
import net.minecraft.recipe.RecipeEntry;
import net.minecraft.recipe.RecipeType;
import net.minecraft.registry.DynamicRegistryManager;
import net.minecraft.registry.Registry;
import net.minecraft.registry.RegistryKey;
import net.minecraft.registry.RegistryKeys;
import net.minecraft.registry.RegistryOps;
import net.minecraft.registry.RegistryWrapper;
import net.minecraft.registry.entry.RegistryEntry;
import net.minecraft.registry.entry.RegistryEntryList;
import net.minecraft.registry.tag.TagGroupLoader;
import net.minecraft.registry.tag.TagKey;
import net.minecraft.resource.NamespaceResourceManager;
import net.minecraft.resource.Resource;
import net.minecraft.resource.ResourceManager;
import net.minecraft.resource.ResourceType;
import net.minecraft.resource.VanillaDataPackProvider;
import net.minecraft.util.Identifier;

/**
 * Parses the vanilla recipe data bundled with the Minecraft client, for display
 * only. It cannot know the real recipe set on a server that sends no recipes.
 * This must not mutate the client's registries or crafting permissions.
 */
public final class VanillaClientRecipeLoader {
	private VanillaClientRecipeLoader() {}

	public static PreparedRecipes load(DynamicRegistryManager registryManager) {
		SortedMap<Identifier, Recipe<?>> recipes = new TreeMap<>();
		// Vanilla recipes depend on vanilla item tags. Build a separate
		// serialization lookup using the tags from the vanilla built-in pack,
		// rather than assuming the connected server's tags match vanilla.
		NamespaceResourceManager resources = new NamespaceResourceManager(ResourceType.SERVER_DATA, "minecraft");
		resources.addPack(VanillaDataPackProvider.createDefaultPack());
		try {
			// Keep an independent vanilla tag snapshot for EMI's browser.
			// Do not mutate the remote server's registry/tag state.
			VanillaRecipeTags.load(resources);
			// Bind private tag entry lists instead of mutating live registries;
			// applying pending tags would change the server connection state.
			RegistryWrapper.WrapperLookup lookup = RegistryWrapper.WrapperLookup.of(
					registryManager.streamAllRegistries()
							.<RegistryWrapper.Impl<?>>map(entry -> fallbackLookup(resources, entry.value())));
			RegistryOps<JsonElement> ops = lookup.getOps(JsonOps.INSTANCE);
			Map<Identifier, Resource> files = resources.findResources("recipe",
					id -> id.getPath().startsWith("recipe/") && id.getPath().endsWith(".json"));
			EmiLog.info("Found " + files.size() + " bundled vanilla recipe JSON files in server-data resources");
			for (Map.Entry<Identifier, Resource> entry : files.entrySet()) {
				Identifier fileId = entry.getKey();
				String path = fileId.getPath();
				String recipePath = path.substring("recipe/".length(), path.length() - ".json".length());
				if (recipePath.isEmpty()) {
					continue;
				}
				Identifier recipeId = Identifier.of(fileId.getNamespace(), recipePath);
				try (Reader reader = entry.getValue().getReader()) {
					Recipe.CODEC.parse(ops, JsonParser.parseReader(reader))
							.resultOrPartial(message -> EmiLog.warn("Skipping vanilla recipe " + recipeId + ": " + message))
							.ifPresent(recipe -> recipes.put(recipeId, recipe));
				} catch (Exception | LinkageError e) {
					EmiLog.warn("Skipping vanilla recipe " + recipeId + ": " + e);
				}
			}
		} catch (Exception | LinkageError e) {
			EmiLog.warn("Unable to parse client-bundled vanilla recipe fallback: " + e);
			return null;
		}

		List<RecipeEntry<?>> entries = new ArrayList<>(recipes.size());
		recipes.forEach((id, recipe) -> entries.add(new RecipeEntry<>(
				RegistryKey.of(RegistryKeys.RECIPE, id), recipe)));
		EmiLog.info("Loaded " + entries.size() + " bundled vanilla recipe fallbacks");
		if (entries.isEmpty()) {
			return null;
		}
		PreparedRecipes map = PreparedRecipes.of(entries);
		EmiLog.info("[EMI] Vanilla serverless recipes by type: crafting=" + map.getAll(RecipeType.CRAFTING).size()
				+ ", smelting=" + map.getAll(RecipeType.SMELTING).size()
				+ ", blasting=" + map.getAll(RecipeType.BLASTING).size()
				+ ", smoking=" + map.getAll(RecipeType.SMOKING).size()
				+ ", campfire=" + map.getAll(RecipeType.CAMPFIRE_COOKING).size()
				+ ", stonecutting=" + map.getAll(RecipeType.STONECUTTING).size()
				+ ", smithing=" + map.getAll(RecipeType.SMITHING).size());
		return map;
	}

	private static <T> RegistryWrapper.Impl<T> fallbackLookup(ResourceManager resources, Registry<T> registry) {
		TagGroupLoader<RegistryEntry<T>> loader = new TagGroupLoader<>(
				(id, required) -> registry.getEntry(id),
				RegistryKeys.getTagPath(registry.getKey()));
		Map<Identifier, List<RegistryEntry<T>>> contents = loader.buildGroup(loader.loadTags(resources));
		if (contents.isEmpty()) {
			return registry;
		}

		Map<TagKey<T>, RegistryEntryList.Named<T>> tags = new HashMap<>();
		contents.forEach((id, values) -> {
			TagKey<T> key = TagKey.of(registry.getKey(), id);
			tags.put(key, new BoundRecipeTag<>(registry, key, values));
		});
		return new FallbackLookup<>(registry, tags);
	}

	private record FallbackLookup<T>(RegistryWrapper.Impl<T> base, Map<TagKey<T>, RegistryEntryList.Named<T>> tags)
			implements RegistryWrapper.Impl.Delegating<T> {
		@Override
		public RegistryWrapper.Impl<T> getBase() {
			return base;
		}

		@Override
		public Optional<RegistryEntryList.Named<T>> getOptional(TagKey<T> tag) {
			return Optional.ofNullable(tags.get(tag));
		}

		@Override
		public Stream<RegistryEntryList.Named<T>> getTags() {
			return tags.values().stream();
		}
	}

	private static final class BoundRecipeTag<T> extends RegistryEntryList.Named<T> {
		private BoundRecipeTag(Registry<T> registry, TagKey<T> key, List<RegistryEntry<T>> values) {
			super(registry, key);
			setEntries(values);
		}

		@Override
		public boolean contains(RegistryEntry<T> entry) {
			// The shared element entries still carry the server's tag membership.
			return getEntries().contains(entry);
		}
	}
}
