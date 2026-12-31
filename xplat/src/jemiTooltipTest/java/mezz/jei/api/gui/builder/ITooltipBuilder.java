package mezz.jei.api.gui.builder;

import java.util.Collection;
import java.util.List;

import com.mojang.datafixers.util.Either;

import mezz.jei.api.ingredients.ITypedIngredient;
import mezz.jei.api.runtime.IJeiKeyMapping;
import net.minecraft.item.tooltip.TooltipData;
import net.minecraft.text.StringVisitable;

public interface ITooltipBuilder {
	void add(StringVisitable component);

	void addAll(Collection<? extends StringVisitable> components);

	void add(TooltipData data);

	void addKeyUsageComponent(String s, IJeiKeyMapping iJeiKeyMapping);

	void setIngredient(ITypedIngredient<?> typedIngredient);

	void clear();

	void clearIngredient();

	List<Either<StringVisitable, TooltipData>> getLines();
}
