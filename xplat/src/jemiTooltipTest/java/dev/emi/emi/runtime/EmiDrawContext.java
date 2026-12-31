package dev.emi.emi.runtime;

import net.minecraft.client.gui.DrawContext;

public final class EmiDrawContext {
	private final DrawContext raw;
	private final Matrices matrices = new Matrices();

	private EmiDrawContext(DrawContext raw) {
		this.raw = raw;
	}

	public static EmiDrawContext wrap(DrawContext raw) {
		return new EmiDrawContext(raw);
	}

	public DrawContext raw() {
		return raw;
	}

	public void enableBlend() {
	}

	public void push() {
	}

	public void pop() {
	}

	public Matrices matrices() {
		return matrices;
	}

	public static final class Matrices {
		public void translate(float x, float y) {
		}
	}
}
