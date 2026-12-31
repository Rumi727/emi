package net.minecraft.resources;

import java.util.Objects;

public final class Identifier {
    private final String value;

    public Identifier(String value) {
        this.value = Objects.requireNonNull(value);
    }

    public static Identifier parse(String value) {
        return new Identifier(value);
    }

    @Override
    public boolean equals(Object o) {
        return o instanceof Identifier other && value.equals(other.value);
    }

    @Override
    public int hashCode() {
        return value.hashCode();
    }

    @Override
    public String toString() {
        return value;
    }
}
