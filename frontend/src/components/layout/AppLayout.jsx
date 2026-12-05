import Navbar from './Navbar';
import Sidebar from './Sidebar';

/**
 * Shared page shell combining sidebar navigation, top bar, and main content area.
 */
export default function AppLayout({ children }) {
  return (
    <div className="min-h-screen bg-slate-50 text-slate-900 lg:flex">
      <Sidebar />
      <div className="flex min-w-0 flex-1 flex-col">
        <Navbar />
        <main className="mx-auto w-full max-w-6xl flex-1 p-6">{children}</main>
      </div>
    </div>
  );
}
