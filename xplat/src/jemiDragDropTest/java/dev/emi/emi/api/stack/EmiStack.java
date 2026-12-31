package dev.emi.emi.api.stack;

import java.util.List;

public class EmiStack implements EmiIngredient {
	public static final EmiStack EMPTY = new EmiStack(null);

	private final Object value;

	public EmiStack(Object value) {
		this.value = value;
	}

	public Object value() {
		return value;
	}

	@Override
	public List<EmiStack> getEmiStacks() {
		return value == null ? List.of() : List.of(this);
	}

	@Override
	public boolean isEmpty() {
		return value == null;
	}
}
