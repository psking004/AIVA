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

console.log(`\nTOTAL: ${total} | PASSED: ${passed} | FAILED: ${total - passed}`);
if (passed !== total) process.exit(1);
