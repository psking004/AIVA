/**
 * AIVA Mobile - Local User Approval Modal
 *
 * Enforces explicit local user consent on physical Android device for L2 operations
 * (e.g. application launch, private note storage).
 *
 * Security Invariants:
 * - Rendered strictly within local device UI context.
 * - Remote callers cannot synthesize or bypass user tap.
 * - Displays sanitized action name and parameters.
 * - Single-use token binding to exact task ID.
 */

import React from 'react';
import {
  View,
  Text,
  Modal,
  StyleSheet,
  TouchableOpacity,
  Platform,
} from 'react-native';
import { Ionicons } from '@expo/vector-icons';

export interface L2ApprovalRequest {
  taskId: string;
  capability: string;
  action: string;
  parameters: Record<string, any>;
}

interface ApprovalModalProps {
  request: L2ApprovalRequest | null;
  onApprove: (request: L2ApprovalRequest) => void;
  onDeny: (request: L2ApprovalRequest) => void;
}

export function ApprovalModal({ request, onApprove, onDeny }: ApprovalModalProps) {
  if (!request) return null;

  const formatActionName = (action: string) => {
    switch (action) {
      case 'launch_app':
      case 'android_app_launch':
        return 'Launch Application';
      case 'create_note':
      case 'append_note':
      case 'android_note_action':
        return 'Store Private Note';
      default:
        return action.replace(/_/g, ' ').toUpperCase();
    }
  };

  const getTargetSummary = () => {
    if (request.parameters?.package_name) {
      return `Target App: ${request.parameters.package_name}`;
    }
    if (request.parameters?.text) {
      const txt = String(request.parameters.text);
      return `Content: "${txt.length > 60 ? txt.substring(0, 57) + '...' : txt}"`;
    }
    return `Capability: ${request.capability}`;
  };

  return (
    <Modal
      visible={Boolean(request)}
      animationType="fade"
      transparent={true}
      onRequestClose={() => onDeny(request)}
    >
      <View style={styles.backdrop}>
        <View style={styles.container}>
          {/* Header */}
          <View style={styles.header}>
            <View style={styles.iconCircle}>
              <Ionicons name="shield-checkmark" size={24} color="#38BDF8" />
            </View>
            <Text style={styles.title}>Authorization Required</Text>
            <Text style={styles.subtitle}>AIVA Distributed Swarm Security</Text>
          </View>

          {/* Details Card */}
          <View style={styles.card}>
            <View style={styles.row}>
              <Text style={styles.label}>Action</Text>
              <Text style={styles.valueHighlight}>{formatActionName(request.action)}</Text>
            </View>
            <View style={styles.divider} />
            <View style={styles.row}>
              <Text style={styles.label}>Target</Text>
              <Text style={styles.value} numberOfLines={2}>
                {getTargetSummary()}
              </Text>
            </View>
            <View style={styles.divider} />
            <View style={styles.row}>
              <Text style={styles.label}>Task ID</Text>
              <Text style={styles.valueMonospace} numberOfLines={1}>
                {request.taskId}
              </Text>
            </View>
          </View>

          <Text style={styles.securityNotice}>
            This operation modifies local state. Local confirmation on this physical device is strictly required.
          </Text>

          {/* Action Buttons */}
          <View style={styles.buttonContainer}>
            <TouchableOpacity
              style={[styles.button, styles.denyButton]}
              onPress={() => onDeny(request)}
              activeOpacity={0.8}
            >
              <Ionicons name="close-circle-outline" size={18} color="#F43F5E" />
              <Text style={styles.denyText}>Deny</Text>
            </TouchableOpacity>

            <TouchableOpacity
              style={[styles.button, styles.approveButton]}
              onPress={() => onApprove(request)}
              activeOpacity={0.8}
            >
              <Ionicons name="checkmark-circle-outline" size={18} color="#060709" />
              <Text style={styles.approveText}>Approve</Text>
            </TouchableOpacity>
          </View>
        </View>
      </View>
    </Modal>
  );
}

const styles = StyleSheet.create({
  backdrop: {
    flex: 1,
    backgroundColor: 'rgba(0, 0, 0, 0.75)',
    justifyContent: 'center',
    alignItems: 'center',
    paddingHorizontal: 24,
  },
  container: {
    width: '100%',
    maxWidth: 380,
    backgroundColor: '#0F172A',
    borderRadius: 20,
    borderWidth: 1,
    borderColor: 'rgba(56, 189, 248, 0.3)',
    padding: 24,
    alignItems: 'center',
    shadowColor: '#38BDF8',
    shadowOffset: { width: 0, height: 8 },
    shadowOpacity: 0.25,
    shadowRadius: 16,
    elevation: 12,
  },
  header: {
    alignItems: 'center',
    marginBottom: 20,
  },
  iconCircle: {
    width: 52,
    height: 52,
    borderRadius: 26,
    backgroundColor: 'rgba(56, 189, 248, 0.12)',
    borderWidth: 1,
    borderColor: 'rgba(56, 189, 248, 0.4)',
    justifyContent: 'center',
    alignItems: 'center',
    marginBottom: 12,
  },
  title: {
    fontSize: 20,
    fontWeight: '700',
    color: '#F8FAFC',
    letterSpacing: 0.3,
  },
  subtitle: {
    fontSize: 12,
    color: '#94A3B8',
    marginTop: 2,
    letterSpacing: 0.2,
  },
  card: {
    width: '100%',
    backgroundColor: 'rgba(30, 41, 59, 0.7)',
    borderRadius: 12,
    borderWidth: 1,
    borderColor: 'rgba(255, 255, 255, 0.08)',
    padding: 14,
    marginBottom: 16,
  },
  row: {
    flexDirection: 'row',
    justifyContent: 'space-between',
    alignItems: 'center',
    paddingVertical: 4,
  },
  label: {
    fontSize: 12,
    color: '#64748B',
    fontWeight: '600',
    textTransform: 'uppercase',
  },
  value: {
    fontSize: 13,
    color: '#E2E8F0',
    fontWeight: '500',
    maxWidth: '65%',
    textAlign: 'right',
  },
  valueHighlight: {
    fontSize: 13,
    color: '#38BDF8',
    fontWeight: '700',
  },
  valueMonospace: {
    fontSize: 11,
    color: '#94A3B8',
    fontFamily: Platform.OS === 'ios' ? 'Menlo' : 'monospace',
    maxWidth: '65%',
    textAlign: 'right',
  },
  divider: {
    height: 1,
    backgroundColor: 'rgba(255, 255, 255, 0.05)',
    marginVertical: 6,
  },
  securityNotice: {
    fontSize: 11,
    color: '#64748B',
    textAlign: 'center',
    lineHeight: 16,
    marginBottom: 20,
  },
  buttonContainer: {
    flexDirection: 'row',
    width: '100%',
    gap: 12,
  },
  button: {
    flex: 1,
    height: 48,
    borderRadius: 12,
    flexDirection: 'row',
    justifyContent: 'center',
    alignItems: 'center',
    gap: 6,
  },
  denyButton: {
    backgroundColor: 'rgba(244, 63, 94, 0.12)',
    borderWidth: 1,
    borderColor: 'rgba(244, 63, 94, 0.4)',
  },
  denyText: {
    color: '#F43F5E',
    fontWeight: '600',
    fontSize: 14,
  },
  approveButton: {
    backgroundColor: '#38BDF8',
  },
  approveText: {
    color: '#060709',
    fontWeight: '700',
    fontSize: 14,
  },
});
