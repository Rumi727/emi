package dev.emi.emi.jemi.runtime;

import java.lang.reflect.Field;
import java.util.ArrayList;
import java.util.HashMap;
import java.util.List;
import java.util.Map;
import java.util.concurrent.atomic.AtomicInteger;
import java.util.function.Consumer;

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

/**
 * Executable regression harness compiled directly against production
 * JemiDragDropHandler and EmiDragDropHandlers.
 */
public final class JemiDragDropHandlerRegressionTest {
	private static int passed = 0;

	public static void main(String[] args) throws Exception {
		run("testSecondHandlerHitAndEmptyHandlerNotCompleted", JemiDragDropHandlerRegressionTest::testSecondHandlerHitAndEmptyHandlerNotCompleted);
		run("testSecondHandlerHitCompletesAllStartedHandlersInOrder", JemiDragDropHandlerRegressionTest::testSecondHandlerHitCompletesAllStartedHandlersInOrder);
		run("testOverlapFirstHitWinsExactlyOnce", JemiDragDropHandlerRegressionTest::testOverlapFirstHitWinsExactlyOnce);
		run("testHighlightOptOutHidesRenderButRemainsDroppable", JemiDragDropHandlerRegressionTest::testHighlightOptOutHidesRenderButRemainsDroppable);
		run("testCancelCompletesStartedOnceAndClearsState", JemiDragDropHandlerRegressionTest::testCancelCompletesStartedOnceAndClearsState);
		run("testScreenChangeCompletesOldSessionBeforeStartingNew", JemiDragDropHandlerRegressionTest::testScreenChangeCompletesOldSessionBeforeStartingNew);
		run("testOtherEmiConsumerAcceptingCompletesJemiSession", JemiDragDropHandlerRegressionTest::testOtherEmiConsumerAcceptingCompletesJemiSession);
		run("testNoRepeatedStartOrCompletionAcrossRendersDropAndReentrantCallbacks", JemiDragDropHandlerRegressionTest::testNoRepeatedStartOrCompletionAcrossRendersDropAndReentrantCallbacks);
		run("testDropWithoutPriorRenderStartsAndCompletesOnce", JemiDragDropHandlerRegressionTest::testDropWithoutPriorRenderStartsAndCompletesOnce);
		run("testPluginFailureInGetTargetsTypedIsolated", JemiDragDropHandlerRegressionTest::testPluginFailureInGetTargetsTypedIsolated);
		run("testPluginFailureInHighlightIsolated", JemiDragDropHandlerRegressionTest::testPluginFailureInHighlightIsolated);
		run("testPluginFailureInAcceptStillCompletesAllAndDoesNotFallThrough", JemiDragDropHandlerRegressionTest::testPluginFailureInAcceptStillCompletesAllAndDoesNotFallThrough);
		run("testPluginFailureInOnCompleteStillCompletesRemaining", JemiDragDropHandlerRegressionTest::testPluginFailureInOnCompleteStillCompletesRemaining);
		run("testClearRegistryEndsActiveDragAndLeavesNoStaleState", JemiDragDropHandlerRegressionTest::testClearRegistryEndsActiveDragAndLeavesNoStaleState);

		System.out.println("ALL " + passed + " JEMI DRAG-DROP REGRESSION TESTS PASSED");
	}

	private interface TestCase {
		void run() throws Exception;
	}

	private static void run(String name, TestCase test) throws Exception {
		reset();
		test.run();
		passed++;
		System.out.println("[PASS] " + name);
	}

	private static void reset() {
		EmiDragDropHandlers.clear();
		EmiDrawContext.reset();
		EmiLog.reset();
		JemiUtil.reset();
		JemiPlugin.runtime = null;
	}

	private static void setHandlersForScreen(Map<Screen, List<IGhostIngredientHandler<Screen>>> map) {
		IScreenHelper helper = new IScreenHelper() {
			@Override
			@SuppressWarnings("unchecked")
			public <T extends Screen> List<IGhostIngredientHandler<T>> getGhostIngredientHandlers(T screen) {
				List<IGhostIngredientHandler<Screen>> list = map.getOrDefault(screen, List.of());
				return (List<IGhostIngredientHandler<T>>) (List<?>) list;
			}
		};
		JemiPlugin.runtime = () -> helper;
	}

	private static Object getActiveSession(JemiDragDropHandler handler) throws Exception {
		Field field = JemiDragDropHandler.class.getDeclaredField("activeSession");
		field.setAccessible(true);
		return field.get(handler);
	}

	private static final class RecordingTarget implements IGhostIngredientHandler.Target<Object> {
		final Rect2i area;
		final List<Object> accepted = new ArrayList<>();
		final Consumer<Object> onAccept;

		RecordingTarget(Rect2i area) {
			this(area, null);
		}

		RecordingTarget(Rect2i area, Consumer<Object> onAccept) {
			this.area = area;
			this.onAccept = onAccept;
		}

		@Override
		public Rect2i getArea() {
			return area;
		}

		@Override
		public void accept(Object ingredient) {
			accepted.add(ingredient);
			if (onAccept != null) {
				onAccept.accept(ingredient);
			}
		}
	}

	private static final class RecordingHandler implements IGhostIngredientHandler<Screen> {
		final String name;
		final List<IGhostIngredientHandler.Target<Object>> targets;
		final boolean highlight;
		final List<Boolean> startFlags = new ArrayList<>();
		final List<String> globalEvents;
		int completeCount = 0;
		RuntimeException failOnGetTargets;
		RuntimeException failOnHighlight;
		RuntimeException failOnComplete;
		Runnable onCompleteHook;

		RecordingHandler(String name, List<IGhostIngredientHandler.Target<Object>> targets, boolean highlight, List<String> globalEvents) {
			this.name = name;
			this.targets = targets;
			this.highlight = highlight;
			this.globalEvents = globalEvents;
		}

		@Override
		@SuppressWarnings("unchecked")
		public <I> List<Target<I>> getTargetsTyped(Screen gui, ITypedIngredient<I> ingredient, boolean doStart) {
			startFlags.add(doStart);
			if (globalEvents != null) {
				globalEvents.add(name + ":start:" + doStart);
			}
			if (failOnGetTargets != null) {
				throw failOnGetTargets;
			}
			return (List<Target<I>>) (List<?>) targets;
		}

		@Override
		public void onComplete() {
			completeCount++;
			if (globalEvents != null) {
				globalEvents.add(name + ":complete");
			}
			if (onCompleteHook != null) {
				onCompleteHook.run();
			}
			if (failOnComplete != null) {
				throw failOnComplete;
			}
		}

		@Override
		public boolean shouldHighlightTargets() {
			if (failOnHighlight != null) {
				throw failOnHighlight;
			}
			return highlight;
		}
	}

	private static void testSecondHandlerHitAndEmptyHandlerNotCompleted() throws Exception {
		Screen screen = new Screen("screenA");
		EmiStack stack = new EmiStack("diamond");
		List<String> events = new ArrayList<>();

		RecordingHandler h1 = new RecordingHandler("h1", List.of(), true, events);
		RecordingTarget t2 = new RecordingTarget(new Rect2i(10, 20, 16, 16));
		RecordingHandler h2 = new RecordingHandler("h2", List.of(t2), true, events);
		setHandlersForScreen(Map.of(screen, List.of(h1, h2)));

		JemiDragDropHandler jemi = new JemiDragDropHandler();
		EmiDragDropHandlers.generic.add(jemi);

		EmiDragDropHandlers.render(screen, stack, new GuiGraphicsExtractor(), 0, 0, 0f);
		assertEquals(1, EmiDrawContext.fills.size(), "second handler target should render");
		assertEquals(List.of(true), h1.startFlags, "h1 queried once with doStart=true");
		assertEquals(List.of(true), h2.startFlags, "h2 queried once with doStart=true");

		boolean dropped = EmiDragDropHandlers.dropStack(screen, stack, 15, 25);
		assertTrue(dropped, "drop on second handler target must succeed");
		assertEquals(List.of("diamond"), t2.accepted, "second handler target must accept ingredient");
		assertEquals(0, h1.completeCount, "empty handler must not receive onComplete");
		assertEquals(1, h2.completeCount, "nonempty handler must receive onComplete once");
		assertNull(getActiveSession(jemi), "active session must be cleared after drop");
	}

	private static void testSecondHandlerHitCompletesAllStartedHandlersInOrder() throws Exception {
		Screen screen = new Screen("screenA");
		EmiStack stack = new EmiStack("emerald");
		List<String> events = new ArrayList<>();

		RecordingTarget t1 = new RecordingTarget(new Rect2i(0, 0, 10, 10));
		RecordingTarget t2 = new RecordingTarget(new Rect2i(50, 50, 10, 10));
		RecordingHandler h1 = new RecordingHandler("h1", List.of(t1), true, events);
		RecordingHandler h2 = new RecordingHandler("h2", List.of(t2), true, events);
		setHandlersForScreen(Map.of(screen, List.of(h1, h2)));

		JemiDragDropHandler jemi = new JemiDragDropHandler();
		EmiDragDropHandlers.generic.add(jemi);

		EmiDragDropHandlers.render(screen, stack, new GuiGraphicsExtractor(), 0, 0, 0f);
		boolean dropped = EmiDragDropHandlers.dropStack(screen, stack, 55, 55);
		assertTrue(dropped, "drop on second handler must succeed");
		assertEquals(0, t1.accepted.size(), "first handler target must not accept");
		assertEquals(List.of("emerald"), t2.accepted, "second handler target must accept");
		assertEquals(1, h1.completeCount, "first started handler must complete once");
		assertEquals(1, h2.completeCount, "second started handler must complete once");
		assertEquals(List.of("h1:start:true", "h2:start:true", "h1:complete", "h2:complete"), events, "events must happen in handler order");
	}

	private static void testOverlapFirstHitWinsExactlyOnce() throws Exception {
		Screen screen = new Screen("overlapScreen");
		EmiStack stack = new EmiStack("iron");

		RecordingTarget t1a = new RecordingTarget(new Rect2i(10, 10, 20, 20));
		RecordingTarget t1b = new RecordingTarget(new Rect2i(10, 10, 20, 20));
		RecordingTarget t2 = new RecordingTarget(new Rect2i(10, 10, 20, 20));
		RecordingHandler h1 = new RecordingHandler("h1", List.of(t1a, t1b), true, null);
		RecordingHandler h2 = new RecordingHandler("h2", List.of(t2), true, null);
		setHandlersForScreen(Map.of(screen, List.of(h1, h2)));

		JemiDragDropHandler jemi = new JemiDragDropHandler();
		EmiDragDropHandlers.generic.add(jemi);

		EmiDragDropHandlers.render(screen, stack, new GuiGraphicsExtractor(), 0, 0, 0f);
		boolean dropped = EmiDragDropHandlers.dropStack(screen, stack, 15, 15);
		assertTrue(dropped, "overlapping drop must succeed");
		assertEquals(List.of("iron"), t1a.accepted, "first target in first handler must win");
		assertEquals(0, t1b.accepted.size(), "second overlapping target in same handler must not be called");
		assertEquals(0, t2.accepted.size(), "overlapping target in second handler must not be called");
		assertEquals(1, h1.completeCount, "h1 must complete once");
		assertEquals(1, h2.completeCount, "h2 must complete once");
	}

	private static void testHighlightOptOutHidesRenderButRemainsDroppable() throws Exception {
		Screen screen = new Screen("highlightScreen");
		EmiStack stack = new EmiStack("gold");

		RecordingTarget hiddenTarget = new RecordingTarget(new Rect2i(10, 10, 16, 16));
		RecordingTarget visibleTarget = new RecordingTarget(new Rect2i(40, 40, 16, 16));
		RecordingHandler hiddenHandler = new RecordingHandler("hidden", List.of(hiddenTarget), false, null);
		RecordingHandler visibleHandler = new RecordingHandler("visible", List.of(visibleTarget), true, null);
		setHandlersForScreen(Map.of(screen, List.of(hiddenHandler, visibleHandler)));

		JemiDragDropHandler jemi = new JemiDragDropHandler();
		EmiDragDropHandlers.generic.add(jemi);

		EmiDragDropHandlers.render(screen, stack, new GuiGraphicsExtractor(), 0, 0, 0f);
		assertEquals(1, EmiDrawContext.fills.size(), "only highlighted handler targets should render");
		assertEquals(40, EmiDrawContext.fills.get(0).x(), "rendered fill must belong to visible handler");

		boolean dropped = EmiDragDropHandlers.dropStack(screen, stack, 15, 15);
		assertTrue(dropped, "hidden target must remain droppable");
		assertEquals(List.of("gold"), hiddenTarget.accepted, "hidden target must receive ingredient");
		assertEquals(0, visibleTarget.accepted.size(), "visible target must not receive ingredient");
		assertEquals(1, hiddenHandler.completeCount, "hidden handler must complete once");
		assertEquals(1, visibleHandler.completeCount, "visible handler must complete once");
	}

	private static void testCancelCompletesStartedOnceAndClearsState() throws Exception {
		Screen screen = new Screen("cancelScreen");
		EmiStack stack = new EmiStack("redstone");

		RecordingHandler emptyHandler = new RecordingHandler("empty", List.of(), true, null);
		RecordingHandler h1 = new RecordingHandler("h1", List.of(new RecordingTarget(new Rect2i(0, 0, 10, 10))), true, null);
		RecordingHandler h2 = new RecordingHandler("h2", List.of(new RecordingTarget(new Rect2i(20, 20, 10, 10))), false, null);
		setHandlersForScreen(Map.of(screen, List.of(emptyHandler, h1, h2)));

		JemiDragDropHandler jemi = new JemiDragDropHandler();
		EmiDragDropHandlers.generic.add(jemi);

		EmiDragDropHandlers.render(screen, stack, new GuiGraphicsExtractor(), 0, 0, 0f);
		assertTrue(getActiveSession(jemi) != null, "session should be active during drag");

		EmiDragDropHandlers.endDrag();
		assertNull(getActiveSession(jemi), "session must be null after cancel");
		assertEquals(0, emptyHandler.completeCount, "empty handler must not complete");
		assertEquals(1, h1.completeCount, "h1 must complete once on cancel");
		assertEquals(1, h2.completeCount, "h2 must complete once on cancel");

		EmiDragDropHandlers.endDrag();
		assertEquals(1, h1.completeCount, "repeated cancel must not complete h1 again");
		assertEquals(1, h2.completeCount, "repeated cancel must not complete h2 again");
	}

	private static void testScreenChangeCompletesOldSessionBeforeStartingNew() throws Exception {
		Screen screen1 = new Screen("screen1");
		Screen screen2 = new Screen("screen2");
		EmiStack stack = new EmiStack("coal");
		List<String> events = new ArrayList<>();

		RecordingHandler s1Handler = new RecordingHandler("s1", List.of(new RecordingTarget(new Rect2i(0, 0, 10, 10))), true, events);
		RecordingHandler s2Handler = new RecordingHandler("s2", List.of(new RecordingTarget(new Rect2i(30, 30, 10, 10))), true, events);
		Map<Screen, List<IGhostIngredientHandler<Screen>>> map = new HashMap<>();
		map.put(screen1, List.of(s1Handler));
		map.put(screen2, List.of(s2Handler));
		setHandlersForScreen(map);

		JemiDragDropHandler jemi = new JemiDragDropHandler();
		EmiDragDropHandlers.generic.add(jemi);

		EmiDragDropHandlers.render(screen1, stack, new GuiGraphicsExtractor(), 0, 0, 0f);
		EmiDragDropHandlers.render(screen2, stack, new GuiGraphicsExtractor(), 0, 0, 0f);
		assertEquals(1, s1Handler.completeCount, "screen1 handler must complete on screen change");
		assertEquals(0, s2Handler.completeCount, "screen2 handler must still be active");
		assertEquals(List.of("s1:start:true", "s1:complete", "s2:start:true"), events, "old session must complete before new starts");

		EmiDragDropHandlers.endDrag();
		assertEquals(1, s2Handler.completeCount, "screen2 handler must complete on endDrag");
		assertNull(getActiveSession(jemi), "no stale session after endDrag");
	}

	private static void testOtherEmiConsumerAcceptingCompletesJemiSession() throws Exception {
		Screen screen = new Screen("otherConsumerScreen");
		EmiStack stack = new EmiStack("lapis");

		RecordingTarget jemiTarget = new RecordingTarget(new Rect2i(10, 10, 20, 20));
		RecordingHandler jemiGhost = new RecordingHandler("jemiGhost", List.of(jemiTarget), true, null);
		setHandlersForScreen(Map.of(screen, List.of(jemiGhost)));

		AtomicInteger emiConsumerDrops = new AtomicInteger();
		EmiDragDropHandler<Screen> emiConsumer = (s, st, x, y) -> {
			emiConsumerDrops.incrementAndGet();
			return true;
		};
		EmiDragDropHandlers.fromClass.computeIfAbsent(screen.getClass(), c -> new ArrayList<>()).add(emiConsumer);
		JemiDragDropHandler jemi = new JemiDragDropHandler();
		EmiDragDropHandlers.generic.add(jemi);

		EmiDragDropHandlers.render(screen, stack, new GuiGraphicsExtractor(), 0, 0, 0f);
		boolean dropped = EmiDragDropHandlers.dropStack(screen, stack, 15, 15);
		assertTrue(dropped, "EMI consumer should accept drop");
		assertEquals(1, emiConsumerDrops.get(), "EMI consumer should run once");
		assertEquals(0, jemiTarget.accepted.size(), "JEMI target must not run when EMI consumer accepted");
		assertEquals(1, jemiGhost.completeCount, "JEMI started handler must still complete once");
		assertNull(getActiveSession(jemi), "JEMI session must be cleared");
	}

	private static void testNoRepeatedStartOrCompletionAcrossRendersDropAndReentrantCallbacks() throws Exception {
		Screen screen = new Screen("reentrantScreen");
		EmiStack stack = new EmiStack("quartz");

		JemiDragDropHandler jemi = new JemiDragDropHandler();
		EmiDragDropHandlers.generic.add(jemi);

		RecordingTarget target = new RecordingTarget(new Rect2i(0, 0, 20, 20), ing -> {
			// Re-entrantly cancel/end drag inside accept callback; state must already be cleared
			EmiDragDropHandlers.endDrag();
		});
		RecordingHandler handler = new RecordingHandler("h1", List.of(target), true, null);
		handler.onCompleteHook = () -> {
			// Re-entrantly call endDrag inside onComplete; must not recurse or double-complete
			EmiDragDropHandlers.endDrag();
		};
		RecordingHandler emptyHandler = new RecordingHandler("empty", List.of(), true, null);
		setHandlersForScreen(Map.of(screen, List.of(handler, emptyHandler)));

		// Render multiple frames for the same screen + drag
		EmiDragDropHandlers.render(screen, stack, new GuiGraphicsExtractor(), 0, 0, 0f);
		EmiDragDropHandlers.render(screen, stack, new GuiGraphicsExtractor(), 5, 5, 0f);
		EmiDragDropHandlers.render(screen, stack, new GuiGraphicsExtractor(), 10, 10, 0f);

		assertEquals(1, handler.startFlags.size(), "handler must only be queried once across multiple renders");
		assertEquals(1, emptyHandler.startFlags.size(), "empty handler must only be queried once across multiple renders");
		assertEquals(List.of(true), handler.startFlags, "doStart must be true");

		boolean dropped = EmiDragDropHandlers.dropStack(screen, stack, 10, 10);
		assertTrue(dropped, "drop should succeed");
		assertEquals(1, handler.startFlags.size(), "drop must reuse active session and not re-query");
		assertEquals(1, emptyHandler.startFlags.size(), "drop must not re-query empty handler");
		assertEquals(1, handler.completeCount, "onComplete must run exactly once despite re-entrant endDrag");
		assertEquals(0, emptyHandler.completeCount, "empty handler must never complete");
		assertNull(getActiveSession(jemi), "session must remain null");
	}

	private static void testDropWithoutPriorRenderStartsAndCompletesOnce() throws Exception {
		Screen screen = new Screen("directDropScreen");
		EmiStack stack = new EmiStack("copper");

		RecordingTarget t1 = new RecordingTarget(new Rect2i(0, 0, 10, 10));
		RecordingTarget t2 = new RecordingTarget(new Rect2i(20, 20, 10, 10));
		RecordingHandler h1 = new RecordingHandler("h1", List.of(t1), true, null);
		RecordingHandler h2 = new RecordingHandler("h2", List.of(t2), true, null);
		setHandlersForScreen(Map.of(screen, List.of(h1, h2)));

		JemiDragDropHandler jemi = new JemiDragDropHandler();
		EmiDragDropHandlers.generic.add(jemi);

		boolean dropped = EmiDragDropHandlers.dropStack(screen, stack, 25, 25);
		assertTrue(dropped, "direct drop without render must succeed");
		assertEquals(List.of(true), h1.startFlags, "h1 queried once with doStart=true");
		assertEquals(List.of(true), h2.startFlags, "h2 queried once with doStart=true");
		assertEquals(List.of("copper"), t2.accepted, "t2 must accept");
		assertEquals(1, h1.completeCount, "h1 must complete once");
		assertEquals(1, h2.completeCount, "h2 must complete once");
		assertNull(getActiveSession(jemi), "session must be null");
	}

	private static void testPluginFailureInGetTargetsTypedIsolated() throws Exception {
		Screen screen = new Screen("failStartScreen");
		EmiStack stack = new EmiStack("apple");

		RecordingHandler broken = new RecordingHandler("broken", List.of(), true, null);
		broken.failOnGetTargets = new RuntimeException("boom in getTargetsTyped");
		RecordingTarget okTarget = new RecordingTarget(new Rect2i(10, 10, 16, 16));
		RecordingHandler ok = new RecordingHandler("ok", List.of(okTarget), true, null);
		setHandlersForScreen(Map.of(screen, List.of(broken, ok)));

		JemiDragDropHandler jemi = new JemiDragDropHandler();
		EmiDragDropHandlers.generic.add(jemi);

		EmiDragDropHandlers.render(screen, stack, new GuiGraphicsExtractor(), 0, 0, 0f);
		assertEquals(1, EmiDrawContext.fills.size(), "ok handler must still render");
		boolean dropped = EmiDragDropHandlers.dropStack(screen, stack, 12, 12);
		assertTrue(dropped, "ok handler must still accept drop");
		assertEquals(List.of("apple"), okTarget.accepted, "ok target must receive ingredient");
		assertEquals(0, broken.completeCount, "broken handler that failed start must not complete");
		assertEquals(1, ok.completeCount, "ok handler must complete once");
		assertTrue(!EmiLog.errors.isEmpty(), "plugin exception should be logged");
	}

	private static void testPluginFailureInHighlightIsolated() throws Exception {
		Screen screen = new Screen("failHighlightScreen");
		EmiStack stack = new EmiStack("bread");

		RecordingTarget t1 = new RecordingTarget(new Rect2i(0, 0, 10, 10));
		RecordingHandler h1 = new RecordingHandler("h1", List.of(t1), true, null);
		h1.failOnHighlight = new RuntimeException("boom in shouldHighlightTargets");
		RecordingTarget t2 = new RecordingTarget(new Rect2i(30, 30, 10, 10));
		RecordingHandler h2 = new RecordingHandler("h2", List.of(t2), true, null);
		setHandlersForScreen(Map.of(screen, List.of(h1, h2)));

		JemiDragDropHandler jemi = new JemiDragDropHandler();
		EmiDragDropHandlers.generic.add(jemi);

		EmiDragDropHandlers.render(screen, stack, new GuiGraphicsExtractor(), 0, 0, 0f);
		assertEquals(1, EmiDrawContext.fills.size(), "h2 must still render when h1 highlight throws");
		assertEquals(30, EmiDrawContext.fills.get(0).x(), "rendered fill must be h2");

		boolean dropped = EmiDragDropHandlers.dropStack(screen, stack, 5, 5);
		assertTrue(dropped, "h1 target must still be droppable even if highlight threw");
		assertEquals(List.of("bread"), t1.accepted, "h1 target must accept");
		assertEquals(1, h1.completeCount, "h1 must complete once");
		assertEquals(1, h2.completeCount, "h2 must complete once");
	}

	private static void testPluginFailureInAcceptStillCompletesAllAndDoesNotFallThrough() throws Exception {
		Screen screen = new Screen("failAcceptScreen");
		EmiStack stack = new EmiStack("carrot");

		RecordingTarget t1 = new RecordingTarget(new Rect2i(10, 10, 20, 20), ing -> {
			throw new RuntimeException("boom in accept");
		});
		RecordingTarget t2 = new RecordingTarget(new Rect2i(10, 10, 20, 20));
		RecordingHandler h1 = new RecordingHandler("h1", List.of(t1), true, null);
		RecordingHandler h2 = new RecordingHandler("h2", List.of(t2), true, null);
		setHandlersForScreen(Map.of(screen, List.of(h1, h2)));

		JemiDragDropHandler jemi = new JemiDragDropHandler();
		EmiDragDropHandlers.generic.add(jemi);

		EmiDragDropHandlers.render(screen, stack, new GuiGraphicsExtractor(), 0, 0, 0f);
		boolean dropped = EmiDragDropHandlers.dropStack(screen, stack, 15, 15);
		assertTrue(!dropped, "failed accept should not report success");
		assertEquals(1, t1.accepted.size(), "first matching target was invoked");
		assertEquals(0, t2.accepted.size(), "must not fall through to second overlapping target");
		assertEquals(1, h1.completeCount, "h1 must still complete once");
		assertEquals(1, h2.completeCount, "h2 must still complete once");
		assertNull(getActiveSession(jemi), "state must be cleared");
	}

	private static void testPluginFailureInOnCompleteStillCompletesRemaining() throws Exception {
		Screen screen = new Screen("failCompleteScreen");
		EmiStack stack = new EmiStack("potato");

		RecordingHandler h1 = new RecordingHandler("h1", List.of(new RecordingTarget(new Rect2i(0, 0, 10, 10))), true, null);
		h1.failOnComplete = new RuntimeException("boom in onComplete");
		RecordingHandler h2 = new RecordingHandler("h2", List.of(new RecordingTarget(new Rect2i(20, 20, 10, 10))), true, null);
		setHandlersForScreen(Map.of(screen, List.of(h1, h2)));

		JemiDragDropHandler jemi = new JemiDragDropHandler();
		EmiDragDropHandlers.generic.add(jemi);

		EmiDragDropHandlers.render(screen, stack, new GuiGraphicsExtractor(), 0, 0, 0f);
		EmiDragDropHandlers.endDrag();

		assertEquals(1, h1.completeCount, "h1 onComplete called once");
		assertEquals(1, h2.completeCount, "h2 onComplete must still be called when h1 throws");
		assertNull(getActiveSession(jemi), "state must be cleared");
		assertTrue(!EmiLog.errors.isEmpty(), "onComplete exception should be logged");
	}

	private static void testClearRegistryEndsActiveDragAndLeavesNoStaleState() throws Exception {
		Screen screen = new Screen("clearScreen");
		EmiStack stack = new EmiStack("stick");

		RecordingHandler h1 = new RecordingHandler("h1", List.of(new RecordingTarget(new Rect2i(0, 0, 10, 10))), true, null);
		setHandlersForScreen(Map.of(screen, List.of(h1)));

		JemiDragDropHandler jemi = new JemiDragDropHandler();
		EmiDragDropHandlers.generic.add(jemi);

		EmiDragDropHandlers.render(screen, stack, new GuiGraphicsExtractor(), 0, 0, 0f);
		EmiDragDropHandlers.clear();

		assertEquals(1, h1.completeCount, "clear() must complete active handlers before clearing registry");
		assertNull(getActiveSession(jemi), "active session must be cleared");
	}

	private static void assertTrue(boolean condition, String message) {
		if (!condition) {
			throw new AssertionError(message);
		}
	}

	private static void assertNull(Object value, String message) {
		if (value != null) {
			throw new AssertionError(message + " (was: " + value + ")");
		}
	}

	private static void assertEquals(Object expected, Object actual, String message) {
		if (expected == null ? actual != null : !expected.equals(actual)) {
			throw new AssertionError(message + " (expected: " + expected + ", actual: " + actual + ")");
		}
	}
}
