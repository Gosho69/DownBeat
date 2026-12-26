import type { Service, Track } from '@downbeat/shared';
import { asSentence, formatTime } from '@/lib/format';
import { otherFileName, SERVICES, type PlacedSong, type SongGroups } from '@/lib/playlists';
import { AlertIcon } from './icons';
import { Numbers } from './numbers';
import { PagedList } from './paged-list';
import { ServiceLink } from './service-link';

type Props = {
  service: Service;
  groups: SongGroups;
  ticks: Set<number>;
  locked: boolean; // the crate is being saved or is there already
  onToggle: (place: number) => void;
};

/** The songs of a playlist in three groups: found, maybe found, and not in the library. */
export function PlaylistSongGroups({ service, groups, ticks, locked, onToggle }: Props) {
  const { found, check, missing } = groups;
  const tick = (song: PlacedSong) => (
    <input
      type="checkbox"
      checked={ticks.has(song.place)}
      disabled={locked}
      onChange={() => onToggle(song.place)}
      className="size-5 shrink-0 accent-main-strong"
    />
  );
  const ticked = (songs: PlacedSong[]) =>
    `${songs.filter(({ place }) => ticks.has(place)).length} of ${songs.length} ticked`;

  return (
    <div className="mt-6 flex flex-col gap-6">
      <Group title="Found" detail={ticked(found)} songs={found}>
        {(song) => (
          <Row key={song.place} service={service} song={song}>
            <label className={ROW}>
              {tick(song)}
              <SongText song={song} file={otherFileName(song)} />
              <span className="hidden shrink-0 rounded-sm border border-success/30 bg-success/15 px-2.5 py-0.5 text-label font-semibold text-success sm:inline">
                {song.match === 'exact' ? 'Exact' : 'Strong'}
              </span>
            </label>
          </Row>
        )}
      </Group>
      <Group
        title="Check"
        detail={ticked(check)}
        note="These are probably the same songs. Tick the right ones."
        songs={check}
      >
        {(song) => (
          <Row key={song.place} service={service} song={song} linkBelow>
            <label className={ROW}>
              {tick(song)}
              <span className="min-w-0 flex-1">
                <span className="grid gap-x-6 gap-y-2 md:grid-cols-2">
                  <SongText song={song} from={`On ${SERVICES[service]}`} />
                  {song.track && <SongText song={song.track} from="In your library" />}
                </span>
                {song.reason && (
                  <span className="mt-2 flex items-start gap-2 text-warning">
                    <AlertIcon />
                    <span>
                      <Numbers text={asSentence(song.reason)} />
                    </span>
                  </span>
                )}
              </span>
            </label>
          </Row>
        )}
      </Group>
      <Group
        title="Not in your library"
        detail={String(missing.length)}
        note="Upload the missing songs in the Library. When they are analysed, open this playlist again."
        songs={missing}
      >
        {(song) => (
          <Row key={song.place} service={service} song={song}>
            <div className={ROW}>
              <SongText song={song} />
            </div>
          </Row>
        )}
      </Group>
    </div>
  );
}

const ROW = 'flex min-h-17 w-full min-w-0 flex-1 items-center gap-4 py-3 pl-4 sm:pl-5';

type GroupProps = {
  title: string;
  detail: string;
  note?: string;
  songs: PlacedSong[];
  children: (song: PlacedSong) => React.ReactNode;
};

function Group({ title, detail, note, songs, children }: GroupProps) {
  if (songs.length === 0) return null;
  return (
    <section className="overflow-hidden rounded-lg border border-card-edge bg-paper shadow-card">
      <div className="border-b border-rule px-4 py-4 sm:px-5">
        <div className="flex items-center justify-between gap-4">
          <h2 className="text-title font-semibold">{title}</h2>
          <span className="whitespace-nowrap text-muted">
            <Numbers text={detail} />
          </span>
        </div>
        {note && <p className="mt-1 text-muted">{note}</p>}
      </div>
      <PagedList items={songs}>{children}</PagedList>
    </section>
  );
}

type RowProps = {
  service: Service;
  song: PlacedSong;
  linkBelow?: boolean; // on a phone, where two songs and a link don't fit next to each other
  children: React.ReactNode;
};

function Row({ service, song, linkBelow = false, children }: RowProps) {
  return (
    <li
      className={`flex border-b border-rule pr-1 last:border-0 sm:flex-row sm:items-center sm:pr-2 ${linkBelow ? 'flex-col items-end' : 'items-center'}`}
    >
      {children}
      <ServiceLink service={service} url={song.url} name={song.title} />
    </li>
  );
}

type SongTextProps = {
  song: Pick<Track, 'title' | 'artist' | 'duration_s'>;
  from?: string;
  file?: string | null; // our file, when its name is different
};

/** Title, artist and length, of a song on the service or of one of ours. */
function SongText({ song, from, file }: SongTextProps) {
  return (
    <span className="min-w-0 flex-1">
      {from && <span className="block text-label text-muted">{from}</span>}
      <span className="block font-semibold break-words text-title">{song.title}</span>
      <span className="block break-words text-muted">
        {song.artist}
        {song.artist && song.duration_s !== null && ', '}
        {song.duration_s !== null && (
          <span className="font-mono tabular-nums">{formatTime(song.duration_s)}</span>
        )}
      </span>
      {file && <span className="block break-words text-muted">Your file: {file}</span>}
    </span>
  );
}
