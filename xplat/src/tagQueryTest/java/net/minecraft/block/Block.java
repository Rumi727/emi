package net.minecraft.block;

public class Block {
	private final String name;

	public Block(String name) {
		this.name = name;
	}

	@Override
	public String toString() {
		return "Block[" + name + "]";
	}
}
