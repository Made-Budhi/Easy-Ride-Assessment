/** Anonymous session persistence — a random UUID on the backend, stored here.
 * No PII is ever stored or sent. */

import AsyncStorage from '@react-native-async-storage/async-storage';

const KEY = 'easychat.session_id';

export async function loadSessionId(): Promise<string | null> {
  try {
    return await AsyncStorage.getItem(KEY);
  } catch {
    return null;
  }
}

export async function saveSessionId(id: string): Promise<void> {
  try {
    await AsyncStorage.setItem(KEY, id);
  } catch {
    // storage unavailable (e.g. private mode) — session just won't persist
  }
}
