import { StyleSheet, View } from 'react-native';
import { useLibrary } from '@/lib/sync';
import { colors, radius, space } from '@/lib/theme';
import { OfflineIcon } from './icons';
import { Text } from './text';

/** Says that the server can't be reached, and that nothing is lost. */
export function OfflineBanner() {
  const { offline, unsent } = useLibrary();
  if (!offline) return null;
  const waiting = `${unsent} ${unsent === 1 ? 'change waits' : 'changes wait'} on your phone`;
  return (
    <View accessibilityLiveRegion="polite" style={styles.banner}>
      <OfflineIcon color={colors.muted} size={18} />
      <Text kind="small" color="muted" style={styles.text}>
        {unsent > 0 ? `No connection. ${waiting}.` : 'No connection to the server.'}
      </Text>
    </View>
  );
}

const styles = StyleSheet.create({
  banner: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: space[2],
    marginHorizontal: 20,
    marginBottom: space[3],
    paddingVertical: space[2],
    paddingHorizontal: space[3],
    backgroundColor: colors.paper,
    borderWidth: 1,
    borderColor: colors.cardEdge,
    borderRadius: radius.md,
  },
  text: { flex: 1 },
});
