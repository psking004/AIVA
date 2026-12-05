// Centralized validation for native Windows speech-listener events.

const ALLOWED_WAKE_PHRASES = new Set(['AIVA', 'HEY AIVA']);
const MIN_WAKE_CONFIDENCE = 0.75;
const ACOUSTIC_SETTLING_WINDOW_MS = 800;

let telemetry = {
  totalEvaluations: 0,
  accepted: 0,
  rejected: 0,
  lastEventTime: 0,
};

function normalizeKeyword(text) {
  if (typeof text !== 'string') return '';
  return text.trim().toUpperCase().replace(/[^A-Z\s]/g, '').replace(/\s+/g, ' ');
}

function reject(parsed, reason, confidence, logger) {
  telemetry.rejected++;
  if (typeof logger === 'function') logger(`[WAKE GATE] Rejected candidate: ${reason}`);
  return {
    accepted: false,
    confidence: Number.isFinite(confidence) ? confidence : null,
    keyword: parsed && (parsed.keyword || parsed.text) || '',
    reason,
  };
}

function isValidWakeEvent(parsed, context = {}, logger) {
  telemetry.totalEvaluations++;
  const confidence = parsed && parsed.confidence;

  // Require the event shape emitted by SpeechRecognized in speech-listener.ps1.
  if (!parsed || parsed.type !== 'candidate') return reject(parsed, 'unsupported event type', confidence, logger);
  if (parsed.isFinal !== true) return reject(parsed, 'recognition is not final', confidence, logger);
  if (parsed.isRejected !== false) return reject(parsed, 'recognition was rejected or unspecified', confidence, logger);
  if (typeof confidence !== 'number' || !Number.isFinite(confidence)) {
    return reject(parsed, 'confidence is missing or invalid', confidence, logger);
  }
  if (confidence < MIN_WAKE_CONFIDENCE) return reject(parsed, 'confidence below threshold', confidence, logger);

  const rawText = typeof parsed.text === 'string' ? parsed.text : parsed.keyword;
  const clean = normalizeKeyword(rawText);
  if (!ALLOWED_WAKE_PHRASES.has(clean)) return reject(parsed, 'phrase is not an exact approved wake phrase', confidence, logger);

  // Only a truly dormant session may be woken. Paused state also covers the
  // acoustic settling window after DORMANT is entered.
  if (context.assistantState !== 'DORMANT') return reject(parsed, 'assistant is not dormant', confidence, logger);
  if (context.isWakeListenerPaused !== false) return reject(parsed, 'listener is paused or pause state is unknown', confidence, logger);
  if (Number.isFinite(context.wakeResumeNotBefore) && Date.now() < context.wakeResumeNotBefore) {
    return reject(parsed, 'acoustic settling window is active', confidence, logger);
  }

  telemetry.accepted++;
  telemetry.lastEventTime = Date.now();
  if (typeof logger === 'function') logger(`[WAKE GATE] Accepted exact phrase (confidence=${confidence})`);
  return { accepted: true, confidence, keyword: 'AIVA' };
}

function shouldResumeWakeListener(context = {}, now = Date.now()) {
  return context.wakeListeningEnabled !== false &&
    context.assistantState === 'DORMANT' &&
    (!Number.isFinite(context.wakeResumeNotBefore) || now >= context.wakeResumeNotBefore);
}

function getWakeTelemetry() {
  return { ...telemetry };
}

function resetWakeTelemetry() {
  telemetry = {
    totalEvaluations: 0,
    accepted: 0,
    rejected: 0,
    lastEventTime: 0,
  };
}

function evaluateWakeWord(candidate) {
  if (typeof candidate === 'string') return ALLOWED_WAKE_PHRASES.has(normalizeKeyword(candidate));
  if (!candidate) return false;
  return ALLOWED_WAKE_PHRASES.has(normalizeKeyword(candidate.text || candidate.keyword));
}

function isFalseTrigger() {
  return false;
}

module.exports = {
  isValidWakeEvent,
  shouldResumeWakeListener,
  getWakeTelemetry,
  resetWakeTelemetry,
  ALLOWED_WAKE_PHRASES,
  MIN_WAKE_CONFIDENCE,
  ACOUSTIC_SETTLING_WINDOW_MS,
  evaluateWakeWord,
  isFalseTrigger,
};
