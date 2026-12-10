/**
 * AIVA Mobile API Client
 *
 * Communicates with the user's private AIVA Cloud Backend.
 * Features:
 * - Persistent sandboxed storage (FileSystem.documentDirectory)
 * - Automatic token discovery, loading, and persistence
 * - Automatic JWT bearer auth and proactive token refresh on HTTP 401
 * - Direct authenticated AI route: /ai/chat
 * - Zero LLM vendor keys exist on client
 */

import axios, { AxiosInstance } from 'axios';
import { Platform } from 'react-native';
import { aivaVoiceService } from '../voice/voice.service';

declare const process: any;

// Production Render private cloud domain
export const DEFAULT_AIVA_URL =
  (typeof process !== 'undefined' && process.env?.EXPO_PUBLIC_AIVA_API_URL) ||
  'https://aiva-yitg.onrender.com';

// Persistent Device Identifier for Android Client (iQOO Neo 10)
export const DEFAULT_DEVICE_ID = 'device_android_iqoo_neo_10';

// SECURITY: no credentials exist in source or in EXPO_PUBLIC_* variables. There is no human login:
// the APK carries a per-device key injected at build time (BuildConfig.AIVA_DEVICE_KEY, from the
// AIVA_DEVICE_KEY Gradle property / env var), which authenticateDevice() trades at POST /auth/device-token
// for a device-bound token pair. Tokens are persisted only in the Android Keystore-backed vault.

export type DevicePairingStatus = 'unknown' | 'paired' | 'not_paired' | 'offline';

class AivaApiClient {
  private client: AxiosInstance;
  private accessToken: string | null = null;
  private refreshToken: string | null = null;
  private deviceId: string = DEFAULT_DEVICE_ID;
  private baseUrl: string = DEFAULT_AIVA_URL;
  private isInitialized = false;

  constructor() {
    this.client = axios.create({
      baseURL: this.baseUrl,
      timeout: 25000,
      headers: {
        'Content-Type': 'application/json',
        'x-device-id': this.deviceId,
        'x-client-platform': 'android',
      },
    });

    // Cloud natural voice (POST /voice/speak) reads the live URL/token/device id through this provider.
    // A setter (instead of voice.service importing this module) avoids a circular import.
    aivaVoiceService.setCloudVoiceProvider(() =>
      this.accessToken
        ? {
            url: this.baseUrl,
            token: this.accessToken,
            deviceId: this.deviceId,
            refreshAuth: async () => (await this.refreshTokens()) || this.authenticateDevice(),
          }
        : null
    );

    // Attach Authorization header dynamically
    this.client.interceptors.request.use((config) => {
      if (this.accessToken) {
        config.headers.Authorization = `Bearer ${this.accessToken}`;
      }
      config.headers['x-device-id'] = this.deviceId;
      config.headers['x-client-platform'] = 'android';
      return config;
    });

    // Auto-refresh token on 401
    this.client.interceptors.response.use(
      (response) => response,
      async (error) => {
        const originalRequest = error.config;
        if (error.response?.status === 401 && !originalRequest._retry && this.refreshToken) {
          originalRequest._retry = true;
          try {
            console.log('[AIVA Client] HTTP 401 received. Attempting automatic token refresh...');
            const refreshRes = await axios.post(
              `${this.baseUrl}/auth/refresh`,
              {
                refreshToken: this.refreshToken,
              },
              {
                headers: {
                  'x-device-id': this.deviceId,
                  'x-client-platform': 'android',
                },
                timeout: 10000,
              }
            );

            if (refreshRes.data?.accessToken) {
              this.accessToken = refreshRes.data.accessToken;
              if (refreshRes.data.refreshToken) {
                this.refreshToken = refreshRes.data.refreshToken;
              }
              await this.persistTokensToDisk();
              console.log('[AIVA Client] Token refreshed & securely stored in app sandbox.');

              originalRequest.headers.Authorization = `Bearer ${this.accessToken}`;
              return this.client(originalRequest);
            }
          } catch (refreshErr: any) {
            console.warn('[AIVA Client] Automatic token refresh failed (HTTP ' + (refreshErr?.response?.status ?? 'network') + ')');
            // Revoked/invalid credentials: wipe them and fail closed. Network errors keep the tokens.
            const st = refreshErr?.response?.status;
            if (st === 401 || st === 403) {
              await this.clearSession();
            }
          }
        }
        // No usable refresh token: silently re-authenticate with the device key once, then retry.
        if (error.response?.status === 401 && !originalRequest._deviceRetry) {
          originalRequest._deviceRetry = true;
          if (await this.authenticateDevice()) {
            originalRequest.headers.Authorization = `Bearer ${this.accessToken}`;
            return this.client(originalRequest);
          }
        }
        return Promise.reject(error);
      }
    );

    // Initialize stored tokens asynchronously
    this.loadTokensFromDisk().catch(() => {});
  }

  /**
   * Load securely stored tokens from Android private sandbox
   */
  public async loadTokensFromDisk(): Promise<boolean> {
    try {
      const stored = await aivaVoiceService.getStoredTokens();
      if (stored?.accessToken) {
        this.accessToken = stored.accessToken;
        if (stored.refreshToken) this.refreshToken = stored.refreshToken;
        console.log('[AIVA Client] Loaded stored credentials from native sandbox.');
        this.isInitialized = true;
        this.notifyAuth();
        return true;
      }
    } catch (err: any) {
      console.warn('[AIVA Client] Error reading tokens from native sandbox:', err.message);
    }
    this.isInitialized = true;
    return false;
  }

  /**
   * Persist active credentials securely into Android private sandbox
   */
  public async persistTokensToDisk(): Promise<void> {
    try {
      if (this.accessToken && this.refreshToken) {
        await aivaVoiceService.saveTokens(this.accessToken, this.refreshToken);
        console.log('[AIVA Client] Tokens persisted into native secure storage.');
      }
    } catch (err: any) {
      console.warn('[AIVA Client] Error persisting tokens to native storage:', err.message);
    }
  }

  private pairingStatus: DevicePairingStatus = 'unknown';
  private pairingListeners = new Set<(status: DevicePairingStatus) => void>();
  private deviceAuthInFlight: Promise<boolean> | null = null;

  /** Subscribe to device pairing status (drives the non-blocking "not paired" banner). */
  onPairingChange(cb: (status: DevicePairingStatus) => void): () => void {
    this.pairingListeners.add(cb);
    cb(this.pairingStatus);
    return () => this.pairingListeners.delete(cb);
  }

  getPairingStatus(): DevicePairingStatus {
    return this.pairingStatus;
  }

  private setPairingStatus(status: DevicePairingStatus) {
    if (this.pairingStatus === status) return;
    this.pairingStatus = status;
    this.pairingListeners.forEach((cb) => {
      try { cb(status); } catch (_e) { /* listener errors must not break auth */ }
    });
  }

  /**
   * Silent device-key authentication (no human login). Trades the build-time device key for a
   * device-bound token pair at POST /auth/device-token. Concurrent callers share one request.
   */
  async authenticateDevice(): Promise<boolean> {
    if (this.deviceAuthInFlight) return this.deviceAuthInFlight;
    this.deviceAuthInFlight = (async () => {
      const deviceKey = await aivaVoiceService.getDeviceKey();
      if (!deviceKey) {
        console.warn('[AIVA Client] No device key in this build; device is not paired with AIVA server.');
        this.setPairingStatus('not_paired');
        return false;
      }
      try {
        const res = await axios.post(
          `${this.baseUrl}/auth/device-token`,
          { deviceId: this.deviceId, deviceKey, deviceName: 'iQOO Neo 10', platform: 'android' },
          { headers: { 'x-device-id': this.deviceId, 'x-client-platform': 'android' }, timeout: 15000 }
        );
        if (res.data?.accessToken) {
          await this.setTokens(res.data.accessToken, res.data.refreshToken);
          this.setPairingStatus('paired');
          console.log('[AIVA Client] Device authenticated with AIVA server.');
          return true;
        }
        this.setPairingStatus('not_paired');
      } catch (e: any) {
        const st = e?.response?.status;
        console.warn('[AIVA Client] Device authentication failed (HTTP ' + (st ?? 'network') + ')');
        this.setPairingStatus(st ? 'not_paired' : 'offline');
      }
      return false;
    })();
    try {
      return await this.deviceAuthInFlight;
    } finally {
      this.deviceAuthInFlight = null;
    }
  }

  /**
   * Ensure the app holds valid credentials without any user interaction:
   * stored tokens -> refresh -> device key.
   */
  async ensureAuthenticated(): Promise<boolean> {
    const hasTokens = await this.loadTokensFromDisk();
    if (hasTokens && this.refreshToken) {
      if (await this.refreshTokens()) {
        this.setPairingStatus('paired');
        return true;
      }
    }
    if (await this.authenticateDevice()) return true;
    // Offline but holding tokens from earlier: keep using them; requests retry auth on 401.
    if (this.accessToken && this.pairingStatus === 'offline') return true;
    return false;
  }

  private authListeners = new Set<(signedIn: boolean) => void>();

  /** Subscribe to sign-in/sign-out transitions. */
  onAuthChange(cb: (signedIn: boolean) => void): () => void {
    this.authListeners.add(cb);
    return () => this.authListeners.delete(cb);
  }

  private notifyAuth() {
    const signedIn = Boolean(this.accessToken);
    this.authListeners.forEach((cb) => {
      try { cb(signedIn); } catch (_e) { /* listener errors must not break auth */ }
    });
  }

  /** Wipe in-memory and persisted credentials. */
  async clearSession(): Promise<void> {
    this.accessToken = null;
    this.refreshToken = null;
    try {
      await aivaVoiceService.clearTokens();
    } catch (_e) { /* best effort */ }
    this.notifyAuth();
  }

  /** Server-side logout (best effort) followed by local credential wipe. */
  async logout(): Promise<void> {
    try {
      if (this.accessToken) await this.client.post('/auth/logout', {}, { timeout: 5000 });
    } catch (_e) { /* still wipe locally */ }
    await this.clearSession();
  }

  setBaseUrl(url: string) {
    this.baseUrl = url.replace(/\/+$/, '');
    this.client.defaults.baseURL = this.baseUrl;
  }

  getBaseUrl(): string {
    return this.baseUrl;
  }

  async setTokens(accessToken: string, refreshToken?: string) {
    this.accessToken = accessToken;
    if (refreshToken) this.refreshToken = refreshToken;
    await this.persistTokensToDisk();
    this.notifyAuth();
  }

  getTokens(): { accessToken: string | null; refreshToken: string | null } {
    return { accessToken: this.accessToken, refreshToken: this.refreshToken };
  }

  isAuthenticated(): boolean {
    return Boolean(this.accessToken);
  }

  setDeviceId(id: string) {
    this.deviceId = id;
    this.client.defaults.headers.common['x-device-id'] = id;
    this.persistTokensToDisk().catch(() => {});
  }

  getDeviceId(): string {
    return this.deviceId;
  }

  /**
   * Proactively refresh token
   */
  async refreshTokens(): Promise<boolean> {
    if (!this.refreshToken) return false;
    try {
      const res = await axios.post(
        `${this.baseUrl}/auth/refresh`,
        { refreshToken: this.refreshToken },
        {
          headers: {
            'x-device-id': this.deviceId,
            'x-client-platform': 'android',
          },
          timeout: 10000,
        }
      );
      if (res.data?.accessToken) {
        this.accessToken = res.data.accessToken;
        if (res.data.refreshToken) {
          this.refreshToken = res.data.refreshToken;
        }
        await this.persistTokensToDisk();
        return true;
      }
    } catch (e: any) {
      console.warn('[AIVA Client] Proactive refresh error (HTTP ' + (e?.response?.status ?? 'network') + ')');
      const st = e?.response?.status;
      if (st === 401 || st === 403) {
        await this.clearSession();
      }
    }
    return false;
  }

  /**
   * Confirm device authorization on backend
   */
  async registerDevice() {
    try {
      await this.client.post('/auth/devices/register', {
        deviceId: this.deviceId,
        deviceName: 'iQOO Neo 10',
        platform: 'android',
      });
      return { success: true };
    } catch (error: any) {
      if (error.response?.status === 409) {
        return { success: true, alreadyRegistered: true };
      }
      return { success: false, error: error.response?.data?.message || error.message };
    }
  }

  /**
   * Send user voice transcript or text query to Private Cloud AIVA Brain
   * Route: POST /ai/chat
   */
  async sendChatMessage(
    message: string,
    conversationId?: string,
    opts?: { inputMode?: 'voice' | 'text' }
  ) {
    const t0 = Date.now();
    const requestId = `req_mob_${Date.now()}_${Math.random().toString(36).substring(2, 6)}`;
    if (!this.accessToken) {
      // Fail closed: never send an unauthenticated chat request.
      return {
        success: false,
        authRequired: true,
        status: 401,
        latencyMs: 0,
        requestId,
        response: 'Please sign in to AIVA first.',
      };
    }
    try {
      const response = await this.client.post(
        '/ai/chat',
        {
          message,
          conversationId,
          // 'voice' makes the backend answer in short, warm, spoken-style sentences.
          ...(opts?.inputMode ? { inputMode: opts.inputMode } : {}),
        },
        {
          headers: {
            'x-request-id': requestId,
          },
        }
      );
      const latencyMs = Date.now() - t0;
      const responseText =
        response.data?.response ||
        response.data?.message ||
        response.data?.content ||
        '';

      return {
        success: true,
        data: response.data,
        response: responseText,
        latencyMs,
        requestId,
        model: response.data?.model || 'cloud',
        target: response.data?.target || 'Render',
      };
    } catch (error: any) {
      const latencyMs = Date.now() - t0;
      const status = error.response?.status;
      const rawError = error.response?.data?.message || error.message || 'Unknown error';

      console.warn(
        `[AIVA Chat] Request failed (${status || 'Network'}): ${rawError} [Latency: ${latencyMs}ms, ID: ${requestId}]`
      );

      if (!error.response || error.code === 'ERR_NETWORK' || error.message?.includes('Network Error')) {
        return {
          success: false,
          offline: true,
          status: 0,
          latencyMs,
          requestId,
          response: "You're offline. Cloud connection to AIVA failed.",
        };
      }

      const isTechnicalError =
        (status !== undefined && status >= 500) ||
        status === 429 ||
        status === 402 ||
        /GoogleGenerativeAI|OpenRouter|gemini|qwen|503|502|500|429|402|status|Error:|Exception|credits|timeout|token|fetch failed|AxiosError|ECONNREFUSED/i.test(
          rawError
        );
      const voiceSafeResponse = isTechnicalError
        ? "I'm having temporary trouble reaching the intelligence servers. Please try again in a moment."
        : rawError;

      return {
        success: false,
        error: rawError,
        status,
        latencyMs,
        requestId,
        response: voiceSafeResponse,
      };
    }
  }

  /**
   * Create a personal note in the user's AIVA cloud database
   * Route: POST /notes
   */
  async createNote(note: { title: string; content?: string; tags?: string[] }): Promise<{ success: boolean; data?: any; error?: string }> {
    try {
      const response = await this.client.post('/notes', {
        title: note.title,
        content: note.content || '',
        tags: note.tags || ['voice-note'],
      });
      return { success: true, data: response.data };
    } catch (error: any) {
      console.warn('[AIVA Client] createNote failed:', error.message);
      return { success: false, error: error.message };
    }
  }

  /**
   * Create a scheduled task in the user's AIVA task protocols
   * Route: POST /tasks
   */
  async createTask(task: { title: string; description?: string; scheduledFor?: string; status?: string }): Promise<{ success: boolean; data?: any; error?: string }> {
    try {
      const response = await this.client.post('/tasks', {
        title: task.title,
        description: task.description || '',
        status: task.status || 'SCHEDULED',
        priority: 'MEDIUM',
      });
      return { success: true, data: response.data };
    } catch (error: any) {
      console.warn('[AIVA Client] createTask failed:', error.message);
      return { success: false, error: error.message };
    }
  }

  /**
   * Check cloud backend health
   */
  async checkBackendHealth(): Promise<{ isOnline: boolean; latencyMs?: number }> {
    const start = Date.now();
    try {
      await this.client.get('/health', { timeout: 5000 });
      return { isOnline: true, latencyMs: Date.now() - start };
    } catch {
      return { isOnline: false };
    }
  }

  /**
   * Query all registered compute nodes in the AIVA Fabric
   */
  async getFabricNodes(): Promise<any[]> {
    try {
      const res = await this.client.get('/ai/fabric/nodes', { timeout: 4000 });
      return Array.isArray(res.data) ? res.data : [];
    } catch (e: any) {
      console.warn('[AIVA Client] Failed to fetch fabric nodes:', e.message);
      return [];
    }
  }

  /**
   * Probe a local LAN AIVA node over Wi-Fi
   */
  async probeLanPeer(ip: string, port: number = 10000): Promise<{ isReachable: boolean; latencyMs: number; error?: string }> {
    const t0 = Date.now();
    try {
      // Never send the user's bearer token to an unverified LAN host. Reachability only:
      // any HTTP answer below 500 (including 401 from the auth guard) proves the node is listening.
      const res = await axios.get(`http://${ip}:${port}/ai/fabric/lan/ping`, {
        timeout: 1500,
        validateStatus: () => true,
      });
      if (res.status >= 500) {
        return { isReachable: false, latencyMs: Date.now() - t0, error: `HTTP ${res.status}` };
      }
      return { isReachable: true, latencyMs: Date.now() - t0 };
    } catch (err: any) {
      return { isReachable: false, latencyMs: Date.now() - t0, error: err.message };
    }
  }
}

export const aivaClient = new AivaApiClient();
