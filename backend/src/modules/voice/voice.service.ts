/**
 * Cloud TTS (Gemini) — gives AIVA a natural, warm voice even when the LAN Kokoro node (PC-B) is off.
 *
 * POST /voice/speak  →  audio/wav
 *
 * - Calls Gemini generateContent with responseModalities=['AUDIO'] using the server-side GEMINI_API_KEY.
 * - Newer Gemini TTS models read the text verbatim, so nothing is ever prepended to the transcript.
 *   generateContent has no turn-level `speech_metadata` (that lives in the Interactions API), so
 *   warmth comes from the chosen voice. `style` is accepted and kept as a config hook only.
 * - Response audio may be a full WAV (RIFF) or raw 16-bit 24 kHz mono PCM; PCM is wrapped in a WAV header.
 */

import { Injectable, Logger } from '@nestjs/common';
import { ConfigService } from '@nestjs/config';

export const DEFAULT_TTS_MODEL = 'gemini-3.8-flash-lite-tts';
export const DEFAULT_TTS_VOICE = 'Sulafat';
export const MAX_TTS_CHARS = 600;
const CACHE_MAX_ENTRIES = 100;
const DEFAULT_TIMEOUT_MS = 15000;
const GEMINI_BASE_URL = 'https://generativelanguage.googleapis.com/v1beta';

export type TtsErrorCode =
  | 'TTS_UNAVAILABLE'
  | 'TTS_EMPTY_TEXT'
  | 'TTS_TIMEOUT'
  | 'TTS_UPSTREAM_ERROR'
  | 'TTS_NO_AUDIO';

export class TtsError extends Error {
  constructor(
    readonly code: TtsErrorCode,
    readonly status: number,
    message: string,
  ) {
    super(message);
    this.name = 'TtsError';
  }
}

export interface SpeakResult {
  audio: Buffer;
  mimeType: 'audio/wav';
  cached: boolean;
  model: string;
  voice: string;
}

export type FetchLike = (url: string, init: any) => Promise<{
  ok: boolean;
  status: number;
  json(): Promise<any>;
  text(): Promise<string>;
}>;

/** Strip markdown, code, URLs and emojis so the TTS reads clean speech. Truncates at a sentence boundary when possible. */
export function cleanTextForSpeech(input: string, maxChars = MAX_TTS_CHARS): string {
  let t = String(input ?? '');
  t = t.replace(/```[\s\S]*?```/g, ' '); // fenced code blocks
  t = t.replace(/```[\s\S]*$/g, ' '); // unterminated fence
  t = t.replace(/`([^`]*)`/g, '$1'); // inline code → keep words
  t = t.replace(/!\[([^\]]*)\]\([^)]*\)/g, '$1'); // images
  t = t.replace(/\[([^\]]+)\]\([^)]*\)/g, '$1'); // links → label
  t = t.replace(/\b(?:https?:\/\/|www\.)\S+/gi, ' '); // bare URLs
  t = t.replace(/^\s{0,3}#{1,6}\s+/gm, ''); // headings
  t = t.replace(/^\s*>\s?/gm, ''); // blockquotes
  t = t.replace(/^\s*(?:[-*+•]|\d+[.)])\s+/gm, ''); // list markers
  t = t.replace(/^\s*(?:-{3,}|\*{3,}|_{3,})\s*$/gm, ' '); // horizontal rules
  t = t.replace(/\|/g, ' '); // table pipes
  t = t.replace(/(\*\*|__)(.*?)\1/g, '$2'); // bold
  t = t.replace(/(\*|_)(\S(?:.*?\S)?)\1/g, '$2'); // italics
  t = t.replace(/~~(.*?)~~/g, '$1');
  t = t.replace(/[*#~]/g, ' ');
  // Emojis & pictographs (keeps Tamil and other scripts intact)
  t = t.replace(/[\p{Extended_Pictographic}\u{1F1E6}-\u{1F1FF}\u{FE0F}\u{200D}\u{20E3}]/gu, '');
  t = t.replace(/\s+/g, ' ').trim();

  if (t.length > maxChars) {
    const slice = t.slice(0, maxChars);
    const lastStop = Math.max(
      slice.lastIndexOf('. '),
      slice.lastIndexOf('! '),
      slice.lastIndexOf('? '),
      slice.lastIndexOf('। '),
    );
    t = lastStop > maxChars * 0.5 ? slice.slice(0, lastStop + 1) : slice.replace(/\s+\S*$/, '');
    t = t.trim();
  }
  return t;
}

export function isWav(buf: Buffer): boolean {
  return buf.length >= 12 && buf.toString('ascii', 0, 4) === 'RIFF' && buf.toString('ascii', 8, 12) === 'WAVE';
}

/** Wrap raw little-endian 16-bit PCM in a 44-byte WAV header. */
export function pcmToWav(pcm: Buffer, sampleRate = 24000, channels = 1, bitsPerSample = 16): Buffer {
  const byteRate = (sampleRate * channels * bitsPerSample) / 8;
  const blockAlign = (channels * bitsPerSample) / 8;
  const header = Buffer.alloc(44);
  header.write('RIFF', 0, 'ascii');
  header.writeUInt32LE(36 + pcm.length, 4);
  header.write('WAVE', 8, 'ascii');
  header.write('fmt ', 12, 'ascii');
  header.writeUInt32LE(16, 16); // PCM fmt chunk size
  header.writeUInt16LE(1, 20); // audio format = PCM
  header.writeUInt16LE(channels, 22);
  header.writeUInt32LE(sampleRate, 24);
  header.writeUInt32LE(byteRate, 28);
  header.writeUInt16LE(blockAlign, 32);
  header.writeUInt16LE(bitsPerSample, 34);
  header.write('data', 36, 'ascii');
  header.writeUInt32LE(pcm.length, 40);
  return Buffer.concat([header, pcm]);
}

/** Parse "audio/L16;codec=pcm;rate=24000" style mime types. */
function sampleRateFromMime(mime: string | undefined): number {
  const m = /rate=(\d+)/i.exec(mime || '');
  const rate = m ? parseInt(m[1] as string, 10) : NaN;
  return Number.isFinite(rate) && rate > 0 ? rate : 24000;
}

@Injectable()
export class VoiceService {
  private readonly logger = new Logger(VoiceService.name);
  /** Map preserves insertion order → simple LRU (re-insert on hit, evict oldest). */
  private readonly cache = new Map<string, Buffer>();
  /** Swappable for tests; defaults to the global fetch (Node 18+). */
  fetchImpl: FetchLike = (url, init) => fetch(url, init) as any;

  constructor(private readonly config: ConfigService) {}

  private get apiKey(): string {
    return this.config.get<string>('GEMINI_API_KEY') || '';
  }

  get enabled(): boolean {
    const flag = (this.config.get<string>('AIVA_TTS_ENABLED') ?? '').toString().trim().toLowerCase();
    return flag !== 'false' && flag !== '0' && flag !== 'off';
  }

  get model(): string {
    return this.config.get<string>('AIVA_TTS_MODEL') || DEFAULT_TTS_MODEL;
  }

  get voice(): string {
    return this.config.get<string>('AIVA_TTS_VOICE') || DEFAULT_TTS_VOICE;
  }

  /** Optional default style hook (not sent to generateContent today; see header). */
  get defaultStyle(): string {
    return this.config.get<string>('AIVA_TTS_STYLE') || '';
  }

  get timeoutMs(): number {
    const raw = parseInt(this.config.get<string>('AIVA_TTS_TIMEOUT_MS') || '', 10);
    return Number.isFinite(raw) && raw > 0 ? raw : DEFAULT_TIMEOUT_MS;
  }

  isAvailable(): boolean {
    return this.enabled && !!this.apiKey;
  }

  async speak(rawText: string, style?: string): Promise<SpeakResult> {
    if (!this.isAvailable()) {
      throw new TtsError('TTS_UNAVAILABLE', 503, 'Cloud voice is not configured on this server.');
    }

    const text = cleanTextForSpeech(rawText);
    if (!text) {
      throw new TtsError('TTS_EMPTY_TEXT', 400, 'Nothing speakable in the text.');
    }

    const model = this.model;
    const voice = this.voice;
    const effectiveStyle = (style || this.defaultStyle || '').trim();
    const key = `${model}|${voice}|${effectiveStyle}|${text}`;

    const hit = this.cache.get(key);
    if (hit) {
      this.cache.delete(key);
      this.cache.set(key, hit);
      return { audio: hit, mimeType: 'audio/wav', cached: true, model, voice };
    }

    const audio = await this.synthesize(text, model, voice);

    this.cache.set(key, audio);
    while (this.cache.size > CACHE_MAX_ENTRIES) {
      const oldest = this.cache.keys().next().value as string | undefined;
      if (oldest === undefined) break;
      this.cache.delete(oldest);
    }
    return { audio, mimeType: 'audio/wav', cached: false, model, voice };
  }

  private async synthesize(text: string, model: string, voice: string): Promise<Buffer> {
    const url = `${GEMINI_BASE_URL}/models/${encodeURIComponent(model)}:generateContent`;
    const body = {
      contents: [{ role: 'user', parts: [{ text }] }],
      generationConfig: {
        responseModalities: ['AUDIO'],
        speechConfig: {
          voiceConfig: { prebuiltVoiceConfig: { voiceName: voice } },
        },
      },
    };

    const controller = new AbortController();
    const timer = setTimeout(() => controller.abort(), this.timeoutMs);
    const started = Date.now();
    let res: Awaited<ReturnType<FetchLike>>;
    try {
      res = await this.fetchImpl(url, {
        method: 'POST',
        headers: {
          'Content-Type': 'application/json',
          // Header (not ?key=) so the key never appears in URLs or logs.
          'x-goog-api-key': this.apiKey,
        },
        body: JSON.stringify(body),
        signal: controller.signal,
      });
    } catch (err: any) {
      if (err?.name === 'AbortError') {
        throw new TtsError('TTS_TIMEOUT', 504, 'Cloud voice timed out.');
      }
      this.logger.warn(`[TTS] network error calling Gemini TTS (${err?.name || 'Error'})`);
      throw new TtsError('TTS_UPSTREAM_ERROR', 502, 'Cloud voice provider unreachable.');
    } finally {
      clearTimeout(timer);
    }

    if (!res.ok) {
      // Log only status + a trimmed, key-free snippet; never return upstream text to the client.
      let snippet = '';
      try {
        snippet = (await res.text())
          .split(this.apiKey).join('[redacted]')
          .replace(/AIza[0-9A-Za-z_-]+/g, '[redacted]')
          .slice(0, 200);
      } catch {
        /* ignore */
      }
      this.logger.warn(`[TTS] Gemini TTS HTTP ${res.status} model=${model}: ${snippet}`);
      throw new TtsError('TTS_UPSTREAM_ERROR', 502, `Cloud voice provider returned HTTP ${res.status}.`);
    }

    let json: any;
    try {
      json = await res.json();
    } catch {
      throw new TtsError('TTS_NO_AUDIO', 502, 'Cloud voice returned an unreadable response.');
    }

    const parts: any[] = json?.candidates?.[0]?.content?.parts || [];
    const inline = parts.map((p) => p?.inlineData || p?.inline_data).find((d) => d?.data);
    if (!inline) {
      throw new TtsError('TTS_NO_AUDIO', 502, 'Cloud voice returned no audio.');
    }

    const raw = Buffer.from(String(inline.data), 'base64');
    if (raw.length === 0) {
      throw new TtsError('TTS_NO_AUDIO', 502, 'Cloud voice returned empty audio.');
    }
    const mime: string = inline.mimeType || inline.mime_type || '';
    const wav = isWav(raw) ? raw : pcmToWav(raw, sampleRateFromMime(mime));
    this.logger.debug(`[TTS] Gemini ${model}/${voice} ${text.length} chars → ${wav.length} bytes in ${Date.now() - started}ms`);
    return wav;
  }
}
