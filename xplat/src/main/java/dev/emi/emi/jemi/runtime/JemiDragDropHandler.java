package dev.emi.emi.jemi.runtime;

import java.lang.ref.WeakReference;
import java.util.ArrayList;
import java.util.List;
import java.util.Optional;

import dev.emi.emi.api.EmiDragDropHandler;
import dev.emi.emi.api.stack.EmiIngredient;
import dev.emi.emi.api.stack.EmiStack;
import dev.emi.emi.jemi.JemiPlugin;
import dev.emi.emi.jemi.JemiUtil;
import dev.emi.emi.registry.EmiDragDropHandlers;
import dev.emi.emi.runtime.EmiDrawContext;
import dev.emi.emi.runtime.EmiLog;
import mezz.jei.api.gui.handlers.IGhostIngredientHandler;
import mezz.jei.api.ingredients.ITypedIngredient;
import mezz.jei.api.runtime.IScreenHelper;
import net.minecraft.client.gui.GuiGraphicsExtractor;
import net.minecraft.client.gui.screens.Screen;
import net.minecraft.client.renderer.Rect2i;

public class JemiDragDropHandler implements EmiDragDropHandler<Screen>, EmiDragDropHandlers.DragLifecycleHandler {
	private ActiveSession<?> activeSession;

	private record StartedHandler<I>(
			IGhostIngredientHandler<Screen> handler,
			List<IGhostIngredientHandler.Target<I>> targets
	) {
	}

	private static final class ActiveSession<I> {
		final WeakReference<Screen> screenRef;
		final EmiIngredient dragged;
		final I ingredient;
		final List<StartedHandler<I>> handlers;

		ActiveSession(Screen screen, EmiIngredient dragged, I ingredient, List<StartedHandler<I>> handlers) {
			this.screenRef = new WeakReference<>(screen);
			this.dragged = dragged;
			this.ingredient = ingredient;
			this.handlers = handlers;
		}

		boolean matches(Screen screen, EmiIngredient dragged) {
			return screen != null && this.screenRef.get() == screen && this.dragged == dragged;
		}
	}

	@Override
	public boolean dropStack(Screen screen, EmiIngredient stack, int x, int y) {
		ActiveSession<?> existing = null;
		ActiveSession<?> stale = null;
		synchronized (this) {
			if (this.activeSession != null && this.activeSession.matches(screen, stack)) {
				existing = this.activeSession;
			} else {
				stale = this.activeSession;
			}
			this.activeSession = null;
		}
		if (stale != null) {
			completeHandlers(stale);
		}
		if (screen == null || stack == null || stack.isEmpty()) {
			return false;
		}
		ActiveSession<?> session = existing != null ? existing : createSession(screen, stack);
		if (session == null || session.handlers.isEmpty()) {
			return false;
		}
		try {
			return dropOnSession(session, x, y);
		} finally {
			completeHandlers(session);
		}
	}

	@Override
	public void render(Screen screen, EmiIngredient dragged, GuiGraphicsExtractor raw, int mouseX, int mouseY, float delta) {
		if (screen == null || dragged == null || dragged.isEmpty()) {
			onDragEnded();
			return;
		}
		ActiveSession<?> session = getOrStartSession(screen, dragged);
		if (session == null || session.handlers.isEmpty()) {
			return;
		}
		renderSession(session, EmiDrawContext.wrap(raw));
	}

	@Override
	public void onDragEnded() {
		ActiveSession<?> session;
		synchronized (this) {
			session = this.activeSession;
			this.activeSession = null;
		}
		if (session != null) {
			completeHandlers(session);
		}
	}

	private ActiveSession<?> getOrStartSession(Screen screen, EmiIngredient dragged) {
		ActiveSession<?> stale = null;
		synchronized (this) {
			if (this.activeSession != null) {
				if (this.activeSession.matches(screen, dragged)) {
					return this.activeSession;
				}
				stale = this.activeSession;
				this.activeSession = null;
			}
		}
		if (stale != null) {
			completeHandlers(stale);
		}
		ActiveSession<?> created = createSession(screen, dragged);
		ActiveSession<?> replaced = null;
		synchronized (this) {
			replaced = this.activeSession;
			this.activeSession = created;
		}
		if (replaced != null && replaced != created) {
			completeHandlers(replaced);
		}
		return created;
	}

	@SuppressWarnings({"rawtypes", "unchecked"})
	private ActiveSession<?> createSession(Screen screen, EmiIngredient dragged) {
		List<EmiStack> stacks = dragged.getEmiStacks();
		if (stacks == null || stacks.isEmpty()) {
			return new ActiveSession<>(screen, dragged, null, List.of());
		}
		Optional<ITypedIngredient<Object>> optional;
		try {
			optional = (Optional<ITypedIngredient<Object>>) (Optional) JemiUtil.getTyped(stacks.get(0));
		} catch (Throwable t) {
			EmiLog.error("Error resolving JEI typed ingredient for ghost drag", t);
			return new ActiveSession<>(screen, dragged, null, List.of());
		}
		if (optional == null || optional.isEmpty()) {
			return new ActiveSession<>(screen, dragged, null, List.of());
		}
		return createSessionForTyped(screen, dragged, optional.get());
	}

	private <I> ActiveSession<I> createSessionForTyped(Screen screen, EmiIngredient dragged, ITypedIngredient<I> typed) {
		List<IGhostIngredientHandler<Screen>> handlers = getGhostHandlers(screen);
		if (handlers.isEmpty()) {
			return new ActiveSession<>(screen, dragged, typed.getIngredient(), List.of());
		}
		List<StartedHandler<I>> started = new ArrayList<>();
		for (IGhostIngredientHandler<Screen> handler : handlers) {
			if (handler == null) {
				continue;
			}
			try {
				List<IGhostIngredientHandler.Target<I>> rawTargets = handler.getTargetsTyped(screen, typed, true);
				if (rawTargets != null && !rawTargets.isEmpty()) {
					List<IGhostIngredientHandler.Target<I>> nonNullTargets = new ArrayList<>(rawTargets.size());
					for (IGhostIngredientHandler.Target<I> target : rawTargets) {
						if (target != null) {
							nonNullTargets.add(target);
						}
					}
					if (!nonNullTargets.isEmpty()) {
						started.add(new StartedHandler<>(handler, List.copyOf(nonNullTargets)));
					}
				}
			} catch (Throwable t) {
				EmiLog.error("Error querying JEI ghost ingredient handler targets", t);
			}
		}
		return new ActiveSession<>(screen, dragged, typed.getIngredient(), List.copyOf(started));
	}

	private List<IGhostIngredientHandler<Screen>> getGhostHandlers(Screen screen) {
		try {
			if (JemiPlugin.runtime == null) {
				return List.of();
			}
			IScreenHelper screenHelper = JemiPlugin.runtime.getScreenHelper();
			if (screenHelper == null) {
				return List.of();
			}
			List<IGhostIngredientHandler<Screen>> handlers = screenHelper.getGhostIngredientHandlers(screen);
			return handlers != null ? handlers : List.of();
		} catch (Throwable t) {
			EmiLog.error("Error querying JEI ghost ingredient handlers", t);
			return List.of();
		}
	}

	private <I> boolean dropOnSession(ActiveSession<I> session, int x, int y) {
		for (StartedHandler<I> started : session.handlers) {
			for (IGhostIngredientHandler.Target<I> target : started.targets) {
				Rect2i area;
				try {
					area = target.getArea();
				} catch (Throwable t) {
					EmiLog.error("Error reading JEI ghost ingredient target area", t);
					continue;
				}
				if (area != null && area.contains(x, y)) {
					try {
						target.accept(session.ingredient);
						return true;
					} catch (Throwable t) {
						EmiLog.error("Error accepting JEI ghost ingredient target", t);
						return false;
					}
				}
			}
		}
		return false;
	}

	private void renderSession(ActiveSession<?> session, EmiDrawContext context) {
		for (StartedHandler<?> started : session.handlers) {
			boolean shouldHighlight;
			try {
				shouldHighlight = started.handler.shouldHighlightTargets();
			} catch (Throwable t) {
				EmiLog.error("Error checking JEI ghost ingredient highlight state", t);
				continue;
			}
			if (!shouldHighlight) {
				continue;
			}
			for (IGhostIngredientHandler.Target<?> target : started.targets) {
				try {
					Rect2i r = target.getArea();
					if (r != null) {
						context.fill(r.getX(), r.getY(), r.getWidth(), r.getHeight(), 0x8822BB33);
					}
				} catch (Throwable t) {
					EmiLog.error("Error rendering JEI ghost ingredient target", t);
				}
			}
		}
	}

	private void completeHandlers(ActiveSession<?> session) {
		for (StartedHandler<?> started : session.handlers) {
			try {
				started.handler.onComplete();
			} catch (Throwable t) {
				EmiLog.error("Error completing JEI ghost ingredient handler", t);
			}
		}
	}
}
