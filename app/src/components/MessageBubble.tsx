import React from 'react';
import { StyleSheet, Text, View } from 'react-native';
import { theme } from '../theme';
import type { Card, ChatMessage } from '../types';
import BookingCard from './BookingCard';
import CarCarousel from './CarCarousel';
import ToolChips from './ToolChips';

/** One chat row: bubble + MCP tool chips + structured cards (assistant only). */
export default function MessageBubble({ message }: { message: ChatMessage }) {
  const isUser = message.role === 'user';
  return (
    <View style={[styles.row, isUser ? styles.rowUser : styles.rowBot]}>
      <View style={[styles.bubble, isUser ? styles.bubbleUser : styles.bubbleBot]}>
        <Text style={[styles.text, isUser && styles.textUser]}>{message.content}</Text>
        {!isUser ? (
          <>
            <ToolChips trace={message.tool_trace} />
            {message.cards.map((card, i) => (
              <CardView key={i} card={card} />
            ))}
          </>
        ) : null}
      </View>
    </View>
  );
}

function CardView({ card }: { card: Card }) {
  switch (card.type) {
    case 'car_results':
      return <CarCarousel cars={card.cars} />;
    case 'booking_confirmation':
      return <BookingCard booking={card.booking} highlight />;
    case 'booking_status':
      return <BookingCard booking={card.booking} highlight={false} />;
    default:
      return null;
  }
}

const styles = StyleSheet.create({
  row: { flexDirection: 'row', paddingHorizontal: 16, marginVertical: 4 },
  rowUser: { justifyContent: 'flex-end' },
  rowBot: { justifyContent: 'flex-start' },
  bubble: {
    maxWidth: '88%',
    borderRadius: theme.radius,
    paddingHorizontal: 14,
    paddingVertical: 10,
  },
  bubbleUser: { backgroundColor: theme.userBubble, borderBottomRightRadius: 4 },
  bubbleBot: {
    backgroundColor: theme.botBubble,
    borderColor: theme.border,
    borderWidth: 1,
    borderBottomLeftRadius: 4,
  },
  text: { color: theme.text, fontSize: 15, lineHeight: 21 },
  textUser: { color: theme.white },
});
