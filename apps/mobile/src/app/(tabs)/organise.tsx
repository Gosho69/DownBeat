import { useFocusEffect } from 'expo-router';
import { useCallback, useState } from 'react';
import { Pressable, StyleSheet } from 'react-native';
import { Counter } from '@/components/counter';
import { FirstLoad } from '@/components/first-load';
import { CardIcon, ListIcon } from '@/components/icons';
import { ManyAtOnce } from '@/components/many-at-once';
import { OfflineBanner } from '@/components/offline-banner';
import { OneByOne } from '@/components/one-by-one';
import { Screen } from '@/components/screen';
import { ToastArea, type ToastContent } from '@/components/toast';
import { useLibrary } from '@/lib/sync';
import { colors } from '@/lib/theme';

/** Files the kept songs into crates, one at a time or many at once. */
export default function Organise() {
  const { inbox, deck } = useLibrary().state;
  const [asList, setAsList] = useState(false);
  const [toast, setToast] = useState<ToastContent | null>(null);

  // Songs that the user put off with Later. When that is all of them, they start again.
  const [putOff, setPutOff] = useState<number[]>([]);
  const later = putOff.filter((id) => inbox.some((track) => track.id === id));
  if (later.length > 0 && later.length === inbox.length) setPutOff([]);

  // Undo is only for a moment. On another tab the crate may change.
  useFocusEffect(useCallback(() => () => setToast(null), []));

  const Icon = asList ? CardIcon : ListIcon;
  return (
    <Screen
      title="Organise"
      action={
        inbox.length > 0 && (
          <>
            {!asList && <Counter place={later.length + 1} of={inbox.length} />}
            <Pressable
              role="button"
              aria-label={asList ? 'Show one song at a time' : 'Show all songs as a list'}
              onPress={() => setAsList(!asList)}
              style={styles.toggle}
            >
              <Icon color={colors.muted} size={22} />
            </Pressable>
          </>
        )
      }
    >
      <OfflineBanner />
      {deck === null && inbox.length === 0 ? (
        <FirstLoad />
      ) : asList ? (
        <ManyAtOnce onToast={setToast} />
      ) : (
        <OneByOne later={later} onLater={setPutOff} onToast={setToast} />
      )}
      <ToastArea toast={toast} />
    </Screen>
  );
}

const styles = StyleSheet.create({
  toggle: {
    width: 44,
    height: 44,
    alignItems: 'center',
    justifyContent: 'center',
    marginRight: -12,
  },
});
