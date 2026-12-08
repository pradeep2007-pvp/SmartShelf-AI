"""FastAPI routes for database-backed Recipe CRUD and Expiry-Based Recipe Combo Optimization."""

from fastapi import APIRouter, Depends, Path, Query, status

from schemas import (
    RecipeAlternativeCreate,
    RecipeAlternativeUpdate,
    RecipeComboOptimizeRequest,
    RecipeComboStatusUpdate,
    RecipeComboUpdate,
    RecipeCreate,
    RecipeIngredientAdd,
    RecipeUpdate,
)
from services import auth_service, recipe_service

router = APIRouter(prefix="/api/recipes", tags=["Recipe Pairing & Combos"])


# Static & combo endpoints MUST be registered before `/{recipe_id}` path params.


@router.get(
    "/dashboard",
    summary="Get Expiry-Based Recipe Combo Optimization dashboard summary, recipes, and combos",
)
def get_recipe_dashboard(
    expiry_window_days: int = Query(default=3, ge=1, le=30),
):
    return recipe_service.get_recipe_dashboard_summary(expiry_window_days=expiry_window_days)


@router.post(
    "/combos/optimize",
    summary="Generate & rank expiry-based recipe combos with Scenario A vs B profit math",
)
def optimize_recipe_combos(payload: RecipeComboOptimizeRequest | None = None):
    req = payload or RecipeComboOptimizeRequest()
    return recipe_service.run_recipe_combo_optimization(req)


@router.get(
    "/combos",
    summary="List persisted recipe combo offers",
)
def list_recipe_combos(
    status_filter: str | None = Query(default=None, alias="status"),
):
    return {
        "combos": recipe_service.list_recipe_combos(status_filter=status_filter),
    }


@router.get(
    "/combos/{combo_id}",
    summary="Get detailed breakdown and Scenario A/B metrics for a recipe combo",
)
def get_recipe_combo(combo_id: int = Path(..., gt=0)):
    return recipe_service.get_recipe_combo_by_id(combo_id)


@router.put(
    "/combos/{combo_id}",
    summary="Edit suggested price, name, or reason for a recipe combo offer",
)
def update_recipe_combo(
    payload: RecipeComboUpdate,
    combo_id: int = Path(..., gt=0),
    _: dict | None = Depends(auth_service.require_owner_approval_role),
):
    return recipe_service.update_recipe_combo(combo_id, payload)


@router.patch(
    "/combos/{combo_id}/status",
    summary="Owner/manager approval, rejection, or activation of a recipe combo offer",
)
def update_recipe_combo_status(
    payload: RecipeComboStatusUpdate,
    combo_id: int = Path(..., gt=0),
    user: dict | None = Depends(auth_service.require_owner_approval_role),
):
    return recipe_service.update_recipe_combo_status(combo_id, payload, user=user)


# Recipe & Ingredient CRUD routes


@router.get(
    "",
    summary="List all stored recipes with live batch-backed ingredient availability",
)
def list_recipes(expiry_window_days: int = Query(default=3, ge=1, le=30)):
    return {"recipes": recipe_service.list_recipes(expiry_window_days=expiry_window_days)}


@router.post(
    "",
    status_code=status.HTTP_201_CREATED,
    summary="Create a new recipe with DB-linked ingredient Product IDs",
)
def create_recipe(payload: RecipeCreate):
    return recipe_service.create_recipe(payload)


@router.get(
    "/{recipe_id}",
    summary="View details, ingredients, and approved alternatives for a recipe",
)
def get_recipe(
    recipe_id: int = Path(..., gt=0),
    expiry_window_days: int = Query(default=3, ge=1, le=30),
):
    return recipe_service.get_recipe_by_id(recipe_id, expiry_window_days=expiry_window_days)


@router.put(
    "/{recipe_id}",
    summary="Update recipe name, description, or preparation instructions",
)
def update_recipe(payload: RecipeUpdate, recipe_id: int = Path(..., gt=0)):
    return recipe_service.update_recipe(recipe_id, payload)


@router.delete(
    "/{recipe_id}",
    summary="Delete a recipe and its ingredient/combo definitions",
)
def delete_recipe(recipe_id: int = Path(..., gt=0)):
    return recipe_service.delete_recipe(recipe_id)


@router.post(
    "/{recipe_id}/ingredients",
    status_code=status.HTTP_201_CREATED,
    summary="Add an ingredient (referencing Product ID) to an existing recipe",
)
def add_recipe_ingredient(
    payload: RecipeIngredientAdd,
    recipe_id: int = Path(..., gt=0),
):
    return recipe_service.add_ingredient(recipe_id, payload)


@router.delete(
    "/{recipe_id}/ingredients/{ingredient_id}",
    summary="Remove an ingredient from a recipe",
)
def remove_recipe_ingredient(
    recipe_id: int = Path(..., gt=0),
    ingredient_id: int = Path(..., gt=0),
):
    return recipe_service.remove_ingredient(recipe_id, ingredient_id)


@router.post(
    "/{recipe_id}/ingredients/{ingredient_id}/alternatives",
    status_code=status.HTTP_201_CREATED,
    summary="Add an alternative product mapping for a recipe ingredient",
)
def add_ingredient_alternative(
    payload: RecipeAlternativeCreate,
    recipe_id: int = Path(..., gt=0),
    ingredient_id: int = Path(..., gt=0),
):
    return recipe_service.add_alternative(recipe_id, ingredient_id, payload)


@router.patch(
    "/{recipe_id}/ingredients/{ingredient_id}/alternatives/{alternative_id}",
    summary="Approve or disapprove an ingredient alternative",
)
def update_ingredient_alternative(
    payload: RecipeAlternativeUpdate,
    recipe_id: int = Path(..., gt=0),
    ingredient_id: int = Path(..., gt=0),
    alternative_id: int = Path(..., gt=0),
):
    return recipe_service.update_alternative_approval(
        recipe_id, ingredient_id, alternative_id, payload
    )


@router.delete(
    "/{recipe_id}/ingredients/{ingredient_id}/alternatives/{alternative_id}",
    summary="Remove an alternative product mapping from a recipe ingredient",
)
def delete_ingredient_alternative(
    recipe_id: int = Path(..., gt=0),
    ingredient_id: int = Path(..., gt=0),
    alternative_id: int = Path(..., gt=0),
):
    return recipe_service.remove_alternative(recipe_id, ingredient_id, alternative_id)
