// Design tokens (dark only). Keep in sync with apps/web/src/app/globals.css.
export const colors = {
  main: '#85CED1', // Aqua Splash: waveform mids, logo on dark
  mainStrong: '#85CED1', // buttons, links, active states
  mainStrongHover: '#9BD8DB',
  mainStrongPressed: '#6FB9BC',
  mainDeep: '#489497', // waveform lows
  accent: '#EABF25', // playhead, blend edges, AI marks
  accentFill: '#EEC743', // AI tag fill, dark text on it
  accentText: '#EABF25',
  light: '#C3E1E3',
  tint: '#1F3A3C', // selected rows, active tab
  sidebar: '#0B1718',
  raised: '#1E2A2B', // secondary buttons, menus
  paper: '#162324', // cards
  paper2: '#132021',
  canvas: '#0F1C1D', // screen background, cards sit on it
  cardEdge: '#243233',
  controlEdge: '#4C5A5B', // buttons
  inputEdge: '#6B7778',
  controlShade: '#2A3637', // darker bottom edge on controls
  rule: '#2A3637',
  text: '#E7ECED',
  muted: '#A3AEAF',
  console: '#051515', // audio surfaces and the swipe card
  console2: '#0D2122',
  consoleRule: '#203839',
  consoleMuted: '#97A9A9',
  onStrong: '#00282A',
  warning: '#FAA453', // always with an icon
  danger: '#FA887D',
  success: '#5ACF90',
} as const;

export const space = { 1: 4, 2: 8, 3: 12, 4: 16, 5: 24, 6: 32, 7: 48, 8: 64 } as const;

export const radius = { none: 0, sm: 6, md: 8, lg: 12, xl: 16, xxl: 20 } as const;
