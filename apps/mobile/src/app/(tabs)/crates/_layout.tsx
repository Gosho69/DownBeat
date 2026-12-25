import { Stack } from 'expo-router';
import { colors } from '@/lib/theme';

/** Pages opened from Crates slide in above it, with the tab bar still there. */
export default function CratesLayout() {
  return (
    <Stack
      screenOptions={{ headerShown: false, contentStyle: { backgroundColor: colors.canvas } }}
    />
  );
}
