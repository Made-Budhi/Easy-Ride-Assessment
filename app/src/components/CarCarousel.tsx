import React from 'react';
import { FlatList, StyleSheet, Text, View } from 'react-native';
import { formatIDR, theme } from '../theme';
import type { CarInfo } from '../types';

function monogram(car: CarInfo): string {
  const make = car.make?.[0] ?? '';
  const model = car.model?.[0] ?? '';
  return `${make}${model}`.toUpperCase() || 'CR';
}

function CarCard({ car }: { car: CarInfo }) {
  return (
    <View style={styles.card}>
      <View style={styles.topRow}>
        <View style={styles.badge}>
          <Text style={styles.badgeText}>{monogram(car)}</Text>
        </View>
        <View style={styles.titleBox}>
          <Text style={styles.title} numberOfLines={1}>
            {car.make} {car.model}
          </Text>
          <Text style={styles.subtitle}>
            {car.year} · {car.transmission === 'auto' ? 'Automatic' : 'Manual'} · {car.seats} seats
          </Text>
        </View>
      </View>
      <Text style={styles.description} numberOfLines={2}>
        {car.description}
      </Text>
      <View style={styles.priceRow}>
        <Text style={styles.rate}>{formatIDR(car.daily_rate_idr)}/day</Text>
        {car.estimated_total_idr ? (
          <Text style={styles.total}>{formatIDR(car.estimated_total_idr)} est.</Text>
        ) : null}
      </View>
    </View>
  );
}

/** Horizontal carousel of available cars (payload from fleet__search_available_cars). */
export default function CarCarousel({ cars }: { cars: CarInfo[] }) {
  return (
    <View style={styles.wrap}>
      <FlatList
        horizontal
        data={cars}
        keyExtractor={(car) => car.id}
        showsHorizontalScrollIndicator={false}
        contentContainerStyle={styles.list}
        renderItem={({ item }) => <CarCard car={item} />}
      />
    </View>
  );
}

const styles = StyleSheet.create({
  wrap: { marginTop: 8 },
  list: { gap: 10, paddingRight: 8 },
  card: {
    width: 248,
    backgroundColor: theme.surfaceAlt,
    borderColor: theme.border,
    borderWidth: 1,
    borderRadius: theme.radius,
    padding: 14,
    gap: 6,
  },
  topRow: { flexDirection: 'row', alignItems: 'center', gap: 10 },
  badge: {
    width: 44,
    height: 44,
    borderRadius: 10,
    backgroundColor: 'rgba(245, 158, 11, 0.12)',
    borderColor: 'rgba(245, 158, 11, 0.4)',
    borderWidth: 1,
    alignItems: 'center',
    justifyContent: 'center',
  },
  badgeText: { color: theme.accent, fontSize: 15, fontWeight: '800' },
  titleBox: { flex: 1 },
  title: { color: theme.text, fontSize: 15, fontWeight: '700' },
  subtitle: { color: theme.textDim, fontSize: 12, marginTop: 1 },
  description: { color: theme.textDim, fontSize: 12, minHeight: 30 },
  priceRow: {
    flexDirection: 'row',
    alignItems: 'center',
    justifyContent: 'space-between',
    marginTop: 2,
    borderTopWidth: 1,
    borderTopColor: theme.border,
    paddingTop: 8,
  },
  rate: { color: theme.accent, fontSize: 14, fontWeight: '700' },
  total: { color: theme.textDim, fontSize: 12 },
});
