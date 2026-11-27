import React, { useEffect, useRef } from 'react';
import { Animated, Easing, StyleSheet, Text, View } from 'react-native';
import { theme } from '../theme';

/** Three bouncing dots shown while the agent loop (LLM ⇄ MCP) is running. */
export default function TypingIndicator({ label }: { label?: string }) {
  const dot = useRef(new Animated.Value(0)).current;

  useEffect(() => {
    const loop = Animated.loop(
      Animated.sequence([
        Animated.timing(dot, { toValue: 1, duration: 600, easing: Easing.linear, useNativeDriver: true }),
        Animated.timing(dot, { toValue: 0, duration: 600, easing: Easing.linear, useNativeDriver: true }),
      ]),
    );
    loop.start();
    return () => loop.stop();
  }, [dot]);

  const translateY = dot.interpolate({ inputRange: [0, 0.5, 1], outputRange: [0, -5, 0] });

  return (
    <View style={styles.wrap}>
      {[0, 1, 2].map((i) => (
        <Animated.View key={i} style={[styles.dot, { transform: [{ translateY }], opacity: dot }] as const} />
      ))}
      {label ? <Text style={styles.label}>{label}</Text> : null}
    </View>
  );
}

const styles = StyleSheet.create({
  wrap: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: 6,
    backgroundColor: theme.botBubble,
    borderColor: theme.border,
    borderWidth: 1,
    paddingHorizontal: 14,
    paddingVertical: 12,
    borderRadius: theme.radius,
    alignSelf: 'flex-start',
    marginHorizontal: 16,
    marginVertical: 4,
  },
  dot: {
    width: 8,
    height: 8,
    borderRadius: 4,
    backgroundColor: theme.textDim,
    marginHorizontal: 2,
  },
  label: { color: theme.textDim, marginLeft: 8, fontSize: 13 },
});
