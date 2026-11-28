import { ApiError, createApi } from './api.js';

const staffSessionKey = 'safe.staff-session';

export function clearStaffSession(storage) {
  try {
    (storage ?? globalThis.sessionStorage).removeItem(staffSessionKey);
  } catch {
    // El tablero también puede funcionar con sesiones en memoria.
  }
}

export function readStaffSession(storage) {
  try {
    const raw = (storage ?? globalThis.sessionStorage).getItem(staffSessionKey);
    if (raw === null) return null;
    const { token, expires } = JSON.parse(raw);
    if (typeof token === 'string' && token && Number.isFinite(expires) && expires > Date.now()) {
      return { token, expires };
    }
  } catch {
    // Una sesión ilegible se descarta igual que una vencida.
  }
  clearStaffSession(storage);
  return null;
}

export function saveStaffSession({ token, expires }, storage) {
  try {
    (storage ?? globalThis.sessionStorage).setItem(staffSessionKey, JSON.stringify({ token, expires }));
  } catch {
    clearStaffSession(storage);
  }
}

export async function getStaffUser(token, { signal } = {}) {
  const user = await createApi(token)('/auth/me', { signal });
  if (!['admin', 'clinician', 'researcher'].includes(user?.role)) {
    throw new ApiError(403, 'Esta cuenta no tiene acceso al tablero de personal.');
  }
  return user;
}
