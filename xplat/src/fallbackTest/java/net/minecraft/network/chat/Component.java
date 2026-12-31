package net.minecraft.network.chat;

import net.minecraft.ChatFormatting;

public final class Component {
    private final boolean translatable;
    private final String value;
    private ChatFormatting style;

    private Component(boolean translatable, String value) {
        this.translatable = translatable;
        this.value = value;
    }

    public static Component literal(String value) {
        return new Component(false, value);
    }

    public static Component translatable(String key) {
        return new Component(true, key);
    }

    public Component withStyle(ChatFormatting formatting) {
        this.style = formatting;
        return this;
    }

    public boolean isTranslatable() {
        return translatable;
    }

    public String getValue() {
        return value;
    }

    public ChatFormatting getStyle() {
        return style;
    }
}
