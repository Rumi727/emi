package mezz.jei.api.ingredients;

public interface ITypedIngredient<T> {
	IIngredientType<T> getType();
	T getIngredient();
}
