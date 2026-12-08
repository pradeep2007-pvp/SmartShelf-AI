import { Navigate, Route, Routes } from 'react-router-dom';
import { ProtectedRoute } from '../components/auth/RouteGuards';
import AppLayout from '../components/layout/AppLayout';
import AgentInsightsPage from '../pages/AgentInsightsPage';
import AiAssistantPage from '../pages/AiAssistantPage';
import AlertsPage from '../pages/AlertsPage';
import AnalyticsPage from '../pages/AnalyticsPage';
import BatchManagementPage from '../pages/BatchManagementPage';
import DashboardPage from '../pages/DashboardPage';
import ExpiryMonitoringPage from '../pages/ExpiryMonitoringPage';
import InventoryInsightsPage from '../pages/InventoryInsightsPage';
import InventoryPage from '../pages/InventoryPage';
import LoginPage from '../pages/LoginPage';
import MarketingStrategyPage from '../pages/MarketingStrategyPage';
import PreventionStrategiesPage from '../pages/PreventionStrategiesPage';
import ProductManagementPage from '../pages/ProductManagementPage';
import RegisterPage from '../pages/RegisterPage';
import SalesPage from '../pages/SalesPage';
import DocumentImportPage from '../pages/DocumentImportPage';
import RecipePairingPage from '../pages/RecipePairingPage';
import SemanticSearchPage from '../pages/SemanticSearchPage';
import StockRotationPage from '../pages/StockRotationPage';

function ProtectedShell({ searchQuery, onSearchChange, children }) {
  return (
    <ProtectedRoute>
      <AppLayout searchQuery={searchQuery} onSearchChange={onSearchChange}>
        {children}
      </AppLayout>
    </ProtectedRoute>
  );
}

/**
 * Centralized application route definitions separating public auth routes and protected SaaS pages.
 */
export default function AppRoutes({ searchQuery = '', onSearchChange }) {
  return (
    <Routes>
      <Route path="/login" element={<LoginPage />} />
      <Route path="/register" element={<RegisterPage />} />

      <Route
        path="/"
        element={
          <ProtectedShell
            searchQuery={searchQuery}
            onSearchChange={onSearchChange}
          >
            <DashboardPage searchQuery={searchQuery} />
          </ProtectedShell>
        }
      />
      <Route
        path="/products"
        element={
          <ProtectedShell
            searchQuery={searchQuery}
            onSearchChange={onSearchChange}
          >
            <ProductManagementPage globalSearchQuery={searchQuery} />
          </ProtectedShell>
        }
      />
      <Route
        path="/batches"
        element={
          <ProtectedShell
            searchQuery={searchQuery}
            onSearchChange={onSearchChange}
          >
            <BatchManagementPage globalSearchQuery={searchQuery} />
          </ProtectedShell>
        }
      />
      <Route
        path="/stock-rotation"
        element={
          <ProtectedShell
            searchQuery={searchQuery}
            onSearchChange={onSearchChange}
          >
            <StockRotationPage globalSearchQuery={searchQuery} />
          </ProtectedShell>
        }
      />
      <Route
        path="/expiry"
        element={
          <ProtectedShell
            searchQuery={searchQuery}
            onSearchChange={onSearchChange}
          >
            <ExpiryMonitoringPage globalSearchQuery={searchQuery} />
          </ProtectedShell>
        }
      />
      <Route
        path="/inventory"
        element={
          <ProtectedShell
            searchQuery={searchQuery}
            onSearchChange={onSearchChange}
          >
            <InventoryPage globalSearchQuery={searchQuery} />
          </ProtectedShell>
        }
      />
      <Route
        path="/alerts"
        element={
          <ProtectedShell
            searchQuery={searchQuery}
            onSearchChange={onSearchChange}
          >
            <AlertsPage searchQuery={searchQuery} />
          </ProtectedShell>
        }
      />
      <Route
        path="/sales"
        element={
          <ProtectedShell
            searchQuery={searchQuery}
            onSearchChange={onSearchChange}
          >
            <SalesPage globalSearchQuery={searchQuery} />
          </ProtectedShell>
        }
      />
      <Route
        path="/marketing"
        element={
          <ProtectedShell
            searchQuery={searchQuery}
            onSearchChange={onSearchChange}
          >
            <MarketingStrategyPage />
          </ProtectedShell>
        }
      />
      <Route
        path="/recipes"
        element={
          <ProtectedShell
            searchQuery={searchQuery}
            onSearchChange={onSearchChange}
          >
            <RecipePairingPage />
          </ProtectedShell>
        }
      />
      <Route
        path="/document-import"
        element={
          <ProtectedShell
            searchQuery={searchQuery}
            onSearchChange={onSearchChange}
          >
            <DocumentImportPage />
          </ProtectedShell>
        }
      />
      <Route
        path="/prevention"
        element={
          <ProtectedShell
            searchQuery={searchQuery}
            onSearchChange={onSearchChange}
          >
            <PreventionStrategiesPage />
          </ProtectedShell>
        }
      />
      <Route
        path="/analytics"
        element={
          <ProtectedShell
            searchQuery={searchQuery}
            onSearchChange={onSearchChange}
          >
            <AnalyticsPage />
          </ProtectedShell>
        }
      />
      <Route
        path="/inventory-insights"
        element={
          <ProtectedShell
            searchQuery={searchQuery}
            onSearchChange={onSearchChange}
          >
            <InventoryInsightsPage globalSearchQuery={searchQuery} />
          </ProtectedShell>
        }
      />
      <Route
        path="/assistant"
        element={
          <ProtectedShell
            searchQuery={searchQuery}
            onSearchChange={onSearchChange}
          >
            <AiAssistantPage />
          </ProtectedShell>
        }
      />
      <Route
        path="/semantic"
        element={
          <ProtectedShell
            searchQuery={searchQuery}
            onSearchChange={onSearchChange}
          >
            <SemanticSearchPage />
          </ProtectedShell>
        }
      />
      <Route
        path="/agent"
        element={
          <ProtectedShell
            searchQuery={searchQuery}
            onSearchChange={onSearchChange}
          >
            <AgentInsightsPage />
          </ProtectedShell>
        }
      />
      <Route path="*" element={<Navigate to="/" replace />} />
    </Routes>
  );
}
