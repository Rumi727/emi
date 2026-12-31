package net.minecraft.client.gui.screens;

public class Screen {
	private final String name;

	public Screen(String name) {
		this.name = name;
	}

	@Override
	public String toString() {
		return name;
	}
}
