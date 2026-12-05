import { BrowserRouter } from 'react-router-dom';
import AppLayout from './components/layout/AppLayout';
import AppRoutes from './routes/AppRoutes';

/**
 * Root application component wrapping router and shared layout shell.
 */
export default function App() {
  return (
    <BrowserRouter>
      <AppLayout>
        <AppRoutes />
      </AppLayout>
    </BrowserRouter>
  );
}
