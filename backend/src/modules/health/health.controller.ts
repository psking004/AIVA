/**
 * Health Controller
 *
 * Three tiers, deliberately separated:
 *  - GET /health          LIVENESS  (public): process is running. No dependency calls, no details.
 *  - GET /health/ready    READINESS (public): required dependency (database) reachable.
 *                         Returns HTTP 503 when not ready. Boolean only, no error text.
 *  - GET /health/details  DIAGNOSTICS (authenticated device): dependency + provider detail.
 *  - GET /health/providers PROVIDER STATUS (authenticated device).
 *
 * Public endpoints never expose secrets, error messages, hostnames, model names or provider config.
 * Authentication is NOT bypassed globally: only the two minimal probes are public.
 */

import { Controller, Get, ServiceUnavailableException, UseGuards } from '@nestjs/common';
import { PrismaService } from '../../database/prisma.service';
import { RedisService } from '../../cache/redis.service';
import { ModelRouterService } from '../../ai/router/model-router.service';
import { checkHealth, checkReadiness } from '../../utils/health';
import { DeviceAuthGuard } from '../auth/guards/device-auth.guard';

@Controller('health')
export class HealthController {
  constructor(
    private readonly prisma: PrismaService,
    private readonly redis: RedisService,
    private readonly modelRouter: ModelRouterService,
  ) {}

  /** Liveness: cheap, dependency-free, safe for platform health checks. */
  @Get()
  getLiveness() {
    return { status: 'ok', timestamp: new Date().toISOString() };
  }

  /** Readiness: database reachable. 503 when not ready. */
  @Get('ready')
  async getReadiness() {
    const isReady = await checkReadiness(this.prisma, this.redis);
    if (!isReady) {
      throw new ServiceUnavailableException({ ready: false, timestamp: new Date().toISOString() });
    }
    return { ready: true, timestamp: new Date().toISOString() };
  }

  /** Authenticated diagnostics (database, cache, AI providers). */
  @Get('details')
  @UseGuards(DeviceAuthGuard)
  async getDetails() {
    return checkHealth(this.prisma, this.redis, this.modelRouter);
  }

  @Get('providers')
  @UseGuards(DeviceAuthGuard)
  async getProviders() {
    return this.modelRouter.getStatus();
  }
}
