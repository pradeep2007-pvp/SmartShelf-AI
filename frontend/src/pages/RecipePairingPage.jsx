import { useCallback, useEffect, useState } from 'react';
import {
  AlertTriangle,
  BookOpen,
  CalendarClock,
  Check,
  ChefHat,
  Edit3,
  Eye,
  GitMerge,
  Loader2,
  Play,
  Plus,
  RefreshCw,
  ShieldAlert,
  Sparkles,
  Trash2,
  TrendingUp,
  X,
} from 'lucide-react';
import Badge from '../components/common/Badge';
import Card from '../components/common/Card';
import ConfirmDialog from '../components/common/ConfirmDialog';
import Modal from '../components/common/Modal';
import StatCard from '../components/common/StatCard';
import {
  IS_RECIPE_API_CONNECTED,
  addIngredientAlternative,
  addRecipeIngredient,
  createRecipe,
  deleteRecipe,
  fetchRecipeDashboard,
  fetchSelectableProducts,
  optimizeRecipeCombos,
  removeIngredientAlternative,
  removeRecipeIngredient,
  updateAlternativeApproval,
  updateRecipe,
  updateRecipeCombo,
  updateRecipeComboStatus,
} from '../services/recipeService.js';

const EXPIRY_WINDOWS = [1, 2, 3, 7];

function formatMoney(value) {
  const num = Number(value || 0);
  return new Intl.NumberFormat('en-IN', {
    style: 'currency',
    currency: 'INR',
    maximumFractionDigits: 2,
  }).format(Number.isFinite(num) ? num : 0);
}

function statusBadgeVariant(status) {
  switch (status) {
    case 'Active':
      return 'success';
    case 'Approved':
      return 'info';
    case 'Pending Approval':
      return 'warning';
    case 'Rejected':
    case 'Expired':
      return 'danger';
    default:
      return 'orange';
  }
}

function confidenceBadgeVariant(confidence) {
  if (confidence === 'high') return 'success';
  if (confidence === 'medium') return 'warning';
  return 'danger';
}

export default function RecipePairingPage() {
  const [expiryWindow, setExpiryWindow] = useState(3);
  const [includeAi, setIncludeAi] = useState(false);
  const [activeTab, setActiveTab] = useState('combos');
  const [dashboard, setDashboard] = useState(null);
  const [products, setProducts] = useState([]);
  const [isLoading, setIsLoading] = useState(true);
  const [isOptimizing, setIsOptimizing] = useState(false);
  const [busyComboId, setBusyComboId] = useState(null);
  const [errorMessage, setErrorMessage] = useState('');
  const [noticeMessage, setNoticeMessage] = useState('');

  // Combo Detail / Edit modals
  const [selectedCombo, setSelectedCombo] = useState(null);
  const [editingCombo, setEditingCombo] = useState(null);
  const [editComboForm, setEditComboForm] = useState({
    combo_name: '',
    suggested_price: '',
    recommendation_reason: '',
  });
  const [isSavingComboEdit, setIsSavingComboEdit] = useState(false);

  // Recipe CRUD modal state
  const [isRecipeModalOpen, setIsRecipeModalOpen] = useState(false);
  const [editingRecipe, setEditingRecipe] = useState(null);
  const [recipeForm, setRecipeForm] = useState({
    name: '',
    description: '',
    preparation_instructions: '',
    ingredients: [{ product_id: '', required_quantity: '1', unit: 'units', is_optional: false }],
  });
  const [isSavingRecipe, setIsSavingRecipe] = useState(false);

  // Ingredient add / Alternative add state
  const [ingredientModalRecipe, setIngredientModalRecipe] = useState(null);
  const [newIngredientForm, setNewIngredientForm] = useState({
    product_id: '',
    required_quantity: '1',
    unit: 'units',
    is_optional: false,
  });
  const [altTarget, setAltTarget] = useState(null);
  const [altProductId, setAltProductId] = useState('');
  const [altApproved, setAltApproved] = useState(true);

  // Delete confirmation
  const [deleteTargetRecipe, setDeleteTargetRecipe] = useState(null);
  const [isDeletingRecipe, setIsDeletingRecipe] = useState(false);

  const loadData = useCallback(async (windowDays = expiryWindow) => {
    if (!IS_RECIPE_API_CONNECTED) {
      setErrorMessage(
        'Backend API URL is not configured. Connect FastAPI + Turso/SQLite to use Expiry-Based Recipe Combo Optimization.',
      );
      setIsLoading(false);
      return;
    }

    setIsLoading(true);
    setErrorMessage('');
    try {
      const [dashData, productList] = await Promise.all([
        fetchRecipeDashboard(windowDays),
        fetchSelectableProducts(),
      ]);
      setDashboard(dashData);
      setProducts(Array.isArray(productList) ? productList : []);
    } catch (err) {
      setErrorMessage(err.message || 'Failed to load recipe pairing dashboard.');
    } finally {
      setIsLoading(false);
    }
  }, [expiryWindow]);

  useEffect(() => {
    let active = true;
    async function syncInitialDashboard() {
      if (!IS_RECIPE_API_CONNECTED) {
        if (active) {
          setErrorMessage(
            'Backend API URL is not configured. Connect FastAPI + Turso/SQLite to use Expiry-Based Recipe Combo Optimization.',
          );
          setIsLoading(false);
        }
        return;
      }
      try {
        const [dashData, productList] = await Promise.all([
          fetchRecipeDashboard(expiryWindow),
          fetchSelectableProducts(),
        ]);
        if (!active) return;
        setDashboard(dashData);
        setProducts(Array.isArray(productList) ? productList : []);
        setErrorMessage('');
      } catch (err) {
        if (active) {
          setErrorMessage(err.message || 'Failed to load recipe pairing dashboard.');
        }
      } finally {
        if (active) setIsLoading(false);
      }
    }
    syncInitialDashboard();
    return () => {
      active = false;
    };
  }, [expiryWindow]);

  async function handleOptimize() {
    setIsOptimizing(true);
    setErrorMessage('');
    setNoticeMessage('');
    try {
      const result = await optimizeRecipeCombos({
        expiryWindowDays: expiryWindow,
        includeAi,
      });
      setNoticeMessage(
        `Generated ${result.generated_combos_count} expiry-based recipe combo(s) across ${result.expiry_risk_products_count} expiring product(s).`,
      );
      await loadData(expiryWindow);
    } catch (err) {
      setErrorMessage(err.message || 'Failed to run recipe combo optimization.');
    } finally {
      setIsOptimizing(false);
    }
  }

  async function handleComboStatusChange(comboId, statusValue) {
    setBusyComboId(comboId);
    setErrorMessage('');
    setNoticeMessage('');
    try {
      const updated = await updateRecipeComboStatus(comboId, {
        status: statusValue,
      });
      setNoticeMessage(`Combo "${updated.combo_name}" marked as ${updated.status}.`);
      await loadData(expiryWindow);
      if (selectedCombo?.id === comboId) {
        setSelectedCombo(updated);
      }
    } catch (err) {
      setErrorMessage(err.message || `Could not update combo status to ${statusValue}.`);
    } finally {
      setBusyComboId(null);
    }
  }

  function openEditComboModal(combo) {
    setEditingCombo(combo);
    setEditComboForm({
      combo_name: combo.combo_name || '',
      suggested_price: String(combo.suggested_price ?? ''),
      recommendation_reason: combo.recommendation_reason || '',
    });
  }

  async function handleSaveComboEdit(event) {
    event.preventDefault();
    if (!editingCombo) return;
    setIsSavingComboEdit(true);
    setErrorMessage('');
    try {
      await updateRecipeCombo(editingCombo.id, {
        combo_name: editComboForm.combo_name.trim(),
        suggested_price: Number(editComboForm.suggested_price),
        recommendation_reason: editComboForm.recommendation_reason.trim(),
      });
      setEditingCombo(null);
      setNoticeMessage('Recipe combo offer updated and Scenario A/B metrics recalculated.');
      await loadData(expiryWindow);
    } catch (err) {
      setErrorMessage(err.message || 'Failed to update recipe combo.');
    } finally {
      setIsSavingComboEdit(false);
    }
  }

  function openNewRecipeModal() {
    setEditingRecipe(null);
    const defaultPid = products[0]?.id ? String(products[0].id) : '';
    setRecipeForm({
      name: '',
      description: '',
      preparation_instructions: '',
      ingredients: [
        { product_id: defaultPid, required_quantity: '1', unit: 'units', is_optional: false },
      ],
    });
    setIsRecipeModalOpen(true);
  }

  function openEditRecipeModal(recipe) {
    setEditingRecipe(recipe);
    setRecipeForm({
      name: recipe.name || '',
      description: recipe.description || '',
      preparation_instructions: recipe.preparation_instructions || '',
      ingredients: [],
    });
    setIsRecipeModalOpen(true);
  }

  function addFormIngredientRow() {
    const defaultPid = products[0]?.id ? String(products[0].id) : '';
    setRecipeForm((prev) => ({
      ...prev,
      ingredients: [
        ...prev.ingredients,
        { product_id: defaultPid, required_quantity: '1', unit: 'units', is_optional: false },
      ],
    }));
  }

  function removeFormIngredientRow(index) {
    setRecipeForm((prev) => ({
      ...prev,
      ingredients: prev.ingredients.filter((_, idx) => idx !== index),
    }));
  }

  async function handleSaveRecipe(event) {
    event.preventDefault();
    setIsSavingRecipe(true);
    setErrorMessage('');
    try {
      if (editingRecipe) {
        await updateRecipe(editingRecipe.id, {
          name: recipeForm.name.trim(),
          description: recipeForm.description.trim(),
          preparation_instructions: recipeForm.preparation_instructions.trim(),
        });
        setNoticeMessage(`Recipe "${recipeForm.name.trim()}" updated.`);
      } else {
        const cleanIngredients = recipeForm.ingredients
          .filter((row) => row.product_id && Number(row.required_quantity) > 0)
          .map((row) => ({
            product_id: Number(row.product_id),
            required_quantity: Number(row.required_quantity),
            unit: (row.unit || 'units').trim(),
            is_optional: Boolean(row.is_optional),
          }));

        await createRecipe({
          name: recipeForm.name.trim(),
          description: recipeForm.description.trim(),
          preparation_instructions: recipeForm.preparation_instructions.trim(),
          ingredients: cleanIngredients,
        });
        setNoticeMessage(`Recipe "${recipeForm.name.trim()}" saved to database.`);
      }
      setIsRecipeModalOpen(false);
      await loadData(expiryWindow);
    } catch (err) {
      setErrorMessage(err.message || 'Failed to save recipe.');
    } finally {
      setIsSavingRecipe(false);
    }
  }

  async function handleDeleteRecipeConfirm() {
    if (!deleteTargetRecipe) return;
    setIsDeletingRecipe(true);
    setErrorMessage('');
    try {
      await deleteRecipe(deleteTargetRecipe.id);
      setNoticeMessage(`Deleted recipe "${deleteTargetRecipe.name}".`);
      setDeleteTargetRecipe(null);
      await loadData(expiryWindow);
    } catch (err) {
      setErrorMessage(err.message || 'Failed to delete recipe.');
    } finally {
      setIsDeletingRecipe(false);
    }
  }

  async function handleAddIngredientSubmit(event) {
    event.preventDefault();
    if (!ingredientModalRecipe) return;
    setErrorMessage('');
    try {
      await addRecipeIngredient(ingredientModalRecipe.id, {
        product_id: Number(newIngredientForm.product_id),
        required_quantity: Number(newIngredientForm.required_quantity),
        unit: newIngredientForm.unit.trim() || 'units',
        is_optional: Boolean(newIngredientForm.is_optional),
      });
      setIngredientModalRecipe(null);
      setNoticeMessage('Ingredient added to recipe.');
      await loadData(expiryWindow);
    } catch (err) {
      setErrorMessage(err.message || 'Failed to add ingredient.');
    }
  }

  async function handleRemoveIngredient(recipeId, ingredientId) {
    setErrorMessage('');
    try {
      await removeRecipeIngredient(recipeId, ingredientId);
      setNoticeMessage('Ingredient removed from recipe.');
      await loadData(expiryWindow);
    } catch (err) {
      setErrorMessage(err.message || 'Failed to remove ingredient.');
    }
  }

  async function handleAddAlternativeSubmit(event) {
    event.preventDefault();
    if (!altTarget || !altProductId) return;
    setErrorMessage('');
    try {
      await addIngredientAlternative(altTarget.recipeId, altTarget.ingredientId, {
        alternative_product_id: Number(altProductId),
        approved: Boolean(altApproved),
      });
      setAltTarget(null);
      setAltProductId('');
      setNoticeMessage('Alternative ingredient added.');
      await loadData(expiryWindow);
    } catch (err) {
      setErrorMessage(err.message || 'Failed to add alternative ingredient.');
    }
  }

  async function handleToggleAlternative(recipeId, ingredientId, alt) {
    setErrorMessage('');
    try {
      await updateAlternativeApproval(recipeId, ingredientId, alt.id, !alt.approved);
      await loadData(expiryWindow);
    } catch (err) {
      setErrorMessage(err.message || 'Failed to update alternative approval.');
    }
  }

  async function handleRemoveAlternative(recipeId, ingredientId, altId) {
    setErrorMessage('');
    try {
      await removeIngredientAlternative(recipeId, ingredientId, altId);
      await loadData(expiryWindow);
    } catch (err) {
      setErrorMessage(err.message || 'Failed to remove alternative.');
    }
  }

  const summary = dashboard?.summary || {
    expiry_risk_products_count: 0,
    potential_recipe_combos_count: 0,
    recommended_combos_count: 0,
    estimated_expiry_loss_avoided: 0,
    total_recipes_count: 0,
  };
  const combos = dashboard?.combos || [];
  const recipes = dashboard?.recipes || [];
  const expiryRiskProducts = dashboard?.expiry_risk_products || [];
  const warnings = dashboard?.warnings || [];

  return (
    <div className="space-y-6">
      {/* Header & Controls */}
      <div className="flex flex-col gap-4 rounded-2xl border border-slate-200 bg-white p-6 shadow-xs lg:flex-row lg:items-center lg:justify-between">
        <div>
          <div className="flex items-center gap-2 text-xs font-semibold uppercase tracking-wider text-emerald-700">
            <ChefHat className="h-4 w-4" aria-hidden="true" />
            <span>Expiry-Based Recipe Combo Optimization</span>
          </div>
          <h1 className="mt-1 text-2xl font-bold tracking-tight text-slate-900">
            Recipe Pairing &amp; Expiry Combo Engine
          </h1>
          <p className="mt-1 text-sm text-slate-500">
            Pairs near-expiry batches with stored culinary recipes, evaluates Scenario A vs Scenario B profits with cannibalization control, and blocks expired stock. Separate from Market Basket Analysis.
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2.5">
          <div className="inline-flex items-center rounded-lg border border-slate-200 bg-slate-50 p-1">
            <span className="px-2 text-xs font-semibold text-slate-500">
              Window:
            </span>
            {EXPIRY_WINDOWS.map((days) => (
              <button
                key={days}
                type="button"
                onClick={() => {
                  setIsLoading(true);
                  setExpiryWindow(days);
                }}
                className={`rounded-md px-2.5 py-1 text-xs font-semibold transition-colors ${
                  expiryWindow === days
                    ? 'bg-emerald-600 text-white shadow-xs'
                    : 'text-slate-600 hover:bg-white'
                }`}
              >
                {days}d
              </button>
            ))}
          </div>

          <label className="inline-flex cursor-pointer items-center gap-1.5 rounded-lg border border-slate-200 bg-white px-3 py-2 text-xs font-medium text-slate-700">
            <input
              type="checkbox"
              checked={includeAi}
              onChange={(e) => setIncludeAi(e.target.checked)}
              className="rounded border-slate-300 text-emerald-600 focus:ring-emerald-500"
            />
            <Sparkles className="h-3.5 w-3.5 text-amber-500" aria-hidden="true" />
            <span>AI Rationale</span>
          </label>

          <button
            type="button"
            onClick={openNewRecipeModal}
            className="inline-flex items-center gap-1.5 rounded-lg border border-slate-300 bg-white px-3.5 py-2 text-xs font-semibold text-slate-700 hover:bg-slate-50"
          >
            <Plus className="h-4 w-4" aria-hidden="true" />
            <span>New Recipe</span>
          </button>

          <button
            type="button"
            onClick={handleOptimize}
            disabled={isOptimizing || !IS_RECIPE_API_CONNECTED}
            className="inline-flex items-center gap-1.5 rounded-lg bg-emerald-600 px-4 py-2 text-xs font-semibold text-white shadow-xs hover:bg-emerald-700 disabled:opacity-60"
          >
            {isOptimizing ? (
              <Loader2 className="h-4 w-4 animate-spin" aria-hidden="true" />
            ) : (
              <RefreshCw className="h-4 w-4" aria-hidden="true" />
            )}
            <span>{isOptimizing ? 'Optimizing...' : 'Optimize Combos'}</span>
          </button>
        </div>
      </div>

      {errorMessage && (
        <div className="flex items-start gap-2.5 rounded-xl border border-rose-200 bg-rose-50 px-4 py-3 text-sm text-rose-800">
          <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0" aria-hidden="true" />
          <span className="flex-1">{errorMessage}</span>
          <button
            type="button"
            onClick={() => setErrorMessage('')}
            className="text-rose-500 hover:text-rose-800"
            aria-label="Dismiss error"
          >
            <X className="h-4 w-4" />
          </button>
        </div>
      )}

      {noticeMessage && (
        <div className="flex items-start gap-2.5 rounded-xl border border-emerald-200 bg-emerald-50 px-4 py-3 text-sm text-emerald-800">
          <Check className="mt-0.5 h-4 w-4 shrink-0" aria-hidden="true" />
          <span className="flex-1">{noticeMessage}</span>
          <button
            type="button"
            onClick={() => setNoticeMessage('')}
            className="text-emerald-600 hover:text-emerald-900"
            aria-label="Dismiss notice"
          >
            <X className="h-4 w-4" />
          </button>
        </div>
      )}

      {/* 4 Required KPI Cards */}
      <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 xl:grid-cols-4">
        <StatCard
          label="Expiry-Risk Products"
          value={summary.expiry_risk_products_count}
          helper={`Non-expired stock expiring in <= ${expiryWindow} day(s)`}
          icon={CalendarClock}
          tone="orange"
        />
        <StatCard
          label="Potential Recipe Combos"
          value={summary.potential_recipe_combos_count}
          helper={`Feasible from ${summary.total_recipes_count} stored recipe(s)`}
          icon={GitMerge}
          tone="indigo"
        />
        <StatCard
          label="Recommended Combos"
          value={summary.recommended_combos_count}
          helper="Open recommended, approved, or active offers"
          icon={ChefHat}
          tone="emerald"
        />
        <StatCard
          label="Est. Expiry Loss Avoided"
          value={formatMoney(summary.estimated_expiry_loss_avoided)}
          helper="Calculated savings vs baseline spoilage"
          icon={TrendingUp}
          tone="green"
        />
      </div>

      {/* Section Tabs */}
      <div className="flex items-center gap-2 border-b border-slate-200">
        <button
          type="button"
          onClick={() => setActiveTab('combos')}
          className={`border-b-2 px-4 py-2.5 text-sm font-semibold transition-colors ${
            activeTab === 'combos'
              ? 'border-emerald-600 text-emerald-700'
              : 'border-transparent text-slate-500 hover:text-slate-800'
          }`}
        >
          Optimized Combo Offers ({combos.length})
        </button>
        <button
          type="button"
          onClick={() => setActiveTab('recipes')}
          className={`border-b-2 px-4 py-2.5 text-sm font-semibold transition-colors ${
            activeTab === 'recipes'
              ? 'border-emerald-600 text-emerald-700'
              : 'border-transparent text-slate-500 hover:text-slate-800'
          }`}
        >
          Recipe Database ({recipes.length})
        </button>
      </div>

      {isLoading ? (
        <div className="flex items-center justify-center rounded-xl border border-slate-200 bg-white py-16">
          <Loader2 className="h-6 w-6 animate-spin text-emerald-600" aria-hidden="true" />
          <span className="ml-2 text-sm font-medium text-slate-600">
            Loading inventory batches and recipes...
          </span>
        </div>
      ) : activeTab === 'combos' ? (
        <div className="space-y-6">
          {/* Expiry Risk Strip */}
          <Card
            title={`Near-Expiry Ingredients (<= ${expiryWindow} days)`}
            subtitle="Only non-expired FEFO batches qualify. Expired stock is excluded automatically."
          >
            {expiryRiskProducts.length === 0 ? (
              <p className="text-sm text-slate-500">
                No non-expired inventory is currently within the {expiryWindow}-day expiry window.
              </p>
            ) : (
              <div className="grid grid-cols-1 gap-3 md:grid-cols-2 lg:grid-cols-3">
                {expiryRiskProducts.map((prod) => (
                  <div
                    key={prod.product_id}
                    className="rounded-lg border border-orange-200 bg-orange-50/40 p-3.5"
                  >
                    <div className="flex items-start justify-between gap-2">
                      <div>
                        <p className="text-sm font-semibold text-slate-900">
                          {prod.name}
                        </p>
                        <p className="text-xs text-slate-500">
                          SKU: {prod.sku} · At-risk: {prod.at_risk_quantity} {prod.unit}
                        </p>
                      </div>
                      <Badge variant="orange" dot>
                        {prod.nearest_remaining_days === 0
                          ? 'Expires Today'
                          : `${prod.nearest_remaining_days}d left`}
                      </Badge>
                    </div>
                    <div className="mt-2.5 flex items-center justify-between text-xs text-slate-600">
                      <span>Est. Unsold: {prod.estimated_unsold_quantity}</span>
                      <span className="font-semibold text-rose-700">
                        Risk Loss: {formatMoney(prod.potential_expiry_loss)}
                      </span>
                    </div>
                  </div>
                ))}
              </div>
            )}
          </Card>

          {warnings.length > 0 && (
            <div className="rounded-xl border border-amber-200 bg-amber-50/70 p-4">
              <div className="flex items-center gap-2 text-xs font-semibold uppercase tracking-wider text-amber-800">
                <ShieldAlert className="h-4 w-4" aria-hidden="true" />
                <span>Recipe Stock Constraints ({warnings.length})</span>
              </div>
              <ul className="mt-2 list-disc space-y-1 pl-5 text-xs text-amber-900">
                {warnings.map((w) => (
                  <li key={w.recipe_id}>
                    <strong>{w.recipe_name}:</strong> {w.reason}
                  </li>
                ))}
              </ul>
            </div>
          )}

          {/* Combo Cards */}
          {combos.length === 0 ? (
            <Card>
              <div className="py-10 text-center">
                <ChefHat className="mx-auto h-10 w-10 text-slate-300" aria-hidden="true" />
                <h3 className="mt-3 text-base font-semibold text-slate-800">
                  No recipe combos generated yet
                </h3>
                <p className="mx-auto mt-1 max-w-md text-sm text-slate-500">
                  Ensure you have stored recipes in the Recipe Database referencing products with near-expiry stock, then click <strong>Optimize Combos</strong>.
                </p>
              </div>
            </Card>
          ) : (
            <div className="grid grid-cols-1 gap-5 xl:grid-cols-2">
              {combos.map((combo) => {
                const isBusy = busyComboId === combo.id;
                const canApprove =
                  combo.status === 'Recommended' ||
                  combo.status === 'Pending Approval' ||
                  combo.status === 'Rejected';
                const canActivate = combo.status === 'Approved';
                const canReject =
                  combo.status !== 'Rejected' && combo.status !== 'Expired';
                const canEdit = combo.status !== 'Expired';

                return (
                  <article
                    key={combo.id}
                    className="flex flex-col justify-between rounded-xl border border-slate-200 bg-white p-5 shadow-xs"
                  >
                    <div>
                      {/* Card Header */}
                      <div className="flex flex-wrap items-start justify-between gap-2 border-b border-slate-100 pb-3">
                        <div>
                          <div className="flex flex-wrap items-center gap-2">
                            <h3 className="text-base font-bold text-slate-900">
                              {combo.combo_name}
                            </h3>
                            <Badge variant={statusBadgeVariant(combo.status)} dot>
                              {combo.status}
                            </Badge>
                          </div>
                          <p className="mt-0.5 text-xs text-slate-500">
                            Recipe: <span className="font-medium text-slate-700">{combo.recipe_name}</span>
                          </p>
                        </div>

                        <Badge variant={confidenceBadgeVariant(combo.confidence_level)}>
                          {combo.confidence_level === 'low'
                            ? 'Low Confidence (Sparse Sales)'
                            : `${combo.confidence_level} confidence`}
                        </Badge>
                      </div>

                      {/* Ingredients & Expiry Badges */}
                      <div className="mt-3 space-y-1.5">
                        {combo.items.map((item) => (
                          <div
                            key={item.id}
                            className={`flex flex-wrap items-center justify-between gap-2 rounded-lg px-3 py-2 text-xs ${
                              item.is_at_risk
                                ? 'border border-orange-200 bg-orange-50/50'
                                : 'bg-slate-50'
                            }`}
                          >
                            <div className="flex items-center gap-2">
                              <span className="font-semibold text-slate-800">
                                {item.quantity} {item.unit} × {item.product_name}
                              </span>
                              {item.is_at_risk && (
                                <Badge variant="orange">
                                  Expiring ({item.remaining_days}d)
                                </Badge>
                              )}
                            </div>
                            <span className="text-slate-500">
                              Batch {item.batch_number || 'N/A'} · Price {formatMoney(item.selling_price)}
                            </span>
                          </div>
                        ))}
                      </div>

                      {/* Pricing & Scenario A vs B */}
                      <div className="mt-4 grid grid-cols-2 gap-2.5 sm:grid-cols-4">
                        <div className="rounded-lg bg-slate-50 p-2.5">
                          <p className="text-[11px] font-medium text-slate-500">Normal Price</p>
                          <p className="text-sm font-semibold text-slate-700 line-through">
                            {formatMoney(combo.normal_price)}
                          </p>
                        </div>
                        <div className="rounded-lg bg-emerald-50 p-2.5">
                          <p className="text-[11px] font-medium text-emerald-700">
                            Suggested ({combo.discount_percentage}% off)
                          </p>
                          <p className="text-sm font-bold text-emerald-800">
                            {formatMoney(combo.suggested_price)}
                          </p>
                        </div>
                        <div className="rounded-lg bg-slate-50 p-2.5">
                          <p className="text-[11px] font-medium text-slate-500">
                            Cost / Unit Profit
                          </p>
                          <p className="text-sm font-semibold text-slate-800">
                            {formatMoney(combo.total_cost)} / {formatMoney(combo.combo_profit)}
                          </p>
                        </div>
                        <div className="rounded-lg bg-indigo-50 p-2.5">
                          <p className="text-[11px] font-medium text-indigo-700">
                            Loss Avoided ({combo.expected_combo_demand} combos)
                          </p>
                          <p className="text-sm font-bold text-indigo-800">
                            {formatMoney(combo.expected_loss_avoided)}
                          </p>
                        </div>
                      </div>

                      <div className="mt-3 flex flex-wrap items-center justify-between gap-2 rounded-lg border border-slate-200 bg-slate-50/70 px-3 py-2 text-xs">
                        <span>
                          <strong>Scenario A (Baseline):</strong> {formatMoney(combo.baseline_outcome)}
                        </span>
                        <span>
                          <strong>Scenario B (Combo):</strong> {formatMoney(combo.combo_outcome)}
                        </span>
                        <span className="font-bold text-emerald-700">
                          Net Benefit: +{formatMoney(combo.incremental_benefit)}
                        </span>
                      </div>

                      <p className="mt-3 text-xs leading-relaxed text-slate-600">
                        {combo.ai_explanation || combo.recommendation_reason}
                      </p>
                    </div>

                    {/* Action Bar */}
                    <div className="mt-4 flex flex-wrap items-center gap-2 border-t border-slate-100 pt-3">
                      <button
                        type="button"
                        onClick={() => setSelectedCombo(combo)}
                        className="inline-flex items-center gap-1 rounded-lg border border-slate-300 bg-white px-2.5 py-1.5 text-xs font-semibold text-slate-700 hover:bg-slate-50"
                      >
                        <Eye className="h-3.5 w-3.5" aria-hidden="true" />
                        <span>View Details</span>
                      </button>

                      {canEdit && (
                        <button
                          type="button"
                          onClick={() => openEditComboModal(combo)}
                          className="inline-flex items-center gap-1 rounded-lg border border-slate-300 bg-white px-2.5 py-1.5 text-xs font-semibold text-slate-700 hover:bg-slate-50"
                        >
                          <Edit3 className="h-3.5 w-3.5" aria-hidden="true" />
                          <span>Edit</span>
                        </button>
                      )}

                      {canApprove && (
                        <button
                          type="button"
                          disabled={isBusy}
                          onClick={() => handleComboStatusChange(combo.id, 'Approved')}
                          className="inline-flex items-center gap-1 rounded-lg bg-sky-600 px-2.5 py-1.5 text-xs font-semibold text-white hover:bg-sky-700 disabled:opacity-60"
                        >
                          <Check className="h-3.5 w-3.5" aria-hidden="true" />
                          <span>Approve</span>
                        </button>
                      )}

                      {canActivate && (
                        <button
                          type="button"
                          disabled={isBusy}
                          onClick={() => handleComboStatusChange(combo.id, 'Active')}
                          className="inline-flex items-center gap-1 rounded-lg bg-emerald-600 px-2.5 py-1.5 text-xs font-semibold text-white hover:bg-emerald-700 disabled:opacity-60"
                        >
                          <Play className="h-3.5 w-3.5" aria-hidden="true" />
                          <span>Activate Offer</span>
                        </button>
                      )}

                      {canReject && (
                        <button
                          type="button"
                          disabled={isBusy}
                          onClick={() => handleComboStatusChange(combo.id, 'Rejected')}
                          className="inline-flex items-center gap-1 rounded-lg border border-rose-200 bg-rose-50 px-2.5 py-1.5 text-xs font-semibold text-rose-700 hover:bg-rose-100 disabled:opacity-60"
                        >
                          <X className="h-3.5 w-3.5" aria-hidden="true" />
                          <span>Reject</span>
                        </button>
                      )}
                    </div>
                  </article>
                );
              })}
            </div>
          )}
        </div>
      ) : (
        /* Recipe Database Tab */
        <div className="space-y-4">
          {recipes.length === 0 ? (
            <Card>
              <div className="py-10 text-center">
                <BookOpen className="mx-auto h-10 w-10 text-slate-300" aria-hidden="true" />
                <h3 className="mt-3 text-base font-semibold text-slate-800">
                  No recipes stored in database yet
                </h3>
                <p className="mx-auto mt-1 max-w-md text-sm text-slate-500">
                  Create recipes referencing real inventory Products and optional approved ingredient substitutes so the optimization engine can pair expiring stock.
                </p>
                <button
                  type="button"
                  onClick={openNewRecipeModal}
                  className="mt-4 inline-flex items-center gap-1.5 rounded-lg bg-emerald-600 px-4 py-2 text-xs font-semibold text-white hover:bg-emerald-700"
                >
                  <Plus className="h-4 w-4" aria-hidden="true" />
                  <span>Create First Recipe</span>
                </button>
              </div>
            </Card>
          ) : (
            <div className="grid grid-cols-1 gap-5 lg:grid-cols-2">
              {recipes.map((recipe) => (
                <Card
                  key={recipe.id}
                  title={recipe.name}
                  subtitle={recipe.description || 'Database-backed culinary recipe'}
                  action={
                    <div className="flex items-center gap-1.5">
                      <Badge variant={recipe.all_required_available ? 'success' : 'warning'}>
                        {recipe.all_required_available ? 'Ingredients Ready' : 'Stock Shortfall'}
                      </Badge>
                      <button
                        type="button"
                        onClick={() => openEditRecipeModal(recipe)}
                        aria-label={`Edit ${recipe.name}`}
                        className="rounded-lg border border-slate-200 p-1.5 text-slate-600 hover:bg-slate-50"
                      >
                        <Edit3 className="h-3.5 w-3.5" />
                      </button>
                      <button
                        type="button"
                        onClick={() => setDeleteTargetRecipe(recipe)}
                        aria-label={`Delete ${recipe.name}`}
                        className="rounded-lg border border-rose-200 p-1.5 text-rose-600 hover:bg-rose-50"
                      >
                        <Trash2 className="h-3.5 w-3.5" />
                      </button>
                    </div>
                  }
                >
                  {recipe.preparation_instructions && (
                    <p className="mb-3 rounded-lg bg-slate-50 px-3 py-2 text-xs text-slate-600">
                      <strong>Prep:</strong> {recipe.preparation_instructions}
                    </p>
                  )}

                  <div className="space-y-2.5">
                    {recipe.ingredients.map((ing) => (
                      <div
                        key={ing.id}
                        className="rounded-lg border border-slate-200 p-3 text-xs"
                      >
                        <div className="flex flex-wrap items-center justify-between gap-2">
                          <div className="flex flex-wrap items-center gap-2">
                            <span className="font-semibold text-slate-800">
                              {ing.required_quantity} {ing.unit} × {ing.product_name}
                            </span>
                            {ing.is_optional && <Badge variant="neutral">Optional</Badge>}
                            <Badge variant={ing.is_available ? 'success' : 'danger'}>
                              Stock: {ing.sellable_stock}
                            </Badge>
                            {ing.at_risk_quantity > 0 && (
                              <Badge variant="orange">
                                Risk: {ing.at_risk_quantity} ({ing.nearest_remaining_days}d)
                              </Badge>
                            )}
                          </div>

                          <div className="flex items-center gap-1.5">
                            <button
                              type="button"
                              onClick={() => {
                                setAltTarget({ recipeId: recipe.id, ingredientId: ing.id });
                                const fallbackAlt = products.find(
                                  (p) => Number(p.id) !== Number(ing.product_id),
                                );
                                setAltProductId(fallbackAlt ? String(fallbackAlt.id) : '');
                                setAltApproved(true);
                              }}
                              className="rounded border border-slate-200 px-2 py-1 text-[11px] font-medium text-slate-600 hover:bg-slate-50"
                            >
                              + Alternative
                            </button>
                            <button
                              type="button"
                              onClick={() => handleRemoveIngredient(recipe.id, ing.id)}
                              className="rounded border border-rose-200 px-2 py-1 text-[11px] font-medium text-rose-600 hover:bg-rose-50"
                            >
                              Remove
                            </button>
                          </div>
                        </div>

                        {ing.alternatives.length > 0 && (
                          <div className="mt-2 space-y-1 border-t border-slate-100 pt-2">
                            {ing.alternatives.map((alt) => (
                              <div
                                key={alt.id}
                                className="flex flex-wrap items-center justify-between gap-2 pl-2 text-[11px] text-slate-600"
                              >
                                <span>
                                  Alt: <strong>{alt.product_name}</strong> (Stock: {alt.sellable_stock})
                                </span>
                                <div className="flex items-center gap-1.5">
                                  <button
                                    type="button"
                                    onClick={() =>
                                      handleToggleAlternative(recipe.id, ing.id, alt)
                                    }
                                    className={`rounded-full px-2 py-0.5 font-semibold ${
                                      alt.approved
                                        ? 'bg-emerald-100 text-emerald-700'
                                        : 'bg-slate-200 text-slate-600'
                                    }`}
                                  >
                                    {alt.approved ? 'Approved' : 'Unapproved'}
                                  </button>
                                  <button
                                    type="button"
                                    onClick={() =>
                                      handleRemoveAlternative(recipe.id, ing.id, alt.id)
                                    }
                                    className="text-rose-500 hover:text-rose-700"
                                    aria-label="Remove alternative"
                                  >
                                    <X className="h-3.5 w-3.5" />
                                  </button>
                                </div>
                              </div>
                            ))}
                          </div>
                        )}
                      </div>
                    ))}
                  </div>

                  <div className="mt-3">
                    <button
                      type="button"
                      onClick={() => {
                        setIngredientModalRecipe(recipe);
                        setNewIngredientForm({
                          product_id: products[0]?.id ? String(products[0].id) : '',
                          required_quantity: '1',
                          unit: 'units',
                          is_optional: false,
                        });
                      }}
                      className="inline-flex items-center gap-1 rounded-lg border border-dashed border-slate-300 px-3 py-1.5 text-xs font-semibold text-slate-700 hover:bg-slate-50"
                    >
                      <Plus className="h-3.5 w-3.5" aria-hidden="true" />
                      <span>Add Ingredient</span>
                    </button>
                  </div>
                </Card>
              ))}
            </div>
          )}
        </div>
      )}

      {/* Combo Detail Modal */}
      <Modal
        isOpen={Boolean(selectedCombo)}
        onClose={() => setSelectedCombo(null)}
        title={selectedCombo?.combo_name || 'Combo Details'}
        subtitle={
          selectedCombo ? `Recipe: ${selectedCombo.recipe_name} · Status: ${selectedCombo.status}` : ''
        }
        maxWidthClass="max-w-2xl"
      >
        {selectedCombo && (
          <div className="space-y-4 text-sm">
            <div className="grid grid-cols-2 gap-3 rounded-xl bg-slate-50 p-4 sm:grid-cols-3">
              <div>
                <p className="text-xs text-slate-500">Total Cost</p>
                <p className="font-semibold text-slate-900">{formatMoney(selectedCombo.total_cost)}</p>
              </div>
              <div>
                <p className="text-xs text-slate-500">Normal / Suggested Price</p>
                <p className="font-semibold text-emerald-700">
                  {formatMoney(selectedCombo.normal_price)} -&gt; {formatMoney(selectedCombo.suggested_price)}
                </p>
              </div>
              <div>
                <p className="text-xs text-slate-500">Discount / Unit Profit</p>
                <p className="font-semibold text-slate-900">
                  {selectedCombo.discount_percentage}% / {formatMoney(selectedCombo.combo_profit)}
                </p>
              </div>
              <div>
                <p className="text-xs text-slate-500">Scenario A (Baseline)</p>
                <p className="font-semibold text-slate-800">{formatMoney(selectedCombo.baseline_outcome)}</p>
              </div>
              <div>
                <p className="text-xs text-slate-500">Scenario B (Combo)</p>
                <p className="font-semibold text-emerald-700">{formatMoney(selectedCombo.combo_outcome)}</p>
              </div>
              <div>
                <p className="text-xs text-slate-500">Incremental Benefit</p>
                <p className="font-bold text-emerald-700">+{formatMoney(selectedCombo.incremental_benefit)}</p>
              </div>
            </div>

            <div>
              <h4 className="mb-2 text-xs font-semibold uppercase tracking-wider text-slate-500">
                Included FEFO Batches (Expired Stock Excluded)
              </h4>
              <div className="space-y-2">
                {selectedCombo.items.map((item) => (
                  <div
                    key={item.id}
                    className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-slate-200 px-3 py-2 text-xs"
                  >
                    <div>
                      <span className="font-semibold text-slate-800">
                        {item.product_name} ({item.quantity} {item.unit})
                      </span>
                      <p className="text-slate-500">
                        Batch {item.batch_number} · Expiry {item.expiry_date} ({item.remaining_days}d remaining)
                      </p>
                    </div>
                    <Badge variant={item.is_at_risk ? 'orange' : 'success'}>
                      {item.is_at_risk ? 'Expiry Driver' : 'Partner Ingredient'}
                    </Badge>
                  </div>
                ))}
              </div>
            </div>

            <div className="rounded-lg border border-slate-200 p-3 text-xs text-slate-700">
              <p className="font-semibold text-slate-900">Optimization Rationale</p>
              <p className="mt-1 leading-relaxed">{selectedCombo.recommendation_reason}</p>
              {selectedCombo.ai_explanation && (
                <>
                  <p className="mt-2 font-semibold text-slate-900">AI Merchandising Note</p>
                  <p className="mt-1 leading-relaxed">{selectedCombo.ai_explanation}</p>
                </>
              )}
            </div>
          </div>
        )}
      </Modal>

      {/* Edit Combo Modal */}
      <Modal
        isOpen={Boolean(editingCombo)}
        onClose={() => setEditingCombo(null)}
        title="Edit Recipe Combo Offer"
        subtitle={editingCombo ? `Total cost floor: ${formatMoney(editingCombo.total_cost)}` : ''}
      >
        <form onSubmit={handleSaveComboEdit} className="space-y-4">
          <div>
            <label className="block text-xs font-semibold text-slate-700">Combo Name</label>
            <input
              type="text"
              required
              value={editComboForm.combo_name}
              onChange={(e) => setEditComboForm((p) => ({ ...p, combo_name: e.target.value }))}
              className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
            />
          </div>
          <div>
            <label className="block text-xs font-semibold text-slate-700">
              Suggested Combo Price (INR)
            </label>
            <input
              type="number"
              step="0.01"
              min="0.01"
              required
              value={editComboForm.suggested_price}
              onChange={(e) => setEditComboForm((p) => ({ ...p, suggested_price: e.target.value }))}
              className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
            />
          </div>
          <div>
            <label className="block text-xs font-semibold text-slate-700">
              Recommendation Reason
            </label>
            <textarea
              rows={3}
              value={editComboForm.recommendation_reason}
              onChange={(e) =>
                setEditComboForm((p) => ({ ...p, recommendation_reason: e.target.value }))
              }
              className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
            />
          </div>
          <div className="flex justify-end gap-2">
            <button
              type="button"
              onClick={() => setEditingCombo(null)}
              className="rounded-lg border border-slate-300 px-4 py-2 text-xs font-semibold text-slate-700"
            >
              Cancel
            </button>
            <button
              type="submit"
              disabled={isSavingComboEdit}
              className="rounded-lg bg-emerald-600 px-4 py-2 text-xs font-semibold text-white hover:bg-emerald-700 disabled:opacity-60"
            >
              {isSavingComboEdit ? 'Saving...' : 'Save & Recalculate'}
            </button>
          </div>
        </form>
      </Modal>

      {/* Create / Edit Recipe Modal */}
      <Modal
        isOpen={isRecipeModalOpen}
        onClose={() => setIsRecipeModalOpen(false)}
        title={editingRecipe ? `Edit Recipe: ${editingRecipe.name}` : 'Create Database Recipe'}
        maxWidthClass="max-w-2xl"
      >
        <form onSubmit={handleSaveRecipe} className="space-y-4">
          <div>
            <label className="block text-xs font-semibold text-slate-700">Recipe Name</label>
            <input
              type="text"
              required
              minLength={2}
              value={recipeForm.name}
              onChange={(e) => setRecipeForm((p) => ({ ...p, name: e.target.value }))}
              placeholder="e.g. Classic Sponge Cake"
              className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
            />
          </div>
          <div>
            <label className="block text-xs font-semibold text-slate-700">Description</label>
            <input
              type="text"
              value={recipeForm.description}
              onChange={(e) => setRecipeForm((p) => ({ ...p, description: e.target.value }))}
              className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
            />
          </div>
          <div>
            <label className="block text-xs font-semibold text-slate-700">
              Preparation Instructions
            </label>
            <textarea
              rows={2}
              value={recipeForm.preparation_instructions}
              onChange={(e) =>
                setRecipeForm((p) => ({ ...p, preparation_instructions: e.target.value }))
              }
              className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
            />
          </div>

          {!editingRecipe && (
            <div className="space-y-2">
              <div className="flex items-center justify-between">
                <label className="text-xs font-semibold text-slate-700">
                  Ingredients (Linked to Products Table)
                </label>
                <button
                  type="button"
                  onClick={addFormIngredientRow}
                  className="text-xs font-semibold text-emerald-700 hover:underline"
                >
                  + Add Row
                </button>
              </div>
              {recipeForm.ingredients.map((row, idx) => (
                <div key={idx} className="grid grid-cols-12 items-center gap-2">
                  <select
                    required
                    value={row.product_id}
                    onChange={(e) => {
                      const val = e.target.value;
                      setRecipeForm((prev) => ({
                        ...prev,
                        ingredients: prev.ingredients.map((item, i) =>
                          i === idx ? { ...item, product_id: val } : item,
                        ),
                      }));
                    }}
                    className="col-span-5 rounded-lg border border-slate-300 px-2.5 py-2 text-xs"
                  >
                    <option value="">Select product...</option>
                    {products.map((prod) => (
                      <option key={prod.id} value={prod.id}>
                        {prod.name} ({prod.sku})
                      </option>
                    ))}
                  </select>
                  <input
                    type="number"
                    step="0.1"
                    min="0.1"
                    required
                    value={row.required_quantity}
                    onChange={(e) => {
                      const val = e.target.value;
                      setRecipeForm((prev) => ({
                        ...prev,
                        ingredients: prev.ingredients.map((item, i) =>
                          i === idx ? { ...item, required_quantity: val } : item,
                        ),
                      }));
                    }}
                    className="col-span-2 rounded-lg border border-slate-300 px-2 py-2 text-xs"
                    placeholder="Qty"
                  />
                  <input
                    type="text"
                    value={row.unit}
                    onChange={(e) => {
                      const val = e.target.value;
                      setRecipeForm((prev) => ({
                        ...prev,
                        ingredients: prev.ingredients.map((item, i) =>
                          i === idx ? { ...item, unit: val } : item,
                        ),
                      }));
                    }}
                    className="col-span-2 rounded-lg border border-slate-300 px-2 py-2 text-xs"
                    placeholder="Unit"
                  />
                  <label className="col-span-2 flex items-center gap-1 text-[11px] text-slate-600">
                    <input
                      type="checkbox"
                      checked={row.is_optional}
                      onChange={(e) => {
                        const checked = e.target.checked;
                        setRecipeForm((prev) => ({
                          ...prev,
                          ingredients: prev.ingredients.map((item, i) =>
                            i === idx ? { ...item, is_optional: checked } : item,
                          ),
                        }));
                      }}
                    />
                    <span>Opt</span>
                  </label>
                  <button
                    type="button"
                    onClick={() => removeFormIngredientRow(idx)}
                    className="col-span-1 text-rose-500 hover:text-rose-700"
                    aria-label="Remove row"
                  >
                    <X className="h-4 w-4" />
                  </button>
                </div>
              ))}
            </div>
          )}

          <div className="flex justify-end gap-2">
            <button
              type="button"
              onClick={() => setIsRecipeModalOpen(false)}
              className="rounded-lg border border-slate-300 px-4 py-2 text-xs font-semibold text-slate-700"
            >
              Cancel
            </button>
            <button
              type="submit"
              disabled={isSavingRecipe}
              className="rounded-lg bg-emerald-600 px-4 py-2 text-xs font-semibold text-white hover:bg-emerald-700 disabled:opacity-60"
            >
              {isSavingRecipe ? 'Saving...' : 'Save Recipe'}
            </button>
          </div>
        </form>
      </Modal>

      {/* Add Ingredient Modal */}
      <Modal
        isOpen={Boolean(ingredientModalRecipe)}
        onClose={() => setIngredientModalRecipe(null)}
        title={`Add Ingredient to ${ingredientModalRecipe?.name || ''}`}
      >
        <form onSubmit={handleAddIngredientSubmit} className="space-y-4">
          <div>
            <label className="block text-xs font-semibold text-slate-700">Product</label>
            <select
              required
              value={newIngredientForm.product_id}
              onChange={(e) =>
                setNewIngredientForm((p) => ({ ...p, product_id: e.target.value }))
              }
              className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
            >
              <option value="">Select product...</option>
              {products.map((prod) => (
                <option key={prod.id} value={prod.id}>
                  {prod.name} ({prod.sku})
                </option>
              ))}
            </select>
          </div>
          <div className="grid grid-cols-2 gap-3">
            <div>
              <label className="block text-xs font-semibold text-slate-700">Quantity</label>
              <input
                type="number"
                step="0.1"
                min="0.1"
                required
                value={newIngredientForm.required_quantity}
                onChange={(e) =>
                  setNewIngredientForm((p) => ({ ...p, required_quantity: e.target.value }))
                }
                className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
              />
            </div>
            <div>
              <label className="block text-xs font-semibold text-slate-700">Unit</label>
              <input
                type="text"
                value={newIngredientForm.unit}
                onChange={(e) => setNewIngredientForm((p) => ({ ...p, unit: e.target.value }))}
                className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
              />
            </div>
          </div>
          <label className="flex items-center gap-2 text-xs text-slate-700">
            <input
              type="checkbox"
              checked={newIngredientForm.is_optional}
              onChange={(e) =>
                setNewIngredientForm((p) => ({ ...p, is_optional: e.target.checked }))
              }
            />
            <span>Optional ingredient</span>
          </label>
          <div className="flex justify-end gap-2">
            <button
              type="button"
              onClick={() => setIngredientModalRecipe(null)}
              className="rounded-lg border border-slate-300 px-4 py-2 text-xs font-semibold text-slate-700"
            >
              Cancel
            </button>
            <button
              type="submit"
              className="rounded-lg bg-emerald-600 px-4 py-2 text-xs font-semibold text-white hover:bg-emerald-700"
            >
              Add Ingredient
            </button>
          </div>
        </form>
      </Modal>

      {/* Add Alternative Modal */}
      <Modal
        isOpen={Boolean(altTarget)}
        onClose={() => setAltTarget(null)}
        title="Add Alternative Ingredient"
      >
        <form onSubmit={handleAddAlternativeSubmit} className="space-y-4">
          <div>
            <label className="block text-xs font-semibold text-slate-700">
              Alternative Product
            </label>
            <select
              required
              value={altProductId}
              onChange={(e) => setAltProductId(e.target.value)}
              className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
            >
              <option value="">Select alternative product...</option>
              {products.map((prod) => (
                <option key={prod.id} value={prod.id}>
                  {prod.name} ({prod.sku})
                </option>
              ))}
            </select>
          </div>
          <label className="flex items-center gap-2 text-xs text-slate-700">
            <input
              type="checkbox"
              checked={altApproved}
              onChange={(e) => setAltApproved(e.target.checked)}
            />
            <span>Approved for automatic combo substitution</span>
          </label>
          <div className="flex justify-end gap-2">
            <button
              type="button"
              onClick={() => setAltTarget(null)}
              className="rounded-lg border border-slate-300 px-4 py-2 text-xs font-semibold text-slate-700"
            >
              Cancel
            </button>
            <button
              type="submit"
              className="rounded-lg bg-emerald-600 px-4 py-2 text-xs font-semibold text-white hover:bg-emerald-700"
            >
              Save Alternative
            </button>
          </div>
        </form>
      </Modal>

      {/* Delete Recipe Confirmation */}
      <ConfirmDialog
        isOpen={Boolean(deleteTargetRecipe)}
        onClose={() => setDeleteTargetRecipe(null)}
        onConfirm={handleDeleteRecipeConfirm}
        title="Delete Recipe"
        message={`Delete "${deleteTargetRecipe?.name || ''}" and its ingredient mappings? Existing products and batches are unaffected.`}
        isProcessing={isDeletingRecipe}
      />
    </div>
  );
}
