package dev.emi.emi.jemi.impl;

import java.util.ArrayList;
import java.util.List;
import java.util.concurrent.atomic.AtomicReference;

import com.mojang.datafixers.util.Either;

import dev.emi.emi.api.recipe.EmiRecipe;
import dev.emi.emi.api.stack.EmiStack;
import dev.emi.emi.jemi.JemiStack;
import dev.emi.emi.jemi.JemiUtil;
import dev.emi.emi.jemi.widget.JemiSlotWidget;
import dev.emi.emi.runtime.EmiLog;
import mezz.jei.api.gui.builder.ITooltipBuilder;
import mezz.jei.api.gui.ingredient.IRecipeSlotView;
import mezz.jei.api.ingredients.IIngredientRenderer;
import mezz.jei.api.ingredients.IIngredientType;
import mezz.jei.api.ingredients.ITypedIngredient;
import mezz.jei.api.recipe.RecipeIngredientRole;
import net.minecraft.client.gui.tooltip.TooltipComponent;
import net.minecraft.item.tooltip.TooltipData;
import net.minecraft.text.StringVisitable;
import net.minecraft.text.Text;

/**
 * Standalone executable regression harness compiled directly against production
 * JemiRecipeSlotBuilder, JemiRecipeSlot, JemiTooltipBuilder, and JemiSlotWidget.
 */
public final class JemiRichTooltipCallbackRegressionTest {
	private static int passed = 0;

	public static void main(String[] args) throws Exception {
		run("testMultipleRegistrationsOrderAndSharedBuilderPreserveBaseTitleOnce",
				JemiRichTooltipCallbackRegressionTest::testMultipleRegistrationsOrderAndSharedBuilderPreserveBaseTitleOnce);
		run("testTitleReplacementViaGetLinesReplacesRenderedTitleOnce",
				JemiRichTooltipCallbackRegressionTest::testTitleReplacementViaGetLinesReplacesRenderedTitleOnce);
		run("testTitleReplacementViaClearReplacesRenderedTitleOnce",
				JemiRichTooltipCallbackRegressionTest::testTitleReplacementViaClearReplacesRenderedTitleOnce);
		run("testNoCallbackPreservesBaseAndTitleOnce",
				JemiRichTooltipCallbackRegressionTest::testNoCallbackPreservesBaseAndTitleOnce);
		run("testCustomRendererInvokeChainWithChainedCallbacksPreservesBaseOnce",
				JemiRichTooltipCallbackRegressionTest::testCustomRendererInvokeChainWithChainedCallbacksPreservesBaseOnce);
		run("testNonTextStringVisitableAndTooltipDataConversion",
				JemiRichTooltipCallbackRegressionTest::testNonTextStringVisitableAndTooltipDataConversion);
		run("testCallbackExceptionFallsBackToBaseOnce",
				JemiRichTooltipCallbackRegressionTest::testCallbackExceptionFallsBackToBaseOnce);

		System.out.println("ALL " + passed + " JEMI RICH TOOLTIP CALLBACK REGRESSION TESTS PASSED");
	}

	private interface TestCase {
		void run() throws Exception;
	}

	private static void run(String name, TestCase test) throws Exception {
		EmiLog.reset();
		JemiUtil.reset();
		test.run();
		passed++;
		System.out.println("[PASS] " + name);
	}

	private static JemiRecipeSlotBuilder newSlotBuilderWithBaseStack(TooltipComponent renderedTitle, String... details) {
		List<TooltipComponent> base = new ArrayList<>();
		base.add(renderedTitle);
		for (String detail : details) {
			base.add(TooltipComponent.of(Text.literal(detail).asOrderedText()));
		}
		EmiStack stack = new EmiStack(Text.literal(renderedTitle.text()), base);
		JemiRecipeSlotBuilder builder = new JemiRecipeSlotBuilder(RecipeIngredientRole.INPUT, 10, 20);
		builder.acceptor.addTestStack(stack);
		return builder;
	}

	private static List<String> labels(List<TooltipComponent> components) {
		List<String> out = new ArrayList<>(components.size());
		for (TooltipComponent c : components) {
			out.add(c.toString());
		}
		return out;
	}

	private static void assertEquals(Object expected, Object actual, String message) {
		if (expected == null ? actual != null : !expected.equals(actual)) {
			throw new AssertionError(message + " | expected=" + expected + " actual=" + actual);
		}
	}

	private static void assertSame(Object expected, Object actual, String message) {
		if (expected != actual) {
			throw new AssertionError(message + " | expectedSame=" + expected + " actual=" + actual);
		}
	}

	private static void assertTrue(boolean condition, String message) {
		if (!condition) {
			throw new AssertionError(message);
		}
	}

	private static void testMultipleRegistrationsOrderAndSharedBuilderPreserveBaseTitleOnce() {
		TooltipComponent renderedTitle = TooltipComponent.customRenderedTitle("Iron Ingot");
		JemiRecipeSlotBuilder builder = newSlotBuilderWithBaseStack(renderedTitle, "Minecraft", "Base Detail");

		List<String> order = new ArrayList<>();
		AtomicReference<ITooltipBuilder> seenBuilder = new AtomicReference<>();
		AtomicReference<IRecipeSlotView> seenSlot = new AtomicReference<>();

		builder.addRichTooltipCallback((slotView, tooltip) -> {
			order.add("first");
			seenBuilder.set(tooltip);
			seenSlot.set(slotView);
			assertEquals(1, tooltip.getLines().size(), "First callback should see seeded title line");
			assertEquals("Iron Ingot", tooltip.getLines().get(0).left().orElseThrow().getString(), "Seeded title text");
			tooltip.add(Text.literal("Callback 1"));
		});
		builder.addRichTooltipCallback((slotView, tooltip) -> {
			order.add("second");
			assertSame(seenBuilder.get(), tooltip, "Second callback must share the same ITooltipBuilder");
			assertSame(seenSlot.get(), slotView, "Second callback must receive the same IRecipeSlotView");
			assertEquals(2, tooltip.getLines().size(), "Second callback must see first callback's line");
			tooltip.add(Text.literal("Callback 2"));
		});
		builder.addRichTooltipCallback((slotView, tooltip) -> {
			order.add("third");
			assertSame(seenBuilder.get(), tooltip, "Third callback must share the same ITooltipBuilder");
			assertSame(seenSlot.get(), slotView, "Third callback must receive the same IRecipeSlotView");
			assertEquals(3, tooltip.getLines().size(), "Third callback must see prior callbacks' lines");
			tooltip.add(Text.literal("Callback 3"));
		});

		JemiRecipeSlot slot = new JemiRecipeSlot(builder);
		JemiSlotWidget widget = new JemiSlotWidget(slot, new EmiRecipe() {});
		widget.addSlotSuffixTooltip(TooltipComponent.of(Text.literal("Slot Suffix").asOrderedText()));

		List<TooltipComponent> tooltip = widget.getTooltip(0, 0);

		assertEquals(List.of("first", "second", "third"), order, "Callbacks must run in registration order");
		assertSame(slot, seenSlot.get(), "Callbacks must receive the built JemiRecipeSlot");
		assertSame(renderedTitle, tooltip.get(0), "Original EMI rendered title wrapper must be preserved once");
		assertEquals(
				List.of("rendered-title:Iron Ingot", "Callback 1", "Callback 2", "Callback 3", "Minecraft", "Base Detail", "Slot Suffix"),
				labels(tooltip),
				"Chained callbacks should preserve title and base lines once in order");
		assertTrue(EmiLog.ERRORS.isEmpty(), "No errors expected");
	}

	private static void testTitleReplacementViaGetLinesReplacesRenderedTitleOnce() {
		TooltipComponent renderedTitle = TooltipComponent.customRenderedTitle("Original Title");
		JemiRecipeSlotBuilder builder = newSlotBuilderWithBaseStack(renderedTitle, "Mod Name", "Extra Base");

		builder.addRichTooltipCallback((slotView, tooltip) -> {
			tooltip.getLines().set(0, Either.left(Text.literal("Replaced Title")));
			tooltip.add(Text.literal("After Replace 1"));
		});
		builder.addRichTooltipCallback((slotView, tooltip) -> {
			assertEquals("Replaced Title", tooltip.getLines().get(0).left().orElseThrow().getString(),
					"Second callback should observe replaced title on shared builder");
			tooltip.add(Text.literal("After Replace 2"));
		});

		JemiRecipeSlot slot = new JemiRecipeSlot(builder);
		JemiSlotWidget widget = new JemiSlotWidget(slot, new EmiRecipe() {});
		List<TooltipComponent> tooltip = widget.getTooltip(0, 0);

		assertTrue(tooltip.get(0) != renderedTitle, "Replaced title must not reuse old rendered title");
		assertEquals(
				List.of("Replaced Title", "After Replace 1", "After Replace 2", "Mod Name", "Extra Base"),
				labels(tooltip),
				"Title replacement should replace title once and preserve remaining base lines once");
	}

	private static void testTitleReplacementViaClearReplacesRenderedTitleOnce() {
		TooltipComponent renderedTitle = TooltipComponent.customRenderedTitle("Old Title");
		JemiRecipeSlotBuilder builder = newSlotBuilderWithBaseStack(renderedTitle, "Base Tail");

		builder.addRichTooltipCallback((slotView, tooltip) -> {
			tooltip.clear();
			tooltip.add(Text.literal("Cleared Replacement Title"));
		});
		builder.addRichTooltipCallback((slotView, tooltip) -> {
			assertEquals(1, tooltip.getLines().size(), "Second callback should see cleared+replaced lines");
			tooltip.add(Text.literal("Second Line"));
		});

		JemiRecipeSlot slot = new JemiRecipeSlot(builder);
		JemiSlotWidget widget = new JemiSlotWidget(slot, new EmiRecipe() {});
		List<TooltipComponent> tooltip = widget.getTooltip(0, 0);

		assertTrue(tooltip.get(0) != renderedTitle, "Cleared title must not reuse old rendered title");
		assertEquals(
				List.of("Cleared Replacement Title", "Second Line", "Base Tail"),
				labels(tooltip),
				"Clear + add should replace title and keep remaining base lines once");
	}

	private static void testNoCallbackPreservesBaseAndTitleOnce() {
		TooltipComponent renderedTitle = TooltipComponent.customRenderedTitle("Plain Item");
		JemiRecipeSlotBuilder builder = newSlotBuilderWithBaseStack(renderedTitle, "Line 2", "Line 3");

		JemiRecipeSlot slot = new JemiRecipeSlot(builder);
		assertEquals(null, slot.richTooltipCallback, "No callback should leave richTooltipCallback null");

		JemiSlotWidget widget = new JemiSlotWidget(slot, new EmiRecipe() {});
		List<TooltipComponent> tooltip = widget.getTooltip(0, 0);

		assertSame(renderedTitle, tooltip.get(0), "No callback must preserve rendered title once");
		assertEquals(
				List.of("rendered-title:Plain Item", "Line 2", "Line 3"),
				labels(tooltip),
				"No callback must preserve full base tooltip once");
	}

	private static void testCustomRendererInvokeChainWithChainedCallbacksPreservesBaseOnce() {
		IIngredientType<String> type = () -> String.class;
		IIngredientRenderer<String> defaultRenderer = (tooltip, ingredient) -> {
			tooltip.add(Text.literal("Default Renderer " + ingredient));
		};
		List<String> rendererCalls = new ArrayList<>();
		IIngredientRenderer<String> customRenderer = (tooltip, ingredient) -> {
			rendererCalls.add(ingredient);
			tooltip.add(Text.literal("Custom Rendered " + ingredient));
			tooltip.add(Text.literal("Renderer Detail"));
		};

		JemiStack<String> jemiStack = new JemiStack<>(
				Text.literal("Custom Rendered Fluid"),
				"Fluid",
				defaultRenderer,
				List.of(TooltipComponent.of(Text.literal("Mod Suffix").asOrderedText())));
		JemiUtil.bindTyped(jemiStack, new ITypedIngredient<String>() {
			@Override
			public IIngredientType<String> getType() {
				return type;
			}

			@Override
			public String getIngredient() {
				return "Fluid";
			}
		});

		JemiRecipeSlotBuilder builder = new JemiRecipeSlotBuilder(RecipeIngredientRole.OUTPUT, 4, 8);
		builder.acceptor.addTestStack(jemiStack);
		builder.setCustomRenderer(type, customRenderer);
		builder.addRichTooltipCallback((slotView, tooltip) -> tooltip.add(Text.literal("Chance: 50%")));
		builder.addRichTooltipCallback((slotView, tooltip) -> tooltip.add(Text.literal("Bonus Info")));

		JemiRecipeSlot slot = new JemiRecipeSlot(builder);
		JemiSlotWidget widget = new JemiSlotWidget(slot, new EmiRecipe() {});
		List<TooltipComponent> tooltip = widget.getTooltip(0, 0);

		assertEquals(List.of("Fluid"), rendererCalls, "Custom renderer should be invoked once via JemiSlotWidget -> JemiStack");
		assertEquals(
				List.of("Custom Rendered Fluid", "Chance: 50%", "Bonus Info", "Renderer Detail", "Mod Suffix"),
				labels(tooltip),
				"Custom renderer title/details and chained callbacks should appear once in order");
	}

	private static void testNonTextStringVisitableAndTooltipDataConversion() {
		TooltipComponent renderedTitle = TooltipComponent.customRenderedTitle("Bundle");
		JemiRecipeSlotBuilder builder = newSlotBuilderWithBaseStack(renderedTitle, "Base Footer");
		TooltipData data = new TooltipData() {
			@Override
			public String toString() {
				return "bundle-contents";
			}
		};

		builder.addRichTooltipCallback((slotView, tooltip) -> tooltip.add(StringVisitable.plain("Plain Visitable")));
		builder.addRichTooltipCallback((slotView, tooltip) -> tooltip.add(data));

		JemiRecipeSlot slot = new JemiRecipeSlot(builder);
		JemiSlotWidget widget = new JemiSlotWidget(slot, new EmiRecipe() {});
		List<TooltipComponent> tooltip = widget.getTooltip(0, 0);

		assertSame(renderedTitle, tooltip.get(0), "Rendered title should remain preserved");
		assertEquals(
				List.of("rendered-title:Bundle", "Plain Visitable", "TooltipData(bundle-contents)", "Base Footer"),
				labels(tooltip),
				"Non-Text StringVisitable and TooltipData should convert in callback order");
	}

	private static void testCallbackExceptionFallsBackToBaseOnce() {
		TooltipComponent renderedTitle = TooltipComponent.customRenderedTitle("Unstable Item");
		JemiRecipeSlotBuilder builder = newSlotBuilderWithBaseStack(renderedTitle, "Safe Detail");

		builder.addRichTooltipCallback((slotView, tooltip) -> tooltip.add(Text.literal("Before Crash")));
		builder.addRichTooltipCallback((slotView, tooltip) -> {
			throw new RuntimeException("boom");
		});

		JemiRecipeSlot slot = new JemiRecipeSlot(builder);
		JemiSlotWidget widget = new JemiSlotWidget(slot, new EmiRecipe() {});
		List<TooltipComponent> tooltip = widget.getTooltip(0, 0);

		assertEquals(1, EmiLog.ERRORS.size(), "Callback exception must be logged");
		assertSame(renderedTitle, tooltip.get(0), "Fallback must preserve original rendered title once");
		assertEquals(
				List.of("rendered-title:Unstable Item", "Safe Detail"),
				labels(tooltip),
				"Callback exception must fall back to base tooltip once without duplication");
	}
}
