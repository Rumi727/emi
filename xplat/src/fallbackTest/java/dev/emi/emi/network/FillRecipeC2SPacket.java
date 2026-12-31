package dev.emi.emi.network;

import java.util.List;

import net.minecraft.network.RegistryFriendlyByteBuf;
import net.minecraft.world.entity.player.Player;
import net.minecraft.world.inventory.AbstractContainerMenu;
import net.minecraft.world.inventory.Slot;
import net.minecraft.world.item.ItemStack;

public class FillRecipeC2SPacket implements EmiPacket {
    public FillRecipeC2SPacket(AbstractContainerMenu menu, int action, List<Slot> input, List<Slot> crafting, Slot output, List<ItemStack> stacks) {
    }

    @Override
    public void write(RegistryFriendlyByteBuf buf) {
    }

    @Override
    public void apply(Player player) {
    }

    @Override
    public Type<FillRecipeC2SPacket> type() {
        return null;
    }
}
