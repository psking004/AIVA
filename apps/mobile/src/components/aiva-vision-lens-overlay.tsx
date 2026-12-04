/**
 * AIVA Vision Lens Overlay Component
 *
 * Hands-Free Automatic Screen Understanding
 * Inspired by Google Circle to Search aesthetic:
 * - Animated pulsing glowing border (Cyan #38BDF8 to Indigo #818CF8)
 * - Semi-transparent background dimming (rgba(15, 23, 42, 0.65))
 * - Automatic target bounding box highlighting without requiring manual drawing/circling
 * - Floating AIVA analysis card with domain badge, spoken response, and suggestion chips
 */

import React, { useEffect, useRef, useState } from 'react';
import {
  View,
  Text,
  Modal,
  StyleSheet,
  TouchableOpacity,
  Animated,
  Dimensions,
  ActivityIndicator,
} from 'react-native';
import { Ionicons } from '@expo/vector-icons';

interface TargetBounds {
  x: number;
  y: number;
  width: number;
  height: number;
}

interface VisualTarget {
  id: string;
  label: string;
  category: string;
  bounds: TargetBounds;
  content_snippet?: string;
  confidence: number;
  metadata?: Record<string, any>;
}

interface VisionLensOverlayProps {
  visible: boolean;
  onClose: () => void;
  onQueryFollowUp?: (query: string) => void;
  initialQuery?: string;
}

export function AivaVisionLensOverlay({
  visible,
  onClose,
  onQueryFollowUp,
  initialQuery,
}: VisionLensOverlayProps) {
  const [loading, setLoading] = useState<boolean>(false);
  const [domain, setDomain] = useState<string>('software_dev');
  const [activeTarget, setActiveTarget] = useState<VisualTarget | null>({
    id: 'target_terminal_error',
    label: 'Compiler Error Diagnostic',
    category: 'terminal',
    bounds: { x: 40, y: 380, width: 310, height: 180 },
    content_snippet: 'TimeoutError: connection to Ollama daemon on port 11434 timed out after 3.0s',
    confidence: 0.96,
  });
  const [spokenResponse, setSpokenResponse] = useState<string>(
    'The terminal shows a connection timeout error. The Ollama service on port 11434 is currently offline.'
  );
  const [allTargets, setAllTargets] = useState<VisualTarget[]>([
    {
      id: 'target_terminal_error',
      label: 'Compiler Error Diagnostic',
      category: 'terminal',
      bounds: { x: 40, y: 380, width: 310, height: 180 },
      confidence: 0.96,
    },
    {
      id: 'target_code_editor',
      label: 'Active Code Editor',
      category: 'code_editor',
      bounds: { x: 40, y: 140, width: 310, height: 210 },
      confidence: 0.92,
    },
  ]);

  // Animated border glow & pulse
  const borderPulse = useRef(new Animated.Value(0.4)).current;
  const overlayFade = useRef(new Animated.Value(0)).current;
  const targetPulse = useRef(new Animated.Value(0.8)).current;

  useEffect(() => {
    if (visible) {
      Animated.timing(overlayFade, {
        toValue: 1,
        duration: 350,
        useNativeDriver: true,
      }).start();

      Animated.loop(
        Animated.sequence([
          Animated.timing(borderPulse, {
            toValue: 1,
            duration: 1200,
            useNativeDriver: false,
          }),
          Animated.timing(borderPulse, {
            toValue: 0.4,
            duration: 1200,
            useNativeDriver: false,
          }),
        ])
      ).start();

      Animated.loop(
        Animated.sequence([
          Animated.timing(targetPulse, {
            toValue: 1.05,
            duration: 1000,
            useNativeDriver: true,
          }),
          Animated.timing(targetPulse, {
            toValue: 0.95,
            duration: 1000,
            useNativeDriver: true,
          }),
        ])
      ).start();

      // Poll session status from desktop/mobile daemon if available
      fetchStatus();
    } else {
      Animated.timing(overlayFade, {
        toValue: 0,
        duration: 250,
        useNativeDriver: true,
      }).start();
    }
  }, [visible]);

  const fetchStatus = async () => {
    try {
      const res = await fetch('http://127.0.0.1:5050/api/vision/lens/session/status');
      if (res.ok) {
        const data = await res.json();
        if (data.active && data.active_target) {
          setActiveTarget(data.active_target);
          setDomain(data.domain || 'software_dev');
          if (data.all_targets) setAllTargets(data.all_targets);
        }
      }
    } catch {
      // Local demo fallback remains active
    }
  };

  const handleSuggestion = async (query: string) => {
    setLoading(true);
    try {
      const res = await fetch('http://127.0.0.1:5050/api/vision/lens/session/query', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ query }),
      });
      if (res.ok) {
        const data = await res.json();
        if (data.spoken_response) {
          setSpokenResponse(data.spoken_response);
        }
        if (data.resolved_target) {
          setActiveTarget(data.resolved_target);
        }
      }
    } catch {
      if (query.includes('next to')) {
        const other = allTargets.find((t) => t.id !== activeTarget?.id);
        if (other) {
          setActiveTarget(other);
          setSpokenResponse(`Switched attention to ${other.label}.`);
        }
      } else {
        setSpokenResponse(`Analyzing: ${query}`);
      }
    } finally {
      setLoading(false);
      if (onQueryFollowUp) onQueryFollowUp(query);
    }
  };

  if (!visible) return null;

  return (
    <Modal visible={visible} transparent animationType="none" onRequestClose={onClose}>
      <Animated.View style={[styles.backdrop, { opacity: overlayFade }]}>
        {/* 1. Google Circle to Search inspired Neon Glowing Border */}
        <Animated.View
          style={[
            styles.glowBorder,
            {
              borderColor: '#38BDF8',
              shadowOpacity: borderPulse,
            },
          ]}
          pointerEvents="none"
        />

        {/* 2. Hands-Free Automatic Target Highlighting Box */}
        {activeTarget && (
          <Animated.View
            style={[
              styles.targetHighlightBox,
              {
                left: activeTarget.bounds.x,
                top: activeTarget.bounds.y,
                width: activeTarget.bounds.width,
                height: activeTarget.bounds.height,
                transform: [{ scale: targetPulse }],
              },
            ]}
            pointerEvents="none"
          >
            <View style={styles.targetBadge}>
              <Ionicons name="scan-outline" size={13} color="#38BDF8" style={{ marginRight: 4 }} />
              <Text style={styles.targetBadgeText}>
                {activeTarget.label} ({Math.round(activeTarget.confidence * 100)}%)
              </Text>
            </View>
          </Animated.View>
        )}

        {/* 3. Floating AIVA Analysis HUD (Bottom Card) */}
        <View style={styles.floatingHudContainer}>
          {/* Header pill */}
          <View style={styles.hudHeader}>
            <View style={styles.domainPill}>
              <View style={styles.pulsingDot} />
              <Text style={styles.domainText}>{domain.replace('_', ' ').toUpperCase()}</Text>
            </View>

            <TouchableOpacity onPress={onClose} style={styles.closeBtn} accessibilityLabel="Close Vision Lens">
              <Ionicons name="close" size={18} color="#94A3B8" />
            </TouchableOpacity>
          </View>

          {/* Spoken analysis card */}
          <View style={styles.analysisContent}>
            {loading ? (
              <View style={styles.loadingRow}>
                <ActivityIndicator size="small" color="#38BDF8" />
                <Text style={styles.loadingText}>Understanding screen context...</Text>
              </View>
            ) : (
              <Text style={styles.spokenText}>{spokenResponse}</Text>
            )}
          </View>

          {/* Hands-Free Suggestion Chips */}
          <View style={styles.suggestionRow}>
            <TouchableOpacity
              style={styles.chip}
              onPress={() => handleSuggestion('Explain this section in detail')}
            >
              <Text style={styles.chipText}>Explain details</Text>
            </TouchableOpacity>

            <TouchableOpacity
              style={styles.chip}
              onPress={() => handleSuggestion('What about the one next to it?')}
            >
              <Text style={styles.chipText}>The one next to it</Text>
            </TouchableOpacity>

            <TouchableOpacity
              style={styles.chip}
              onPress={() => handleSuggestion('What should I do to fix this?')}
            >
              <Text style={styles.chipText}>How to fix</Text>
            </TouchableOpacity>
          </View>
        </View>
      </Animated.View>
    </Modal>
  );
}

const { width: SCREEN_WIDTH, height: SCREEN_HEIGHT } = Dimensions.get('window');

const styles = StyleSheet.create({
  backdrop: {
    flex: 1,
    backgroundColor: 'rgba(15, 23, 42, 0.65)',
    justifyContent: 'space-between',
    padding: 16,
  },
  glowBorder: {
    position: 'absolute',
    top: 6,
    left: 6,
    right: 6,
    bottom: 6,
    borderWidth: 3.5,
    borderRadius: 28,
    shadowColor: '#38BDF8',
    shadowOffset: { width: 0, height: 0 },
    shadowRadius: 18,
    elevation: 20,
  },
  targetHighlightBox: {
    position: 'absolute',
    borderWidth: 2,
    borderColor: '#38BDF8',
    backgroundColor: 'rgba(56, 189, 248, 0.08)',
    borderRadius: 14,
    shadowColor: '#38BDF8',
    shadowOffset: { width: 0, height: 0 },
    shadowOpacity: 0.8,
    shadowRadius: 10,
    elevation: 8,
  },
  targetBadge: {
    position: 'absolute',
    top: -14,
    left: 8,
    flexDirection: 'row',
    alignItems: 'center',
    backgroundColor: '#0F172A',
    borderColor: '#38BDF8',
    borderWidth: 1,
    paddingHorizontal: 8,
    paddingVertical: 2,
    borderRadius: 10,
  },
  targetBadgeText: {
    color: '#38BDF8',
    fontSize: 11,
    fontWeight: '700',
    letterSpacing: 0.3,
  },
  floatingHudContainer: {
    position: 'absolute',
    bottom: 30,
    left: 16,
    right: 16,
    backgroundColor: '#0F172A',
    borderRadius: 22,
    borderWidth: 1.5,
    borderColor: '#334155',
    padding: 16,
    shadowColor: '#000',
    shadowOffset: { width: 0, height: 8 },
    shadowOpacity: 0.6,
    shadowRadius: 16,
    elevation: 12,
  },
  hudHeader: {
    flexDirection: 'row',
    alignItems: 'center',
    justifyContent: 'space-between',
    marginBottom: 10,
  },
  domainPill: {
    flexDirection: 'row',
    alignItems: 'center',
    backgroundColor: 'rgba(56, 189, 248, 0.12)',
    paddingHorizontal: 10,
    paddingVertical: 4,
    borderRadius: 12,
  },
  pulsingDot: {
    width: 6,
    height: 6,
    borderRadius: 3,
    backgroundColor: '#38BDF8',
    marginRight: 6,
  },
  domainText: {
    color: '#38BDF8',
    fontSize: 11,
    fontWeight: '800',
    letterSpacing: 0.8,
  },
  closeBtn: {
    width: 28,
    height: 28,
    borderRadius: 14,
    backgroundColor: '#1E293B',
    alignItems: 'center',
    justifyContent: 'center',
  },
  analysisContent: {
    marginBottom: 12,
  },
  spokenText: {
    color: '#F8FAFC',
    fontSize: 14.5,
    lineHeight: 21,
    fontWeight: '500',
  },
  loadingRow: {
    flexDirection: 'row',
    alignItems: 'center',
    paddingVertical: 4,
  },
  loadingText: {
    color: '#94A3B8',
    fontSize: 13,
    marginLeft: 8,
  },
  suggestionRow: {
    flexDirection: 'row',
    flexWrap: 'wrap',
    gap: 8,
    marginTop: 4,
  },
  chip: {
    backgroundColor: '#1E293B',
    borderColor: '#38BDF8',
    borderWidth: 1,
    borderRadius: 16,
    paddingHorizontal: 12,
    paddingVertical: 6,
  },
  chipText: {
    color: '#E2E8F0',
    fontSize: 12,
    fontWeight: '600',
  },
});
