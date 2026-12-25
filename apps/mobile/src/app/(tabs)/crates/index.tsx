import { Link, useFocusEffect, useRouter } from 'expo-router';
import { uuid } from 'expo';
import { useCallback, useState } from 'react';
import { Pressable, StyleSheet, View } from 'react-native';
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
import { ToastArea, type ToastContent } from '@/components/toast';
import type { Crate } from '@/lib/actions';
import { newCrateProblem, restoreCrate, takeDeleted } from '@/lib/crates';
import { act, getLibrary, useLibrary } from '@/lib/sync';
import { colors } from '@/lib/theme';

export default function Crates() {
  const router = useRouter();
  const { crates, deck } = useLibrary().state;
  const [naming, setNaming] = useState(false);
  const [toast, setToast] = useState<ToastContent | null>(null);

  const undo = useCallback((crate: Crate) => {
    const { crates } = getLibrary().state;
    if (crates.some(({ id }) => id === crate.id)) return; // the second tap of a double tap
    // By now there can be 50 others, made on another phone.
    const problem = newCrateProblem(crates);
    if (problem) setToast({ text: problem });
    else if (act(...restoreCrate(crate))) setToast({ text: `${crate.name} is back` });
  }, []);

  // A crate is deleted on its page and this one opens. Undo is there until the user goes on.
  useFocusEffect(
    useCallback(() => {
      const deleted = takeDeleted();
      if (deleted) {
        // A new id, so a late request to delete the old crate can't hit it. It is made here and not
        // in undo, because two quick taps must not bring back two crates.
        const crate = { ...deleted, id: uuid.v4() };
        setToast({ text: `Deleted ${crate.name}`, undo: () => undo(crate) });
      }
      return () => setToast(null);
    }, [undo]),
  );

  const open = useCallback(
    ({ id }: Crate) => router.navigate({ pathname: '/crates/[id]', params: { id } }),
    [router],
  );

  function create(name: string) {
    setNaming(false);
    if (!act({ type: 'saveCrate', crateId: uuid.v4(), name })) return;
    // In a long list the new crate is below the screen.
    setToast({ text: `${name} created` });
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
          renderItem={({ item, index }) => <CrateRow crate={item} place={index} onPress={open} />}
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
      <ToastArea toast={toast} />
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
