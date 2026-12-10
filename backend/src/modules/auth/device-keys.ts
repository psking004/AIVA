/**
 * Device keys - pre-shared per-device secrets for AIVA's tri-node system
 * (owner's Android phone, PC-A, PC-B). There is no human login: each trusted
 * device holds its own key and trades it for a device-bound JWT pair at
 * POST /auth/device-token.
 *
 * Configuration (any combination):
 *   AIVA_DEVICE_KEY_PHONE  key for the phone; bound to AIVA_DEVICE_ID_PHONE
 *                          (default "device_android_iqoo_neo_10")
 *   AIVA_DEVICE_KEY_PCA    key for PC-A; bound to AIVA_DEVICE_ID_PCA if set,
 *                          otherwise to any "device_win_*" id not bound elsewhere
 *   AIVA_DEVICE_KEY_PCB    same for PC-B
 *   AIVA_DEVICE_KEYS       JSON map {"<deviceId>": "<key>"} for exact bindings
 *
 * Keys shorter than 16 characters are ignored (generate with `openssl rand -hex 32`).
 */

import { createHash, timingSafeEqual } from 'crypto';

export const DEFAULT_PHONE_DEVICE_ID = 'device_android_iqoo_neo_10';
export const MIN_DEVICE_KEY_LENGTH = 16;
const WINDOWS_DEVICE_ID = /^device_win_[A-Za-z0-9_-]{1,64}$/;

export type DeviceRole = 'phone' | 'pc-a' | 'pc-b' | 'mapped';

export interface DeviceKeyEntry {
  role: DeviceRole;
  key: string;
  /** Exact device id the key is bound to; undefined = any unbound Windows device id. */
  deviceId?: string | undefined;
  platform: 'android' | 'windows';
  deviceName: string;
}

type Getter = (name: string) => string | undefined;

function clean(v: string | undefined): string | undefined {
  const t = typeof v === 'string' ? v.trim() : '';
  return t ? t : undefined;
}

export function loadDeviceKeys(get: Getter): { entries: DeviceKeyEntry[]; warnings: string[] } {
  const entries: DeviceKeyEntry[] = [];
  const warnings: string[] = [];

  const add = (e: DeviceKeyEntry, label: string) => {
    if (e.key.length < MIN_DEVICE_KEY_LENGTH) {
      warnings.push(`${label} is shorter than ${MIN_DEVICE_KEY_LENGTH} characters and was ignored`);
      return;
    }
    entries.push(e);
  };

  const phoneKey = clean(get('AIVA_DEVICE_KEY_PHONE'));
  if (phoneKey) {
    add(
      {
        role: 'phone',
        key: phoneKey,
        deviceId: clean(get('AIVA_DEVICE_ID_PHONE')) || DEFAULT_PHONE_DEVICE_ID,
        platform: 'android',
        deviceName: 'Owner Android Phone',
      },
      'AIVA_DEVICE_KEY_PHONE',
    );
  }

  for (const [suffix, role, name] of [
    ['PCA', 'pc-a', 'PC-A'],
    ['PCB', 'pc-b', 'PC-B'],
  ] as const) {
    const key = clean(get(`AIVA_DEVICE_KEY_${suffix}`));
    if (key) {
      add(
        {
          role,
          key,
          deviceId: clean(get(`AIVA_DEVICE_ID_${suffix}`)),
          platform: 'windows',
          deviceName: name,
        },
        `AIVA_DEVICE_KEY_${suffix}`,
      );
    }
  }

  const mapRaw = clean(get('AIVA_DEVICE_KEYS'));
  if (mapRaw) {
    try {
      const parsed = JSON.parse(mapRaw);
      if (!parsed || typeof parsed !== 'object' || Array.isArray(parsed)) {
        throw new Error('not an object');
      }
      for (const [deviceId, key] of Object.entries(parsed)) {
        if (typeof key !== 'string' || !deviceId.trim()) continue;
        add(
          {
            role: 'mapped',
            key: key.trim(),
            deviceId: deviceId.trim(),
            platform: deviceId.startsWith('device_win_') ? 'windows' : 'android',
            deviceName: deviceId.trim(),
          },
          `AIVA_DEVICE_KEYS[${deviceId}]`,
        );
      }
    } catch {
      warnings.push('AIVA_DEVICE_KEYS is not a valid JSON object of deviceId -> key and was ignored');
    }
  }

  return { entries, warnings };
}

/** Constant-time string compare (hashes first so lengths never leak through timing). */
export function safeEqual(a: string, b: string): boolean {
  const ha = createHash('sha256').update(a, 'utf8').digest();
  const hb = createHash('sha256').update(b, 'utf8').digest();
  return timingSafeEqual(ha, hb) && a.length === b.length;
}

/**
 * Find the entry whose key matches AND that is allowed to mint tokens for deviceId.
 * Every entry is compared (no early exit) so timing does not reveal which keys exist.
 */
export function matchDeviceKey(
  entries: DeviceKeyEntry[],
  deviceId: string,
  deviceKey: string,
): DeviceKeyEntry | null {
  const boundIds = new Set(entries.filter((e) => e.deviceId).map((e) => e.deviceId as string));
  let match: DeviceKeyEntry | null = null;
  for (const entry of entries) {
    const keyOk = safeEqual(entry.key, deviceKey);
    const idOk = entry.deviceId
      ? entry.deviceId === deviceId
      : WINDOWS_DEVICE_ID.test(deviceId) && !boundIds.has(deviceId);
    if (keyOk && idOk && !match) match = entry;
  }
  return match;
}
