/**
 * Cloud TTS (POST /voice/speak) — VoiceService regression suite.
 * Mocks fetch; never touches the network or real keys.
 */
import 'reflect-metadata';
import { VoiceService, TtsError, cleanTextForSpeech, isWav, pcmToWav, DEFAULT_TTS_MODEL, DEFAULT_TTS_VOICE } from './voice.service';
import { VoiceController } from './voice.controller';
import { DeviceAuthGuard } from '../auth/guards/device-auth.guard';
import { buildPersonalizedPrompt } from '../../ai/personality/aiva-personality';

function assert(c: boolean, m: string) {
  if (!c) throw new Error(`Assertion failed: ${m}`);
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

const FAKE_KEY = 'test-key-not-real';

function makeConfig(env: Record<string, string | undefined>): any {
  return { get: (k: string) => env[k] };
}

function geminiReply(data: Buffer, mimeType: string) {
  return {
    ok: true,
    status: 200,
    json: async () => ({ candidates: [{ content: { parts: [{ inlineData: { mimeType, data: data.toString('base64') } }] } }] }),
    text: async () => '',
  };
}

function makeService(env: Record<string, string | undefined>, reply: () => any) {
  const svc = new VoiceService(makeConfig(env));
  const calls: Array<{ url: string; init: any }> = [];
  svc.fetchImpl = async (url: string, init: any) => {
    calls.push({ url, init });
    return reply();
  };
  return { svc, calls };
}

(async () => {
  const pcm = Buffer.alloc(4800, 7); // 0.1 s of 24 kHz mono 16-bit

  await test('raw PCM (audio/L16) is wrapped in a valid 24 kHz mono 16-bit WAV header', async () => {
    const { svc, calls } = makeService({ GEMINI_API_KEY: FAKE_KEY }, () => geminiReply(pcm, 'audio/L16;codec=pcm;rate=24000'));
    const r = await svc.speak('Hello there!');
    assert(r.mimeType === 'audio/wav', 'mime is audio/wav');
    assert(isWav(r.audio), 'has RIFF/WAVE header');
    assert(r.audio.length === pcm.length + 44, `length ${r.audio.length}`);
    assert(r.audio.readUInt16LE(22) === 1, 'mono');
    assert(r.audio.readUInt32LE(24) === 24000, 'sample rate 24000');
    assert(r.audio.readUInt16LE(34) === 16, '16-bit');
    assert(r.audio.readUInt32LE(40) === pcm.length, 'data chunk size');
    assert(calls.length === 1, 'one upstream call');
  });

  await test('request shape: generateContent, AUDIO modality, prebuilt voice, key in header not URL, plain text', async () => {
    const { svc, calls } = makeService({ GEMINI_API_KEY: FAKE_KEY }, () => geminiReply(pcm, 'audio/L16;rate=24000'));
    await svc.speak('Good morning, Partha.');
    const c = calls[0]!;
    assert(c.url.endsWith(`/models/${DEFAULT_TTS_MODEL}:generateContent`), `url ${c.url}`);
    assert(!c.url.includes(FAKE_KEY), 'key must not be in the URL');
    assert(c.init.headers['x-goog-api-key'] === FAKE_KEY, 'key in x-goog-api-key header');
    const body = JSON.parse(c.init.body);
    assert(body.generationConfig.responseModalities[0] === 'AUDIO', 'AUDIO modality');
    assert(body.generationConfig.speechConfig.voiceConfig.prebuiltVoiceConfig.voiceName === DEFAULT_TTS_VOICE, 'default voice');
    assert(body.contents[0].parts[0].text === 'Good morning, Partha.', 'text sent verbatim, no prepended instructions');
  });

  await test('AIVA_TTS_MODEL / AIVA_TTS_VOICE override defaults', async () => {
    const { svc, calls } = makeService(
      { GEMINI_API_KEY: FAKE_KEY, AIVA_TTS_MODEL: 'gemini-3.8-flash-tts', AIVA_TTS_VOICE: 'Achernar' },
      () => geminiReply(pcm, 'audio/L16;rate=24000'),
    );
    await svc.speak('hi');
    assert(calls[0]!.url.includes('/models/gemini-3.8-flash-tts:'), 'model override');
    assert(JSON.parse(calls[0]!.init.body).generationConfig.speechConfig.voiceConfig.prebuiltVoiceConfig.voiceName === 'Achernar', 'voice override');
  });

  await test('WAV response passes through unchanged', async () => {
    const wav = pcmToWav(pcm, 24000);
    const { svc } = makeService({ GEMINI_API_KEY: FAKE_KEY }, () => geminiReply(wav, 'audio/wav'));
    const r = await svc.speak('Already a wav.');
    assert(r.audio.equals(wav), 'WAV returned byte-for-byte');
  });

  await test('markdown, code fences, URLs and emojis are stripped; Tamil kept', async () => {
    const out = cleanTextForSpeech(
      '## Plan\n- **Buy** milk 😀\n- See [docs](https://x.io/a) or https://example.com/page\n```ts\nconst x = 1;\n```\nSemma! எப்படி இருக்கீங்க? 🎉',
    );
    assert(!/[#*`\[\]]/.test(out), `markdown left: ${out}`);
    assert(!/https?:|example\.com/.test(out), `url left: ${out}`);
    assert(!out.includes('const x'), `code left: ${out}`);
    assert(!/😀|🎉/u.test(out), `emoji left: ${out}`);
    assert(out.includes('Buy milk') && out.includes('docs') && out.includes('எப்படி இருக்கீங்க'), `content lost: ${out}`);
  });

  await test('long text is capped near 600 chars at a sentence boundary', async () => {
    const long = Array.from({ length: 40 }, (_, i) => `This is sentence number ${i}.`).join(' ');
    const out = cleanTextForSpeech(long);
    assert(out.length <= 600, `length ${out.length}`);
    assert(out.endsWith('.'), 'ends at sentence boundary');
  });

  await test('cleaned text is what is sent upstream', async () => {
    const { svc, calls } = makeService({ GEMINI_API_KEY: FAKE_KEY }, () => geminiReply(pcm, 'audio/L16;rate=24000'));
    await svc.speak('**Hey!** Check https://a.b/c 🙂');
    const sent = JSON.parse(calls[0]!.init.body).contents[0].parts[0].text;
    assert(sent === 'Hey! Check', `sent "${sent}"`);
  });

  await test('cache hit: identical request does not call Gemini twice', async () => {
    const { svc, calls } = makeService({ GEMINI_API_KEY: FAKE_KEY }, () => geminiReply(pcm, 'audio/L16;rate=24000'));
    const a = await svc.speak('Cache me please.');
    const b = await svc.speak('Cache me please.');
    assert(calls.length === 1, `upstream calls ${calls.length}`);
    assert(!a.cached && b.cached, 'second is a cache hit');
    assert(a.audio.equals(b.audio), 'same audio');
  });

  await test('cache is bounded (LRU, ~100 entries)', async () => {
    const { svc, calls } = makeService({ GEMINI_API_KEY: FAKE_KEY }, () => geminiReply(pcm, 'audio/L16;rate=24000'));
    for (let i = 0; i < 105; i++) await svc.speak(`line ${i}`);
    await svc.speak('line 0'); // evicted → refetch
    assert(calls.length === 106, `calls ${calls.length}`);
    await svc.speak('line 104'); // still cached
    assert(calls.length === 106, 'recent entry still cached');
  });

  await test('no GEMINI_API_KEY → 503 TTS_UNAVAILABLE, no upstream call', async () => {
    const { svc, calls } = makeService({}, () => geminiReply(pcm, 'audio/wav'));
    let err: any;
    try { await svc.speak('hi'); } catch (e) { err = e; }
    assert(err instanceof TtsError && err.status === 503 && err.code === 'TTS_UNAVAILABLE', `got ${err?.code}`);
    assert(calls.length === 0, 'no fetch');
  });

  await test('AIVA_TTS_ENABLED=false → 503 TTS_UNAVAILABLE even with a key', async () => {
    const { svc, calls } = makeService({ GEMINI_API_KEY: FAKE_KEY, AIVA_TTS_ENABLED: 'false' }, () => geminiReply(pcm, 'audio/wav'));
    let err: any;
    try { await svc.speak('hi'); } catch (e) { err = e; }
    assert(err instanceof TtsError && err.status === 503 && err.code === 'TTS_UNAVAILABLE', `got ${err?.code}`);
    assert(calls.length === 0, 'no fetch');
  });

  await test('upstream error → 502 with no secret or upstream body in the message', async () => {
    const { svc } = makeService({ GEMINI_API_KEY: FAKE_KEY }, () => ({
      ok: false, status: 400, json: async () => ({}), text: async () => `bad key ${FAKE_KEY}`,
    }));
    let err: any;
    try { await svc.speak('hi'); } catch (e) { err = e; }
    assert(err instanceof TtsError && err.status === 502 && err.code === 'TTS_UPSTREAM_ERROR', `got ${err?.code}`);
    assert(!err.message.includes(FAKE_KEY) && !err.message.includes('bad key'), 'no leak');
  });

  await test('timeout → 504 TTS_TIMEOUT', async () => {
    const svc = new VoiceService(makeConfig({ GEMINI_API_KEY: FAKE_KEY, AIVA_TTS_TIMEOUT_MS: '20' }));
    svc.fetchImpl = (_url: string, init: any) => new Promise((_res, rej) => {
      init.signal.addEventListener('abort', () => { const e = new Error('aborted'); e.name = 'AbortError'; rej(e); });
    });
    let err: any;
    try { await svc.speak('slow'); } catch (e) { err = e; }
    assert(err instanceof TtsError && err.status === 504 && err.code === 'TTS_TIMEOUT', `got ${err?.code}`);
  });

  await test('controller returns 503 JSON {code: TTS_UNAVAILABLE} and uses DeviceAuthGuard', async () => {
    const svc = new VoiceService(makeConfig({}));
    const ctrl = new VoiceController(svc);
    let status = 0; let payload: any;
    const res: any = { status: (s: number) => { status = s; return res; }, json: (p: any) => { payload = p; return res; }, setHeader() {}, end() {} };
    await ctrl.speak({ text: 'hi' } as any, res);
    assert(status === 503 && payload?.code === 'TTS_UNAVAILABLE', `got ${status} ${JSON.stringify(payload)}`);
    const guards = Reflect.getMetadata('__guards__', VoiceController) || [];
    assert(guards.includes(DeviceAuthGuard), 'VoiceController must use DeviceAuthGuard');
  });

  await test('controller streams audio/wav on success', async () => {
    const svc = new VoiceService(makeConfig({ GEMINI_API_KEY: FAKE_KEY }));
    svc.fetchImpl = async () => geminiReply(pcm, 'audio/L16;rate=24000');
    const ctrl = new VoiceController(svc);
    const headers: Record<string, string> = {}; let status = 0; let sent: Buffer | undefined;
    const res: any = { status: (s: number) => { status = s; return res; }, json() { return res; }, setHeader: (k: string, v: string) => { headers[k] = v; }, end: (b: Buffer) => { sent = b; } };
    await ctrl.speak({ text: 'hello' } as any, res);
    assert(status === 200 && headers['Content-Type'] === 'audio/wav', `status ${status} ${headers['Content-Type']}`);
    assert(!!sent && isWav(sent), 'wav body');
  });

  await test('VOICE MODE prompt section only for voice turns; no fixed Kokoro voice claim', async () => {
    const voice = buildPersonalizedPrompt(undefined, undefined, undefined, { inputMode: 'voice' });
    const text = buildPersonalizedPrompt(undefined, undefined, undefined, { inputMode: 'text' });
    const plain = buildPersonalizedPrompt();
    assert(voice.includes('VOICE MODE'), 'voice turn has VOICE MODE');
    assert(!text.includes('VOICE MODE') && !plain.includes('VOICE MODE'), 'text turns unchanged');
    assert(/1 to 3 short spoken sentences/.test(voice) && /Tanglish/.test(voice), 'voice rules present');
    assert(!/af_bella/.test(plain), 'no Kokoro af_bella claim in base prompt');
  });

  await test('upstream error log redacts the key', async () => {
    const svc = new VoiceService(makeConfig({ GEMINI_API_KEY: FAKE_KEY }));
    const logged: string[] = [];
    (svc as any).logger = { warn: (m: string) => logged.push(m), debug() {}, log() {} };
    svc.fetchImpl = async () => ({ ok: false, status: 403, json: async () => ({}), text: async () => `key ${FAKE_KEY} denied` });
    try { await svc.speak('hi'); } catch { /* expected */ }
    assert(logged.length === 1 && !logged[0]!.includes(FAKE_KEY), `log leaked: ${logged[0]}`);
  });

  console.log(`\nTOTAL: ${total} | PASSED: ${passed} | FAILED: ${total - passed}`);
  if (passed !== total) process.exit(1);
})();
