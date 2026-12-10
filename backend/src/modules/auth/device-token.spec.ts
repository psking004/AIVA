/**
 * AIVA device-key authentication tests (POST /auth/device-token)
 *
 * No human login: each trusted device trades its pre-shared key for a
 * device-bound token pair that DeviceAuthGuard and /auth/refresh accept.
 */

import { ConfigService } from '@nestjs/config';
import { JwtService } from '@nestjs/jwt';
import {
  ExecutionContext,
  ForbiddenException,
  ServiceUnavailableException,
  UnauthorizedException,
} from '@nestjs/common';
import { AuthService } from './auth.service';
import { DeviceAuthGuard } from './guards/device-auth.guard';
import { loadDeviceKeys, matchDeviceKey, safeEqual, DEFAULT_PHONE_DEVICE_ID } from './device-keys';

const results: { name: string; passed: boolean; error?: string }[] = [];
function assert(c: boolean, m: string) {
  if (!c) throw new Error(`Assertion failed: ${m}`);
}
async function runTest(name: string, fn: () => Promise<void>) {
  try {
    await fn();
    results.push({ name, passed: true });
    console.log(`  ✓ PASS: ${name}`);
  } catch (e: any) {
    results.push({ name, passed: false, error: e.message });
    console.error(`  ✗ FAIL: ${name} -> ${e.message}`);
  }
}
async function expectThrow(fn: () => Promise<any>, cls: any, msg: string) {
  let threw = false;
  try {
    await fn();
  } catch (e: any) {
    threw = true;
    assert(e instanceof cls, `${msg}: expected ${cls.name}, got ${e?.constructor?.name}: ${e?.message}`);
  }
  assert(threw, `${msg}: expected to throw`);
}

const JWT_SECRET = 'test-super-secret-key-32-bytes-minimum-length!';
const PHONE_KEY = 'a'.repeat(64);
const PCA_KEY = 'b'.repeat(64);
const PCB_KEY = 'c'.repeat(64);

const config = (env: Record<string, string>) =>
  ({ get: (k: string, d?: string) => env[k] ?? d ?? undefined } as unknown as ConfigService);

function mockPrisma(opts: { owner?: any; revoked?: string[] } = {}) {
  const devices = new Map<string, any>();
  const state = { owner: opts.owner ?? null, createdUsers: 0, sessions: 0 };
  const prisma: any = {
    user: {
      findFirst: async () => state.owner,
      findUnique: async (a: any) => (state.owner && a.where.id === state.owner.id ? state.owner : null),
      create: async (a: any) => {
        state.createdUsers++;
        state.owner = { id: 'owner-new', ...a.data };
        return state.owner;
      },
    },
    device: {
      findUnique: async (a: any) => {
        const id = a.where.deviceId;
        if (opts.revoked?.includes(id)) return { deviceId: id, userId: 'owner-1', revokedAt: new Date() };
        return devices.get(id) ?? null;
      },
      create: async (a: any) => {
        const d = { ...a.data, revokedAt: null };
        devices.set(d.deviceId, d);
        return d;
      },
      update: async (a: any) => {
        const d = { ...(devices.get(a.where.deviceId) || {}), ...a.data };
        devices.set(a.where.deviceId, d);
        return d;
      },
    },
    session: { create: async () => { state.sessions++; return {}; } },
  };
  return { prisma, state, devices };
}

const fullEnv = {
  JWT_SECRET,
  AIVA_DEVICE_KEY_PHONE: PHONE_KEY,
  AIVA_DEVICE_KEY_PCA: PCA_KEY,
  AIVA_DEVICE_KEY_PCB: PCB_KEY,
  AIVA_DEVICE_ID_PCB: 'device_win_pcb0001',
};

async function main() {
  console.log('\n==================================================');
  console.log('AIVA DEVICE-KEY AUTHENTICATION TESTS');
  console.log('==================================================\n');
  const jwt = new JwtService();

  await runTest('1. safeEqual: equal, different, different length', async () => {
    assert(safeEqual('abc', 'abc'), 'equal strings');
    assert(!safeEqual('abc', 'abd'), 'different strings');
    assert(!safeEqual('abc', 'abcd'), 'different lengths');
  });

  await runTest('2. loadDeviceKeys: role vars, JSON map, short keys and bad JSON ignored', async () => {
    const { entries, warnings } = loadDeviceKeys((k) =>
      ({
        AIVA_DEVICE_KEY_PHONE: PHONE_KEY,
        AIVA_DEVICE_KEY_PCA: 'short',
        AIVA_DEVICE_KEYS: JSON.stringify({ device_win_x1: PCB_KEY }),
      } as any)[k],
    );
    assert(entries.length === 2, `expected 2 entries, got ${entries.length}`);
    assert(entries[0]?.deviceId === DEFAULT_PHONE_DEVICE_ID, 'phone bound to default id');
    assert(entries[1]?.deviceId === 'device_win_x1' && entries[1]?.platform === 'windows', 'mapped entry');
    assert(warnings.some((w) => w.includes('AIVA_DEVICE_KEY_PCA')), 'short key warned');
    const bad = loadDeviceKeys((k) => (k === 'AIVA_DEVICE_KEYS' ? '{not json' : undefined));
    assert(bad.entries.length === 0 && bad.warnings.length === 1, 'bad JSON ignored with warning');
  });

  await runTest('3. matchDeviceKey: binding rules (phone exact, unbound PC windows-only, no hijack of bound ids)', async () => {
    const { entries } = loadDeviceKeys((k) => (fullEnv as any)[k]);
    assert(matchDeviceKey(entries, DEFAULT_PHONE_DEVICE_ID, PHONE_KEY)?.role === 'phone', 'phone ok');
    assert(!matchDeviceKey(entries, 'device_android_other', PHONE_KEY), 'phone key bound to phone id');
    assert(matchDeviceKey(entries, 'device_win_abc123', PCA_KEY)?.role === 'pc-a', 'unbound PC-A key ok for windows id');
    assert(!matchDeviceKey(entries, DEFAULT_PHONE_DEVICE_ID, PCA_KEY), 'PC key cannot mint phone id');
    assert(!matchDeviceKey(entries, 'device_win_pcb0001', PCA_KEY), 'PC-A key cannot take PC-B bound id');
    assert(matchDeviceKey(entries, 'device_win_pcb0001', PCB_KEY)?.role === 'pc-b', 'PC-B bound ok');
    assert(!matchDeviceKey(entries, 'device_win_other', PCB_KEY), 'PC-B key bound to its id');
    assert(!matchDeviceKey(entries, DEFAULT_PHONE_DEVICE_ID, 'z'.repeat(64)), 'wrong key rejected');
  });

  await runTest('4. Fails closed (503) when no device keys are configured', async () => {
    const { prisma } = mockPrisma({ owner: { id: 'owner-1', email: 'o@a' } });
    const svc = new AuthService(prisma, jwt, config({ JWT_SECRET, NODE_ENV: 'production' }));
    await expectThrow(() => svc.authenticateDevice(DEFAULT_PHONE_DEVICE_ID, PHONE_KEY), ServiceUnavailableException, 'no keys');
  });

  await runTest('5. Wrong key / empty key rejected with 401 and no token or device created', async () => {
    const { prisma, devices, state } = mockPrisma({ owner: { id: 'owner-1', email: 'o@a' } });
    const svc = new AuthService(prisma, jwt, config(fullEnv));
    await expectThrow(() => svc.authenticateDevice(DEFAULT_PHONE_DEVICE_ID, 'x'.repeat(64)), UnauthorizedException, 'wrong key');
    await expectThrow(() => svc.authenticateDevice(DEFAULT_PHONE_DEVICE_ID, ''), UnauthorizedException, 'empty key');
    assert(devices.size === 0 && state.sessions === 0, 'nothing created on failure');
  });

  await runTest('6. Valid phone key -> device upserted, tokens bound to deviceId, accepted by DeviceAuthGuard', async () => {
    const { prisma, devices } = mockPrisma({ owner: { id: 'owner-1', email: 'owner@aiva.local', passwordHash: 'h' } });
    const svc = new AuthService(prisma, jwt, config(fullEnv));
    const res: any = await svc.authenticateDevice(DEFAULT_PHONE_DEVICE_ID, PHONE_KEY);
    assert(!!res.accessToken && !!res.refreshToken && res.tokenType === 'Bearer', 'token pair returned');
    assert(!('passwordHash' in res.user), 'user sanitized');
    const d = devices.get(DEFAULT_PHONE_DEVICE_ID);
    assert(d && d.userId === 'owner-1' && d.platform === 'android', 'device registered to owner');
    const payload: any = jwt.decode(res.accessToken);
    assert(payload.deviceId === DEFAULT_PHONE_DEVICE_ID && payload.sub === 'owner-1' && payload.type === 'access', 'bound claims');

    const guard = new DeviceAuthGuard(svc);
    const req: any = { headers: { authorization: `Bearer ${res.accessToken}`, 'x-device-id': DEFAULT_PHONE_DEVICE_ID } };
    const ctx = { switchToHttp: () => ({ getRequest: () => req }) } as unknown as ExecutionContext;
    assert((await guard.canActivate(ctx)) === true, 'guard accepts');
    assert(req.user.id === 'owner-1', 'guard attaches owner');

    const req2: any = { headers: { authorization: `Bearer ${res.accessToken}`, 'x-device-id': 'device_win_other' } };
    const ctx2 = { switchToHttp: () => ({ getRequest: () => req2 }) } as unknown as ExecutionContext;
    await expectThrow(() => guard.canActivate(ctx2), ForbiddenException, 'guard rejects header mismatch');
  });

  await runTest('7. Refresh keeps working with device-token refresh token', async () => {
    const { prisma } = mockPrisma({ owner: { id: 'owner-1', email: 'owner@aiva.local' } });
    const svc = new AuthService(prisma, jwt, config(fullEnv));
    const res: any = await svc.authenticateDevice('device_win_abc123', PCA_KEY, { deviceName: 'PC-A box' });
    const refreshed: any = await svc.refreshToken(res.refreshToken, 'device_win_abc123');
    assert(!!refreshed.accessToken, 'refresh returns new access token');
    await expectThrow(() => svc.refreshToken(res.refreshToken, DEFAULT_PHONE_DEVICE_ID), UnauthorizedException, 'refresh on other device');
  });

  await runTest('8. Bootstraps a passwordless owner when no user exists (AIVA_OWNER_EMAIL)', async () => {
    const { prisma, state } = mockPrisma();
    const svc = new AuthService(prisma, jwt, config({ ...fullEnv, AIVA_OWNER_EMAIL: 'me@example.com' }));
    const res: any = await svc.authenticateDevice(DEFAULT_PHONE_DEVICE_ID, PHONE_KEY);
    assert(state.createdUsers === 1 && state.owner.email === 'me@example.com', 'owner created');
    assert(state.owner.passwordHash === null, 'no password set');
    assert(res.user.id === 'owner-new', 'tokens for new owner');
  });

  await runTest('9. Revoked device stays revoked even with a valid key (403)', async () => {
    const { prisma } = mockPrisma({ owner: { id: 'owner-1', email: 'o@a' }, revoked: [DEFAULT_PHONE_DEVICE_ID] });
    const svc = new AuthService(prisma, jwt, config(fullEnv));
    await expectThrow(() => svc.authenticateDevice(DEFAULT_PHONE_DEVICE_ID, PHONE_KEY), ForbiddenException, 'revoked');
  });

  console.log('\n==================================================');
  const failed = results.filter((r) => !r.passed).length;
  console.log(`TOTAL: ${results.length} | PASSED: ${results.length - failed} | FAILED: ${failed}`);
  console.log('==================================================\n');
  if (failed > 0) process.exit(1);
}

main().catch((e) => {
  console.error('Fatal test error:', e);
  process.exit(1);
});
