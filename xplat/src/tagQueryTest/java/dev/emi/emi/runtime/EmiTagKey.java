package dev.emi.emi.runtime;

import java.util.List;
import java.util.stream.Stream;

import net.minecraft.registry.Registry;
import net.minecraft.text.Text;
import net.minecraft.util.Identifier;

public class EmiTagKey<T> {
	private final Identifier id;
	private final boolean hasTranslation;
	private final Text tagName;
	private final List<T> values;

	public EmiTagKey(String id, String translatedName, List<T> values) {
		this.id = new Identifier(id);
		this.hasTranslation = translatedName != null;
		this.tagName = new Text(translatedName != null ? translatedName : "#" + id);
		this.values = List.copyOf(values);
	}

	public Identifier id() {
		return id;
	}

	public boolean hasTranslation() {
		return hasTranslation;
	}

	public Text getTagName() {
		return tagName;
	}

	public Stream<T> stream() {
		return values.stream();
	}

	public static <T> Stream<EmiTagKey<T>> fromRegistry(Registry<T> registry) {
		return registry.tags().stream();
	}
}
