package dev.emi.emi.api.stack;

public class EmiStack {
	private final Object key;

	public EmiStack(Object key) {
		this.key = key;
	}

	public Object getKey() {
		return key;
	}
}
