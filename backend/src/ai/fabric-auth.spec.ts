/**
 * Regression: fabric endpoints must bind node identity to the token-verified device
 * (req.deviceId), never to a client-supplied body field.
 */
import { BadRequestException, ForbiddenException } from '@nestjs/common';
import { AIController } from './ai.controller';
import { ComputeNodeService } from './nodes/compute-node.service';

function assert(c: boolean, m: string) {
  if (!c) throw new Error(`Assertion failed: ${m}`);
}

const reg = (deviceId: string, nodeId: 'PC-A' | 'PC-B', models: string[] = ['m1']) => ({
  deviceId,
  deviceName: deviceId,
  nodeId,
  nodeRole: nodeId === 'PC-A' ? ('AI_POWER_NODE' as const) : ('CPU_LOCAL_NODE' as const),
  cpu: { model: 'i5', cores: 10, utilizationPercent: 5 },
  memory: { totalGb: 16, availableGb: 8 },
  gpu: { hasCuda: false, deviceCount: 0, deviceName: 'none', vramMb: 0, utilizationPercent: 0 },
  models,
  ttsEngines: [],
  capabilities: [],
  status: 'ONLINE' as const,
});

function controller() {
  const nodes = new ComputeNodeService();
  const c = new AIController({} as any, {} as any, {} as any, nodes, {} as any, {} as any, {} as any);
  return { c, nodes };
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
async function rejects(fn: () => Promise<any>): Promise<boolean> {
  try {
    await fn();
    return false;
  } catch (e) {
    return e instanceof ForbiddenException;
  }
}

(async () => {
  await test('register: device can register itself', async () => {
    const { c, nodes } = controller();
    await c.registerNode({ deviceId: 'dev-a' } as any, reg('dev-a', 'PC-A'));
    assert(!!nodes.getNode('dev-a'), 'node should be registered');
  });

  await test('register: device cannot register as another device', async () => {
    const { c, nodes } = controller();
    assert(await rejects(() => c.registerNode({ deviceId: 'dev-b' } as any, reg('dev-a', 'PC-A'))), 'must be Forbidden');
    assert(!nodes.getNode('dev-a'), 'spoofed node must not exist');
  });

  await test('register: missing authenticated device is rejected', async () => {
    const { c } = controller();
    assert(await rejects(() => c.registerNode({} as any, reg('dev-a', 'PC-A'))), 'must be Forbidden');
  });

  await test('heartbeat: cannot keep another device alive', async () => {
    const { c, nodes } = controller();
    await c.registerNode({ deviceId: 'dev-a' } as any, reg('dev-a', 'PC-A'));
    const before = nodes.getNode('dev-a')!.lastHeartbeat;
    assert(await rejects(() => c.heartbeat({ deviceId: 'dev-b' } as any, { deviceId: 'dev-a' })), 'must be Forbidden');
    assert(nodes.getNode('dev-a')!.lastHeartbeat === before, 'heartbeat must not change');
  });

  await test('heartbeat: unregistered device gets success=false (no fake online)', async () => {
    const { c } = controller();
    const r = await c.heartbeat({ deviceId: 'ghost' } as any, { deviceId: 'ghost' });
    assert(r.success === false, 'unregistered heartbeat must not succeed');
  });

  await test('telemetry: device cannot report telemetry for another node', async () => {
    const { c, nodes } = controller();
    await c.registerNode({ deviceId: 'dev-a' } as any, reg('dev-a', 'PC-A'));
    await c.registerNode({ deviceId: 'dev-b' } as any, reg('dev-b', 'PC-B'));
    assert(
      await rejects(() => c.updateTelemetry({ deviceId: 'dev-b' } as any, { nodeId: 'PC-A', gpuUtilizationPercent: 99 })),
      'must be Forbidden',
    );
    assert((nodes.getNode('dev-a')!.gpu.utilizationPercent ?? 0) === 0, 'PC-A telemetry must be untouched');
  });

  await test('telemetry: device can report its own telemetry', async () => {
    const { c, nodes } = controller();
    await c.registerNode({ deviceId: 'dev-a' } as any, reg('dev-a', 'PC-A'));
    await c.updateTelemetry({ deviceId: 'dev-a' } as any, { nodeId: 'PC-A', cpuUtilizationPercent: 33 });
    assert(nodes.getNode('dev-a')!.cpu.utilizationPercent === 33, 'own telemetry should apply');
  });

  await test('remote/execute rejects spoofed sourceDeviceId and binds to req.deviceId', async () => {
    let capturedSource: string | undefined;
    const remoteAgentMock = {
      executeRemoteCapability: async (req: any) => {
        capturedSource = req.sourceDeviceId;
        return { status: 'SUCCEEDED', requestId: req.requestId };
      },
    };
    const nodes = new ComputeNodeService();
    const c = new AIController({} as any, {} as any, {} as any, nodes, {} as any, remoteAgentMock as any, {} as any);

    assert(
      await rejects(() =>
        c.executeRemoteCapability(
          { deviceId: 'dev-a' } as any,
          { sourceDeviceId: 'dev-b', targetNodeId: 'PC-A', capability: 'SYSTEM_INFO' } as any
        )
      ),
      'spoofing sourceDeviceId must be rejected with ForbiddenException'
    );

    await c.executeRemoteCapability(
      { deviceId: 'dev-a' } as any,
      { targetNodeId: 'PC-A', capability: 'SYSTEM_INFO', requestId: 'r1' } as any
    );
    assert(capturedSource === 'dev-a', `expected sourceDeviceId bound to dev-a, got ${capturedSource}`);
  });

  await test('fabric/work/poll ignores unverified x-device-id header and throws ForbiddenException', async () => {
    const { c } = controller();
    let threwForbidden = false;
    try {
      await c.pollFabricWork({ headers: { 'x-device-id': 'dev-a' } } as any, { nodeId: 'PC-A' });
    } catch (e) {
      threwForbidden = e instanceof ForbiddenException;
    }
    assert(threwForbidden, 'pollFabricWork without req.deviceId must throw ForbiddenException');
  });

  await test('fabric/lan/probe rejects non-LAN / cloud-metadata SSRF targets', async () => {
    const { c } = controller();
    for (const targetIp of ['169.254.169.254', '8.8.8.8', 'localhost']) {
      let threwBadReq = false;
      try {
        await c.probePeer({ targetIp, targetPort: 80 });
      } catch (e) {
        threwBadReq = e instanceof BadRequestException;
      }
      assert(threwBadReq, `probePeer must reject non-LAN IP ${targetIp} with BadRequestException`);
    }
  });

  console.log(`\nTOTAL: ${total} | PASSED: ${passed} | FAILED: ${total - passed}`);
  if (passed !== total) process.exit(1);
})();
