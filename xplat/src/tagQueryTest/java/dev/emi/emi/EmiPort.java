package dev.emi.emi;

import net.minecraft.block.Block;
import net.minecraft.registry.Registry;

public class EmiPort {
	public static final Registry<Block> BLOCK_REGISTRY = new Registry<>();

	public static Registry<Block> getBlockRegistry() {
		return BLOCK_REGISTRY;
	}
}
