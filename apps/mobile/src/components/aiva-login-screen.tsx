/**
 * AIVA Mobile - Owner sign-in screen.
 *
 * Credentials are sent once to POST /auth/login (with this device's identity) and are never stored.
 * The resulting tokens are persisted only by the native Keystore-backed vault.
 */
import React, { useState } from 'react';
import {
  View,
  Text,
  TextInput,
  TouchableOpacity,
  StyleSheet,
  ActivityIndicator,
  SafeAreaView,
} from 'react-native';
import { aivaClient } from '../services/api/aiva-client';

export function AivaLoginScreen() {
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const submit = async () => {
    if (busy) return;
    if (!email.trim() || !password) {
      setError('Enter your email and password.');
      return;
    }
    setBusy(true);
    setError(null);
    const result = await aivaClient.login(email.trim(), password);
    setBusy(false);
    setPassword('');
    if (!result.success) {
      setError(typeof result.error === 'string' ? result.error : 'Sign-in failed.');
    }
    // On success aivaClient notifies auth listeners and the app swaps this screen out.
  };

  return (
    <SafeAreaView style={styles.container}>
      <View style={styles.card}>
        <Text style={styles.title}>Sign in to AIVA</Text>
        <TextInput
          style={styles.input}
          placeholder="Email"
          placeholderTextColor="#7a7f8c"
          autoCapitalize="none"
          autoCorrect={false}
          keyboardType="email-address"
          value={email}
          onChangeText={setEmail}
          editable={!busy}
        />
        <TextInput
          style={styles.input}
          placeholder="Password"
          placeholderTextColor="#7a7f8c"
          secureTextEntry
          autoCapitalize="none"
          autoCorrect={false}
          value={password}
          onChangeText={setPassword}
          editable={!busy}
          onSubmitEditing={submit}
        />
        {error ? <Text style={styles.error}>{error}</Text> : null}
        <TouchableOpacity style={[styles.button, busy && styles.buttonBusy]} onPress={submit} disabled={busy}>
          {busy ? <ActivityIndicator color="#fff" /> : <Text style={styles.buttonText}>Sign in</Text>}
        </TouchableOpacity>
      </View>
    </SafeAreaView>
  );
}

const styles = StyleSheet.create({
  container: { flex: 1, backgroundColor: '#05060a', justifyContent: 'center', padding: 24 },
  card: { backgroundColor: '#10131c', borderRadius: 16, padding: 20, gap: 12 },
  title: { color: '#fff', fontSize: 22, fontWeight: '600', marginBottom: 4 },
  input: { backgroundColor: '#1a1f2c', color: '#fff', borderRadius: 10, paddingHorizontal: 14, paddingVertical: 12, fontSize: 16 },
  error: { color: '#ff6b6b', fontSize: 14 },
  button: { backgroundColor: '#3d6bff', borderRadius: 10, paddingVertical: 14, alignItems: 'center' },
  buttonBusy: { opacity: 0.6 },
  buttonText: { color: '#fff', fontSize: 16, fontWeight: '600' },
});
