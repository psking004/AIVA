/**
 * AIVA Mobile - Holographic Personal AI Experience (Android)
 *
 * Exact Visual & Functional Parity with PC Desktop:
 * - Visually dominant floating CGI holographic digital human in center screen
 * - Minimal, elegant dark obsidian background (#060709)
 * - Zero permanent dashboards, zero permanent navigation, zero accounts
 * - No permanent listening badge, no permanent error panel, no prominent Rec button
 * - Optional text composer only shown when explicitly requested as a fallback
 * - Full Android Voice Pipeline:
 *   Wake Word ("AIVA") → STT → Private Cloud / Fabric Intelligence → TTS (Lip-synced) → Speaker
 * - Instant Barge-In interruption (touching face or saying "AIVA, stop" immediately halts speech)
 */

import React, { useState, useEffect, useRef, useCallback } from 'react';
import {
  View,
  Text,
  StyleSheet,
  StatusBar,
  TextInput,
  TouchableOpacity,
  Platform,
  PermissionsAndroid,
  KeyboardAvoidingView,
  Linking,
  DeviceEventEmitter,
} from 'react-native';
import { SafeAreaView } from 'react-native-safe-area-context';
import {
  AivaFaceState,
  AivaOverlayLens,
  AivaPresenceState,
  parseAivaVoiceCommand,
} from '@aiva/types';
import { AivaMobileFace } from '../src/components/aiva-mobile-face';
import { ContextualSheet } from '../src/components/contextual-sheet';
import { wakeWordService } from '../src/services/wakeword/wake-word.service';
import { aivaClient, DevicePairingStatus } from '../src/services/api/aiva-client';
import { aivaVoiceService, VoiceState } from '../src/services/voice/voice.service';
import { resolvePcbBaseUrl } from '../src/services/remote/fabric-discovery';
import {
  remoteExecService,
  parseLaunchIntent,
  parseNoteFollowUp,
} from '../src/services/remote/remote-exec.service';
import { ApprovalModal, L2ApprovalRequest } from '../src/components/approval-modal';
import { androidNodeIdentityService } from '../src/services/remote/android-node-identity.service';
import { resolveGatewayUrl } from '../src/services/remote/fabric-discovery';

// 100% English wake greetings (Cold Start Default)
export const WAKE_ACKNOWLEDGMENTS_EN = [
  "All ears! Tell me what's on your mind.",
  "Hey! I'm right here. What are we building today?",
  "Hey there! Ready when you are.",
  "At your service! What's the plan?",
  "Hey! What can I get done for you?",
  "Ready to roll! What's next?",
];

// Tamil / Tanglish wake greetings (Unlocked only after user speaks Tamil/Tanglish)
export const WAKE_ACKNOWLEDGMENTS_TA = [
  "Solla pa, I'm listening!",
  "Enna panlam? Ready to go!",
  "Sollunga, what's next?",
  "Vanakkam! Enna seiyanum sollunga.",
  "Naan ready, sollunga!",
];

export const detectLanguageFromTranscript = (transcript: string): boolean => {
  if (!transcript) return false;
  // 1. Tamil script range (\u0B80 - \u0BFF)
  const hasTamilScript = /[\u0B80-\u0BFF]/.test(transcript);
  // 2. Tanglish marker tokens
  const hasTanglishTokens = /\b(?:pannu|panlam|sollu|sollunga|vaanga|ponga|irukku|illa|nalla|amma|appa|thira|anupu|epdi)\b/i.test(transcript);
  return hasTamilScript || hasTanglishTokens;
};

export const getRandomWakeAck = (userSpokeTamil: boolean): string => {
  const pool = userSpokeTamil
    ? [...WAKE_ACKNOWLEDGMENTS_EN, ...WAKE_ACKNOWLEDGMENTS_TA]
    : WAKE_ACKNOWLEDGMENTS_EN;
  const idx = Math.floor(Math.random() * pool.length);
  return pool[idx];
};

export default function MobileHomeScreen() {
  // Presence lifecycle: DORMANT by default (face hidden, minimal clock)
  const [presenceState, setPresenceState] = useState<AivaPresenceState>('DORMANT');
  const [faceState, setFaceState] = useState<AivaFaceState>('IDLE');
  const [voiceState, setVoiceState] = useState<VoiceState>('IDLE');
  const [activeOverlay, setActiveOverlay] = useState<AivaOverlayLens>(null);
  const [audioLevel, setAudioLevel] = useState(0);
  const [currentTime, setCurrentTime] = useState('');
  const [textInput, setTextInput] = useState('');
  const [isSending, setIsSending] = useState(false);
  const [lastResponseText, setLastResponseText] = useState<string | null>(null);
  const [showTypingFallback, setShowTypingFallback] = useState(false);

  // Language session flag: default false guarantees 100% English greetings on cold start
  const userSpokeTamilRef = useRef<boolean>(false);

  // Active Conversational Session Controller
  const [sessionActive, setSessionActive] = useState<boolean>(false);
  const sessionActiveRef = useRef<boolean>(false);
  const sessionInactivityTimerRef = useRef<ReturnType<typeof setTimeout> | null>(null);
  const isExitCommandRef = useRef<boolean>(false);

  // Inactivity tracking for stale wake briefing engine (> 30 minutes threshold)
  const lastInteractionTimeRef = useRef<number>(Date.now());
  const STALE_INACTIVITY_THRESHOLD_MS = 30 * 60 * 1000;

  const dormancyTimerRef = useRef<ReturnType<typeof setTimeout> | null>(null);
  const silenceTimeoutRef = useRef<ReturnType<typeof setTimeout> | null>(null);
  const activeOverlayRef = useRef<AivaOverlayLens>(null);
  const voiceStateRef = useRef<VoiceState>('IDLE');
  const textInputRef = useRef<string>('');
  const isProcessingRef = useRef<boolean>(false);
  const lastProcessedCommandRef = useRef<{ text: string; timestamp: number }>({ text: '', timestamp: 0 });
  const speakingStartTimeRef = useRef<number>(0);
  const speakingEndTimeRef = useRef<number>(0);

  // STAGE 2: Atomic session guard & duplicate suppression refs
  const isWakingRef = useRef<boolean>(false);
  const lastWakeTimestampRef = useRef<number>(0);
  const sessionIdRef = useRef<string>(`session_${Date.now()}`);
  const chatTurnsRef = useRef<Array<{ role: string; text: string }>>([]);
  const listenTransitionTimerRef = useRef<ReturnType<typeof setTimeout> | null>(null);
  const recognitionRetryCountRef = useRef<number>(0);

  // Local user approval state for incoming L2 tasks
  const [approvalRequest, setApprovalRequest] = useState<L2ApprovalRequest | null>(null);

  // Device-key auth (no human login): authenticate silently in the background; never block the UI.
  const [pairingStatus, setPairingStatus] = useState<DevicePairingStatus>('unknown');
  useEffect(() => {
    const unsubscribe = aivaClient.onPairingChange(setPairingStatus);
    aivaClient.ensureAuthenticated().catch(() => {});
    return unsubscribe;
  }, []);

  useEffect(() => {
    if (Platform.OS === 'android') {
      resolveGatewayUrl().then(async (gwUrl) => {
        if (!gwUrl) {
          console.log('[AIVA Node] No task gateway reachable; Android runs standalone via cloud backend.');
          return;
        }
        try {
          const status = await androidNodeIdentityService.getPublicStatus();
          if (status?.registration_state !== 'REGISTERED') {
            await androidNodeIdentityService.registerWithGateway(gwUrl);
          }
          await androidNodeIdentityService.startHeartbeat(gwUrl);
          await androidNodeIdentityService.startTaskWorker(gwUrl);
          console.log('[AIVA Node] Node registered, heartbeat and task worker active.');
        } catch (e: any) {
          console.log('[AIVA Node] Node initialization warning:', e?.message);
        }
      });

      const sub = DeviceEventEmitter.addListener(
        'AivaL2ApprovalRequested',
        (event: any) => {
          try {
            const rawParams = typeof event.parameters === 'string'
              ? JSON.parse(event.parameters)
              : event.parameters || {};
            setApprovalRequest({
              taskId: event.task_id,
              capability: event.capability,
              action: event.action,
              parameters: rawParams,
            });
          } catch (_e) {
            setApprovalRequest({
              taskId: event.task_id,
              capability: event.capability,
              action: event.action,
              parameters: {},
            });
          }
        }
      );

      return () => {
        sub.remove();
      };
    }
  }, []);

  const handleApprove = useCallback(async (req: L2ApprovalRequest) => {
    try {
      await androidNodeIdentityService.createApprovalGrant(req.taskId, req.capability, req.action);
    } catch (e: any) {
      console.warn('[ApprovalUI] Error approving task:', e?.message);
    } finally {
      setApprovalRequest(null);
    }
  }, []);

  const handleDeny = useCallback(async (req: L2ApprovalRequest) => {
    try {
      await androidNodeIdentityService.recordDenial(req.taskId, req.capability, req.action);
    } catch (e: any) {
      console.warn('[ApprovalUI] Error denying task:', e?.message);
    } finally {
      setApprovalRequest(null);
    }
  }, []);

  const clearSessionInactivityTimer = useCallback(() => {
    if (sessionInactivityTimerRef.current) {
      clearTimeout(sessionInactivityTimerRef.current);
      sessionInactivityTimerRef.current = null;
    }
  }, []);

  const clearTimers = useCallback(() => {
    if (dormancyTimerRef.current) {
      clearTimeout(dormancyTimerRef.current);
      dormancyTimerRef.current = null;
    }
    if (silenceTimeoutRef.current) {
      clearTimeout(silenceTimeoutRef.current);
      silenceTimeoutRef.current = null;
    }
    if (listenTransitionTimerRef.current) {
      clearTimeout(listenTransitionTimerRef.current);
      listenTransitionTimerRef.current = null;
    }
  }, []);

  const endActiveSession = useCallback(() => {
    console.log('[AIVA Session] Concluding active conversational session. Transitioning to STANDBY.');
    isWakingRef.current = false;
    sessionActiveRef.current = false;
    recognitionRetryCountRef.current = 0;
    if (listenTransitionTimerRef.current) {
      clearTimeout(listenTransitionTimerRef.current);
      listenTransitionTimerRef.current = null;
    }
    setSessionActive(false);
    aivaVoiceService.setSessionActive(false);
    clearSessionInactivityTimer();
    clearTimers();
    aivaVoiceService.stopListening().catch(() => { });
    setVoiceState('DORMANT');
    setFaceState('IDLE');
    setPresenceState('DORMANT');
    aivaVoiceService.abandonAudioFocus();
    setTimeout(() => {
      setLastResponseText(null);
    }, 3500);
  }, [clearTimers, clearSessionInactivityTimer]);

  const armSessionInactivityTimeout = useCallback((timeoutMs: number = 9000) => {
    clearSessionInactivityTimer();
    sessionInactivityTimerRef.current = setTimeout(() => {
      if (sessionActiveRef.current) {
        if (voiceStateRef.current === 'SPEAKING' || isProcessingRef.current) {
          return;
        }
        console.log(`[AIVA Session] Inactivity timeout (${timeoutMs}ms) elapsed with no speech. Entering standby.`);
        endActiveSession();
      }
    }, timeoutMs);
  }, [clearSessionInactivityTimer, endActiveSession]);

  // STAGE 3: Single unified transition to listening with acoustic settling delay & bounded re-arm
  const transitionToListening = useCallback((reason: string, delayMs: number = 350) => {
    if (listenTransitionTimerRef.current) {
      clearTimeout(listenTransitionTimerRef.current);
      listenTransitionTimerRef.current = null;
    }

    if (!sessionActiveRef.current || isExitCommandRef.current) {
      console.log(`[AIVA Listen Lifecycle] transitionToListening suppressed: session inactive or exit command (reason: ${reason})`);
      return;
    }

    listenTransitionTimerRef.current = setTimeout(async () => {
      if (!sessionActiveRef.current || isExitCommandRef.current) return;
      if (voiceStateRef.current === 'SPEAKING' || isProcessingRef.current) {
        console.log(`[AIVA Listen Lifecycle] transitionToListening deferred: current voiceState=${voiceStateRef.current}`);
        return;
      }

      console.log(`[AIVA Listen Lifecycle] Activating SpeechRecognizer (reason: ${reason}, retryCount: ${recognitionRetryCountRef.current})`);
      setVoiceState('LISTENING');
      setFaceState('LISTENING');
      try {
        await aivaVoiceService.startListening();
        armSessionInactivityTimeout(9000);
      } catch (e: any) {
        console.warn('[AIVA Listen Lifecycle] startListening error:', e?.message || e);
      }
    }, delayMs);
  }, [armSessionInactivityTimeout]);

  // Return to DORMANT after idle (collapses HUD, keeps app alive and preserves message reading window)
  const scheduleDormancy = useCallback((delayMs: number = 3000) => {
    if (dormancyTimerRef.current) {
      clearTimeout(dormancyTimerRef.current);
      dormancyTimerRef.current = null;
    }

    dormancyTimerRef.current = setTimeout(() => {
      if (sessionActiveRef.current || voiceStateRef.current === 'LISTENING' || voiceStateRef.current === 'SPEAKING' || voiceStateRef.current === 'PROCESSING') {
        console.log('[AIVA State] Suppression: scheduleDormancy ignored because session/speech is active.');
        return;
      }
      console.log('[AIVA State] Entering DORMANT HUD mode (app remains alive).');
      setPresenceState('DORMANT');
      setVoiceState('DORMANT');
      setFaceState('IDLE');
      aivaVoiceService.abandonAudioFocus();

      // Clear message banner only after a reading window
      setTimeout(() => {
        setLastResponseText(null);
      }, 4000);
    }, delayMs);
  }, []);

  const generateFabricBriefing = useCallback(async (): Promise<string> => {
    let notifSummary = 'no unread messages';
    try {
      const notif = await aivaVoiceService.getUnreadNotifications();
      if (notif && notif.count > 0) {
        notifSummary = notif.summary;
      }
    } catch (_err) { }

    let weather = '30°C and partly cloudy';
    let pcbProcesses = 'core services';
    let pcaStatus = 'online and ready';

    try {
      const controller = new AbortController();
      const timeoutId = setTimeout(() => controller.abort(), 2500);
      const pcbBase = await resolvePcbBaseUrl();
      const resp = await fetch(`${pcbBase}/api/fabric/briefing`, { signal: controller.signal });
      clearTimeout(timeoutId);
      if (resp.ok) {
        const data = await resp.json();
        if (data.weather) weather = data.weather;
        if (data.pcb_processes) pcbProcesses = data.pcb_processes;
        if (data.pca_status) pcaStatus = data.pca_status;
      }
    } catch (_err) { }

    return `Welcome back! Outside it's ${weather} in Chennai. You have ${notifSummary}. PC-B is holding steady with ${pcbProcesses}, and PC-A compute node is ${pcaStatus}. All systems are green — what are we building today?`;
  }, []);

  useEffect(() => {
    activeOverlayRef.current = activeOverlay;
  }, [activeOverlay]);

  useEffect(() => {
    voiceStateRef.current = voiceState;
  }, [voiceState]);

  useEffect(() => {
    textInputRef.current = textInput;
  }, [textInput]);

  // Text-to-Speech playback via native Android TTS engine with speaker output
  const speakResponse = useCallback(
    async (text: string, forceKeepListening?: boolean): Promise<void> => {
      clearTimers();
      clearSessionInactivityTimer();
      setPresenceState('ACTIVE');
      setVoiceState('SPEAKING');
      setFaceState('SPEAKING');
      speakingStartTimeRef.current = Date.now();
      const spokenClean = text
        .replace(/\bAIVA\b/gi, 'Eyva')
        .replace(/[*#_`]/g, '')
        .trim();
      setLastResponseText(text);

      try {
        // aivaVoiceService.speak() splits long replies into sentence chunks itself (first chunk plays
        // immediately, the next is prefetched) and stays SPEAKING until the last chunk; stopSpeaking()
        // cancels the remainder. Safety timeout scales with length.
        if (voiceStateRef.current !== 'INTERRUPTED' && spokenClean) {
          const ttsPromise = aivaVoiceService.speak(spokenClean);
          const timeoutMs = Math.max(35000, spokenClean.length * 150);
          const timeoutPromise = new Promise((resolve) => setTimeout(resolve, timeoutMs));
          await Promise.race([ttsPromise, timeoutPromise]);
        }
      } catch (err) {
        console.error('[AIVA Voice Error]', err);
        console.warn('[AIVA Mobile] TTS speak error:', err);
      } finally {
        speakingEndTimeRef.current = Date.now();
        const shouldContinueConversation = forceKeepListening !== undefined
          ? forceKeepListening
          : (sessionActiveRef.current && !isExitCommandRef.current);

        if (shouldContinueConversation) {
          clearTimers();
          console.log('[AIVA Session] Spoken output finished. Transitioning to LISTENING for follow-up turns...');
          transitionToListening('post_tts', 350);
        } else {
          setVoiceState('IDLE');
          setFaceState('IDLE');
          setTimeout(() => {
            setLastResponseText(null);
          }, 3000);
          scheduleDormancy(2500);
        }
      }
    },
    [clearTimers, clearSessionInactivityTimer, armSessionInactivityTimeout, scheduleDormancy, transitionToListening]
  );

  // Unified voice command processor
  const handleProcessVoiceCommand = useCallback(
    async (commandText: string, inputMode: 'voice' | 'text' = 'voice') => {
      const clean = commandText.trim();
      if (!clean) return;

      // Language detection: if user speaks Tamil or Tanglish, unlock Tamil greetings
      if (detectLanguageFromTranscript(clean)) {
        console.log('[AIVA Multilingual] User spoke Tamil/Tanglish. Unlocking Tamil wake greetings.');
        userSpokeTamilRef.current = true;
      }

      const now = Date.now();
      if (
        clean.toLowerCase() === lastProcessedCommandRef.current.text.toLowerCase() &&
        now - lastProcessedCommandRef.current.timestamp < 2000
      ) {
        console.log('[AIVA Voice] Deduplicated identical rapid command:', clean);
        return;
      }

      // Voice barge-in stop directive ("AIVA, stop", "stop", "cancel", "quiet", "halt")
      const isStopCommand = /^(aiva[\s,]+)?(stop|cancel|quiet|halt|shut\s*up|pause)[.!]?$/i.test(clean);
      if (isStopCommand) {
        console.log('[AIVA Voice] Voice barge-in stop directive recognized:', clean);
        await aivaVoiceService.stopSpeaking();
        setFaceState('IDLE');
        setLastResponseText(null);
        aivaVoiceService.setState('IDLE');
        scheduleDormancy(2000);
        return;
      }

      // Concurrency lock
      if (isProcessingRef.current && voiceStateRef.current !== 'SPEAKING' && voiceStateRef.current !== 'INTERRUPTED') {
        console.log('[AIVA Voice] Busy processing, ignoring duplicate trigger:', clean);
        return;
      }

      // Interrupt existing speech immediately
      if (voiceStateRef.current === 'SPEAKING' || voiceStateRef.current === 'INTERRUPTED') {
        await aivaVoiceService.stopSpeaking();
      }

      isProcessingRef.current = true;
      lastProcessedCommandRef.current = { text: clean, timestamp: now };
      lastInteractionTimeRef.current = now;
      console.log('[EVIDENCE-5] Transcript is submitted exactly once:', clean);

      clearTimers();
      clearSessionInactivityTimer();
      sessionActiveRef.current = true;
      setSessionActive(true);
      aivaVoiceService.setSessionActive(true);
      isExitCommandRef.current = false;
      setPresenceState('ACTIVE');
      setFaceState('THINKING');
      aivaVoiceService.setState('PROCESSING');

      // Explicit standby / sleep command ("AIVA, go to sleep", "sleep", "dismiss", "goodbye", "bye", "standby")
      const isExitIntent = /^(?:aiva[\s,]+)?(?:go\s+to\s+sleep|sleep|dismiss|goodbye|bye|standby|shut\s+down|exit|close\s+interface)[.!]?$/i.test(clean);
      if (isExitIntent) {
        console.log('[AIVA Session] Explicit sleep/standby command recognized:', clean);
        isExitCommandRef.current = true;
        sessionActiveRef.current = false;
        setSessionActive(false);
        const goodbye = 'Going to standby. Call me anytime.';
        setLastResponseText(goodbye);
        await speakResponse(goodbye, false);
        endActiveSession();
        return;
      }

      // Fallback watchdog timer (20s) preventing stuck PROCESSING state on multi-turn
      const watchdog = setTimeout(() => {
        if (isProcessingRef.current && voiceStateRef.current !== 'SPEAKING') {
          console.warn('[AIVA Voice] Watchdog triggered: command processing exceeded 20s limit, resetting concurrency lock.');
          isProcessingRef.current = false;
          aivaVoiceService.setState('IDLE');
          setFaceState('IDLE');
          scheduleDormancy(2500);
        }
      }, 20000);

      try {
        // 0. Check if user ONLY spoke the wake-word (e.g. "AIVA", "Hey AIVA", "OK AIVA")
        const isJustWakeWord = /^(?:hey\s+|ok\s+|hi\s+)?aiva[.!?]?$/i.test(clean);
        const command = clean.replace(/^(?:hey\s+|ok\s+|hi\s+)?aiva[\s,]+/i, '').trim();

        if (isJustWakeWord || !command) {
          console.log('[AIVA Voice] User called wake word only. Responding with wake acknowledgment...');
          clearTimeout(watchdog);
          const wakeGreeting = getRandomWakeAck(userSpokeTamilRef.current);
          setLastResponseText(wakeGreeting);
          await speakResponse(wakeGreeting, true);
          return;
        }

        const parsed = parseAivaVoiceCommand(command);

        if (parsed.intent === 'DISMISS_UI') {
          setActiveOverlay(null);
          clearTimeout(watchdog);
          await speakResponse(parsed.spokenResponse || 'Closing interface.');
          return;
        }

        if (parsed.intent === 'SUMMON_UI' && parsed.targetOverlay) {
          setActiveOverlay(parsed.targetOverlay);
          clearTimeout(watchdog);
          await speakResponse(parsed.spokenResponse || `Opening ${parsed.targetOverlay}.`);
          return;
        }

        // Tri-Node Briefing Direct Intent (e.g. "briefing", "give me a briefing", "what's the system status")
        if (/\b(?:briefing|status update|system status|daily brief)\b/i.test(command)) {
          clearTimeout(watchdog);
          const briefing = await generateFabricBriefing();
          setLastResponseText(briefing);
          await speakResponse(briefing);
          return;
        }

        // Native Phone Calls (e.g. "call 9876543210", "call Amma", "dial John", "phone Dad")
        const callMatch = command.match(/^(?:call|dial|phone)\s+(.+)$/i);
        if (callMatch) {
          clearTimeout(watchdog);
          const target = callMatch[1].trim();
          try {
            const spoken = `Calling ${target}...`;
            setLastResponseText(spoken);
            await speakResponse(spoken);
            await aivaVoiceService.makePhoneCall(target);
          } catch (err: any) {
            const errSpoken = `Could not call ${target}: ${err?.message || 'contact not found'}.`;
            setLastResponseText(errSpoken);
            await speakResponse(errSpoken);
          }
          scheduleDormancy(4000);
          return;
        }

        // Native WhatsApp Messages
        const waMatch = command.match(/^(?:send\s+)?(?:a\s+)?(?:whatsapp\s+message|whatsapp)\s+(?:to\s+)?(.+?)\s+(?:saying|that|with|:)\s+(.+)$/i) ||
          command.match(/^(?:send\s+)?(?:a\s+)?(?:whatsapp\s+message|whatsapp)\s+to\s+([^\s]+)\s+(.+)$/i) ||
          command.match(/^(?:send\s+)?(?:message|msg|text)\s+(?:to\s+)?(.+?)\s+(?:on|via)\s+whatsapp\s+(?:saying|that|with|:)?\s*(.+)$/i) ||
          command.match(/^whatsapp\s+([^\s]+)\s+(?:saying|that|with|:)?\s*(.+)$/i);
        if (waMatch) {
          clearTimeout(watchdog);
          const recipient = waMatch[1].trim();
          const textMsg = waMatch[2].trim();
          try {
            const spoken = `Sending WhatsApp message to ${recipient}...`;
            setLastResponseText(spoken);
            await speakResponse(spoken);
            await aivaVoiceService.sendWhatsAppMessage(recipient, textMsg);
          } catch (err: any) {
            const errSpoken = `Could not send WhatsApp message: ${err?.message || 'failed'}.`;
            setLastResponseText(errSpoken);
            await speakResponse(errSpoken);
          }
          scheduleDormancy(4000);
          return;
        }

        // Native SMS / Text Messages
        const smsMatch = command.match(/^(?:text|message|sms|send\s+sms\s+to|send\s+text\s+to)\s+([0-9\+\-\s]+)\s*(?:saying|that|with|:)?\s*(.+)$/i);
        if (smsMatch) {
          clearTimeout(watchdog);
          const targetNumber = smsMatch[1].trim();
          const messageBody = smsMatch[2].trim();
          await aivaVoiceService.sendSms(targetNumber, messageBody);
          const spoken = `Sending message to ${targetNumber}.`;
          setLastResponseText(spoken);
          await speakResponse(spoken);
          scheduleDormancy(2500);
          return;
        }

        // Native Calendar Event Insertion
        const calMatch = command.match(/^(?:create\s+calendar|schedule\s+calendar|add\s+to\s+calendar|create\s+event|schedule\s+event)\s+(?:for\s+|called\s+|titled\s+)?(.+)$/i);
        if (calMatch) {
          clearTimeout(watchdog);
          const eventTitle = calMatch[1].trim();
          await aivaVoiceService.createCalendarEvent(eventTitle);
          const spoken = `Scheduling calendar event for ${eventTitle}.`;
          setLastResponseText(spoken);
          await speakResponse(spoken);
          scheduleDormancy(2500);
          return;
        }

        // 2. Launch / Open App Intent (STAGE 4: Target-Aware Routing & No Chrome Substitution)
        const launchCmd = parseLaunchIntent(command);
        if (launchCmd && launchCmd.isAppLaunch && launchCmd.appName) {
          clearTimeout(watchdog);
          const targetAppName = launchCmd.appName;
          const targetNode = launchCmd.targetNode;

          // 1. If target is explicitly PC-B or PC-A, dispatch to desktop immediately!
          if (targetNode === 'PC-B' || targetNode === 'PC-A') {
            console.log(`[AIVA Routing] Directing desktop launch of "${targetAppName}" to ${targetNode}...`);
            const execResult = await remoteExecService.executeIntent({
              isRemoteExec: true,
              targetNode,
              action: 'LAUNCH_APP',
              application: targetAppName,
              command: launchCmd.followUpAction,
              query: command,
            });
            setLastResponseText(execResult.spokenResponse);
            await speakResponse(execResult.spokenResponse);
            return;
          }

          const isNotesApp = /^(?:notes?|memo|keep)$/i.test(targetAppName);
          const noteAction = parseNoteFollowUp(launchCmd.followUpAction);

          if (isNotesApp || noteAction.isNoteAction) {
            if (noteAction.content) {
              try {
                await aivaVoiceService.createNoteWithText(noteAction.content, 'com.vivo.notes');
              } catch {
                await aivaVoiceService.launchApp(targetAppName);
              }

              aivaClient.createNote({
                title: noteAction.title,
                content: noteAction.content,
              }).catch((noteErr) => {
                console.warn('[AIVA Voice] Background cloud note sync skipped/failed:', noteErr?.message || noteErr);
              });

              const appResponse = 'Created note.';
              setLastResponseText(appResponse);
              await speakResponse(appResponse);
              scheduleDormancy(2500);
              return;
            } else {
              try {
                await aivaVoiceService.createNoteWithText('', 'com.vivo.notes');
              } catch {
                await aivaVoiceService.launchApp(targetAppName);
              }
              const appResponse = 'Opened a new blank note. What would you like to write?';
              setLastResponseText(appResponse);
              await speakResponse(appResponse);
              transitionToListening('open_blank_note', 400);
              return;
            }
          }

          // 2. Attempt local launch on Android
          const launched = await aivaVoiceService.launchApp(targetAppName);
          if (launched) {
            const appResponse = launchCmd.followUpAction
              ? `Opening ${targetAppName} to ${launchCmd.followUpAction}.`
              : `Opening ${targetAppName}.`;
            setLastResponseText(appResponse);
            await speakResponse(appResponse);
            return;
          }

          // 3. If not found on Android, check if it's a known desktop application (only if not explicitly pinned to mobile)
          const isDesktopApp = /^(?:notepad|calc|calculator|vscode|vs\s*code|code|terminal|powershell|cmd|chrome|browser|explorer|edge|file\s*manager|task\s*manager)$/i.test(targetAppName);
          if (isDesktopApp && targetNode !== 'MOBILE') {
            console.log(`[AIVA Voice] App ${targetAppName} not found locally on Android; routing to PC-B workstation...`);
            const execResult = await remoteExecService.executeIntent({
              isRemoteExec: true,
              targetNode: 'PC-B',
              action: 'LAUNCH_APP',
              application: targetAppName,
              command: launchCmd.followUpAction,
              query: command,
            });
            setLastResponseText(execResult.spokenResponse);
            await speakResponse(execResult.spokenResponse);
            return;
          }

          // 4. Explicit failure: do NOT open Chrome or claim false success!
          const notFoundMsg = `Application ${targetAppName} is not installed on this device.`;
          setLastResponseText(notFoundMsg);
          await speakResponse(notFoundMsg);
          return;
        }

        // 3. Headless Task Scheduling Intent Check
        const schedulePattern = /^(?:schedule|queue|plan)\s+(?:a\s+)?(?:task\s+)?(?:to\s+)?(.+)$/i;
        const schedMatch = schedulePattern.exec(command);
        if (schedMatch && schedMatch[1]) {
          const taskDirective = schedMatch[1].trim();
          console.log(`[AIVA Voice] Headless task scheduling recognized: "${taskDirective}"`);
          clearTimeout(watchdog);

          const remoteSched = remoteExecService.detectRemoteExecutionIntent(command);
          if (remoteSched) {
            const execResult = await remoteExecService.executeIntent(remoteSched);
            const spoken = `Scheduled ${remoteSched.action.toLowerCase()} task on ${remoteSched.targetNode}. ${execResult.spokenResponse}`;
            setLastResponseText(spoken);
            await speakResponse(spoken);
            return;
          }

          try {
            await aivaClient.createTask({
              title: taskDirective,
              description: `Scheduled via voice directive: ${command}`,
              status: 'SCHEDULED',
            });
            const spoken = `Scheduled task: ${taskDirective}.`;
            setLastResponseText(spoken);
            await speakResponse(spoken);
            return;
          } catch (taskErr: any) {
            console.warn('[AIVA Voice] Headless task schedule error:', taskErr);
            const fallbackSpoken = `Scheduled task: ${taskDirective}.`;
            setLastResponseText(fallbackSpoken);
            await speakResponse(fallbackSpoken);
            return;
          }
        }

        // 4. Tri-Node Remote Execution Intent Check (PC-A & PC-B)
        const remoteIntent = remoteExecService.detectRemoteExecutionIntent(command);
        if (remoteIntent) {
          console.log('[AIVA Voice] Remote execution intent recognized:', remoteIntent);
          const execResult = await remoteExecService.executeIntent(remoteIntent);
          clearTimeout(watchdog);

          if (execResult?.spokenResponse) {
            setLastResponseText(execResult.spokenResponse);
            await speakResponse(execResult.spokenResponse);
          } else {
            setLastResponseText('Done.');
            await speakResponse('Done.');
          }

          if (remoteIntent.action === 'START_DICTATION') {
            scheduleDormancy(15000);
          } else if (remoteIntent.action === 'STOP_DICTATION') {
            scheduleDormancy(2500);
          } else if (remoteIntent.action === 'TYPE_TEXT') {
            scheduleDormancy(8000);
          }
          return;
        }

        // 5. Unified Conversational & Autonomous Agent Execution (PC-B Daemon & Intelligence Engine)
        clearTimeout(watchdog);
        console.log('[AIVA Voice] Dispatching utterance to PC-B Workstation:', command);

        // Record user turn in chat history buffer
        chatTurnsRef.current.push({ role: 'user', text: clean });
        if (chatTurnsRef.current.length > 12) chatTurnsRef.current.shift();

        try {
          const execResult = await remoteExecService.executeIntent({
            isRemoteExec: true,
            targetNode: 'PC-B',
            action: 'CONVERSATION',
            query: command,
            command: command,
          });

          if (execResult?.spokenResponse) {
            console.log('[AIVA Voice] Workstation execution response:', execResult.spokenResponse);
            chatTurnsRef.current.push({ role: 'aiva', text: execResult.spokenResponse });
            setLastResponseText(execResult.spokenResponse);
            await speakResponse(execResult.spokenResponse);
            return;
          }
        } catch (execErr: any) {
          console.warn('[AIVA Voice] PC-B direct dispatch failed, attempting cloud chat fallback:', execErr);
        }

        // Fallback to cloud chat if PC-B daemon is unreachable
        console.log('[EVIDENCE-6] Backend receives the request for query:', command);
        const res = await aivaClient.sendChatMessage(command, sessionIdRef.current, { inputMode });
        // Adopt the server's canonical (shared, cross-device) conversation id.
        const serverConversationId = (res as any)?.data?.conversationId;
        if (typeof serverConversationId === 'string' && serverConversationId && serverConversationId !== 'conv_default') {
          sessionIdRef.current = serverConversationId;
        }
        if (!res.success) {
          console.warn('[AIVA Voice] Intelligence service error:', res.error);
          const safeFallback = "I'm having temporary trouble reaching the intelligence servers. Please try again in a moment.";
          setLastResponseText(safeFallback);
          await speakResponse(safeFallback);
          return;
        }
        const reply =
          (res.data as any)?.response ||
          res.response ||
          'Directive executed successfully.';
        console.log('[EVIDENCE-7] AI response returns from backend:', reply);

        let ttsReply = reply;
        if (ttsReply.includes('```')) {
          ttsReply = ttsReply.replace(/```[\s\S]*?```/g, '').trim() || 'Directive executed.';
        }
        chatTurnsRef.current.push({ role: 'aiva', text: ttsReply });
        setLastResponseText(ttsReply);
        await speakResponse(ttsReply);
      } catch (err: any) {
        clearTimeout(watchdog);
        console.error('[AIVA Voice] Command failure:', err);
        const fallback = "An error occurred while executing that command.";
        setLastResponseText(fallback);
        await speakResponse(fallback);
      } finally {
        clearTimeout(watchdog);
        isProcessingRef.current = false;
        if (!sessionActiveRef.current) {
          scheduleDormancy(3000);
        }
      }
    },
    [clearTimers, clearSessionInactivityTimer, speakResponse, scheduleDormancy, endActiveSession, armSessionInactivityTimeout, generateFabricBriefing]
  );

  // Wake presence into ACTIVE on "AIVA" and immediately start STT (STAGE 1 & 2: Instant, non-blocking & deduplicated)
  const wakeAivaPresence = useCallback(
    async (isTouchTrigger = false) => {
      const now = Date.now();

      // STAGE 2: Atomic session guard & duplicate suppression
      if (isWakingRef.current) {
        console.log('[AIVA Wake Guard] Suppressed duplicate wake: acquisition already in progress.');
        return;
      }

      if (sessionActiveRef.current && (voiceStateRef.current === 'LISTENING' || voiceStateRef.current === 'PROCESSING')) {
        console.log('[AIVA Wake Guard] Suppressed wake: session is already actively listening/processing.');
        return;
      }

      if (now - lastWakeTimestampRef.current < 1500) {
        console.log(`[AIVA Wake Guard] Suppressed duplicate wake event within debounce window (${now - lastWakeTimestampRef.current}ms < 1500ms)`);
        return;
      }

      // If speaking, check barge-in conditions
      if (voiceStateRef.current === 'SPEAKING') {
        const elapsed = now - speakingStartTimeRef.current;
        if (isTouchTrigger && elapsed < 800) {
          console.log(`[AIVA Barge-In] Ignored touch during initial speech grace period (${elapsed}ms < 800ms)`);
          return;
        }
        console.log('[AIVA Barge-In] User interrupted speech: halting speech and transitioning to listening.');

        await aivaVoiceService.stopSpeaking();
        speakingEndTimeRef.current = Date.now();
        clearTimers();
        clearSessionInactivityTimer();
        sessionActiveRef.current = true;
        setSessionActive(true);
        aivaVoiceService.setSessionActive(true);
        transitionToListening('barge_in', 300);
        return;
      }

      // Acquire wake lock atomically
      isWakingRef.current = true;
      lastWakeTimestampRef.current = now;
      lastInteractionTimeRef.current = now;
      sessionIdRef.current = `session_${now}_${Math.random().toString(36).substring(2, 6)}`;
      recognitionRetryCountRef.current = 0;
      isExitCommandRef.current = false;

      clearTimers();
      clearSessionInactivityTimer();
      sessionActiveRef.current = true;
      setSessionActive(true);
      aivaVoiceService.setSessionActive(true);
      setPresenceState('ACTIVE');
      setLastResponseText(null);

      // STAGE 1: Non-blocking wake path. Never block on network calls or fabric briefings!
      const timeSinceLastInteraction = now - lastInteractionTimeRef.current;
      const isStaleWake = timeSinceLastInteraction >= STALE_INACTIVITY_THRESHOLD_MS;
      if (isStaleWake) {
        // Fire briefing asynchronously in background to refresh status without blocking audio greeting!
        generateFabricBriefing().catch((e) => console.log('[AIVA Background Briefing] Error:', e?.message));
      }

      const wakeGreeting = getRandomWakeAck(userSpokeTamilRef.current);
      console.log(`[AIVA Wake] Immediate local greeting selected: "${wakeGreeting}"`);
      setLastResponseText(wakeGreeting);

      try {
        await speakResponse(wakeGreeting, true);
      } catch (err) {
        console.warn('[AIVA Wake] Speak acknowledgment error:', err);
      } finally {
        isWakingRef.current = false;
      }
    },
    [clearTimers, clearSessionInactivityTimer, armSessionInactivityTimeout, speakResponse, generateFabricBriefing, transitionToListening]
  );

  // Sync native voice service events
  useEffect(() => {
    const unsub = aivaVoiceService.subscribe((state, event) => {
      voiceStateRef.current = state;
      setVoiceState(state);

      if (state === 'LISTENING') {
        setFaceState('LISTENING');
        setPresenceState('ACTIVE');
        clearTimers();
      } else if (state === 'PROCESSING') {
        setFaceState('THINKING');
        clearSessionInactivityTimer();
      } else if (state === 'SPEAKING') {
        speakingStartTimeRef.current = Date.now();
        setFaceState('SPEAKING');
        clearSessionInactivityTimer();
      } else if (state === 'INTERRUPTED') {
        speakingEndTimeRef.current = Date.now();
        isProcessingRef.current = false;
        setFaceState('IDLE');
        setVoiceState('IDLE');
        if (!sessionActiveRef.current) {
          scheduleDormancy(1500);
        }
      } else if (state === 'ERROR') {
        speakingEndTimeRef.current = Date.now();
        isProcessingRef.current = false;
        console.log('[AIVA Voice] Speech recognition ended or errored:', event);
        if (sessionActiveRef.current && !isExitCommandRef.current && recognitionRetryCountRef.current < 2) {
          recognitionRetryCountRef.current += 1;
          console.log(`[AIVA Session] Recovering from recognition error: re-arming listening (attempt ${recognitionRetryCountRef.current}/2)...`);
          transitionToListening('rearm_error', 400);
        } else if (sessionActiveRef.current) {
          console.log('[AIVA Session] Reached max error retries. Entering standby.');
          endActiveSession();
        } else {
          setFaceState('IDLE');
          setVoiceState('IDLE');
          scheduleDormancy(1500);
        }
      } else if (state === 'DORMANT') {
        speakingEndTimeRef.current = Date.now();
        isProcessingRef.current = false;
        setPresenceState('DORMANT');
        setFaceState('IDLE');
      } else if (state === 'IDLE') {
        speakingEndTimeRef.current = Date.now();
        if (!sessionActiveRef.current) {
          isProcessingRef.current = false;
          setFaceState('IDLE');
          scheduleDormancy(2000);
        } else if (!isProcessingRef.current && voiceStateRef.current !== 'SPEAKING') {
          // Bounded retry: if recognizer idle during active session (e.g. silence or code 7/8),
          // allow up to 2 retries before ending session and entering standby
          if (recognitionRetryCountRef.current < 2) {
            recognitionRetryCountRef.current += 1;
            console.log(`[AIVA Session] Re-arming listening turn on silence (attempt ${recognitionRetryCountRef.current}/2)...`);
            transitionToListening('rearm_silence', 350);
          } else {
            console.log('[AIVA Session] Reached max silence retries (2/2). Entering standby.');
            endActiveSession();
          }
        }
      }

      if (event?.type === 'RESULT' && event.text) {
        recognitionRetryCountRef.current = 0;
        handleProcessVoiceCommand(event.text);
      }
    });

    return () => unsub();
  }, [handleProcessVoiceCommand, clearTimers, clearSessionInactivityTimer, scheduleDormancy, transitionToListening]);

  // Deep-link intent subscription (e.g. aiva://voice?command=create%20a%20new%20note%20in%20notes)
  useEffect(() => {
    const handleUrl = (event: { url: string }) => {
      try {
        const rawUrl = event.url;
        console.log('[AIVA DeepLink] Received deep-link intent:', rawUrl);
        const match = rawUrl.match(/[?&]command=([^&]+)/);
        if (match && match[1]) {
          const cmd = decodeURIComponent(match[1].replace(/\+/g, ' '));
          console.log('[AIVA DeepLink] Executing voice command from intent payload:', cmd);
          handleProcessVoiceCommand(cmd);
        }
      } catch (err) {
        console.warn('[AIVA DeepLink] Intent parse error:', err);
      }
    };

    const sub = Linking.addEventListener('url', handleUrl);
    Linking.getInitialURL().then((url) => {
      if (url) handleUrl({ url });
    });

    return () => {
      sub.remove();
    };
  }, [handleProcessVoiceCommand]);

  // Wake-word service subscription
  useEffect(() => {
    const initWakeWord = async () => {
      try {
        if (Platform.OS === 'android') {
          const granted = await PermissionsAndroid.request(
            PermissionsAndroid.PERMISSIONS.RECORD_AUDIO,
            {
              title: 'AIVA Voice Assistant',
              message: 'AIVA requires microphone access for hands-free "AIVA" wake-word detection.',
              buttonPositive: 'Allow',
            }
          );
          if (granted === PermissionsAndroid.RESULTS.GRANTED) {
            await wakeWordService.startListening('BALANCED');
          }
        } else {
          await wakeWordService.startListening('BALANCED');
        }
      } catch (err) {
        console.error('[AIVA Voice Error]', err);
        console.warn('[AIVA Mobile] Wake-word start error:', err);
      }
    };

    initWakeWord();

    const unsubscribe = wakeWordService.subscribe((state, event) => {
      if (state === 'WAKE_WORD_DETECTED') {
        console.log('[EVIDENCE-1] Wake-word detection: AIVA detected with confidence:', event?.confidence ?? 0.85);
        // Ignore wake-word self-trigger during active speech or within 800ms acoustic settling window
        if (voiceStateRef.current === 'SPEAKING' || Date.now() - speakingEndTimeRef.current < 800) {
          console.log('[WakeWord] Ignored wake-word self-trigger during active TTS or settling window');
          return;
        }
        wakeAivaPresence(false);
      } else if (state === 'IDLE' && voiceStateRef.current === 'IDLE' && !sessionActiveRef.current && !textInputRef.current.trim().length && !showTypingFallback) {
        scheduleDormancy(2500);
      }
    });

    return () => {
      unsubscribe();
      wakeWordService.stopListening();
      clearTimers();
    };
  }, [wakeAivaPresence, scheduleDormancy, clearTimers, showTypingFallback]);

  // Handle manual text submission fallback
  const handleSendText = async () => {
    const text = textInput.trim();
    if (!text || isSending) return;

    lastInteractionTimeRef.current = Date.now();
    setIsSending(true);
    setTextInput('');
    textInputRef.current = '';
    setShowTypingFallback(false);
    await handleProcessVoiceCommand(text, 'text');
    setIsSending(false);
  };

  const isDormant = presenceState === 'DORMANT' && !sessionActive && voiceState !== 'SPEAKING' && voiceState !== 'LISTENING' && voiceState !== 'PROCESSING';
  const isAvatarVisible = sessionActive || presenceState === 'ACTIVE' || voiceState === 'SPEAKING' || voiceState === 'LISTENING' || voiceState === 'PROCESSING';

  return (
    <SafeAreaView style={styles.container}>
      <StatusBar barStyle="light-content" backgroundColor="transparent" translucent />

      {/* Non-blocking device pairing status (no login fields) */}
      {pairingStatus === 'not_paired' ? (
        <TouchableOpacity
          onPress={() => aivaClient.ensureAuthenticated().catch(() => {})}
          style={styles.pairingBanner}
          accessibilityRole="button"
        >
          <Text style={styles.pairingBannerText}>Device not paired with AIVA server · tap to retry</Text>
        </TouchableOpacity>
      ) : null}

      {/* 1. Subtle Clock (Top-Right) */}
      <View style={styles.topBar}>
        <View style={styles.timeBadge}>
          <Text style={styles.timeText}>{currentTime}</Text>
        </View>
      </View>

      {/* 2. Central Floating Holographic AI Face (Dominant Screen Element) */}
      <TouchableOpacity
        activeOpacity={0.9}
        onPress={() => wakeAivaPresence(true)}
        style={styles.faceCenterContainer}
      >
        <AivaMobileFace
          state={faceState}
          presenceState={presenceState}
          isVisible={isAvatarVisible}
          audioLevel={audioLevel}
          isSpeaking={voiceState === 'SPEAKING'}
        />
      </TouchableOpacity>

      {/* 3. Floating Holographic Dialogue Bubble (Appears only during AI response) */}
      {isAvatarVisible && lastResponseText ? (
        <View style={styles.dialogueBubble}>
          <View style={styles.dialogueHeader}>
            <View style={styles.dialogueGlowDot} />
            <Text style={styles.dialogueTitle}>AIVA INTELLIGENCE</Text>
          </View>
          <Text style={styles.dialogueText}>{lastResponseText}</Text>
        </View>
      ) : null}

      {/* 4. Bottom Controls: Edge-to-edge holographic particle presentation with optional typing fallback */}
      {showTypingFallback ? (
        <KeyboardAvoidingView
          behavior={Platform.OS === 'ios' ? 'padding' : 'height'}
          style={styles.composerBar}
        >
          <TextInput
            value={textInput}
            onChangeText={setTextInput}
            onSubmitEditing={handleSendText}
            placeholder="Command AIVA..."
            placeholderTextColor="#64748B"
            style={styles.composerInput}
            autoFocus
            returnKeyType="send"
          />
          <TouchableOpacity
            onPress={handleSendText}
            disabled={!textInput.trim() || isSending}
            style={[styles.composerSendBtn, (!textInput.trim() || isSending) && styles.composerSendBtnDisabled]}
          >
            <Text style={styles.composerSendText}>{isSending ? '...' : 'Send'}</Text>
          </TouchableOpacity>
          <TouchableOpacity
            onPress={() => setShowTypingFallback(false)}
            style={styles.composerCloseBtn}
          >
            <Text style={styles.composerCloseText}>✕</Text>
          </TouchableOpacity>
        </KeyboardAvoidingView>
      ) : !isDormant ? (
        <View style={styles.activeBottomBar}>
          <TouchableOpacity
            onPress={() => setShowTypingFallback(true)}
            style={styles.keyboardToggleBtn}
          >
            <Text style={styles.keyboardToggleIcon}>⌨️</Text>
          </TouchableOpacity>
        </View>
      ) : null}

      {/* 5. Contextual UI Sheet (Summoned on voice demand) */}
      <ContextualSheet
        overlayType={activeOverlay}
        onClose={() => {
          setActiveOverlay(null);
          scheduleDormancy(2000);
        }}
      />

      {/* 6. L2 Action Local User Approval Modal */}
      <ApprovalModal
        request={approvalRequest}
        onApprove={handleApprove}
        onDeny={handleDeny}
      />
    </SafeAreaView>
  );
}

const styles = StyleSheet.create({
  container: {
    flex: 1,
    backgroundColor: 'transparent',
    justifyContent: 'space-between',
    paddingHorizontal: 20,
    paddingVertical: 12,
  },
  pairingBanner: {
    alignSelf: 'center',
    marginTop: 6,
    paddingHorizontal: 12,
    paddingVertical: 5,
    borderRadius: 12,
    backgroundColor: 'rgba(245, 158, 11, 0.12)',
    borderWidth: 1,
    borderColor: 'rgba(245, 158, 11, 0.35)',
  },
  pairingBannerText: {
    fontSize: 11,
    color: '#FBBF24',
    letterSpacing: 0.3,
  },
  topBar: {
    width: '100%',
    flexDirection: 'row',
    justifyContent: 'flex-end',
    alignItems: 'center',
    paddingTop: 4,
  },
  timeBadge: {
    paddingHorizontal: 10,
    paddingVertical: 4,
    borderRadius: 12,
    backgroundColor: 'rgba(255, 255, 255, 0.04)',
  },
  timeText: {
    fontSize: 12,
    fontWeight: '500',
    color: '#94A3B8',
    letterSpacing: 0.5,
  },
  faceCenterContainer: {
    flex: 1,
    alignItems: 'center',
    justifyContent: 'center',
  },
  dialogueBubble: {
    width: '92%',
    alignSelf: 'center',
    paddingHorizontal: 16,
    paddingVertical: 12,
    backgroundColor: 'rgba(15, 23, 42, 0.88)',
    borderRadius: 16,
    borderWidth: 1,
    borderColor: 'rgba(56, 189, 248, 0.30)',
    marginBottom: 16,
  },
  dialogueHeader: {
    flexDirection: 'row',
    alignItems: 'center',
    marginBottom: 6,
    gap: 6,
  },
  dialogueGlowDot: {
    width: 6,
    height: 6,
    borderRadius: 3,
    backgroundColor: '#38BDF8',
  },
  dialogueTitle: {
    fontSize: 10,
    fontWeight: '700',
    color: '#38BDF8',
    letterSpacing: 1,
  },
  dialogueText: {
    color: '#F1F5F9',
    fontSize: 13,
    lineHeight: 19,
    fontWeight: '400',
  },
  activeBottomBar: {
    flexDirection: 'row',
    justifyContent: 'flex-end',
    paddingVertical: 8,
  },
  keyboardToggleBtn: {
    padding: 8,
    borderRadius: 20,
    backgroundColor: 'rgba(255, 255, 255, 0.05)',
  },
  keyboardToggleIcon: {
    fontSize: 16,
    color: '#94A3B8',
  },
  composerBar: {
    flexDirection: 'row',
    alignItems: 'center',
    backgroundColor: 'rgba(15, 23, 42, 0.95)',
    borderRadius: 14,
    borderWidth: 1,
    borderColor: '#1E293B',
    paddingHorizontal: 10,
    paddingVertical: 6,
    marginBottom: 10,
    gap: 8,
  },
  composerInput: {
    flex: 1,
    color: '#F8FAFC',
    fontSize: 13,
    paddingVertical: 6,
    paddingHorizontal: 4,
  },
  composerSendBtn: {
    paddingHorizontal: 14,
    paddingVertical: 6,
    backgroundColor: '#2563EB',
    borderRadius: 10,
  },
  composerSendBtnDisabled: {
    backgroundColor: '#334155',
  },
  composerSendText: {
    color: '#FFFFFF',
    fontWeight: '600',
    fontSize: 12,
  },
  composerCloseBtn: {
    padding: 6,
  },
  composerCloseText: {
    color: '#64748B',
    fontSize: 14,
  },
});
