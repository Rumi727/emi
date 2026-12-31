package net.minecraft.client;

import java.util.ArrayList;
import java.util.List;

import net.minecraft.client.multiplayer.ClientPacketListener;
import net.minecraft.network.chat.Component;
import net.minecraft.world.entity.player.Player;

public class Minecraft {
    private static Minecraft instance = new Minecraft();

    public ClientPacketListener connection;
    public ClientLevel level;
    public Object singleplayerServer;
    public Player player;
    public final Gui gui = new Gui();

    public static Minecraft getInstance() {
        return instance;
    }

    public static void resetInstance() {
        instance = new Minecraft();
    }

    public ClientPacketListener getConnection() {
        return connection;
    }

    public Object getSingleplayerServer() {
        return singleplayerServer;
    }

    public static final class ClientLevel {
        public Object registryAccess() {
            return new Object();
        }
    }

    public static final class Gui {
        public final Hud hud = new Hud();
    }

    public static final class Hud {
        private final Chat chat = new Chat();

        public Chat getChat() {
            return chat;
        }
    }

    public static final class Chat {
        public final List<Component> messages = new ArrayList<>();

        public void addClientSystemMessage(Component component) {
            messages.add(component);
        }
    }
}
