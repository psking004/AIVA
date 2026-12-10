/**
 * AI Controller - HTTP endpoints for AI Chat, Streaming, and Model Status
 */

import {
  Controller,
  Post,
  Get,
  Body,
  UseGuards,
  Request,
  Res,
  Optional,
  ForbiddenException,
  BadRequestException,
} from '@nestjs/common';
import { Response } from 'express';
import { AIVAService } from './aiva.service';
import { ModelRouterService } from './router/model-router.service';
import { MemoryOrchestrator } from './memory/memory-orchestrator.service';
import { DeviceAuthGuard } from '../modules/auth/guards/device-auth.guard';
import { IsString, IsOptional, IsObject, IsIn } from 'class-validator';

import { ComputeNodeService, type ComputeNodeRegistration } from './nodes/compute-node.service';
import { ComputeSchedulerService, WorkloadRequest } from './nodes/compute-scheduler.service';
import { RemoteAgentService, RemoteExecutionRequest } from './nodes/remote-agent.service';
import { FabricDispatchService } from './nodes/fabric-dispatch.service';
import { LanDiscoveryService } from './nodes/lan-discovery.service';

export class ChatRequestDto {
  @IsString()
  message!: string;

  @IsOptional()
  @IsString()
  conversationId?: string;

  @IsOptional()
  @IsString()
  strategy?: string;

  @IsOptional()
  @IsString()
  provider?: string;

  @IsOptional()
  @IsString()
  model?: string;

  /** 'voice' when the message is a spoken transcript; enables the VOICE MODE prompt section. */
  @IsOptional()
  @IsIn(['voice', 'text'])
  inputMode?: 'voice' | 'text';

  @IsOptional()
  @IsObject()
  options?: {
    temperature?: number;
    maxTokens?: number;
    strategy?: string;
    provider?: string;
    model?: string;
  };
}

@Controller('ai')
@UseGuards(DeviceAuthGuard)
export class AIController {
  constructor(
    private readonly aivaService: AIVAService,
    private readonly modelRouter: ModelRouterService,
    private readonly memoryOrchestrator: MemoryOrchestrator,
    private readonly computeNodeService: ComputeNodeService,
    private readonly computeScheduler: ComputeSchedulerService,
    private readonly remoteAgent: RemoteAgentService,
    private readonly fabricDispatch: FabricDispatchService,
    @Optional() private readonly lanDiscovery?: LanDiscoveryService,
  ) {}

  /**
   * Standard Chat Completion
   */
  @Post('chat')
  async chat(@Request() req: any, @Body() body: ChatRequestDto) {
    const userId = req.user?.id;
    const deviceId = req.deviceId || req.headers?.['x-device-id'] || 'none';
    const clientPlatform =
      (req.headers?.['x-client-platform'] as string) ||
      (req.headers?.['x-platform'] as string) ||
      'web';
    const requestId =
      (req.headers?.['x-request-id'] as string) ||
      `req_${Date.now()}_${Math.random().toString(36).substring(2, 7)}`;
    const mode = body.strategy || body.options?.strategy || 'default';
    const provider = body.provider || body.options?.provider;
    const model = body.model || body.options?.model;

    return this.aivaService.chat(userId, body.message, body.conversationId, {
      requestId,
      authenticated: !!req.user,
      deviceAuthorized: !!req.deviceId || deviceId !== 'none',
      route: '/ai/chat',
      mode,
      provider,
      model,
      clientPlatform,
      sourceDeviceId: deviceId,
      inputMode: body.inputMode === 'voice' ? 'voice' : 'text',
    });
  }

  /**
   * Server-Sent Events (SSE) Streaming Chat Completion
   */
  @Post('stream')
  async streamChat(
    @Request() req: any,
    @Body() body: ChatRequestDto,
    @Res() res: Response,
  ) {
    const userId = req.user.id;

    res.setHeader('Content-Type', 'text/event-stream');
    res.setHeader('Cache-Control', 'no-cache');
    res.setHeader('Connection', 'keep-alive');
    res.flushHeaders();

    const clientPlatform =
      (req.headers?.['x-client-platform'] as string) ||
      (req.headers?.['x-platform'] as string) ||
      'web';

    const streamOptions = {
      ...body.options,
      clientPlatform,
    };

    try {
      const response = await this.modelRouter.streamChat(
        [{ role: 'user', content: body.message }],
        (chunk: string) => {
          res.write(`data: ${JSON.stringify({ chunk })}\n\n`);
        },
        streamOptions,
      );

      // Record interaction turn in memory
      await this.memoryOrchestrator.writeBack({
        type: 'user_turn',
        userId,
        content: body.message,
      });

      await this.memoryOrchestrator.writeBack({
        type: 'assistant_turn',
        userId,
        content: response.content,
      });

      res.write(`data: ${JSON.stringify({ done: true, fullResponse: response.content })}\n\n`);
      res.end();
    } catch (error: any) {
      res.write(`data: ${JSON.stringify({ error: error.message })}\n\n`);
      res.end();
    }
  }

  /**
   * Get Model Router & Provider Health Status
   */
  @Get('status')
  async getStatus() {
    return this.modelRouter.getStatus();
  }

  /**
   * Get Memory Statistics for authenticated user
   */
  @Get('memory/stats')
  async getMemoryStats(@Request() req: any) {
    return this.memoryOrchestrator.getStats(req.user.id);
  }

  /**
   * Register or Update Node in AIVA Compute Fabric
   */
  @Post('fabric/register')
  async registerNode(
    @Request() req: any,
    @Body() body: Omit<ComputeNodeRegistration, 'lastHeartbeat'>,
  ) {
    // A device may only register itself. Identity comes from the verified token binding.
    if (!req.deviceId || body?.deviceId !== req.deviceId) {
      throw new ForbiddenException('Authenticated device cannot register a different device identity');
    }
    return this.computeNodeService.registerNode(body);
  }

  /**
   * Node Heartbeat Ping
   */
  @Post('fabric/heartbeat')
  async heartbeat(
    @Request() req: any,
    @Body()
    body: {
      deviceId: string;
      latencyMs?: number;
      lanAddress?: string;
      port?: number;
    },
  ) {
    if (!req.deviceId || body?.deviceId !== req.deviceId) {
      throw new ForbiddenException('Authenticated device cannot send heartbeats for a different device');
    }
    const success = this.computeNodeService.recordHeartbeat(
      body.deviceId,
      body.latencyMs,
      body.lanAddress,
      body.port,
    );
    return { success, deviceId: body.deviceId, timestamp: Date.now() };
  }

  /**
   * Direct Local LAN Node Health & Status Endpoint
   */
  @Get('fabric/lan/ping')
  async lanPing() {
    return {
      status: 'ONLINE',
      timestamp: Date.now(),
      nodeId: process.env.AIVA_NODE_ID || 'PC-A',
      nodeRole: process.env.AIVA_NODE_ROLE || 'AI_POWER_NODE',
      capabilities: ['CUDA', 'LOCAL_LLM', 'FAST_PATH', 'CODE_EXEC'],
    };
  }

  /**
   * Local Wi-Fi Discovery Status
   */
  @Get('fabric/discovery/status')
  async getDiscoveryStatus() {
    return this.lanDiscovery?.getDiscoveryStatus() || { active: false };
  }

  /**
   * Direct Local LAN Peer Reachability Probe
   */
  @Post('fabric/lan/probe')
  async probePeer(
    @Body()
    body: {
      targetIp: string;
      targetPort?: number;
      timeoutMs?: number;
    },
  ) {
    const ip = typeof body?.targetIp === 'string' ? body.targetIp.trim() : '';
    const isPrivateLanIp =
      /^127\.0\.0\.1$/.test(ip) ||
      /^10\.(25[0-5]|2[0-4]\d|1\d\d|[1-9]?\d)\.(25[0-5]|2[0-4]\d|1\d\d|[1-9]?\d)\.(25[0-5]|2[0-4]\d|1\d\d|[1-9]?\d)$/.test(ip) ||
      /^192\.168\.(25[0-5]|2[0-4]\d|1\d\d|[1-9]?\d)\.(25[0-5]|2[0-4]\d|1\d\d|[1-9]?\d)$/.test(ip) ||
      /^172\.(1[6-9]|2\d|3[0-1])\.(25[0-5]|2[0-4]\d|1\d\d|[1-9]?\d)\.(25[0-5]|2[0-4]\d|1\d\d|[1-9]?\d)$/.test(ip);
    if (!isPrivateLanIp) {
      throw new BadRequestException('targetIp must be a private LAN IPv4 address');
    }
    const port = body.targetPort ?? 10000;
    if (!Number.isInteger(port) || port < 1 || port > 65535) {
      throw new BadRequestException('targetPort must be an integer between 1 and 65535');
    }
    const timeout = Math.min(Math.max(Number(body.timeoutMs) || 1500, 100), 5000);
    const t0 = Date.now();

    return new Promise((resolve) => {
      const net = require('net');
      const socket = new net.Socket();
      socket.setTimeout(timeout);

      socket.on('connect', () => {
        const latencyMs = Date.now() - t0;
        socket.destroy();
        this.computeNodeService.recordLanReachability(body.targetIp, true, 'ALLOW');
        resolve({
          reachable: true,
          targetIp: body.targetIp,
          port,
          latencyMs,
          firewallStatus: 'ALLOW',
        });
      });

      socket.on('timeout', () => {
        socket.destroy();
        this.computeNodeService.recordLanReachability(body.targetIp, false, 'RESTRICTED');
        resolve({
          reachable: false,
          targetIp: body.targetIp,
          port,
          latencyMs: Date.now() - t0,
          firewallStatus: 'RESTRICTED',
          error: 'Connection timed out (firewall restriction or offline)',
        });
      });

      socket.on('error', (err: any) => {
        socket.destroy();
        this.computeNodeService.recordLanReachability(body.targetIp, false, 'RESTRICTED');
        resolve({
          reachable: false,
          targetIp: body.targetIp,
          port,
          latencyMs: Date.now() - t0,
          firewallStatus: 'RESTRICTED',
          error: err?.message || 'Connection error',
        });
      });

      socket.connect(port, body.targetIp);
    });
  }

  /**
   * Get Live Compute Fabric Nodes & Telemetry
   */
  @Get('fabric/nodes')
  async getFabricNodes() {
    return this.computeNodeService.listNodes();
  }

  /**
   * Schedule Workload across Compute Fabric
   */
  @Post('fabric/schedule')
  async scheduleWorkload(@Body() body: WorkloadRequest) {
    return this.computeScheduler.schedule(body);
  }

  /**
   * Update Node Telemetry Heartbeat
   */
  @Post('fabric/telemetry')
  async updateTelemetry(
    @Request() req: any,
    @Body()
    body: {
      nodeId: string;
      cpuUtilizationPercent?: number;
      gpuUtilizationPercent?: number;
      vramUsedMb?: number;
      ramUsedGb?: number;
      status?: 'ONLINE' | 'BUSY' | 'OFFLINE';
    },
  ) {
    const own = req.deviceId ? this.computeNodeService.getNode(req.deviceId) : null;
    if (!own || own.nodeId !== body?.nodeId) {
      throw new ForbiddenException('Authenticated device cannot report telemetry for another node');
    }
    return this.computeNodeService.updateTelemetry(own.deviceId, body);
  }

  /**
   * Execute Remote Capability through Protected Remote Agent
   */

  /**
   * Poll for work assigned to the authenticated compute node.
   */
  @Post('fabric/work/poll')
  async pollFabricWork(
    @Request() req: any,
    @Body() body: {
      nodeId: 'PC-A' | 'PC-B' | 'ANDROID' | 'CLOUD';
    },
  ) {
    const deviceId = req.deviceId;

    if (!deviceId) {
      throw new ForbiddenException('Authenticated device ID is required');
    }

    if (!body?.nodeId) {
      throw new BadRequestException('nodeId is required');
    }

    const node = this.computeNodeService.getNode(deviceId);

    if (!node) {
      throw new ForbiddenException('Device is not registered with the compute fabric');
    }

    if (node.nodeId !== body.nodeId) {
      throw new ForbiddenException('Authenticated device/node mismatch');
    }

    if (node.status !== 'ONLINE') {
      return {
        work: null,
        reason: 'NODE_OFFLINE',
        timestamp: Date.now(),
      };
    }

    const work = this.fabricDispatch.pollWork(
      body.nodeId,
      deviceId,
    );

    return {
      work,
      reason: work ? 'WORK_CLAIMED' : 'NO_WORK',
      timestamp: Date.now(),
    };
  }

  /**
   * Submit successful node execution.
   */
  @Post('fabric/work/complete')
  async completeFabricWork(
    @Request() req: any,
    @Body()
    body: {
      requestId: string;
      result?: {
        content?: string;
        model?: string;
        provider?: string;
        latencyMs?: number;
      };
    },
  ) {
    const deviceId = req.deviceId;

    if (!deviceId) {
      throw new ForbiddenException('Authenticated device ID is required');
    }

    if (!body?.requestId) {
      throw new BadRequestException('requestId is required');
    }

    const work = this.fabricDispatch.completeWork(
      body.requestId,
      deviceId,
      body.result,
    );

    return {
      success: true,
      requestId: work.requestId,
      status: work.status,
      result: work.result,
      timestamp: Date.now(),
    };
  }

  /**
   * Submit failed node execution.
   */
  @Post('fabric/work/fail')
  async failFabricWork(
    @Request() req: any,
    @Body()
    body: {
      requestId: string;
      error: string;
    },
  ) {
    const deviceId = req.deviceId;

    if (!deviceId) {
      throw new ForbiddenException('Authenticated device ID is required');
    }

    if (!body?.requestId) {
      throw new BadRequestException('requestId is required');
    }

    const work = this.fabricDispatch.failWork(
      body.requestId,
      deviceId,
      body.error || 'Unknown node execution error',
    );

    return {
      success: true,
      requestId: work.requestId,
      status: work.status,
      error: work.error,
      timestamp: Date.now(),
    };
  }

  @Post('remote/execute')
  async executeRemoteCapability(@Request() req: any, @Body() body: RemoteExecutionRequest) {
    if (!req.deviceId || (body?.sourceDeviceId && body.sourceDeviceId !== req.deviceId)) {
      throw new ForbiddenException('Authenticated device cannot spoof sourceDeviceId');
    }
    return this.remoteAgent.executeRemoteCapability({
      ...body,
      sourceDeviceId: req.deviceId,
    });
  }
}
