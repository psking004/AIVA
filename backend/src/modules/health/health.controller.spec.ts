/**
 * Regression: public health endpoints must be minimal and leak nothing; detailed diagnostics need auth.
 */
import { ServiceUnavailableException } from '@nestjs/common';
import { HealthController } from './health.controller';
import { DeviceAuthGuard } from '../auth/guards/device-auth.guard';

function assert(c: boolean, m: string) {
  if (!c) throw new Error(`Assertion failed: ${m}`);
}

let passed = 0;
let total = 0;
async function test(name: string, fn: () => Promise<void>) {
  total++;
  try {
    await fn();
    passed++;
    console.log(`  ✓ PASS: ${name}`);
  } catch (e: any) {
    console.error(`  ✗ FAIL: ${name}\n    ${e.message}`);
  }
}

(async () => {
  const boom: any = new Proxy({}, { get: () => () => { throw new Error('dependency must not be touched by liveness'); } });

  await test('liveness touches no dependency and exposes only status+timestamp', async () => {
    const c = new HealthController(boom, boom, boom);
    const r: any = c.getLiveness();
    assert(r.status === 'ok', 'status ok');
    assert(Object.keys(r).sort().join(',') === 'status,timestamp', `unexpected fields: ${Object.keys(r)}`);
  });

  await test('readiness returns ready:true when database answers', async () => {
    const prisma: any = { user: { findFirst: async () => ({ id: 'x' }) } };
    const r: any = await new HealthController(prisma, boom, boom).getReadiness();
    assert(r.ready === true, 'ready');
  });

  await test('readiness returns HTTP 503 and no error text when database is down', async () => {
    const prisma: any = { user: { findFirst: async () => { throw new Error('postgres://user:secret@host/db refused'); } } };
    let err: any;
    try { await new HealthController(prisma, boom, boom).getReadiness(); } catch (e) { err = e; }
    assert(err instanceof ServiceUnavailableException, 'must be 503');
    assert(!JSON.stringify(err.getResponse()).includes('secret'), 'must not leak error text');
  });

  await test('details and providers endpoints are protected by DeviceAuthGuard', async () => {
    const proto = HealthController.prototype as any;
    for (const m of ['getDetails', 'getProviders']) {
      const guards = Reflect.getMetadata('__guards__', proto[m]) || [];
      assert(guards.includes(DeviceAuthGuard), `${m} must use DeviceAuthGuard`);
    }
    for (const m of ['getLiveness', 'getReadiness']) {
      const guards = Reflect.getMetadata('__guards__', proto[m]) || [];
      assert(guards.length === 0, `${m} must stay public and minimal`);
    }
  });

  console.log(`\nTOTAL: ${total} | PASSED: ${passed} | FAILED: ${total - passed}`);
  if (passed !== total) process.exit(1);
})();
