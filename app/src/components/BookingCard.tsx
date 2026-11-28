import React from 'react';
import { StyleSheet, Text, View } from 'react-native';
import { dateRange, formatIDR, theme } from '../theme';
import type { BookingInfo } from '../types';

/** Confirmation / status card for a booking (payload from booking__create_booking,
 * booking__get_booking or booking__cancel_booking). The code is the guest's only
 * booking reference — it is displayed big and screenshot-friendly. */
export default function BookingCard({ booking, highlight }: { booking: BookingInfo; highlight: boolean }) {
  const carLabel =
    booking.car_label ?? [booking.car?.make, booking.car?.model].filter(Boolean).join(' ') ?? 'Car';
  const cancelled = booking.status === 'cancelled';

  return (
    <View style={[styles.card, highlight && !cancelled && styles.highlight]}>
      <View style={styles.headerRow}>
        <Text style={[styles.header, cancelled && styles.headerCancelled]}>
          {cancelled ? 'Booking cancelled' : 'Booking confirmed'}
        </Text>
        <Text style={[styles.statusTag, cancelled ? styles.tagCancelled : styles.tagConfirmed]}>
          {booking.status.toUpperCase()}
        </Text>
      </View>

      <View style={styles.codeBox}>
        <Text style={styles.codeLabel}>YOUR CODE — SCREENSHOT THIS</Text>
        <Text style={styles.code}>{booking.booking_code}</Text>
      </View>

      <View style={styles.rows}>
        <Row label="Car" value={`${carLabel}${booking.car?.year ? ` (${booking.car.year})` : ''}`} />
        <Row label="Dates" value={dateRange(booking.pickup_date, booking.return_date)} />
        {booking.pickup_location ? <Row label="Pickup" value={booking.pickup_location.name} /> : null}
        {booking.extras && booking.extras.length > 0 ? (
          <Row label="Extras" value={booking.extras.map((e) => e.name ?? e.extra_id).join(', ')} />
        ) : null}
      </View>

      {booking.quote?.lines?.length ? (
        <View style={styles.quote}>
          {booking.quote.lines.map((line, i) => (
            <View key={i} style={styles.quoteLine}>
              <Text style={styles.quoteLabel} numberOfLines={2}>
                {line.label}
              </Text>
              <Text style={styles.quoteAmount}>{formatIDR(line.amount_idr)}</Text>
            </View>
          ))}
          <View style={[styles.quoteLine, styles.totalLine]}>
            <Text style={styles.totalLabel}>Total</Text>
            <Text style={styles.totalAmount}>
              {formatIDR(booking.quote.total_idr ?? booking.total_idr ?? 0)}
            </Text>
          </View>
        </View>
      ) : booking.total_idr ? (
        <Text style={styles.totalAmount}>{formatIDR(booking.total_idr)}</Text>
      ) : null}

      {booking.note ? <Text style={styles.note}>{booking.note}</Text> : null}
    </View>
  );
}

function Row({ label, value }: { label: string; value: string }) {
  return (
    <View style={styles.row}>
      <Text style={styles.rowLabel}>{label}</Text>
      <Text style={styles.rowValue}>{value}</Text>
    </View>
  );
}

const styles = StyleSheet.create({
  card: {
    marginTop: 8,
    backgroundColor: theme.surfaceAlt,
    borderColor: theme.border,
    borderWidth: 1,
    borderRadius: theme.radius,
    padding: 14,
    gap: 10,
  },
  highlight: { borderColor: theme.accent, borderWidth: 1.5 },
  headerRow: {
    flexDirection: 'row',
    justifyContent: 'space-between',
    alignItems: 'center',
    gap: 8,
  },
  header: { color: theme.text, fontSize: 14, fontWeight: '700' },
  headerCancelled: { color: theme.textDim },
  statusTag: {
    fontSize: 10,
    fontWeight: '800',
    letterSpacing: 0.5,
    borderRadius: 6,
    paddingHorizontal: 8,
    paddingVertical: 3,
    overflow: 'hidden',
  },
  tagConfirmed: { color: theme.ok, backgroundColor: '#EBFBEE' },
  tagCancelled: { color: theme.danger, backgroundColor: '#FFF5F5' },
  codeBox: {
    backgroundColor: theme.surfaceAlt,
    borderColor: theme.border,
    borderWidth: 1,
    borderRadius: 10,
    paddingVertical: 10,
    paddingHorizontal: 14,
    alignItems: 'center',
  },
  codeLabel: { color: theme.textDim, fontSize: 10, fontWeight: '700', letterSpacing: 1 },
  code: { color: theme.text, fontSize: 24, fontWeight: '800', letterSpacing: 2, marginTop: 2 },
  rows: { gap: 6 },
  row: { flexDirection: 'row', justifyContent: 'space-between', gap: 12 },
  rowLabel: { color: theme.textDim, fontSize: 13 },
  rowValue: { color: theme.text, fontSize: 13, fontWeight: '600', flexShrink: 1, textAlign: 'right' },
  quote: { borderTopWidth: 1, borderTopColor: theme.border, paddingTop: 8, gap: 4 },
  quoteLine: { flexDirection: 'row', justifyContent: 'space-between', gap: 12 },
  quoteLabel: { color: theme.textDim, fontSize: 12, flex: 1 },
  quoteAmount: { color: theme.text, fontSize: 12 },
  totalLine: { borderTopWidth: 1, borderTopColor: theme.border, paddingTop: 6, marginTop: 2 },
  totalLabel: { color: theme.text, fontSize: 14, fontWeight: '700' },
  totalAmount: { color: theme.text, fontSize: 14, fontWeight: '800' },
  note: { color: theme.textDim, fontSize: 12, fontStyle: 'italic' },
});
