package mezz.jei.api.gui.drawable;

import net.minecraft.client.gui.DrawContext;

public interface IDrawable {
	void draw(DrawContext raw, int x, int y);
}
