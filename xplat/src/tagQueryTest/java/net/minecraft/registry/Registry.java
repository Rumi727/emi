package net.minecraft.registry;

import java.util.ArrayList;
import java.util.List;

import dev.emi.emi.runtime.EmiTagKey;

public class Registry<T> {
	private final List<EmiTagKey<T>> tags = new ArrayList<>();

	public void addTag(EmiTagKey<T> tag) {
		tags.add(tag);
	}

	public void clear() {
		tags.clear();
	}

	public List<EmiTagKey<T>> tags() {
		return tags;
	}
}
