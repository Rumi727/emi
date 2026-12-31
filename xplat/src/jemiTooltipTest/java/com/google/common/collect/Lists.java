package com.google.common.collect;

import java.util.ArrayList;
import java.util.List;

public final class Lists {
	private Lists() {
	}

	public static <T> ArrayList<T> newArrayList() {
		return new ArrayList<>();
	}

	public static <T> ArrayList<T> newArrayList(List<T> elements) {
		return new ArrayList<>(elements);
	}
}
