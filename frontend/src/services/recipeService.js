import { apiRequest, IS_API_CONNECTED } from './apiClient.js';

export const IS_RECIPE_API_CONNECTED = IS_API_CONNECTED;

function assertConnected() {
  if (!IS_API_CONNECTED) {
    throw new Error(
      'FastAPI backend URL is not configured (VITE_API_BASE_URL). Connect the backend to manage recipes and combos.',
    );
  }
}

export async function fetchRecipeDashboard(expiryWindowDays = 3) {
  assertConnected();
  return apiRequest(
    `/api/recipes/dashboard?expiry_window_days=${encodeURIComponent(expiryWindowDays)}`,
  );
}

export async function fetchSelectableProducts() {
  assertConnected();
  const data = await apiRequest('/api/products');
  if (Array.isArray(data)) return data;
  if (Array.isArray(data?.products)) return data.products;
  if (Array.isArray(data?.items)) return data.items;
  return [];
}

export async function optimizeRecipeCombos({
  expiryWindowDays = 3,
  includeAi = false,
  maxCombosPerRecipe = 3,
  cannibalizationRate = 0.25,
} = {}) {
  assertConnected();
  return apiRequest('/api/recipes/combos/optimize', {
    method: 'POST',
    body: JSON.stringify({
      expiry_window_days: Number(expiryWindowDays),
      include_ai: Boolean(includeAi),
      max_combos_per_recipe: Number(maxCombosPerRecipe),
      cannibalization_rate: Number(cannibalizationRate),
    }),
  });
}

export async function fetchRecipeCombos(statusFilter = '') {
  assertConnected();
  const suffix = statusFilter
    ? `?status=${encodeURIComponent(statusFilter)}`
    : '';
  return apiRequest(`/api/recipes/combos${suffix}`);
}

export async function updateRecipeCombo(comboId, payload) {
  assertConnected();
  return apiRequest(`/api/recipes/combos/${encodeURIComponent(comboId)}`, {
    method: 'PUT',
    body: JSON.stringify(payload),
  });
}

export async function updateRecipeComboStatus(comboId, payload) {
  assertConnected();
  return apiRequest(
    `/api/recipes/combos/${encodeURIComponent(comboId)}/status`,
    {
      method: 'PATCH',
      body: JSON.stringify(payload),
    },
  );
}

export async function fetchRecipes(expiryWindowDays = 3) {
  assertConnected();
  return apiRequest(
    `/api/recipes?expiry_window_days=${encodeURIComponent(expiryWindowDays)}`,
  );
}

export async function createRecipe(payload) {
  assertConnected();
  return apiRequest('/api/recipes', {
    method: 'POST',
    body: JSON.stringify(payload),
  });
}

export async function updateRecipe(recipeId, payload) {
  assertConnected();
  return apiRequest(`/api/recipes/${encodeURIComponent(recipeId)}`, {
    method: 'PUT',
    body: JSON.stringify(payload),
  });
}

export async function deleteRecipe(recipeId) {
  assertConnected();
  return apiRequest(`/api/recipes/${encodeURIComponent(recipeId)}`, {
    method: 'DELETE',
  });
}

export async function addRecipeIngredient(recipeId, payload) {
  assertConnected();
  return apiRequest(
    `/api/recipes/${encodeURIComponent(recipeId)}/ingredients`,
    {
      method: 'POST',
      body: JSON.stringify(payload),
    },
  );
}

export async function removeRecipeIngredient(recipeId, ingredientId) {
  assertConnected();
  return apiRequest(
    `/api/recipes/${encodeURIComponent(recipeId)}/ingredients/${encodeURIComponent(ingredientId)}`,
    { method: 'DELETE' },
  );
}

export async function addIngredientAlternative(recipeId, ingredientId, payload) {
  assertConnected();
  return apiRequest(
    `/api/recipes/${encodeURIComponent(recipeId)}/ingredients/${encodeURIComponent(ingredientId)}/alternatives`,
    {
      method: 'POST',
      body: JSON.stringify(payload),
    },
  );
}

export async function updateAlternativeApproval(
  recipeId,
  ingredientId,
  alternativeId,
  approved,
) {
  assertConnected();
  return apiRequest(
    `/api/recipes/${encodeURIComponent(recipeId)}/ingredients/${encodeURIComponent(ingredientId)}/alternatives/${encodeURIComponent(alternativeId)}`,
    {
      method: 'PATCH',
      body: JSON.stringify({ approved: Boolean(approved) }),
    },
  );
}

export async function removeIngredientAlternative(
  recipeId,
  ingredientId,
  alternativeId,
) {
  assertConnected();
  return apiRequest(
    `/api/recipes/${encodeURIComponent(recipeId)}/ingredients/${encodeURIComponent(ingredientId)}/alternatives/${encodeURIComponent(alternativeId)}`,
    { method: 'DELETE' },
  );
}
