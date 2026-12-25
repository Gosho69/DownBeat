import type { Track } from '@downbeat/shared';
import { render, screen } from '@testing-library/react-native';
import { TrackSheet } from './track-sheet';

const mockSections = [
  { start_s: 5, label: 'intro' }, // before the preview
  { start_s: 60, label: 'verse' },
  { start_s: 88, label: 'chorus' },
  { start_s: 89.8, label: 'break' }, // the preview has only 0.2 s of it
  { start_s: 120, label: 'outro' },
];
jest.mock('expo-router', () => ({ Link: 'Text' }));
jest.mock('./waveform', () => ({ Waveform: () => null }));
jest.mock('@/lib/media', () => ({
  useMedia: () => ({ preview: '1.mp3', analysis: { preview_start_s: 60, sections: mockSections } }),
}));

test('only sections that the preview really plays can be tapped', async () => {
  const track = { id: 1, title: 'Song', artist: 'Ana', bpm: null, duration_s: null } as Track;
  const player = { playing: false, broken: false, position: { get: () => 0 } } as never;
  await render(<TrackSheet track={track} player={player} width={390} onClose={() => {}} />);
  const rows = screen.getAllByRole('button', { name: /In the preview/ });
  expect(rows).toHaveLength(2);
});
