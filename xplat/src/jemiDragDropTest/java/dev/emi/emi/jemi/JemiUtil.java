package dev.emi.emi.jemi;

import java.util.Optional;
import java.util.function.Function;

import dev.emi.emi.api.stack.EmiStack;
import mezz.jei.api.ingredients.ITypedIngredient;

public final class JemiUtil {
	public static Function<EmiStack, Optional<ITypedIngredient<?>>> typedResolver = stack -> {
		if (stack == null || stack.isEmpty()) {
			return Optional.empty();
		}
		Object value = stack.value();
		return Optional.of(() -> value);
	};

	private JemiUtil() {}

	public static Optional<ITypedIngredient<?>> getTyped(EmiStack stack) {
		return typedResolver.apply(stack);
	}

	public static void reset() {
		typedResolver = stack -> {
			if (stack == null || stack.isEmpty()) {
				return Optional.empty();
			}
			Object value = stack.value();
			return Optional.of(() -> value);
		};
	}
}
