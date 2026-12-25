import { act, renderHook } from '@testing-library/react-native';
import { api, ApiError } from './api';
import { deleteMedia, keepReady, useMedia } from './media';

let mockFiles: Map<string, string>; // the cache folder
const mockDownload = jest.fn<Promise<string>, [string, string]>(); // of a preview, with its token

jest.mock('expo-file-system', () => {
  class File {
    name: string;
    constructor(_folder: unknown, name: string) {
      this.name = name;
    }
    static async downloadFileAsync(
      url: string,
      file: File,
      options: { headers: { Authorization: string } },
    ) {
      mockFiles.set(file.name, 'half');
      const path = url.replace(/^http:\/\/[^/]+/, '');
      mockFiles.set(file.name, await mockDownload(path, options.headers.Authorization));
    }
    get uri() {
      return `file:///${this.name}`;
    }
    get exists() {
      return mockFiles.has(this.name);
    }
    text = async () => mockFiles.get(this.name);
    bytes = async () => new TextEncoder().encode(mockFiles.get(this.name));
    write = async (text: string) => void mockFiles.set(this.name, text);
    delete = () => void mockFiles.delete(this.name);
    moveSync(to: File) {
      mockFiles.set(to.name, mockFiles.get(this.name)!);
      mockFiles.delete(this.name);
    }
  }
  class Directory {
    create() {}
    list = () => [...mockFiles.keys()].map((name) => new File(this, name));
  }
  return { File, Directory, Paths: { cache: {} } };
});
let mockToken: string;
jest.mock('./session', () => ({ getSession: () => ({ accessToken: mockToken }) }));
jest.mock('./api', () => ({ ...jest.requireActual('./api'), api: jest.fn() }));

const mockApi = jest.mocked(api);
const names = () => [...mockFiles.keys()].sort();
const ready = (ids: number[], screen = 'Discover', open = true) =>
  act(() => keepReady(screen, ids, open));
const status = (code: number) =>
  new Error(`Unable to download a file: response has status ${code}`);

beforeEach(async () => {
  mockFiles = new Map();
  mockToken = 'good';
  mockDownload.mockReset().mockResolvedValue('ID3 sound');
  mockApi.mockReset().mockResolvedValue('{"bpm": 96}');
  await act(async () => deleteMedia());
});

test('downloads the songs in order, once, and deletes the ones that are not needed', async () => {
  await ready([1, 2]);
  expect(mockDownload.mock.calls.map(([path]) => path)).toEqual([
    '/tracks/1/preview',
    '/tracks/2/preview',
  ]);
  await ready([2, 3]);
  expect(mockDownload).toHaveBeenCalledTimes(3);
  expect(names()).toEqual(['2.json', '2.mp3', '3.json', '3.mp3']);
  const { result } = await renderHook(() => useMedia(2));
  expect(result.current).toEqual({
    analysis: { bpm: 96 },
    preview: 'file:///2.mp3',
    missing: false,
  });
});

test('half a download is not used, and does not stop the next song', async () => {
  mockDownload.mockRejectedValueOnce(new Error('The network connection was lost'));
  await ready([1, 2]);
  expect(names()).toContain('2.mp3');
  expect(names()).not.toContain('1.mp3');
  const { result } = await renderHook(() => useMedia(1));
  expect(result.current).toMatchObject({ preview: null, missing: false });
  await ready([1, 2]); // the network is back
  expect(result.current.preview).toBe('file:///1.mp3');
});

test.each([
  ['iOS', 'response has status 404'],
  ['Android', 'response has status: 404'],
])('a song without a preview says so and is not asked for again on %s', async (_, message) => {
  mockDownload.mockRejectedValue(new Error(`Unable to download a file: ${message}`));
  await ready([404]);
  await ready([404]);
  expect(mockDownload).toHaveBeenCalledTimes(1);
  const { result } = await renderHook(() => useMedia(404));
  expect(result.current).toEqual({ analysis: { bpm: 96 }, preview: null, missing: true });
});

test('a song without an analysis still has its preview', async () => {
  mockApi.mockRejectedValue(new ApiError(404, 'The file is missing on the server'));
  await ready([1]);
  const { result } = await renderHook(() => useMedia(1));
  expect(result.current).toEqual({ analysis: null, preview: 'file:///1.mp3', missing: false });
});

test('an expired access token is renewed and the download starts again', async () => {
  mockToken = 'old';
  mockApi.mockImplementation(async (path) => {
    if (path === '/auth/me') mockToken = 'new'; // api() refreshes it on the way
    return '{}';
  });
  mockDownload.mockImplementation(async (_, header) => {
    if (header === 'Bearer old') throw status(401);
    return 'ID3 sound';
  });
  await ready([1]);
  expect(mockDownload.mock.calls.map(([, header]) => header)).toEqual(['Bearer old', 'Bearer new']);
  expect(names()).toContain('1.mp3');
});

test('every screen keeps its songs, and the ones of the open screen come first', async () => {
  await Promise.all([ready([1, 2]), ready([2, 7], 'Organise', false)]); // both at the start
  expect(mockDownload.mock.calls.map(([path]) => path)).toEqual(
    [1, 2, 7].map((id) => `/tracks/${id}/preview`),
  );
  await ready([2], 'Discover', false);
  expect(names()).toEqual(['2.json', '2.mp3', '7.json', '7.mp3']);
  mockDownload.mockClear();
  await act(() => Promise.all([keepReady('Discover', [4], false), keepReady('Crate', [9], true)]));
  expect(mockDownload.mock.calls[0][0]).toBe('/tracks/9/preview');
  await act(async () => deleteMedia());
  expect(names()).toEqual([]);
});

test('when the app starts again, the first screen does not delete what the next one needs', async () => {
  await ready([1]);
  await ready([7], 'Organise');
  mockDownload.mockRejectedValue(new Error('No network'));
  await act(async () => {
    keepReady('Discover', [], true); // has nothing, so it is done at once
    await keepReady('Organise', [7], false);
  });
  expect(names()).toEqual(['7.json', '7.mp3']);
});

test('a failed analysis does not stop the preview, and is loaded later', async () => {
  mockApi.mockRejectedValueOnce(new ApiError(503, 'The server is not answering'));
  await ready([1]);
  const { result } = await renderHook(() => useMedia(1));
  expect(result.current).toEqual({ analysis: null, preview: 'file:///1.mp3', missing: false });
  await ready([1]);
  expect(result.current.analysis).toEqual({ bpm: 96 });
  expect(mockDownload).toHaveBeenCalledTimes(1);
});

test('the login page of a hotel Wi-Fi is not saved as a song', async () => {
  mockDownload.mockResolvedValueOnce('<html>');
  await ready([1]);
  expect(names()).not.toContain('1.mp3');
  await ready([1]);
  expect(names()).toContain('1.mp3');
});

test('files that the phone has deleted are downloaded again', async () => {
  await ready([1]);
  mockFiles.clear();
  await ready([1]);
  expect(names()).toEqual(['1.json', '1.mp3']);
});

test('logging out deletes everything, also what is still on its way', async () => {
  await ready([1]);
  let arrive = (_: string) => {};
  mockDownload.mockReturnValue(new Promise((resolve) => (arrive = resolve)));
  await act(async () => {
    const loading = keepReady('Discover', [1, 2], true);
    deleteMedia();
    expect(names()).not.toContain('1.mp3');
    arrive('ID3 sound');
    await loading;
  });
  expect(names()).toEqual([]);
});

test('a song that is needed again while it is still loading is not lost', async () => {
  let arrive = (_: string) => {};
  mockDownload.mockImplementation(() => new Promise((resolve) => (arrive = resolve)));
  await act(async () => {
    const loading = keepReady('Discover', [1], true);
    await new Promise(setImmediate);
    keepReady('Discover', [2], true); // swiped away
    arrive('ID3 sound');
    await new Promise(setImmediate); // now it loads the next song
    keepReady('Discover', [1, 2], true); // and back with Undo
    arrive('ID3 sound');
    await loading;
  });
  const { result } = await renderHook(() => useMedia(1));
  expect(result.current.preview).toBe('file:///1.mp3');
});
