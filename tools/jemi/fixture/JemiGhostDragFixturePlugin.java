package dev.emi.emi.jemi.test;

import java.util.List;
import java.util.Optional;
import dev.emi.emi.api.recipe.EmiCraftingRecipe;
import dev.emi.emi.api.recipe.handler.EmiCraftContext;
import dev.emi.emi.api.stack.EmiStack;
import dev.emi.emi.jemi.JemiRecipeHandler;
import mezz.jei.api.recipe.RecipeIngredientRole;
import mezz.jei.api.recipe.transfer.IRecipeTransferContext;
import mezz.jei.api.recipe.transfer.IRecipeTransferError;
import mezz.jei.api.recipe.transfer.IRecipeTransferHandler;
import mezz.jei.api.recipe.transfer.RecipeTransferResult;
import mezz.jei.api.recipe.types.IRecipeType;
import net.minecraft.world.inventory.InventoryMenu;
import net.minecraft.world.inventory.MenuType;
import net.minecraft.world.item.Items;
import java.util.concurrent.atomic.AtomicInteger;

import dev.emi.emi.EmiPort;
import dev.emi.emi.api.EmiApi;
import dev.emi.emi.api.recipe.EmiRecipeCategory;
import dev.emi.emi.api.recipe.EmiRecipeManager;
import dev.emi.emi.config.SidebarType;
import dev.emi.emi.mixin.accessor.HandledScreenAccessor;
import dev.emi.emi.runtime.EmiLog;
import dev.emi.emi.runtime.EmiReloadManager;
import dev.emi.emi.screen.EmiScreenManager;
import mezz.jei.api.IModPlugin;
import mezz.jei.api.JeiPlugin;
import mezz.jei.api.gui.handlers.IGhostIngredientHandler;
import mezz.jei.api.ingredients.ITypedIngredient;
import mezz.jei.api.registration.IGuiHandlerRegistration;
import net.minecraft.client.Minecraft;
import net.minecraft.client.gui.screens.Screen;
import net.minecraft.client.gui.screens.TitleScreen;
import net.minecraft.client.gui.screens.inventory.AbstractContainerScreen;
import net.minecraft.client.gui.screens.inventory.InventoryScreen;
import net.minecraft.client.renderer.Rect2i;
import net.minecraft.resources.Identifier;

@JeiPlugin
public class JemiGhostDragFixturePlugin implements IModPlugin {
	private static final Identifier PLUGIN_UID = EmiPort.id("emi", "jemi_ghost_drag_fixture");
	private static final AtomicInteger CALLBACK_SEQ = new AtomicInteger(0);

	private static boolean loggedTitleScreen = false;
	private static boolean loggedJepStatus = false;
	private static Screen lastLoggedScreen = null;
	private static boolean loggedInventoryLayout = false;

	@Override
	public Identifier getPluginUid() {
		return PLUGIN_UID;
	}

	@Override
	public void registerGuiHandlers(IGuiHandlerRegistration registration) {
		registration.addGhostIngredientHandler(AbstractContainerScreen.class, new LoggingGhostHandler("handler-1", "slot1", 12, 12));
		registration.addGhostIngredientHandler(AbstractContainerScreen.class, new LoggingGhostHandler("handler-2", "slot2", 12, 46));
		EmiLog.info("[JEMI-DRAG-FIXTURE] registerGuiHandlers registered handler-1(slot1) and handler-2(slot2) via AbstractContainerScreen for InventoryScreen");
	}

	private static Rect2i slotRect(InventoryScreen screen, int offsetX, int offsetY) {
		HandledScreenAccessor acc = (HandledScreenAccessor) screen;
		return new Rect2i(acc.getX() + offsetX, acc.getY() + offsetY, 24, 24);
	}

	private static final class LoggingGhostHandler implements IGhostIngredientHandler<AbstractContainerScreen> {
		private final String handlerName;
		private final String slotName;
		private final int offsetX;
		private final int offsetY;

		LoggingGhostHandler(String handlerName, String slotName, int offsetX, int offsetY) {
			this.handlerName = handlerName;
			this.slotName = slotName;
			this.offsetX = offsetX;
			this.offsetY = offsetY;
		}

		@Override
		public <I> List<Target<I>> getTargetsTyped(AbstractContainerScreen gui, ITypedIngredient<I> ingredient, boolean doStart) {
			if (!(gui instanceof InventoryScreen inv)) {
				return List.of();
			}
			Rect2i area = slotRect(inv, offsetX, offsetY);
			int seq = CALLBACK_SEQ.incrementAndGet();
			EmiLog.info("[JEMI-DRAG-FIXTURE] CALLBACK seq=" + seq
				+ " event=start"
				+ " handler=" + handlerName
				+ " slot=" + slotName
				+ " doStart=" + doStart
				+ " ingredient=" + ingredient.getIngredient()
				+ " rect=" + area.getX() + "," + area.getY() + "," + area.getWidth() + "," + area.getHeight());
			return List.of(new Target<I>() {
				@Override
				public Rect2i getArea() {
					return area;
				}

				@Override
				public void accept(I accepted) {
					int acceptSeq = CALLBACK_SEQ.incrementAndGet();
					EmiLog.info("[JEMI-DRAG-FIXTURE] CALLBACK seq=" + acceptSeq
						+ " event=accept"
						+ " handler=" + handlerName
						+ " slot=" + slotName
						+ " ingredient=" + accepted);
				}
			});
		}

		@Override
		public void onComplete() {
			int seq = CALLBACK_SEQ.incrementAndGet();
			EmiLog.info("[JEMI-DRAG-FIXTURE] CALLBACK seq=" + seq
				+ " event=complete"
				+ " handler=" + handlerName
				+ " slot=" + slotName);
		}

		@Override
		public boolean shouldHighlightTargets() {
			return true;
		}
	}

	/**
	 * Read-only telemetry for the external gamescope input driver.
	 * Never invokes drag/drop handlers or mutates game state.
	 */
	public static void onClientTick(Minecraft client) {
		if (client == null || client.gui == null) {
			return;
		}
		Screen screen = client.gui.screen();
		if (screen != lastLoggedScreen) {
			lastLoggedScreen = screen;
			loggedInventoryLayout = false;
			String name = screen == null ? "null" : screen.getClass().getName();
			EmiLog.info("[JEMI-DRAG-FIXTURE] SCREEN_CHANGE screen=" + name);
			if (!loggedTitleScreen && screen instanceof TitleScreen) {
				loggedTitleScreen = true;
				EmiLog.info("[JEMI-DRAG-FIXTURE] TITLE_READY width=" + client.getWindow().getScreenWidth()
					+ " height=" + client.getWindow().getScreenHeight()
					+ " guiScale=" + client.getWindow().getGuiScale());
			}
		}

		if (!loggedJepStatus && client.level != null && EmiReloadManager.isLoaded()) {
			EmiRecipeManager manager = EmiApi.getRecipeManager();
			if (manager != null) {
				int totalRecipes = manager.getRecipes().size();
				int jepCategories = 0;
				int jepRecipes = 0;
				StringBuilder catIds = new StringBuilder();
				for (EmiRecipeCategory cat : manager.getCategories()) {
					String id = String.valueOf(cat.getId());
					if (id.contains("justenoughprofessions") || id.contains("profession")) {
						jepCategories++;
						int count = manager.getRecipes(cat).size();
						jepRecipes += count;
						if (catIds.length() > 0) {
							catIds.append(",");
						}
						catIds.append(id).append("(").append(count).append(")");
					}
				}
				loggedJepStatus = true;
				EmiLog.info("[JEMI-DRAG-FIXTURE] JEP_INDEX totalRecipes=" + totalRecipes
					+ " jepCategories=" + jepCategories
					+ " jepRecipes=" + jepRecipes
					+ " categories=[" + catIds + "]");
			}
		}

		if (!loggedInventoryLayout && screen instanceof InventoryScreen inv && EmiReloadManager.isLoaded()) {
			if (!transferChecked) {
				checkTransfer(inv);
				transferChecked = true;
			}
			EmiScreenManager.SidebarPanel panel = EmiScreenManager.getPanelFor(SidebarType.INDEX);
			if (panel != null && panel.space != null && panel.space.th > 0 && panel.space.getWidth(0) > 0) {
				double scale = client.getWindow().getGuiScale();
				Rect2i s1 = slotRect(inv, 12, 12);
				Rect2i s2 = slotRect(inv, 12, 46);
				int sidebarGuiX = panel.space.getX(0, 0) + 9;
				int sidebarGuiY = panel.space.getY(0, 0) + 9;
				int s1GuiX = s1.getX() + s1.getWidth() / 2;
				int s1GuiY = s1.getY() + s1.getHeight() / 2;
				int s2GuiX = s2.getX() + s2.getWidth() / 2;
				int s2GuiY = s2.getY() + s2.getHeight() / 2;
				loggedInventoryLayout = true;
				EmiLog.info("[JEMI-DRAG-FIXTURE] INVENTORY_LAYOUT"
					+ " winW=" + client.getWindow().getScreenWidth()
					+ " winH=" + client.getWindow().getScreenHeight()
					+ " guiScale=" + scale
					+ " sidebarPx=" + Math.round(sidebarGuiX * scale) + "," + Math.round(sidebarGuiY * scale)
					+ " slot1Px=" + Math.round(s1GuiX * scale) + "," + Math.round(s1GuiY * scale)
					+ " slot2Px=" + Math.round(s2GuiX * scale) + "," + Math.round(s2GuiY * scale));
			}
		}
	}

	private static boolean transferChecked;

	// A context-only JEI handler. No packets or inventory mutations in this fixture.
	private static void checkTransfer(InventoryScreen screen) {
		var recipe = new EmiCraftingRecipe(List.of(EmiStack.of(Items.STONE)), EmiStack.of(Items.STONE_BUTTON), null, false);
		var calls = new java.util.ArrayList<Boolean>();
		var bridge = new JemiRecipeHandler<>(new IRecipeTransferHandler<InventoryMenu, Object>() {
			public Class<InventoryMenu> getContainerClass() { return InventoryMenu.class; }
			public Optional<MenuType<InventoryMenu>> getMenuType() { return Optional.empty(); }
			public IRecipeType<Object> getRecipeType() {
				return IRecipeType.create("jei", "universal_recipe_transfer_handler", Object.class);
			}
			@Override
			public IRecipeTransferError transferRecipe(IRecipeTransferContext<Object, InventoryMenu> ctx, boolean execute) {
				var inputs = ctx.getRecipeSlots().getSlotViews(RecipeIngredientRole.INPUT);
				if (ctx.getRecipe() != recipe || ctx.getContainer() != screen.getMenu() || ctx.getScreen() != screen
						|| !ctx.isMaxTransfer() || inputs.size() != 9 || inputs.get(4).isEmpty()
						|| inputs.stream().filter(slot -> !slot.isEmpty()).count() != 1) {
					throw new AssertionError("Incorrect JEI transfer context or centered grid");
				}
				calls.add(execute);
				if (execute) ctx.completeRecipeTransfer(RecipeTransferResult.SUCCESS);
				return null;
			}
		});
		var context = new EmiCraftContext<>(screen, bridge.getInventory(screen), EmiCraftContext.Type.FILL_BUTTON,
			EmiCraftContext.Destination.NONE, 64);
		if (!bridge.canCraft(recipe, context) || !bridge.craft(recipe, context) || !calls.equals(List.of(false, true))) {
			throw new AssertionError("JEI transfer failed: " + calls);
		}
		EmiLog.info("[JEMI-TRANSFER] PASS preview, execute, max transfer, centered grid");
	}
}
