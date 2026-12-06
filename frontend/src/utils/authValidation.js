const EMAIL_REGEX = /^[^\s@]+@[^\s@]+\.[^\s@]+$/;

/**
 * Checks whether an email address has valid basic format.
 * @param {string} email
 * @returns {boolean}
 */
export function isValidEmail(email) {
  return EMAIL_REGEX.test(email.trim());
}

/**
 * Evaluates password strength rules for registration UX.
 * @param {string} password
 * @returns {{ score: number, label: string, valid: boolean }}
 */
export function getPasswordStrength(password) {
  if (!password) {
    return { score: 0, label: 'Enter a password', valid: false };
  }

  let score = 0;
  if (password.length >= 8) score += 1;
  if (/[A-Z]/.test(password) && /[a-z]/.test(password)) score += 1;
  if (/\d/.test(password)) score += 1;
  if (/[^A-Za-z0-9]/.test(password)) score += 1;

  const labels = ['Too weak', 'Weak', 'Fair', 'Good', 'Strong'];
  return {
    score,
    label: labels[score] ?? 'Weak',
    valid: password.length >= 8 && /[A-Za-z]/.test(password) && /\d/.test(password),
  };
}

/**
 * Validates login form inputs and returns a field-keyed error map.
 * @param {{ email: string, password: string }} values
 * @returns {{ email?: string, password?: string }}
 */
export function validateLoginForm({ email, password }) {
  const errors = {};
  const trimmedEmail = email.trim();

  if (!trimmedEmail) {
    errors.email = 'Email address is required.';
  } else if (!isValidEmail(trimmedEmail)) {
    errors.email = 'Enter a valid email address (e.g., manager@store.com).';
  }

  if (!password) {
    errors.password = 'Password is required.';
  } else if (password.length < 8) {
    errors.password = 'Password must be at least 8 characters.';
  }

  return errors;
}

/**
 * Validates registration form inputs and returns a field-keyed error map.
 * @param {{ name: string, email: string, password: string, confirmPassword?: string }} values
 * @returns {{ name?: string, email?: string, password?: string, confirmPassword?: string }}
 */
export function validateRegisterForm({ name, email, password, confirmPassword }) {
  const errors = {};
  const trimmedName = name.trim();
  const trimmedEmail = email.trim();

  if (!trimmedName) {
    errors.name = 'Full name is required.';
  } else if (trimmedName.length < 2) {
    errors.name = 'Name must be at least 2 characters.';
  }

  if (!trimmedEmail) {
    errors.email = 'Email address is required.';
  } else if (!isValidEmail(trimmedEmail)) {
    errors.email = 'Enter a valid email address.';
  }

  const strength = getPasswordStrength(password);
  if (!password) {
    errors.password = 'Password is required.';
  } else if (!strength.valid) {
    errors.password =
      'Use at least 8 characters including both letters and numbers.';
  }

  if (confirmPassword !== undefined) {
    if (!confirmPassword) {
      errors.confirmPassword = 'Please confirm your password.';
    } else if (confirmPassword !== password) {
      errors.confirmPassword = 'Passwords do not match.';
    }
  }

  return errors;
}
