import { Navigate, Route, Routes } from 'react-router-dom';
import AgentInsightsPage from '../pages/AgentInsightsPage';
import AlertsPage from '../pages/AlertsPage';
import DashboardPage from '../pages/DashboardPage';
import InventoryPage from '../pages/InventoryPage';

/**
 * Centralized application route definitions.
 */
export default function AppRoutes() {
  return (
    <Routes>
      <Route path="/" element={<DashboardPage />} />
      <Route path="/inventory" element={<InventoryPage />} />
      <Route path="/alerts" element={<AlertsPage />} />
      <Route path="/agent" element={<AgentInsightsPage />} />
      <Route path="*" element={<Navigate to="/" replace />} />
    </Routes>
  );
}
