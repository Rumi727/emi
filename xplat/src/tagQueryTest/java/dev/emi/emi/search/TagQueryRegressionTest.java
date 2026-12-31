package dev.emi.emi.search;

import java.util.List;

import dev.emi.emi.EmiPort;
import dev.emi.emi.api.stack.EmiStack;
import dev.emi.emi.registry.EmiTags;
import dev.emi.emi.runtime.EmiTagKey;
import net.minecraft.block.Block;
import net.minecraft.item.BlockItem;

public class TagQueryRegressionTest {
	private static final class SimpleItem {
		private final String name;

		SimpleItem(String name) {
			this.name = name;
		}

		@Override
		public String toString() {
			return "Item[" + name + "]";
		}
	}

	private static final class FluidEntry {
		private final String name;

		FluidEntry(String name) {
			this.name = name;
		}

		@Override
		public String toString() {
			return "Fluid[" + name + "]";
		}
	}

	private static final class CustomRegistryEntry {
		private final String name;

		CustomRegistryEntry(String name) {
			this.name = name;
		}

		@Override
		public String toString() {
			return "Custom[" + name + "]";
		}
	}

	public static void main(String[] args) {
		testItemTagsAndDirectBlockItemMatch();
		testBlockOnlyTagsViaBlockItemAndDirectBlockKey();
		testOtherRegistriesViaEmiTags();
		testTranslationAndRegexPreservation();
		testNegativesAndInvalidRegex();
		System.out.println("TagQueryRegressionTest passed.");
	}

	private static void reset() {
		EmiTags.TAGS.clear();
		EmiPort.BLOCK_REGISTRY.clear();
	}

	private static void testItemTagsAndDirectBlockItemMatch() {
		reset();
		SimpleItem ironIngot = new SimpleItem("iron_ingot");
		SimpleItem copperIngot = new SimpleItem("copper_ingot");
		Block oakLogBlock = new Block("oak_log");
		BlockItem oakLogItem = new BlockItem("oak_log_item", oakLogBlock);

		EmiTags.TAGS.add(new EmiTagKey<>("c:ingots/iron", "Iron Ingots", List.of(ironIngot)));
		EmiTags.TAGS.add(new EmiTagKey<>("minecraft:logs", "Logs", List.of(oakLogItem)));

		EmiStack ironStack = new EmiStack(ironIngot);
		EmiStack copperStack = new EmiStack(copperIngot);
		EmiStack oakLogItemStack = new EmiStack(oakLogItem);
		EmiStack oakLogBlockStack = new EmiStack(oakLogBlock);

		TagQuery ingotQuery = new TagQuery("ingots/iron");
		assertTrue(ingotQuery.matches(ironStack), "TagQuery should match item tag by id");
		assertFalse(ingotQuery.matches(copperStack), "TagQuery should not match unrelated item");

		TagQuery logQuery = new TagQuery("minecraft:logs");
		assertTrue(logQuery.matches(oakLogItemStack), "TagQuery should match BlockItem directly when present in item tag");
		assertFalse(logQuery.matches(oakLogBlockStack), "TagQuery should not match raw Block when only BlockItem is in item tag");

		RegexTagQuery regexIngotQuery = new RegexTagQuery("^c:ingots/(iron|gold)$");
		assertTrue(regexIngotQuery.matches(ironStack), "RegexTagQuery should match item tag by regex id");
		assertFalse(regexIngotQuery.matches(copperStack), "RegexTagQuery should not match non-matching item");

		RegexTagQuery regexLogQuery = new RegexTagQuery("minecraft:l.gs");
		assertTrue(regexLogQuery.matches(oakLogItemStack), "RegexTagQuery should match BlockItem directly when present in item tag");
	}

	private static void testBlockOnlyTagsViaBlockItemAndDirectBlockKey() {
		reset();
		Block stoneBlock = new Block("stone");
		Block dirtBlock = new Block("dirt");
		BlockItem stoneItem = new BlockItem("stone_item", stoneBlock);
		BlockItem dirtItem = new BlockItem("dirt_item", dirtBlock);
		SimpleItem stick = new SimpleItem("stick");

		// Block-only tag exists solely in the block registry, not in EmiTags.TAGS
		EmiPort.BLOCK_REGISTRY.addTag(new EmiTagKey<>("minecraft:mineable/pickaxe", "Pickaxe Mineable", List.of(stoneBlock)));

		EmiStack stoneItemStack = new EmiStack(stoneItem);
		EmiStack stoneBlockStack = new EmiStack(stoneBlock);
		EmiStack dirtItemStack = new EmiStack(dirtItem);
		EmiStack stickStack = new EmiStack(stick);

		TagQuery pickaxeById = new TagQuery("mineable/pickaxe");
		assertTrue(pickaxeById.matches(stoneItemStack), "TagQuery should match BlockItem via BlockItem.getBlock() for block-only tag");
		assertTrue(pickaxeById.matches(stoneBlockStack), "TagQuery should match direct Block key for block-only tag");
		assertFalse(pickaxeById.matches(dirtItemStack), "TagQuery should not match BlockItem whose block is not in block-only tag");
		assertFalse(pickaxeById.matches(stickStack), "TagQuery should not match non-BlockItem for block-only tag");

		RegexTagQuery regexPickaxe = new RegexTagQuery("mineable/(pickaxe|axe)");
		assertTrue(regexPickaxe.matches(stoneItemStack), "RegexTagQuery should match BlockItem via BlockItem.getBlock() for block-only tag");
		assertTrue(regexPickaxe.matches(stoneBlockStack), "RegexTagQuery should match direct Block key for block-only tag");
		assertFalse(regexPickaxe.matches(dirtItemStack), "RegexTagQuery should not match unrelated BlockItem for block-only tag");
	}

	private static void testOtherRegistriesViaEmiTags() {
		reset();
		FluidEntry water = new FluidEntry("water");
		FluidEntry lava = new FluidEntry("lava");
		CustomRegistryEntry magicRune = new CustomRegistryEntry("magic_rune");
		CustomRegistryEntry mundaneRune = new CustomRegistryEntry("mundane_rune");

		EmiTags.TAGS.add(new EmiTagKey<>("minecraft:water", "Water Fluids", List.of(water)));
		EmiTags.TAGS.add(new EmiTagKey<>("modid:arcane/runes", "Arcane Runes", List.of(magicRune)));

		EmiStack waterStack = new EmiStack(water);
		EmiStack lavaStack = new EmiStack(lava);
		EmiStack magicStack = new EmiStack(magicRune);
		EmiStack mundaneStack = new EmiStack(mundaneRune);

		TagQuery waterQuery = new TagQuery("minecraft:water");
		assertTrue(waterQuery.matches(waterStack), "TagQuery should match fluid registry tags from EmiTags.TAGS");
		assertFalse(waterQuery.matches(lavaStack), "TagQuery should not match unrelated fluid");

		TagQuery customQuery = new TagQuery("arcane/runes");
		assertTrue(customQuery.matches(magicStack), "TagQuery should match custom registry tags from EmiTags.TAGS");
		assertFalse(customQuery.matches(mundaneStack), "TagQuery should not match unrelated custom registry entry");

		RegexTagQuery regexFluid = new RegexTagQuery("^minecraft:w.*r$");
		assertTrue(regexFluid.matches(waterStack), "RegexTagQuery should match fluid registry tags from EmiTags.TAGS");
		assertFalse(regexFluid.matches(lavaStack), "RegexTagQuery should not match unrelated fluid via regex");

		RegexTagQuery regexCustom = new RegexTagQuery("modid:(arcane|divine)/runes");
		assertTrue(regexCustom.matches(magicStack), "RegexTagQuery should match custom registry tags from EmiTags.TAGS");
		assertFalse(regexCustom.matches(mundaneStack), "RegexTagQuery should not match unrelated custom registry entry via regex");
	}

	private static void testTranslationAndRegexPreservation() {
		reset();
		SimpleItem ruby = new SimpleItem("ruby");
		Block marbleBlock = new Block("marble");
		BlockItem marbleItem = new BlockItem("marble_item", marbleBlock);

		EmiTags.TAGS.add(new EmiTagKey<>("c:gems/ruby", "Precious Crimson Gems", List.of(ruby)));
		EmiPort.BLOCK_REGISTRY.addTag(new EmiTagKey<>("modid:polished_stone", "Decorative Marble Blocks", List.of(marbleBlock)));

		EmiStack rubyStack = new EmiStack(ruby);
		EmiStack marbleItemStack = new EmiStack(marbleItem);

		TagQuery translatedItemQuery = new TagQuery("CRIMSON GEMS");
		assertTrue(translatedItemQuery.matches(rubyStack), "TagQuery should match translated tag name case-insensitively");

		TagQuery translatedBlockQuery = new TagQuery("marble blocks");
		assertTrue(translatedBlockQuery.matches(marbleItemStack), "TagQuery should match translated block-only tag name");

		RegexTagQuery regexTranslatedItem = new RegexTagQuery("precious\\s+crimson\\s+g.ms");
		assertTrue(regexTranslatedItem.matches(rubyStack), "RegexTagQuery should match translated tag name case-insensitively with regex");

		RegexTagQuery regexTranslatedBlock = new RegexTagQuery("^DECORATIVE.*BLOCKS$");
		assertTrue(regexTranslatedBlock.matches(marbleItemStack), "RegexTagQuery should match translated block-only tag name with regex");
	}

	private static void testNegativesAndInvalidRegex() {
		reset();
		SimpleItem flint = new SimpleItem("flint");
		Block glassBlock = new Block("glass");
		BlockItem glassItem = new BlockItem("glass_item", glassBlock);

		// Untranslated tag: getTagName() returns "#c:flints", hasTranslation() is false
		EmiTags.TAGS.add(new EmiTagKey<>("c:flints", null, List.of(flint)));
		EmiPort.BLOCK_REGISTRY.addTag(new EmiTagKey<>("c:glass_blocks", null, List.of(glassBlock)));

		EmiStack flintStack = new EmiStack(flint);
		EmiStack glassItemStack = new EmiStack(glassItem);

		// '#' prefix is only in getTagName() fallback, not in id(); since hasTranslation() is false, '#c:flints' must not match
		TagQuery untranslatedFallbackQuery = new TagQuery("#c:flints");
		assertFalse(untranslatedFallbackQuery.matches(flintStack), "TagQuery must not match getTagName() fallback when hasTranslation() is false");

		RegexTagQuery regexUntranslatedFallback = new RegexTagQuery("^#c:flints$");
		assertFalse(regexUntranslatedFallback.matches(flintStack), "RegexTagQuery must not match getTagName() fallback when hasTranslation() is false");

		TagQuery unmatchedQuery = new TagQuery("does_not_exist");
		assertFalse(unmatchedQuery.matches(flintStack), "TagQuery should not match when no tag matches");
		assertFalse(unmatchedQuery.matches(glassItemStack), "TagQuery should not match BlockItem when no tag matches");

		RegexTagQuery invalidRegexQuery = new RegexTagQuery("[unclosed");
		assertFalse(invalidRegexQuery.matches(flintStack), "RegexTagQuery should safely match nothing on invalid regex");
		assertFalse(invalidRegexQuery.matches(glassItemStack), "RegexTagQuery should safely match nothing for BlockItem on invalid regex");

		TagQuery matchingQuery = new TagQuery("c:flints");
		assertTrue(matchingQuery.matches(flintStack), "TagQuery should still match untranslated tag by id");
		assertFalse(matchingQuery.matches(glassItemStack), "TagQuery should not match unrelated BlockItem when matching another tag");
	}

	private static void assertTrue(boolean condition, String message) {
		if (!condition) {
			throw new AssertionError("Expected true: " + message);
		}
	}

	private static void assertFalse(boolean condition, String message) {
		if (condition) {
			throw new AssertionError("Expected false: " + message);
		}
	}
}
