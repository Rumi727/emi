package mezz.jei.api.ingredients;

public interface IIngredientType<T> {
	Class<? extends T> getIngredientClass();
}
