/**
 * Regression: one shared server-side conversation across devices.
 * Uses an in-memory fake of the Prisma conversation/message tables (no network, no AI).
 */
import { MemoryService } from './memory.service';

function assert(c: boolean, m: string) {
  if (!c) throw new Error(`Assertion failed: ${m}`);
}

function fakeDb() {
  const conversations: any[] = [];
  const messages: any[] = [];
  let tick = 0;
  const uuid = (n: number) => `00000000-0000-4000-8000-${String(n).padStart(12, '0')}`;
  const prisma: any = {
    conversation: {
      findFirst: async ({ where, orderBy }: any) => {
        let r = conversations.filter((c) => c.userId === where.userId && (!where.id || c.id === where.id));
        if (orderBy) r = r.sort((a, b) => b.updatedAt - a.updatedAt);
        return r[0] || null;
      },
      create: async ({ data }: any) => {
        const c = { id: uuid(conversations.length + 1), ...data, updatedAt: ++tick };
        conversations.push(c);
        return c;
      },
    },
    message: {
      create: async ({ data }: any) => {
        messages.push({ ...data, createdAt: ++tick });
      },
      findMany: async ({ where, orderBy, take }: any) => {
        let r = messages.filter((m) => m.conversationId === where.conversationId);
        r = r.sort((a, b) => (orderBy.createdAt === 'desc' ? b.createdAt - a.createdAt : a.createdAt - b.createdAt));
        return r.slice(0, take);
      },
    },
  };
  const store = new Map<string, string>();
  const redis: any = { get: async (k: string) => store.get(k) ?? null, set: async (k: string, v: string) => void store.set(k, v), del: async (k: string) => void store.delete(k) };
  return { svc: new MemoryService(prisma, redis), conversations, messages };
}

let passed = 0;
let total = 0;
async function test(name: string, fn: () => Promise<void>) {
  total++;
  try { await fn(); passed++; console.log(`  ✓ PASS: ${name}`); }
  catch (e: any) { console.error(`  ✗ FAIL: ${name}\n    ${e.message}`); }
}

(async () => {
  await test('fabricated client ids (session_123, conv_default) resolve to the one shared conversation', async () => {
    const { svc } = fakeDb();
    const canonical = await svc.getOrCreateConversation('owner');
    assert((await svc.resolveConversation('owner', 'session_1733400000')) === canonical, 'session_* must map to canonical');
    assert((await svc.resolveConversation('owner', 'conv_default')) === canonical, 'conv_default must map to canonical');
    assert((await svc.resolveConversation('owner', undefined)) === canonical, 'missing id must map to canonical');
  });

  await test('a conversation owned by another user is never honoured', async () => {
    const { svc, conversations } = fakeDb();
    const other = await svc.getOrCreateConversation('intruder-victim');
    const mine = await svc.resolveConversation('owner', other);
    assert(mine !== other, 'must not resolve to another user conversation');
    assert(conversations.some((c) => c.id === mine && c.userId === 'owner'), 'must be owner conversation');
  });

  await test('cross-device: Android -> PC-A -> PC-B -> Android all see one ordered history', async () => {
    const { svc } = fakeDb();
    const say = async (device: string, text: string, reply: string, cid?: string) => {
      const id = await svc.resolveConversation('owner', cid);
      await svc.addMessage({ userId: 'owner', conversationId: id, role: 'user', content: text, metadata: { device } });
      await svc.addMessage({ userId: 'owner', conversationId: id, role: 'assistant', content: reply });
      return id;
    };
    const a = await say('android', 'my name is Cosmic', 'hi Cosmic', 'session_999');
    const b = await say('pc-a', 'what is my name?', 'Cosmic', undefined);
    const c = await say('pc-b', 'thanks', 'welcome', a);
    assert(a === b && b === c, 'all devices must share one conversation id');
    const ctx = await svc.getConversationContext('owner', a);
    assert(ctx.messages.length === 6, `expected 6 messages, got ${ctx.messages.length}`);
    assert(ctx.messages[0]!.content === 'my name is Cosmic', 'oldest first');
    assert(ctx.messages[5]!.content === 'welcome', 'newest last');
  });

  await test('context window returns the NEWEST messages in chronological order', async () => {
    const { svc } = fakeDb();
    const id = await svc.getOrCreateConversation('owner');
    for (let i = 1; i <= 25; i++) {
      await svc.addMessage({ userId: 'owner', conversationId: id, role: 'user', content: `m${i}` });
    }
    const ctx = await svc.getConversationContext('owner', id);
    assert(ctx.messages.length === 10, 'window of 10');
    assert(ctx.messages[0]!.content === 'm16' && ctx.messages[9]!.content === 'm25', `got ${ctx.messages[0]!.content}..${ctx.messages[9]!.content}`);
  });

  console.log(`\nTOTAL: ${total} | PASSED: ${passed} | FAILED: ${total - passed}`);
  if (passed !== total) process.exit(1);
})();
