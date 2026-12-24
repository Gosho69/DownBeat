// The three-band waveform: how loud the lows, mids and highs are in every column of the picture.

export type Bands = { low: number[]; mid: number[]; high: number[] }; // each from 0 to 1

// The same split points as the EQ of the mixer (backend/src/downbeat/analysis/bars.py).
const LOW_HZ = 246;
const HIGH_HZ = 2500;

const SAMPLE_RATE = 22050; // enough for a picture, with half the memory of 44100
const COLUMNS = 2400;
const SILENCE = 0.001; // a band that never gets louder than this is empty, not worth scaling up

/** The three bands of a song, measured from its sound. */
export async function measureBands(file: Blob): Promise<Bands> {
  // An offline context works in its own thread, so the page stays usable. decodeAudioData also
  // converts the sound to the sample rate of its context.
  const decoder = new OfflineAudioContext(1, 1, SAMPLE_RATE);
  const sound = await decoder.decodeAudioData(await file.arrayBuffer());

  const context = new OfflineAudioContext(3, sound.length, SAMPLE_RATE);
  const source = new AudioBufferSourceNode(context, { buffer: sound });
  const merger = new ChannelMergerNode(context, { numberOfInputs: 3 });
  const filter = (type: BiquadFilterType, frequency: number) =>
    new BiquadFilterNode(context, { type, frequency });

  // One channel per band. A merger input is mono, so left and right are mixed together.
  source.connect(filter('lowpass', LOW_HZ)).connect(merger, 0, 0);
  source
    .connect(filter('highpass', LOW_HZ))
    .connect(filter('lowpass', HIGH_HZ))
    .connect(merger, 0, 1);
  source.connect(filter('highpass', HIGH_HZ)).connect(merger, 0, 2);
  merger.connect(context.destination);
  source.start();
  const filtered = await context.startRendering();

  const [low, mid, high] = [0, 1, 2].map((band) =>
    toUnit(loudness(filtered.getChannelData(band), COLUMNS)),
  );
  return { low, mid, high };
}

/** Average loudness (RMS) of each of `columns` equal parts. */
export function loudness(samples: Float32Array, columns: number): number[] {
  return Array.from({ length: columns }, (_, column) => {
    const start = Math.floor((column * samples.length) / columns);
    const end = Math.floor(((column + 1) * samples.length) / columns);
    let sum = 0;
    for (let i = start; i < end; i++) sum += samples[i] * samples[i];
    return end > start ? Math.sqrt(sum / (end - start)) : 0;
  });
}

/**
 * The three bands from the level per bar that the analysis stored. Coarser than the sound, but
 * there without downloading a song: for the library, and until measureBands is done.
 */
export function bandsFromBars(
  bars: number[],
  levels: number[][],
  duration: number,
  columns: number,
): Bands {
  let bar = 0;
  const barOfColumn = Array.from({ length: columns }, (_, column) => {
    const time = ((column + 0.5) * duration) / columns;
    while (bar + 1 < bars.length && bars[bar + 1] <= time) bar++;
    return bar;
  });
  const [low, mid, high] = [0, 1, 2].map((band) =>
    toUnit(barOfColumn.map((i) => (levels[i] ? 10 ** (levels[i][band] / 20) : 0))),
  );
  return { low, mid, high };
}

/**
 * Scale to 0..1 against the loudest part of the same band. Highs carry far less energy than
 * lows, so on a common scale they would be too small to see.
 */
function toUnit(values: number[]): number[] {
  const loudest = Math.max(...values);
  return values.map((value) => (loudest > SILENCE ? value / loudest : 0));
}

/** Every how many bars to print a bar number, so that the numbers don't touch. */
export function barNumberStep(pixelsPerBar: number): number {
  return [8, 16, 32, 64].find((step) => step * pixelsPerBar >= 44) ?? 128;
}
