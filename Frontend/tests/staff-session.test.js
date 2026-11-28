import test from 'node:test';
import assert from 'node:assert/strict';
import { clearStaffSession, getStaffUser, readStaffSession, saveStaffSession } from '../src/staff-session.js';

function sessionStorageFixture() {
  const entries = new Map();
  return {
    entries,
    getItem: key => entries.get(key) ?? null,
    setItem: (key, value) => entries.set(key, value),
    removeItem: key => entries.delete(key),
  };
}

test('recupera en la pestaña solo el token y su vencimiento y los borra al salir', () => {
  const storage = sessionStorageFixture();
  const saved = { token: 'token-prueba', expires: Date.now() + 60000 };
  saveStaffSession({ ...saved, user: { email: 'prueba@example.test' } }, storage);
  assert.deepEqual(readStaffSession(storage), saved);
  assert.deepEqual([...storage.entries.values()].map(JSON.parse), [saved]);
  clearStaffSession(storage);
  assert.equal(readStaffSession(storage), null);
  assert.equal(storage.entries.size, 0);
});

test('descarta credenciales vencidas o ilegibles antes de consultar el servidor', () => {
  const storage = sessionStorageFixture();
  saveStaffSession({ token: 'vencido', expires: Date.now() - 1 }, storage);
  assert.equal(readStaffSession(storage), null);
  assert.equal(storage.entries.size, 0);

  saveStaffSession({ token: 'actual', expires: Date.now() + 60000 }, storage);
  const [key] = storage.entries.keys();
  storage.setItem(key, 'json incompleto');
  assert.equal(readStaffSession(storage), null);
  assert.equal(storage.entries.size, 0);
});

test('confirma el rol vigente con el servidor al recuperar la sesión', async t => {
  let role = 'admin';
  t.mock.method(globalThis, 'fetch', async (url, options) => {
    assert.equal(url, '/api/v1/auth/me');
    assert.equal(options.headers.Authorization, 'Bearer token-prueba');
    return Response.json({ role });
  });
  assert.deepEqual(await getStaffUser('token-prueba'), { role: 'admin' });
  role = 'service';
  await assert.rejects(getStaffUser('token-prueba'), { status: 403 });
});
