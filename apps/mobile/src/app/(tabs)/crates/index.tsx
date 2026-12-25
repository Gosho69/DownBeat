import { Link } from 'expo-router';
import { Pressable, StyleSheet } from 'react-native';
import { SettingsIcon } from '@/components/icons';
import { Screen } from '@/components/screen';
import { colors } from '@/lib/theme';

export default function Crates() {
  return (
    <Screen
      title="Crates"
      action={
        <Link href="/crates/settings" asChild>
          <Pressable aria-label="Settings" style={styles.settings}>
            <SettingsIcon color={colors.muted} size={22} />
          </Pressable>
        </Link>
      }
    />
  );
}

const styles = StyleSheet.create({
  settings: { width: 44, height: 44, alignItems: 'center', justifyContent: 'center' },
});
