const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const test = require('node:test');
const {
  isValidWakeEvent,
  shouldResumeWakeListener,
  MIN_WAKE_CONFIDENCE,
} = require('../wake-gate');

const listenerSource = fs.readFileSync(path.join(__dirname, '..', 'speech-listener.ps1'), 'utf8');
const mainSource = fs.readFileSync(path.join(__dirname, '..', 'main.js'), 'utf8');

// These fixtures mirror the fields serialized by SpeechRecognized,
// SpeechHypothesized, and SpeechRecognitionRejected in speech-listener.ps1.
function finalCandidate(text, confidence = 0.75) {
  return {
    type: 'candidate', text, confidence, isFinal: true, isRejected: false,
    audioDetectedMs: 1700000000000, confirmedMs: 1700000000120,
  };
}

function dormantContext(overrides = {}) {
  return {
    assistantState: 'DORMANT', isWakeListenerPaused: false, wakeResumeNotBefore: 0,
    ...overrides,
  };
}

test('gate contract matches the native PowerShell event schema', () => {
  assert.match(listenerSource, /\$wakePhrases\s*=\s*@\("AIVA",\s*"Hey AIVA"\)/);
  assert.doesNotMatch(listenerSource, /\$wakePhrases\s*=.*Iva/);
  assert.match(listenerSource, /type\s*=\s*"candidate"[\s\S]*?isFinal\s*=\s*\$false/);
  assert.match(listenerSource, /type\s*=\s*"candidate"[\s\S]*?isFinal\s*=\s*\$true[\s\S]*?isRejected\s*=\s*\$false/);
  assert.match(listenerSource, /type\s*=\s*"candidate"[\s\S]*?isFinal\s*=\s*\$true[\s\S]*?isRejected\s*=\s*\$true/);
  assert.match(listenerSource, /confidence\s*=\s*\[math\]::Round\(\$res\.Confidence,\s*3\)/);
});

test('exact AIVA phrase is accepted at the minimum confidence', () => {
  assert.equal(MIN_WAKE_CONFIDENCE, 0.75);
  assert.equal(isValidWakeEvent(finalCandidate('AIVA'), dormantContext()).accepted, true);
});

test('exact Hey AIVA phrase is accepted at the minimum confidence', () => {
  assert.equal(isValidWakeEvent(finalCandidate('Hey AIVA'), dormantContext()).accepted, true);
});

test('confidence below threshold is rejected', () => {
  assert.equal(isValidWakeEvent(finalCandidate('AIVA', 0.749), dormantContext()).accepted, false);
});

test('missing confidence is rejected', () => {
  const event = finalCandidate('AIVA');
  delete event.confidence;
  assert.equal(isValidWakeEvent(event, dormantContext()).accepted, false);
});

test('non-numeric, NaN, and infinite confidence are rejected', () => {
  for (const confidence of ['0.9', NaN, Infinity, -Infinity]) {
    assert.equal(isValidWakeEvent(finalCandidate('AIVA', confidence), dormantContext()).accepted, false);
  }
});

test('legacy IVA phrases are rejected', () => {
  assert.equal(isValidWakeEvent(finalCandidate('IVA'), dormantContext()).accepted, false);
  assert.equal(isValidWakeEvent(finalCandidate('Hey Iva'), dormantContext()).accepted, false);
});

test('substring and appended-word matches are rejected', () => {
  for (const text of ['AIVA PLEASE', 'HEY AIVA NOW', 'X AIVA Y', 'NOTAIVA']) {
    assert.equal(isValidWakeEvent(finalCandidate(text), dormantContext()).accepted, false, text);
  }
});

test('partial recognition payload from PowerShell is rejected', () => {
  const event = { type: 'candidate', text: 'AIVA', confidence: 0.99, isFinal: false };
  assert.equal(isValidWakeEvent(event, dormantContext()).accepted, false);
});

test('rejected recognition payload from PowerShell is rejected', () => {
  const event = { type: 'candidate', text: 'AIVA', confidence: 0.99, isFinal: true, isRejected: true };
  assert.equal(isValidWakeEvent(event, dormantContext()).accepted, false);
});

test('wake event during SPEAKING is rejected', () => {
  assert.equal(isValidWakeEvent(finalCandidate('AIVA'), dormantContext({ assistantState: 'SPEAKING' })).accepted, false);
});

test('wake event during COOLDOWN is rejected', () => {
  assert.equal(isValidWakeEvent(finalCandidate('AIVA'), dormantContext({ assistantState: 'COOLDOWN' })).accepted, false);
});

test('listener restart during SPEAKING and PROCESSING stays paused', () => {
  for (const assistantState of ['SPEAKING', 'PROCESSING']) {
    assert.equal(shouldResumeWakeListener({ assistantState, wakeListeningEnabled: true }, Date.now()), false);
  }
  assert.match(mainSource, /'-StartPaused'/);
  assert.match(mainSource, /if \(parsed\.type === 'ready'\)[\s\S]*?syncWakeListenerState\(\)/);
});

test('listener restart while dormant honors the configured listening preference', () => {
  assert.equal(shouldResumeWakeListener({ assistantState: 'DORMANT', wakeListeningEnabled: true }, 1000), true);
  assert.equal(shouldResumeWakeListener({ assistantState: 'DORMANT', wakeListeningEnabled: false }, 1000), false);
  assert.equal(shouldResumeWakeListener({ assistantState: 'DORMANT', wakeListeningEnabled: true, wakeResumeNotBefore: 1200 }, 1000), false);
  assert.equal(shouldResumeWakeListener({ assistantState: 'DORMANT', wakeListeningEnabled: true, wakeResumeNotBefore: 1200 }, 1200), true);
  assert.match(mainSource, /let wakeListeningEnabled = true/);
  assert.match(mainSource, /stop-wake-listener'[\s\S]*?wakeListeningEnabled = false/);
  assert.match(mainSource, /start-wake-listener'[\s\S]*?wakeListeningEnabled = true/);
});
