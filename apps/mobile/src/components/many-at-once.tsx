import type { Track } from '@downbeat/shared';
import { uuid } from 'expo';
import { memo, useCallback, useState } from 'react';
import { AccessibilityInfo, Pressable, StyleSheet, View } from 'react-native';
import type { Action, Crate } from '@/lib/actions';
import { newCrateProblem, roomProblem } from '@/lib/crates';
import { countTracks, describe } from '@/lib/format';
import { act, getLibrary, useLibrary } from '@/lib/sync';
import { colors, radius, space } from '@/lib/theme';
import { Button } from './button';
import { CardList } from './card-list';
import { CrateRow } from './crate-row';
import { CheckIcon } from './icons';
import { NameForm } from './name-form';
import { NothingToOrganise } from './one-by-one';
import { Sheet } from './sheet';
import { Text } from './text';
import type { ToastContent } from './toast';
import { TrackLine } from './track-line';

/** All songs that wait, to move many of them into one crate. */
export function ManyAtOnce({ onToast }: { onToast: (toast: ToastContent | null) => void }) {
  const { inbox, crates } = useLibrary().state;
  const [marked, setMarked] = useState<ReadonlySet<number>>(new Set());
  const [sheet, setSheet] = useState<'crates' | 'name' | null>(null);
  const selected = inbox.filter(({ id }) => marked.has(id));
  const all = selected.length === inbox.length;
  // A sync can take the songs away. Then there is nothing to move, also when they come back.
  if (sheet && selected.length === 0) setSheet(null);

  const toggle = useCallback((id: number) => {
    setMarked((before) => {
      const after = new Set(before);
      if (!after.delete(id)) after.add(id);
      return after;
    });
  }, []);

  function move(crate: Crate, first: Action[] = []) {
    setSheet(null);
    // A quick second tap finds nothing here any more, because the first one has moved them.
    const songs = getLibrary().state.inbox.filter(({ id }) => marked.has(id));
    if (songs.length === 0) return;
    const problem = roomProblem(crate, songs.length);
    if (problem) return onToast({ text: problem });
    const crateId = crate.id;
    const adds = songs.map((track) => ({ type: 'addToCrate', crateId, track }) as const);
    if (!act(...first, ...adds)) return;
    setMarked(new Set());
    const text = `${countTracks(songs.length)} moved to ${crate.name}`;
    onToast({
      text,
      undo: () => {
        const ids = songs.map(({ id }) => id);
        if (!act(...ids.map((trackId) => ({ type: 'removeFromCrate', crateId, trackId }) as const)))
          return;
        setMarked(new Set(ids));
        onToast(null);
      },
    });
    AccessibilityInfo.announceForAccessibility(text);
  }

  function create(name: string) {
    const crate = { id: uuid.v4(), name, tracks: [] };
    move(crate, [{ type: 'saveCrate', crateId: crate.id, name }]);
  }

  if (inbox.length === 0) return <NothingToOrganise />;
  return (
    <>
      <View style={styles.head}>
        <Text kind="data" color="muted" style={styles.count}>
          {selected.length} selected
        </Text>
        <Button
          title={all ? 'Select none' : 'Select all'}
          onPress={() => setMarked(new Set(all ? [] : inbox.map(({ id }) => id)))}
        />
      </View>
      <CardList
        data={inbox}
        extraData={marked}
        keyExtractor={(track) => String(track.id)}
        renderItem={({ item }) => (
          <SelectRow track={item} selected={marked.has(item.id)} onToggle={toggle} />
        )}
      />
      <View style={styles.move}>
        <Button
          kind="primary"
          title="Move to crate"
          disabled={selected.length === 0}
          onPress={() => setSheet('crates')}
        />
      </View>
      {/* One sheet for both steps. iOS can't open a second one while the first one closes. */}
      {sheet && (
        <Sheet
          title={sheet === 'name' ? 'New crate' : `Move ${countTracks(selected.length)} to`}
          onClose={() => setSheet(null)}
        >
          {sheet === 'name' ? (
            <NameForm
              button="Create and move"
              problem={newCrateProblem(crates, selected.length)}
              onSave={create}
            />
          ) : (
            <>
              {crates.length > 0 && (
                <CardList
                  data={crates}
                  keyExtractor={(crate) => crate.id}
                  renderItem={({ item, index }) => (
                    <CrateRow crate={item} place={index} onPress={move} />
                  )}
                />
              )}
              <View style={styles.new}>
                <Button kind="tonal" title="New crate" onPress={() => setSheet('name')} />
              </View>
            </>
          )}
        </Sheet>
      )}
    </>
  );
}

type RowProps = { track: Track; selected: boolean; onToggle: (id: number) => void };

const SelectRow = memo(function SelectRow({ track, selected, onToggle }: RowProps) {
  return (
    <Pressable
      role="checkbox"
      aria-checked={selected}
      aria-label={describe(track)}
      onPress={() => onToggle(track.id)}
      style={[styles.row, selected && styles.selected]}
    >
      <View style={[styles.box, selected && styles.checked]}>
        {selected && <CheckIcon color={colors.onStrong} size={18} />}
      </View>
      <TrackLine track={track} />
    </Pressable>
  );
});

const styles = StyleSheet.create({
  head: {
    flexDirection: 'row',
    alignItems: 'center',
    paddingLeft: space[5],
    paddingRight: 20,
    paddingBottom: space[3],
  },
  count: { flex: 1 },
  row: {
    minHeight: 64,
    flexDirection: 'row',
    alignItems: 'center',
    gap: 14,
    paddingVertical: space[2],
    paddingHorizontal: space[4],
  },
  selected: { backgroundColor: colors.tint },
  box: {
    width: 24,
    height: 24,
    alignItems: 'center',
    justifyContent: 'center',
    borderWidth: 1.5,
    borderColor: colors.inputEdge,
    borderRadius: radius.sm,
  },
  checked: { backgroundColor: colors.mainStrong, borderColor: colors.mainStrong },
  move: { paddingTop: space[3], paddingHorizontal: 20 },
  new: { paddingTop: space[3], paddingHorizontal: 20 },
});
