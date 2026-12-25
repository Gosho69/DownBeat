import { Link, useFocusEffect, useRouter } from 'expo-router';
import { uuid } from 'expo';
import { useCallback, useState } from 'react';
import { AccessibilityInfo, Pressable, StyleSheet, View } from 'react-native';
import { Button } from '@/components/button';
import { CardList } from '@/components/card-list';
import { CrateRow } from '@/components/crate-row';
import { FirstLoad } from '@/components/first-load';
import { SettingsIcon } from '@/components/icons';
import { Message } from '@/components/message';
import { NameForm } from '@/components/name-form';
import { OfflineBanner } from '@/components/offline-banner';
import { Screen } from '@/components/screen';
import { Sheet } from '@/components/sheet';
import { ToastArea } from '@/components/toast';
import type { Crate } from '@/lib/actions';
import { newCrateProblem, restoreCrate, takeDeleted } from '@/lib/crates';
import { act, useLibrary } from '@/lib/sync';
import { colors } from '@/lib/theme';

export default function Crates() {
  const router = useRouter();
  const { crates, deck } = useLibrary().state;
  const [naming, setNaming] = useState(false);
  const [deleted, setDeleted] = useState<Crate | null>(null);

  // A crate is deleted on its page and this one opens. Undo is there until the user goes on.
  useFocusEffect(
    useCallback(() => {
      setDeleted(takeDeleted());
      return () => setDeleted(null);
    }, []),
  );

  const open = useCallback(
    ({ id }: Crate) => router.navigate({ pathname: '/crates/[id]', params: { id } }),
    [router],
  );

  function create(name: string) {
    act({ type: 'saveCrate', crateId: uuid.v4(), name });
    setNaming(false);
    setDeleted(null); // there could be no room for it any more
    AccessibilityInfo.announceForAccessibility(`${name} created`);
  }

  function undo() {
    if (deleted) act(...restoreCrate(deleted));
    setDeleted(null);
  }

  return (
    <Screen
      title="Crates"
      action={
        <View style={styles.actions}>
          {crates.length > 0 && (
            <Button kind="tonal" title="New crate" onPress={() => setNaming(true)} />
          )}
          <Link href="/crates/settings" asChild>
            <Pressable aria-label="Settings" style={styles.settings}>
              <SettingsIcon color={colors.muted} size={22} />
            </Pressable>
          </Link>
        </View>
      }
    >
      <OfflineBanner />
      {crates.length > 0 ? (
        <CardList
          data={crates}
          keyExtractor={(crate) => crate.id}
          renderItem={({ item }) => <CrateRow crate={item} onPress={open} />}
        />
      ) : deck === null ? (
        <FirstLoad />
      ) : (
        <Message
          title="No crates yet"
          text="A crate is a list of songs that belong together, like Warm-up or Peak time."
          button={{ title: 'New crate', onPress: () => setNaming(true) }}
        />
      )}
      <ToastArea toast={deleted && { text: `Deleted ${deleted.name}`, undo }} />
      {naming && (
        <Sheet title="New crate" onClose={() => setNaming(false)}>
          <NameForm button="Create crate" problem={newCrateProblem(crates)} onSave={create} />
        </Sheet>
      )}
    </Screen>
  );
}

const styles = StyleSheet.create({
  actions: { flexDirection: 'row', alignItems: 'center', gap: 4, marginRight: -12 },
  settings: { width: 44, height: 44, alignItems: 'center', justifyContent: 'center' },
});
