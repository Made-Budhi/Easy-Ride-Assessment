/** EasyChat main screen: message list, MCP tool chips, cards, composer. */

import { Ionicons } from '@expo/vector-icons';
import React, { useCallback, useEffect, useRef, useState } from 'react';
import {
  FlatList,
  KeyboardAvoidingView,
  Platform,
  Pressable,
  StyleSheet,
  Text,
  TextInput,
  View,
} from 'react-native';

import { loadHistory, resetSession, sendChat } from './api';
import { API_BASE_URL } from './config';
import MessageBubble from './components/MessageBubble';
import SuggestionChips from './components/SuggestionChips';
import TypingIndicator from './components/TypingIndicator';
import { loadSessionId, saveSessionId } from './storage';
import { theme } from './theme';
import type { ChatMessage } from './types';

const WELCOME: ChatMessage = {
  id: 'welcome',
  role: 'assistant',
  content:
    "Hello! I'm EasyChat, your Easy Rent Bali concierge.\n\n" +
    "Tell me when you need a car and I'll take care of the rest — " +
    'search, quotes and booking all happen right here in the chat. ' +
    'No account, no forms: you only get a booking code to keep.',
  tool_trace: [],
  cards: [],
};

let idSeq = 0;
const nextId = () => `m-${Date.now()}-${idSeq++}`;

export default function ChatScreen() {
  const [messages, setMessages] = useState<ChatMessage[]>([]);
  const [input, setInput] = useState('');
  const [loading, setLoading] = useState(false);
  const [sessionId, setSessionId] = useState<string | null>(null);
  const listRef = useRef<FlatList<ChatMessage>>(null);

  // restore the anonymous session (history + "my bookings" survive restarts)
  useEffect(() => {
    (async () => {
      const existing = await loadSessionId();
      if (!existing) return;
      setSessionId(existing);
      try {
        const history = await loadHistory(existing);
        if (history.length > 0) setMessages(history);
      } catch {
        // backend unreachable on launch — cold start is fine
      }
    })();
  }, []);

  const scrollToEnd = useCallback(() => {
    listRef.current?.scrollToEnd({ animated: true });
  }, []);
  useEffect(scrollToEnd, [messages, loading, scrollToEnd]);

  const send = useCallback(
    async (text: string) => {
      const trimmed = text.trim();
      if (!trimmed || loading) return;
      setInput('');
      setMessages((prev) => [
        ...prev,
        { id: nextId(), role: 'user', content: trimmed, tool_trace: [], cards: [] },
      ]);
      setLoading(true);
      try {
        const reply = await sendChat(sessionId, trimmed);
        setSessionId(reply.session_id);
        void saveSessionId(reply.session_id);
        setMessages((prev) => [
          ...prev,
          {
            id: nextId(),
            role: 'assistant',
            content: reply.reply,
            tool_trace: reply.tool_trace,
            cards: reply.cards,
          },
        ]);
      } catch (err) {
        // full details for the developer console only — the guest sees plain language
        console.warn('chat request failed:', err);
        setMessages((prev) => [
          ...prev,
          {
            id: nextId(),
            role: 'assistant',
            content:
              "Sorry, I couldn't reach the booking server just now. Please try again.\n\n" +
              `If it keeps failing, this app is looking for the server at ${API_BASE_URL}. ` +
              'Ask the front desk (or developer) to make sure the EasyChat backend is ' +
              'running and reachable from this device.',
            tool_trace: [],
            cards: [],
          },
        ]);
      } finally {
        setLoading(false);
      }
    },
    [loading, sessionId],
  );

  const onReset = useCallback(async () => {
    if (loading) return;
    try {
      if (sessionId) {
        const fresh = await resetSession(sessionId);
        setSessionId(fresh);
        void saveSessionId(fresh);
      }
      setMessages([]);
      setInput('');
    } catch {
      // keep the current chat when the reset call fails
    }
  }, [loading, sessionId]);

  return (
    <KeyboardAvoidingView
      style={styles.root}
      behavior={Platform.OS === 'ios' ? 'padding' : 'height'}
      keyboardVerticalOffset={0}
    >
      <View style={styles.header}>
        <View style={styles.headerText}>
          <Text style={styles.title}>EasyChat</Text>
          <Text style={styles.subtitle}>Easy Rent Bali · search & book in chat</Text>
        </View>
        <Pressable onPress={onReset} hitSlop={8} style={({ pressed }) => [styles.reset, pressed && { opacity: 0.7 }]}>
          <Text style={styles.resetText}>New chat</Text>
        </Pressable>
      </View>

      <FlatList
        ref={listRef}
        style={styles.list} // flex:1 — fills the space so quick prompts hug the composer
        data={messages.length > 0 ? messages : [WELCOME]}
        keyExtractor={(m) => m.id}
        renderItem={({ item }) => <MessageBubble message={item} />}
        ListFooterComponent={loading ? <TypingIndicator label="Asking the fleet…" /> : undefined}
        contentContainerStyle={styles.listContent}
        onContentSizeChange={scrollToEnd}
        onLayout={scrollToEnd}
      />

      {messages.length === 0 && !loading ? <SuggestionChips onPick={send} /> : null}

      <View style={styles.inputRow}>
        <TextInput
          style={styles.input}
          value={input}
          onChangeText={setInput}
          placeholder="Try: 7-seater in December with a driver…"
          placeholderTextColor={theme.textDim}
          // web: single-line <input> — exact 44px height (no auto-grow) and
          // native Enter-to-send; native: multiline + submitBehavior
          multiline={Platform.OS !== 'web'}
          editable={!loading}
          submitBehavior="submit"
          onSubmitEditing={() => void send(input)}
        />
        <Pressable
          style={[styles.send, (!input.trim() || loading) && styles.sendDisabled]}
          onPress={() => void send(input)}
          disabled={!input.trim() || loading}
        >
          <Ionicons name="send" size={20} color={theme.accentText} />
        </Pressable>
      </View>
    </KeyboardAvoidingView>
  );
}

const styles = StyleSheet.create({
  root: { flex: 1, backgroundColor: theme.bg },
  header: {
    flexDirection: 'row',
    alignItems: 'center',
    paddingHorizontal: 16,
    paddingVertical: 12,
    borderBottomWidth: 1,
    borderBottomColor: theme.border,
    backgroundColor: theme.surface,
    gap: 12,
  },
  headerText: { flex: 1 },
  title: { color: theme.text, fontSize: 18, fontWeight: '800' },
  subtitle: { color: theme.textDim, fontSize: 12, marginTop: 2 },
  reset: {
    backgroundColor: theme.surfaceAlt,
    borderColor: theme.border,
    borderWidth: 1,
    borderRadius: 999,
    paddingHorizontal: 12,
    paddingVertical: 6,
  },
  resetText: { color: theme.accent, fontSize: 12, fontWeight: '700' },
  list: { flex: 1 }, // fills the space so the quick prompts hug the composer
  listContent: { paddingBottom: 16, paddingTop: 8 },
  inputRow: {
    flexDirection: 'row',
    alignItems: 'flex-end',
    paddingHorizontal: 12,
    paddingTop: 8,
    paddingBottom: 12,
    borderTopWidth: 1,
    borderTopColor: theme.border,
    backgroundColor: theme.surface,
    gap: 8,
  },
  input: {
    flex: 1,
    maxHeight: 110,
    minHeight: 44,
    backgroundColor: theme.surfaceAlt,
    borderColor: theme.border,
    borderWidth: 1,
    borderRadius: 22,
    paddingHorizontal: 14,
    // intrinsic content kept below minHeight (20 + 2×8 + 2 = 38 < 44) so the
    // container is exactly 44px — same as the send button — with text
    // vertically centered (Android font padding otherwise inflates it)
    paddingVertical: 8,
    lineHeight: 20,
    textAlignVertical: 'center',
    color: theme.text,
    fontSize: 15,
  },
  send: {
    width: 44,
    height: 44,
    borderRadius: 22,
    backgroundColor: theme.accent,
    alignItems: 'center',
    justifyContent: 'center',
  },
  sendDisabled: { opacity: 0.4 },
});
