/**
 * AIVA Centralized Wake Gate & False-Positive Elimination Test Suite
 *
 * Tests the production wake-gate module (`apps/desktop/wake-gate.js`) contract:
 * 1. Positive Acceptance: "AIVA" and "Hey AIVA" candidate events
 * 2. False Trigger Rejection: non-wake phrases and phonetic lookalikes
 * 3. Confidence Threshold Gating: < MIN_WAKE_CONFIDENCE (0.75) rejected
 * 4. State Machine Locking: rejected when assistantState !== 'DORMANT' or listener paused
 * 5. Partial & Rejected Recognition Safety: isFinal !== true or isRejected !== false rejected
 * 6. Acoustic Settling: suppressed when Date.now() < wakeResumeNotBefore
 * 7. Listener Resume Guard: shouldResumeWakeListener respects state & settling window
 * 8. Telemetry Tracking: totalEvaluations, accepted, rejected, and resetWakeTelemetry()
 */

import path from 'path';

// Import production wake-gate module directly from apps/desktop
const wakeGatePath = path.resolve(__dirname, '../../../../apps/desktop/wake-gate.js');
// eslint-disable-next-line @typescript-eslint/no-var-requires
const {
  isValidWakeEvent,
  shouldResumeWakeListener,
  getWakeTelemetry,
  resetWakeTelemetry,
  MIN_WAKE_CONFIDENCE,
} = require(wakeGatePath);

function assert(condition: boolean, message: string) {
  if (!condition) {
    throw new Error(`Assertion failed: ${message}`);
  }
}

const dormantContext = (overrides: Record<string, unknown> = {}) => ({
  assistantState: 'DORMANT',
  isWakeListenerPaused: false,
  ...overrides,
});

const wakeCandidate = (overrides: Record<string, unknown> = {}) => ({
  type: 'candidate',
  text: 'AIVA',
  confidence: 0.92,
  isFinal: true,
  isRejected: false,
  ...overrides,
});

async function runWakeGateTestSuite() {
  console.log('\n============================================================');
  console.log('AIVA WAKE GATE & FALSE TRIGGER ELIMINATION TEST SUITE');
  console.log('============================================================\n');

  let passed = 0;
  let total = 0;

  async function test(name: string, fn: () => void | Promise<void>) {
    total++;
    try {
      await fn();
      console.log(`  ✓ PASS: ${name}`);
      passed++;
    } catch (err: any) {
      console.error(`  ✗ FAIL: ${name} -> ${err.message}`);
    }
  }

  // 1. Positive Wake Word Acceptance
  await test('1. Positive Acceptance: "AIVA" and "Hey AIVA" candidates are accepted', () => {
    resetWakeTelemetry();

    const res1 = isValidWakeEvent(
      wakeCandidate({ text: 'AIVA', confidence: 0.92 }),
      dormantContext()
    );
    assert(res1.accepted === true, 'Exact "AIVA" with high confidence must be accepted');
    assert(res1.keyword === 'AIVA', 'Keyword must be AIVA');

    const res2 = isValidWakeEvent(
      wakeCandidate({ text: 'Hey AIVA', confidence: 0.88 }),
      dormantContext()
    );
    assert(res2.accepted === true, 'Exact "Hey AIVA" must be accepted');
  });

  // 2. False Positive Rejection Matrix
  await test('2. False Trigger Matrix: Rejects conversational words and phonetic lookalikes', () => {
    resetWakeTelemetry();

    const falsePhrases = [
      'okay',
      'ok',
      'ava',
      'hey ava',
      'ai',
      'area',
      'idea',
      'java',
      'diva',
      'okay aiva',
      'this is an idea',
      'AI assistant',
      'hello',
      'hey',
      "I've",
      'I have',
      'weather',
      'music',
    ];

    for (const phrase of falsePhrases) {
      const res = isValidWakeEvent(
        wakeCandidate({ text: phrase, confidence: 0.99 }),
        dormantContext()
      );
      assert(res.accepted === false, `False phrase "${phrase}" must be rejected`);
      assert(
        res.reason === 'phrase is not an exact approved wake phrase',
        `Expected phrase rejection for "${phrase}", got: ${res.reason}`
      );
    }
  });

  // 3. Confidence Threshold Gating
  await test('3. Confidence Policy: Rejects weak candidates below MIN_WAKE_CONFIDENCE', () => {
    resetWakeTelemetry();
    assert(MIN_WAKE_CONFIDENCE === 0.75, `Expected MIN_WAKE_CONFIDENCE=0.75, got ${MIN_WAKE_CONFIDENCE}`);

    const low = isValidWakeEvent(
      wakeCandidate({ text: 'AIVA', confidence: 0.65 }),
      dormantContext()
    );
    assert(low.accepted === false, 'Confidence 0.65 must be rejected');
    assert(low.reason === 'confidence below threshold', `Expected confidence rejection, got: ${low.reason}`);

    const missing = isValidWakeEvent(
      wakeCandidate({ text: 'AIVA', confidence: undefined }),
      dormantContext()
    );
    assert(missing.accepted === false, 'Missing confidence must be rejected');
  });

  // 4. State Machine & Pause Gate
  await test('4. State Gate: Rejects wake events during active assistant presence or paused listener', () => {
    resetWakeTelemetry();

    for (const state of ['MATERIALIZING', 'LISTENING', 'THINKING', 'SPEAKING', 'EXECUTING', 'COOLDOWN']) {
      const res = isValidWakeEvent(
        wakeCandidate({ text: 'AIVA', confidence: 0.95 }),
        dormantContext({ assistantState: state })
      );
      assert(res.accepted === false, `Must reject wake during ${state}`);
      assert(res.reason === 'assistant is not dormant', `Expected dormant rejection, got: ${res.reason}`);
    }

    const paused = isValidWakeEvent(
      wakeCandidate({ text: 'AIVA', confidence: 0.95 }),
      dormantContext({ isWakeListenerPaused: true })
    );
    assert(paused.accepted === false, 'Must reject wake when listener is paused');
    assert(paused.reason === 'listener is paused or pause state is unknown', `Unexpected reason: ${paused.reason}`);
  });

  // 5. Partial & Rejected Recognition Safety
  await test('5. Partial & Rejected Recognition Safety: Rejects non-final, rejected, or non-candidate events', () => {
    resetWakeTelemetry();

    const partial = isValidWakeEvent(
      wakeCandidate({ isFinal: false }),
      dormantContext()
    );
    assert(partial.accepted === false, 'Non-final hypothesis must be rejected');
    assert(partial.reason === 'recognition is not final', `Unexpected reason: ${partial.reason}`);

    const rejected = isValidWakeEvent(
      wakeCandidate({ isRejected: true }),
      dormantContext()
    );
    assert(rejected.accepted === false, 'Rejected recognition must be rejected');

    const wrongType = isValidWakeEvent(
      wakeCandidate({ type: 'wake' }),
      dormantContext()
    );
    assert(wrongType.accepted === false, 'Unsupported event type must be rejected');
  });

  // 6. Acoustic Settling Window
  await test('6. Acoustic Settling: Rejects wake events while wakeResumeNotBefore is in the future', () => {
    resetWakeTelemetry();

    const futureResume = Date.now() + 800;
    const duringSettle = isValidWakeEvent(
      wakeCandidate({ text: 'AIVA', confidence: 0.95 }),
      dormantContext({ wakeResumeNotBefore: futureResume })
    );
    assert(duringSettle.accepted === false, 'Wake during acoustic settling window must be rejected');
    assert(duringSettle.reason === 'acoustic settling window is active', `Unexpected reason: ${duringSettle.reason}`);

    const pastResume = Date.now() - 100;
    const afterSettle = isValidWakeEvent(
      wakeCandidate({ text: 'AIVA', confidence: 0.95 }),
      dormantContext({ wakeResumeNotBefore: pastResume })
    );
    assert(afterSettle.accepted === true, 'Wake after acoustic settling window must be accepted');
  });

  // 7. Listener Resume Guard
  await test('7. Listener Resume Guard: shouldResumeWakeListener enforces dormant state and settling window', () => {
    const now = 1_000_000;
    assert(
      shouldResumeWakeListener({ assistantState: 'DORMANT', wakeListeningEnabled: true }, now) === true,
      'Should resume when DORMANT and enabled'
    );
    assert(
      shouldResumeWakeListener({ assistantState: 'SPEAKING', wakeListeningEnabled: true }, now) === false,
      'Must not resume while SPEAKING'
    );
    assert(
      shouldResumeWakeListener({ assistantState: 'DORMANT', wakeResumeNotBefore: now + 500 }, now) === false,
      'Must not resume before wakeResumeNotBefore'
    );
    assert(
      shouldResumeWakeListener({ assistantState: 'DORMANT', wakeListeningEnabled: false }, now) === false,
      'Must not resume when disabled'
    );
  });

  // 8. Telemetry Accounting
  await test('8. Telemetry Tracking: Accurate count of totalEvaluations, accepted, and rejected', () => {
    resetWakeTelemetry();

    isValidWakeEvent(wakeCandidate({ text: 'AIVA', confidence: 0.95 }), dormantContext());
    isValidWakeEvent(wakeCandidate({ text: 'okay', confidence: 0.95 }), dormantContext());
    isValidWakeEvent(wakeCandidate({ text: 'AIVA', confidence: 0.50 }), dormantContext());
    isValidWakeEvent(wakeCandidate({ text: 'AIVA', confidence: 0.95 }), dormantContext({ assistantState: 'SPEAKING' }));

    const telem = getWakeTelemetry();
    assert(telem.totalEvaluations === 4, `Expected 4 totalEvaluations, got ${telem.totalEvaluations}`);
    assert(telem.accepted === 1, `Expected 1 accepted, got ${telem.accepted}`);
    assert(telem.rejected === 3, `Expected 3 rejected, got ${telem.rejected}`);
    assert(telem.lastEventTime > 0, 'lastEventTime must be recorded on accepted wake');
  });

  console.log('\n============================================================');
  console.log(`TOTAL: ${total} | PASSED: ${passed} | FAILED: ${total - passed}`);
  console.log('============================================================\n');

  if (passed !== total) {
    process.exit(1);
  }
}

runWakeGateTestSuite().catch((err) => {
  console.error(err);
  process.exit(1);
});
