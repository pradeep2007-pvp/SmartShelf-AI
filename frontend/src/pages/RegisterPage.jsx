import { useEffect, useState } from 'react';
import { Loader2, Mail, User } from 'lucide-react';
import { Link, Navigate, useNavigate } from 'react-router-dom';
import AuthLayout from '../components/auth/AuthLayout';
import FormAlert from '../components/auth/FormAlert';
import FormInput from '../components/auth/FormInput';
import GoogleAuthButton from '../components/auth/GoogleAuthButton';
import PasswordField from '../components/auth/PasswordField';
import { useAuth } from '../hooks/useAuth.js';
import { warmUpBackend } from '../services/apiClient.js';
import {
  getPasswordStrength,
  validateRegisterForm,
} from '../utils/authValidation.js';

const STRENGTH_BAR_COLORS = [
  'bg-slate-200',
  'bg-rose-500',
  'bg-orange-500',
  'bg-amber-400',
  'bg-emerald-500',
];

/**
 * Registration page with name/email/password validation, Google sign-up, strength meter, loading indicator, and feedback.
 */
export default function RegisterPage() {
  const { isAuthenticated, register, loginWithGoogle } = useAuth();
  const navigate = useNavigate();

  const [formValues, setFormValues] = useState({
    name: '',
    email: '',
    password: '',
    confirmPassword: '',
  });
  const [fieldErrors, setFieldErrors] = useState({});
  const [formError, setFormError] = useState('');
  const [successMessage, setSuccessMessage] = useState('');
  const [isSubmitting, setIsSubmitting] = useState(false);

  useEffect(() => {
    warmUpBackend();
  }, []);

  const strength = getPasswordStrength(formValues.password);

  useEffect(() => {
    if (!successMessage) return undefined;
    const timer = setTimeout(() => {
      navigate('/', { replace: true });
    }, 650);
    return () => clearTimeout(timer);
  }, [successMessage, navigate]);

  if (isAuthenticated && !successMessage) {
    return <Navigate to="/" replace />;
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

    const errors = validateRegisterForm(formValues);
    if (Object.keys(errors).length > 0) {
      setFieldErrors(errors);
      setFormError('Please fix the validation errors before submitting.');
      return;
    }

    setIsSubmitting(true);
    try {
      const result = await register(formValues);
      setSuccessMessage(`${result.message} Redirecting to dashboard...`);
    } catch (err) {
      setFormError(err.message || 'Registration failed. Please try again.');
    } finally {
      setIsSubmitting(false);
    }
  }

  return (
    <AuthLayout
      title="Create your account"
      subtitle="Set up SmartShelf AI monitoring for your store inventory."
      footer={
        <span>
          Already have an account?{' '}
          <Link
            to="/login"
            className="font-semibold text-emerald-700 hover:text-emerald-800 hover:underline"
          >
            Sign in
          </Link>
        </span>
      }
    >
      <form onSubmit={handleSubmit} noValidate className="space-y-4">
        <FormAlert type="error" message={formError} />
        <FormAlert type="success" message={successMessage} />

        <FormInput
          id="register-name"
          label="Full Name"
          type="text"
          icon={User}
          value={formValues.name}
          onChange={handleChange('name')}
          error={fieldErrors.name}
          placeholder="Alex Rivera"
          autoComplete="name"
          disabled={isSubmitting || Boolean(successMessage)}
        />

        <FormInput
          id="register-email"
          label="Work Email"
          type="email"
          icon={Mail}
          value={formValues.email}
          onChange={handleChange('email')}
          error={fieldErrors.email}
          placeholder="alex@smartshelf.ai"
          autoComplete="email"
          disabled={isSubmitting || Boolean(successMessage)}
        />

        <div>
          <PasswordField
            id="register-password"
            label="Password"
            value={formValues.password}
            onChange={handleChange('password')}
            error={fieldErrors.password}
            placeholder="Min. 8 chars with letters & numbers"
            autoComplete="new-password"
            disabled={isSubmitting || Boolean(successMessage)}
          />
          {formValues.password && (
            <div className="mt-2">
              <div className="grid grid-cols-4 gap-1.5">
                {[1, 2, 3, 4].map((step) => (
                  <span
                    key={step}
                    className={`h-1.5 rounded-full transition-colors ${
                      strength.score >= step
                        ? STRENGTH_BAR_COLORS[strength.score]
                        : 'bg-slate-200'
                    }`}
                  />
                ))}
              </div>
              <p className="mt-1 text-xs text-slate-500">
                Password strength:{' '}
                <span className="font-semibold text-slate-700">
                  {strength.label}
                </span>
              </p>
            </div>
          )}
        </div>

        <PasswordField
          id="register-confirm-password"
          label="Confirm Password"
          value={formValues.confirmPassword}
          onChange={handleChange('confirmPassword')}
          error={fieldErrors.confirmPassword}
          placeholder="Re-enter your password"
          autoComplete="new-password"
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
          <span>{isSubmitting ? 'Creating account...' : 'Create Account'}</span>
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
        label="Sign up with Google"
        disabled={isSubmitting || Boolean(successMessage)}
        onAuthenticate={loginWithGoogle}
        onSuccess={(msg) => setSuccessMessage(`${msg} Redirecting to dashboard...`)}
        onError={(msg) => setFormError(msg)}
      />
    </AuthLayout>
  );
}
