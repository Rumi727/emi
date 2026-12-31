package dev.emi.emi.jemi.impl;

import java.util.Collection;
import java.util.List;
import java.util.Optional;

import com.google.common.collect.Lists;
import com.mojang.datafixers.util.Either;

import dev.emi.emi.runtime.EmiLog;
import mezz.jei.api.gui.builder.ITooltipBuilder;
import mezz.jei.api.ingredients.ITypedIngredient;
import mezz.jei.api.runtime.IJeiKeyMapping;

import net.minecraft.client.gui.tooltip.TooltipComponent;
import net.minecraft.item.tooltip.TooltipData;
import net.minecraft.text.MutableText;
import net.minecraft.text.StringVisitable;
import net.minecraft.text.Style;
import net.minecraft.text.Text;

public class JemiTooltipBuilder implements ITooltipBuilder {
	private final List<Either<StringVisitable, TooltipData>> lines = Lists.newArrayList();
	private Either<StringVisitable, TooltipData> titleLine;
	private TooltipComponent renderedTitle;

	// Slot callbacks expect an existing item name. Preserve EMI's rendered title
	// (including its custom wrapper) unless a callback actually replaces it.
	public void addSlotTitle(Text name, TooltipComponent title) {
		titleLine = Either.left(name);
		renderedTitle = title;
		lines.add(titleLine);
	}

	@Override
	public void add(StringVisitable component) {
		lines.add(Either.left(component));
	}

	@Override
	public void addAll(Collection<? extends StringVisitable> components) {
		for (StringVisitable v : components) {
			add(v);
		}
	}

	@Override
	public void add(TooltipData data) {
		lines.add(Either.right(data));
	}

	@Override
	public void addKeyUsageComponent(String s, IJeiKeyMapping iJeiKeyMapping) {
		// EMI does not use JEI key mappings
	}

	@Override
	public void setIngredient(ITypedIngredient<?> typedIngredient) {
		// EMI's methods bypass the vanilla tooltip render which accepts a stack, so this will do nothing
	}

	@Override
	public void clear() {
		lines.clear();
	}

	@Override
	public void clearIngredient() {
		// EMI does not support tooltip removal
	}

	private static Text asText(StringVisitable text) {
		if (text instanceof Text component) {
			return component;
		}
		MutableText result = Text.empty();
		text.visit((style, part) -> {
			result.append(Text.literal(part).setStyle(style));
			return Optional.empty();
		}, Style.EMPTY);
		return result;
	}

	public List<TooltipComponent> toClientComponents() {
		List<TooltipComponent> tooltip = Lists.newArrayList();
		for (Either<StringVisitable, TooltipData> line : lines) {
			if (line == titleLine && renderedTitle != null) {
				tooltip.add(renderedTitle);
				continue;
			}
			line.left().ifPresent(text -> tooltip.add(TooltipComponent.of(asText(text).asOrderedText())));
			line.right().ifPresent(data -> {
				try {
					tooltip.add(TooltipComponent.of(data));
				} catch (Exception e) {
					EmiLog.error("Error converting TooltipComponent", e);
				}
			});
		}
		return tooltip;
	}

	public List<Text> toLegacyToComponents() {
		return lines.stream().flatMap(line -> line.left().stream()).map(JemiTooltipBuilder::asText).toList();
	}

	@Override
	public List<Either<StringVisitable, TooltipData>> getLines() {
		// JEI callbacks may insert, replace, or remove entries directly.
		return lines;
	}
}
