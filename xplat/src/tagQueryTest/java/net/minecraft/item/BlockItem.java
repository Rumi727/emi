package net.minecraft.item;

import net.minecraft.block.Block;

public class BlockItem {
	private final Block block;
	private final String name;

	public BlockItem(String name, Block block) {
		this.name = name;
		this.block = block;
	}

	public Block getBlock() {
		return block;
	}

	@Override
	public String toString() {
		return "BlockItem[" + name + "->" + block + "]";
	}
}
