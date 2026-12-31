package dev.emi.emi.network;

import net.minecraft.network.protocol.common.custom.CustomPacketPayload;
import net.minecraft.resources.Identifier;

public final class EmiNetwork {
    public static final CustomPacketPayload.Type<PingS2CPacket> PING =
            new CustomPacketPayload.Type<>(Identifier.parse("emi:ping"));

    public static void sendToServer(EmiPacket packet) {
    }
}
