package mezz.jei.api.runtime;

import java.util.List;
import mezz.jei.api.gui.handlers.IGhostIngredientHandler;
import net.minecraft.client.gui.screens.Screen;

public interface IScreenHelper {
	<T extends Screen> List<IGhostIngredientHandler<T>> getGhostIngredientHandlers(T screen);
}
