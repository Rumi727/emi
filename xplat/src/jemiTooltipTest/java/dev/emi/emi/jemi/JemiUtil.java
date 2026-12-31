package dev.emi.emi.jemi;

import java.util.IdentityHashMap;
import java.util.Map;
import java.util.Optional;

import dev.emi.emi.api.stack.EmiStack;
import mezz.jei.api.ingredients.IIngredientType;
import mezz.jei.api.ingredients.ITypedIngredient;

public final class JemiUtil {
	private static final Map<EmiStack, ITypedIngredient<?>> TYPED = new IdentityHashMap<>();

	private JemiUtil() {
	}

	public static void reset() {
		TYPED.clear();
	}

	public static void bindTyped(EmiStack stack, ITypedIngredient<?> typed) {
		TYPED.put(stack, typed);
	}

	public static Optional<ITypedIngredient<?>> getTyped(EmiStack stack) {
		return Optional.ofNullable(TYPED.get(stack));
	}

	public static <I> EmiStack getStack(IIngredientType<I> type, I ingredient) {
		throw new UnsupportedOperationException();
	}
}
