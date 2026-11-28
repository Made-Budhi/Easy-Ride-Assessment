import React from 'react';
import { Pressable, ScrollView, StyleSheet, Text } from 'react-native';
import { theme } from '../theme';

const SUGGESTIONS = [
  'Find a car for Dec 20-23',
  '7-seater with a driver',
  'What is available in Canggu?',
  'Cancel a booking',
];

/** Cold-start quick prompts (PRD §7.1). */
export default function SuggestionChips({ onPick }: { onPick: (text: string) => void }) {
  return (
    <ScrollView horizontal showsHorizontalScrollIndicator={false} contentContainerStyle={styles.row}>
      {SUGGESTIONS.map((text) => (
        <Pressable
          key={text}
          style={({ pressed }) => [styles.chip, pressed && styles.pressed]}
          onPress={() => onPick(text)}
        >
          <Text style={styles.text}>{text}</Text>
        </Pressable>
      ))}
    </ScrollView>
  );
}

const styles = StyleSheet.create({
  row: { paddingHorizontal: 16, paddingTop: 4, paddingBottom: 10, gap: 8 },
  chip: {
    backgroundColor: theme.surfaceAlt,
    borderColor: theme.border,
    borderWidth: 1,
    borderRadius: 8,
    paddingHorizontal: 14,
    height: 36,
    justifyContent: 'center',
  },
  pressed: { opacity: 0.7, backgroundColor: theme.border },
  text: { color: theme.text, fontSize: 13, lineHeight: 18 },
});
