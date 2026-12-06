import { useCallback, useMemo, useState } from 'react';
import {
  getStoredSession,
  loginWithEmail,
  logoutUser,
  registerUser,
  signInWithGoogle,
} from '../services/authService.js';
import { AuthContext } from './authContextValue.js';

/**
 * Provides authentication session state and actions to the React tree.
 */
export function AuthProvider({ children }) {
  const [user, setUser] = useState(() => getStoredSession());

  const login = useCallback(async (credentials) => {
    const result = await loginWithEmail(credentials);
    setUser(result.user);
    return result;
  }, []);

  const loginWithGoogle = useCallback(async (profile) => {
    const result = await signInWithGoogle(profile);
    if (result?.user) {
      setUser(result.user);
    }
    return result;
  }, []);

  const register = useCallback(async (payload) => {
    const result = await registerUser(payload);
    setUser(result.user);
    return result;
  }, []);

  const logout = useCallback(async () => {
    await logoutUser();
    setUser(null);
  }, []);

  const value = useMemo(
    () => ({
      user,
      isAuthenticated: Boolean(user),
      login,
      loginWithGoogle,
      register,
      logout,
    }),
    [user, login, loginWithGoogle, register, logout],
  );

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}
