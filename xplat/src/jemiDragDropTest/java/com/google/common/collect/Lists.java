package com.google.common.collect;

import java.util.ArrayList;
import java.util.List;

public final class Lists {
	private Lists() {}

	public static <E> List<E> newArrayList() {
		return new ArrayList<>();
	}
}
