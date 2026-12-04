/**
 * AIVA Fabric Host Resolution Helper
 *
 * Resolves the PC-B voice daemon (:5050) and the task gateway (:5051) without
 * hardcoded LAN addresses. Candidates come from configuration only:
 *
 *   EXPO_PUBLIC_AIVA_PCB_URL        e.g. http://pc-b.local:5050
 *   EXPO_PUBLIC_AIVA_GATEWAY_URL    e.g. http://pc-b.local:5051
 *   EXPO_PUBLIC_AIVA_PCB_CANDIDATES / EXPO_PUBLIC_AIVA_GATEWAY_CANDIDATES
 *                                   comma-separated extra base URLs
 *
 * plus the last URL that actually answered /health in this session.
 *
 * When nothing answers, the resolvers return an empty string. Callers must
 * treat '' as "node unreachable" and fall back to the cloud backend
 * (/ai/chat -> Gemini). Android never falls back to localhost Ollama.
 */

declare const process: any;

const env = (name: string): string =>
  (typeof process !== 'undefined' && process.env && process.env[name]) || '';

const parseList = (raw: string): string[] =>
  raw
    .split(',')
    .map((s) => s.trim().replace(/\/+$/, ''))
    .filter((s) => /^https?:\/\//i.test(s));

function candidatesFor(primaryEnv: string, listEnv: string, lastGood: string | null): string[] {
  const out: string[] = [];
  if (lastGood) out.push(lastGood);
  const primary = env(primaryEnv).trim().replace(/\/+$/, '');
  if (/^https?:\/\//i.test(primary)) out.push(primary);
  out.push(...parseList(env(listEnv)));
  return Array.from(new Set(out));
}

let cachedPcbBaseUrl: string | null = null;
let cachedGatewayUrl: string | null = null;

async function probe(base: string, timeoutMs = 1500): Promise<string | null> {
  const controller = new AbortController();
  const id = setTimeout(() => controller.abort(), timeoutMs);
  try {
    const res = await fetch(`${base}/health`, { signal: controller.signal });
    if (res.ok) return base;
  } catch (_e) {
    // unreachable
  } finally {
    clearTimeout(id);
  }
  return null;
}

async function resolveFirst(candidates: string[]): Promise<string> {
  if (candidates.length === 0) return '';
  try {
    return await Promise.any(
      candidates.map((c) =>
        probe(c).then((r) => {
          if (!r) throw new Error('unreachable');
          return r;
        })
      )
    );
  } catch (_e) {
    return '';
  }
}

export async function resolvePcbBaseUrl(forceRefresh = false): Promise<string> {
  if (cachedPcbBaseUrl && !forceRefresh) return cachedPcbBaseUrl;
  const winner = await resolveFirst(
    candidatesFor('EXPO_PUBLIC_AIVA_PCB_URL', 'EXPO_PUBLIC_AIVA_PCB_CANDIDATES', cachedPcbBaseUrl)
  );
  cachedPcbBaseUrl = winner || null;
  if (winner) console.log(`[Fabric Discovery] PC-B reachable: ${winner}`);
  return winner;
}

export function getCachedPcbBaseUrl(): string {
  return cachedPcbBaseUrl || '';
}

export async function resolveGatewayUrl(forceRefresh = false): Promise<string> {
  if (cachedGatewayUrl && !forceRefresh) return cachedGatewayUrl;
  const winner = await resolveFirst(
    candidatesFor(
      'EXPO_PUBLIC_AIVA_GATEWAY_URL',
      'EXPO_PUBLIC_AIVA_GATEWAY_CANDIDATES',
      cachedGatewayUrl
    )
  );
  cachedGatewayUrl = winner || null;
  return winner;
}

export function getCachedGatewayUrl(): string {
  return cachedGatewayUrl || '';
}
