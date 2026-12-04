/**
 * AIVA Mobile - Android Node Identity Service
 *
 * Bridge wrapper for native Android Node Identity & KeyStore-backed authentication.
 * Interfaces with PC-B Task Gateway (:5051).
 *
 * Security:
 * - Credentials are encrypted via AndroidKeyStore and never logged to console/dev tools.
 * - Enforces anti-replay timestamp skew and cryptographic nonces.
 */

import { NativeModules, Platform } from 'react-native';

const { AivaNodeModule } = NativeModules;

export interface AndroidNodeIdentity {
  node_id: string;
  name: string;
  hostname: string;
  platform: string;
  capabilities: string[];
  runtime_version: string;
  status: string;
  transport_url?: string;
  last_heartbeat: number;
  current_workload: number;
}

export interface NodePublicStatus {
  node_id: string;
  installation_id: string;
  name: string;
  hostname: string;
  platform: string;
  runtime_version: string;
  registration_state: 'UNREGISTERED' | 'REGISTERED' | 'REVOKED';
  registered_gateway: string | null;
  token_provisioned: boolean;
}

export interface NodeRegistrationResult {
  success: boolean;
  node_id: string;
  status: string;
  gateway_url: string;
}

export class AndroidNodeIdentityService {
  /**
   * Retrieves Node Identity structure matching Python NodeIdentity schema.
   */
  public async getIdentity(): Promise<AndroidNodeIdentity | null> {
    if (Platform.OS !== 'android' || !AivaNodeModule?.getIdentity) {
      return null;
    }
    try {
      const identity = await AivaNodeModule.getIdentity();
      return identity as AndroidNodeIdentity;
    } catch (err: any) {
      console.warn('[NodeIdentity] Error retrieving identity:', err?.message);
      return null;
    }
  }

  /**
   * Retrieves public node status with zero credential exposure.
   */
  public async getPublicStatus(): Promise<NodePublicStatus | null> {
    if (Platform.OS !== 'android' || !AivaNodeModule?.getPublicStatus) {
      return null;
    }
    try {
      const status = await AivaNodeModule.getPublicStatus();
      return status as NodePublicStatus;
    } catch (err: any) {
      console.warn('[NodeIdentity] Error retrieving public status:', err?.message);
      return null;
    }
  }

  /**
   * Registers Android node identity with the PC-B Central Gateway (:5051).
   */
  public async registerWithGateway(gatewayUrl: string): Promise<NodeRegistrationResult> {
    if (Platform.OS !== 'android' || !AivaNodeModule?.registerWithGateway) {
      throw new Error('AivaNodeModule is not available on this platform');
    }
    console.log(`[NodeIdentity] Registering Android node with gateway: ${gatewayUrl}`);
    const res = await AivaNodeModule.registerWithGateway(gatewayUrl);
    console.log(`[NodeIdentity] Successfully registered node [${res.node_id}]`);
    return res as NodeRegistrationResult;
  }

  /**
   * Prepares authenticated HTTP headers with anti-replay signature.
   */
  public async createAuthHeaders(): Promise<Record<string, string>> {
    if (Platform.OS !== 'android' || !AivaNodeModule?.createAuthHeaders) {
      return {};
    }
    return await AivaNodeModule.createAuthHeaders();
  }

  /**
   * Rotates cluster authentication token.
   */
  public async rotateToken(newToken: string): Promise<boolean> {
    if (Platform.OS !== 'android' || !AivaNodeModule?.rotateClusterToken) {
      return false;
    }
    return await AivaNodeModule.rotateClusterToken(newToken);
  }

  /**
   * Revokes node identity and wipes stored credentials.
   */
  public async revokeIdentity(): Promise<boolean> {
    if (Platform.OS !== 'android' || !AivaNodeModule?.revokeIdentity) {
      return false;
    }
    return await AivaNodeModule.revokeIdentity();
  }

  /**
   * Starts periodic outbound heartbeat and telemetry reporting to Gateway.
   */
  public async startHeartbeat(gatewayUrl: string): Promise<boolean> {
    if (Platform.OS !== 'android' || !AivaNodeModule?.startHeartbeat) {
      return false;
    }
    return await AivaNodeModule.startHeartbeat(gatewayUrl);
  }

  /**
   * Stops heartbeat worker.
   */
  public async stopHeartbeat(): Promise<boolean> {
    if (Platform.OS !== 'android' || !AivaNodeModule?.stopHeartbeat) {
      return false;
    }
    return await AivaNodeModule.stopHeartbeat();
  }

  /**
   * Retrieves live heartbeat state and last reported telemetry.
   */
  public async getHeartbeatStatus(): Promise<any> {
    if (Platform.OS !== 'android' || !AivaNodeModule?.getHeartbeatStatus) {
      return null;
    }
    return await AivaNodeModule.getHeartbeatStatus();
  }

  /**
   * Collects instantaneous device telemetry (battery, RAM, network, mode).
   */
  public async collectTelemetry(): Promise<any> {
    if (Platform.OS !== 'android' || !AivaNodeModule?.collectTelemetry) {
      return null;
    }
    return await AivaNodeModule.collectTelemetry();
  }

  /**
   * Starts outbound task polling worker to receive and execute swarm tasks from Gateway.
   */
  public async startTaskWorker(gatewayUrl: string): Promise<boolean> {
    if (Platform.OS !== 'android' || !AivaNodeModule?.startTaskWorker) {
      return false;
    }
    return await AivaNodeModule.startTaskWorker(gatewayUrl);
  }

  /**
   * Stops task polling worker.
   */
  public async stopTaskWorker(): Promise<boolean> {
    if (Platform.OS !== 'android' || !AivaNodeModule?.stopTaskWorker) {
      return false;
    }
    return await AivaNodeModule.stopTaskWorker();
  }

  /**
   * Retrieves live task polling worker status and metrics.
   */
  public async getTaskWorkerStatus(): Promise<any> {
    if (Platform.OS !== 'android' || !AivaNodeModule?.getTaskWorkerStatus) {
      return null;
    }
    return await AivaNodeModule.getTaskWorkerStatus();
  }

  /**
   * Directly executes a controlled task locally and returns execution receipt.
   */
  public async executeTaskLocally(taskJsonStr: string): Promise<any> {
    if (Platform.OS !== 'android' || !AivaNodeModule?.executeTaskLocally) {
      throw new Error('AivaNodeModule.executeTaskLocally is not available on this platform');
    }
    return await AivaNodeModule.executeTaskLocally(taskJsonStr);
  }

  /**
   * Creates a local approval grant for an L2 task.
   */
  public async createApprovalGrant(taskId: string, capability: string, action: string): Promise<any> {
    if (Platform.OS !== 'android' || !AivaNodeModule?.createApprovalGrant) {
      return null;
    }
    return await AivaNodeModule.createApprovalGrant(taskId, capability, action);
  }

  /**
   * Records a local user denial for an L2 task.
   */
  public async recordDenial(taskId: string, capability: string = '', action: string = ''): Promise<boolean> {
    if (Platform.OS !== 'android' || !AivaNodeModule?.recordDenial) {
      return false;
    }
    return await AivaNodeModule.recordDenial(taskId, capability, action);
  }

  /**
   * Configures local approval gate policy.
   */
  public async setApprovalPolicy(policyName: 'MANUAL' | 'ALWAYS_DENY' | 'AUTO_APPROVE_TESTING'): Promise<string | null> {
    if (Platform.OS !== 'android' || !AivaNodeModule?.setApprovalPolicy) {
      return null;
    }
    return await AivaNodeModule.setApprovalPolicy(policyName);
  }
}

export const androidNodeIdentityService = new AndroidNodeIdentityService();
