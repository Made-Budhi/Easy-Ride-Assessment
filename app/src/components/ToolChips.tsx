import React from 'react';
import { StyleSheet, Text, View } from 'react-native';
import { theme } from '../theme';
import type { ToolTraceItem } from '../types';

function ToolChip({ item }: { item: ToolTraceItem }) {
  return (
    <View style={[styles.chip, !item.ok && styles.chipError]}>
      <View style={[styles.dot, !item.ok && styles.dotError]} />
      <Text style={styles.name} numberOfLines={1}>
        {item.server}.{item.tool}
      </Text>
      <Text style={[styles.duration, !item.ok && styles.durationError]}>
        {item.ok ? `${item.duration_ms} ms` : 'failed'}
      </Text>
    </View>
  );
}

/** MCP audit chips: every tool call the agent made for this reply.
 * This is the assessment's "two-way MCP flow" made visible in the UI. */
export default function ToolChips({ trace }: { trace: ToolTraceItem[] }) {
  if (!trace.length) return null;
  return (
    <View style={styles.wrap}>
      {trace.map((item, i) => (
        <ToolChip key={`${item.server}.${item.tool}.${i}`} item={item} />
      ))}
    </View>
  );
}

const styles = StyleSheet.create({
  wrap: { flexDirection: 'row', flexWrap: 'wrap', gap: 6, marginTop: 8 },
  chip: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: 6,
    backgroundColor: 'rgba(52, 211, 153, 0.10)',
    borderColor: 'rgba(52, 211, 153, 0.35)',
    borderWidth: 1,
    borderRadius: 999,
    paddingHorizontal: 10,
    paddingVertical: 4,
    maxWidth: '100%',
  },
  chipError: {
    backgroundColor: 'rgba(248, 113, 113, 0.10)',
    borderColor: 'rgba(248, 113, 113, 0.4)',
  },
  dot: { width: 6, height: 6, borderRadius: 3, backgroundColor: theme.ok },
  dotError: { backgroundColor: theme.danger },
  name: { color: theme.textDim, fontSize: 11 },
  duration: { color: theme.ok, fontSize: 11, fontWeight: '600' },
  durationError: { color: theme.danger },
});
