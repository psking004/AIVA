/**
 * Regression: scheduler must never route to Ollama on a node that advertises no models,
 * and must never invent a model name. Android with both PCs offline must go to cloud.
 */
import { ComputeNodeService } from './compute-node.service';
import { ComputeSchedulerService } from './compute-scheduler.service';
import { AivaPolicyEngine } from '../policy/aiva-policy-engine';
import { ConfigService } from '@nestjs/config';

function assert(c: boolean, m: string) {
  if (!c) throw new Error(`Assertion failed: ${m}`);
}

const config = { get: (k: string, d?: any) => (k === 'MAX_GPU_LOAD' ? 90 : d) } as unknown as ConfigService;
const policy = new AivaPolicyEngine();

function pcA(models: string[]) {
  return {
    deviceId: 'device_pc_a_test',
    deviceName: 'pc-a',
    nodeId: 'PC-A' as const,
    nodeRole: 'AI_POWER_NODE' as const,
    cpu: { model: 'i5', cores: 16, utilizationPercent: 10 },
    memory: { totalGb: 32, availableGb: 20 },
    gpu: { hasCuda: true, deviceCount: 1, deviceName: 'RTX 3050', vramMb: 8192, utilizationPercent: 10 },
    models,
    ttsEngines: [],
    capabilities: ['INFERENCE'],
    status: 'ONLINE' as const,
  };
}

let passed = 0;
let total = 0;
function test(name: string, fn: () => void) {
  total++;
  try {
    fn();
    passed++;
    console.log(`  ✓ PASS: ${name}`);
  } catch (e: any) {
    console.error(`  ✗ FAIL: ${name}\n    ${e.message}`);
  }
}

test('PC-A online with NO models is not used for heavy desktop inference', () => {
  const ns = new ComputeNodeService();
  const s = new ComputeSchedulerService(ns, policy, config);
  ns.registerNode(pcA([]));
  const d = s.schedule({ type: 'HEAVY_INFERENCE', sourceDeviceId: 'x', sourceDeviceType: 'desktop', privacyLevel: 'STANDARD' });
  assert(d.targetNode === 'CLOUD', `expected CLOUD, got ${d.targetNode}`);
});

test('PRIVATE workload with model-less PC-A is rejected, not sent to cloud or invented model', () => {
  const ns = new ComputeNodeService();
  const s = new ComputeSchedulerService(ns, policy, config);
  ns.registerNode(pcA([]));
  const d = s.schedule({ type: 'HEAVY_INFERENCE', sourceDeviceId: 'x', sourceDeviceType: 'desktop', privacyLevel: 'PRIVATE' });
  assert(d.provider === 'local' && d.model === 'none', `got ${d.provider}/${d.model}`);
});

test('PC-A with a real model uses that exact model name', () => {
  const ns = new ComputeNodeService();
  const s = new ComputeSchedulerService(ns, policy, config);
  ns.registerNode(pcA(['qwen3:8b']));
  const d = s.schedule({ type: 'HEAVY_INFERENCE', sourceDeviceId: 'x', sourceDeviceType: 'desktop', privacyLevel: 'STANDARD' });
  assert(d.targetNode === 'PC-A' && d.model === 'qwen3:8b', `got ${d.targetNode}/${d.model}`);
});

test('Android with both PCs offline routes to cloud Gemini, never Ollama', () => {
  const ns = new ComputeNodeService();
  const s = new ComputeSchedulerService(ns, policy, config);
  const d = s.schedule({ type: 'AI_INFERENCE', sourceDeviceId: 'device_android_iqoo_neo_10', sourceDeviceType: 'android', privacyLevel: 'STANDARD' });
  assert(d.provider === 'gemini' && d.targetNode === 'CLOUD', `got ${d.provider}/${d.targetNode}`);
});


function pcB(bench?: { model: string; tokensPerSecond: number; measuredAt: number }, models = ['qwen3:4b']) {
  return {
    deviceId: 'device_pc_b_test',
    deviceName: 'pc-b',
    nodeId: 'PC-B' as const,
    nodeRole: 'CPU_LOCAL_NODE' as const,
    cpu: { model: 'i5', cores: 10, utilizationPercent: 10 },
    memory: { totalGb: 16, availableGb: 10 },
    gpu: { hasCuda: false, deviceCount: 0, deviceName: 'none', vramMb: 0, utilizationPercent: 0 },
    models,
    benchmark: bench,
    ttsEngines: [],
    capabilities: ['LIGHT_INFERENCE'],
    status: 'ONLINE' as const,
  };
}
const light = { type: 'LIGHT_INFERENCE' as const, sourceDeviceId: 'x', sourceDeviceType: 'desktop' as const, privacyLevel: 'STANDARD' as const };
const route = (b?: any, models?: string[]) => {
  const ns = new ComputeNodeService();
  const s = new ComputeSchedulerService(ns, policy, config);
  ns.registerNode(pcB(b, models));
  return s.schedule(light);
};

test('PC-B without a benchmark does not get local inference', () => {
  assert(route(undefined).targetNode === 'CLOUD', 'must go to cloud');
});
test('PC-B with a too-slow benchmark does not get local inference', () => {
  assert(route({ model: 'qwen3:4b', tokensPerSecond: 1.5, measuredAt: Date.now() }).targetNode === 'CLOUD', 'slow -> cloud');
});
test('PC-B with a stale benchmark does not get local inference', () => {
  assert(route({ model: 'qwen3:4b', tokensPerSecond: 12, measuredAt: Date.now() - 48 * 3600_000 }).targetNode === 'CLOUD', 'stale -> cloud');
});
test('PC-B benchmark for a model it does not advertise is discarded', () => {
  assert(route({ model: 'qwen3:70b', tokensPerSecond: 50, measuredAt: Date.now() }).targetNode === 'CLOUD', 'unadvertised model -> cloud');
});
test('PC-B with a fresh passing benchmark gets local inference on the benchmarked model', () => {
  const d = route({ model: 'qwen3:4b', tokensPerSecond: 9, measuredAt: Date.now() });
  assert(d.targetNode === 'PC-B' && d.model === 'qwen3:4b', `got ${d.targetNode}/${d.model}`);
});

console.log(`\nTOTAL: ${total} | PASSED: ${passed} | FAILED: ${total - passed}`);
if (passed !== total) process.exit(1);
