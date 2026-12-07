import { useEffect, useState } from 'react';
import { Loader2, Mail } from 'lucide-react';
import { Link, Navigate, useLocation, useNavigate } from 'react-router-dom';
import AuthLayout from '../components/auth/AuthLayout';
import FormAlert from '../components/auth/FormAlert';
import FormInput from '../components/auth/FormInput';
import GoogleAuthButton from '../components/auth/GoogleAuthButton';
import PasswordField from '../components/auth/PasswordField';
import { useAuth } from '../hooks/useAuth.js';
import { warmUpBackend } from '../services/apiClient.js';
import { validateLoginForm } from '../utils/authValidation.js';

/**
 * Login page with email/password validation, visibility toggle, Google sign-in, loading state, and feedback banners.
 */
export default function LoginPage() {
  const { isAuthenticated, login, loginWithGoogle } = useAuth();
  const navigate = useNavigate();
  const location = useLocation();
  const redirectPath = location.state?.from?.pathname || '/';

  const [formValues, setFormValues] = useState({ email: '', password: '' });
  const [fieldErrors, setFieldErrors] = useState({});
  const [formError, setFormError] = useState('');
  const [successMessage, setSuccessMessage] = useState('');
  const [isSubmitting, setIsSubmitting] = useState(false);

  useEffect(() => {
    warmUpBackend();
  }, []);

  useEffect(() => {
    if (!successMessage) return undefined;
    const timer = setTimeout(() => {
      navigate(redirectPath, { replace: true });
    }, 650);
    return () => clearTimeout(timer);
  }, [successMessage, navigate, redirectPath]);

  if (isAuthenticated && !successMessage) {
    return <Navigate to={redirectPath} replace />;
  }

  function handleChange(field) {
    return (event) => {
      const value = event.target.value;
      setFormValues((prev) => ({ ...prev, [field]: value }));
      setFieldErrors((prev) => ({ ...prev, [field]: '' }));
      setFormError('');
    };
  }

  async function handleSubmit(event) {
    event.preventDefault();
    setFormError('');
    setSuccessMessage('');

    const errors = validateLoginForm(formValues);
    if (Object.keys(errors).length > 0) {
      setFieldErrors(errors);
      setFormError('Please correct the highlighted fields to sign in.');
      return;
    }

    setIsSubmitting(true);
    try {
      const result = await login(formValues);
      setSuccessMessage(`${result.message} Redirecting to dashboard...`);
    } catch (err) {
      setFormError(err.message || 'Sign in failed. Please try again.');
    } finally {
      setIsSubmitting(false);
    }
  }

  return (
    <AuthLayout
      title="Welcome back"
      subtitle="Sign in with a registered SmartShelf AI account to access your dashboard."
      footer={
        <span>
          New to SmartShelf AI?{' '}
          <Link
            to="/register"
            className="font-semibold text-emerald-700 hover:text-emerald-800 hover:underline"
          >
            Create an account
          </Link>
        </span>
      }
    >
      <form onSubmit={handleSubmit} noValidate className="space-y-4">
        <FormAlert type="error" message={formError} />
        <FormAlert type="success" message={successMessage} />

        <FormInput
          id="login-email"
          label="Work Email"
          type="email"
          icon={Mail}
          value={formValues.email}
          onChange={handleChange('email')}
          error={fieldErrors.email}
          placeholder="manager@smartshelf.ai"
          autoComplete="email"
          disabled={isSubmitting || Boolean(successMessage)}
        />

        <PasswordField
          id="login-password"
          label="Password"
          value={formValues.password}
          onChange={handleChange('password')}
          error={fieldErrors.password}
          autoComplete="current-password"
          disabled={isSubmitting || Boolean(successMessage)}
        />

        <button
          type="submit"
          disabled={isSubmitting || Boolean(successMessage)}
          className="inline-flex w-full items-center justify-center gap-2 rounded-lg bg-emerald-600 px-4 py-2.5 text-sm font-semibold text-white shadow-xs transition-colors hover:bg-emerald-700 focus:outline-none focus:ring-2 focus:ring-emerald-500 focus:ring-offset-2 disabled:cursor-not-allowed disabled:opacity-70"
        >
          {isSubmitting && (
            <Loader2 className="h-4 w-4 animate-spin" aria-hidden="true" />
          )}
          <span>{isSubmitting ? 'Signing in...' : 'Sign In'}</span>
        </button>
      </form>

      <div className="my-4 relative flex items-center">
        <div className="grow border-t border-slate-200" />
        <span className="mx-3 shrink-0 text-xs font-medium uppercase tracking-wider text-slate-400">
          or
        </span>
        <div className="grow border-t border-slate-200" />
      </div>

      <GoogleAuthButton
        label="Sign in with Google"
        disabled={isSubmitting || Boolean(successMessage)}
        onAuthenticate={loginWithGoogle}
        onSuccess={(msg) => setSuccessMessage(`${msg} Redirecting to dashboard...`)}
        onError={(msg) => setFormError(msg)}
      />
    </AuthLayout>
  );
}
