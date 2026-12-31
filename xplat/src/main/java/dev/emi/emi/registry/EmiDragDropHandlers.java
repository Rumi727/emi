package dev.emi.emi.registry;

import java.util.List;
import java.util.Map;
import net.minecraft.client.gui.GuiGraphicsExtractor;
import net.minecraft.client.gui.screens.Screen;
import com.google.common.collect.Lists;
import com.google.common.collect.Maps;

import dev.emi.emi.api.EmiDragDropHandler;
import dev.emi.emi.api.stack.EmiIngredient;
import dev.emi.emi.runtime.EmiLog;

public class EmiDragDropHandlers {
	public static Map<Class<?>, List<EmiDragDropHandler<?>>> fromClass = Maps.newHashMap();
	public static List<EmiDragDropHandler<?>> generic = Lists.newArrayList();

	/**
	 * Internal lifecycle hook for drag-drop handlers that maintain per-drag session state.
	 */
	public interface DragLifecycleHandler {
		void onDragEnded();
	}

	public static void clear() {
		endDrag();
		fromClass.clear();
		generic.clear();
	}

	public static void endDrag() {
		for (List<EmiDragDropHandler<?>> handlers : fromClass.values()) {
			for (EmiDragDropHandler<?> handler : handlers) {
				endDrag(handler);
			}
		}
		for (EmiDragDropHandler<?> handler : generic) {
			endDrag(handler);
		}
	}

	private static void endDrag(EmiDragDropHandler<?> handler) {
		if (handler instanceof DragLifecycleHandler lifecycle) {
			try {
				lifecycle.onDragEnded();
			} catch (Throwable t) {
				EmiLog.error("Error ending drag drop handler", t);
			}
		}
	}

	@SuppressWarnings({"unchecked", "rawtypes"})
	public static void render(Screen screen, EmiIngredient stack, GuiGraphicsExtractor draw, int mouseX, int mouseY, float delta) {
		if (screen == null || stack == null || stack.isEmpty()) {
			endDrag();
			return;
		}
		List<EmiDragDropHandler<?>> classHandlers = fromClass.get(screen.getClass());
		if (classHandlers != null) {
			for (EmiDragDropHandler handler : classHandlers) {
				handler.render(screen, stack, draw, mouseX, mouseY, delta);
			}
		}
		for (EmiDragDropHandler handler : generic) {
			handler.render(screen, stack, draw, mouseX, mouseY, delta);
		}
	}
	
	@SuppressWarnings({"unchecked", "rawtypes"})
	public static boolean dropStack(Screen screen, EmiIngredient stack, int x, int y) {
		try {
			if (screen == null || stack == null || stack.isEmpty()) {
				return false;
			}
			List<EmiDragDropHandler<?>> classHandlers = fromClass.get(screen.getClass());
			if (classHandlers != null) {
				for (EmiDragDropHandler handler : classHandlers) {
					if (handler.dropStack(screen, stack, x, y)) {
						return true;
					}
				}
			}
			for (EmiDragDropHandler handler : generic) {
				if (handler.dropStack(screen, stack, x, y)) {
					return true;
				}
			}
			return false;
		} finally {
			endDrag();
		}
	}
}
