// Design tokens (dark only). Keep the values in sync with apps/web/src/app/globals.css.
import type { TextStyle } from 'react-native';

export const colors = {
  main: '#85CED1', // Aqua Splash: waveform mids, logo
  mainStrong: '#85CED1', // buttons, links, active states
  mainStrongPressed: '#6FB9BC',
  mainDeep: '#489497', // waveform lows
  accent: '#EABF25', // playhead, badges, Undo
  accentFill: '#EEC743',
  light: '#C3E1E3',
  tint: '#1F3A3C', // selected tiles, active tab
  tonal: '#0E4648', // tonal buttons, with light text
  tonalEdge: '#1B5C5F',
  onTonal: '#E3F8F9',
  raised: '#1E2A2B', // secondary buttons
  paper: '#162324', // cards, tab bar
  paper2: '#132021', // text fields
  canvas: '#0F1C1D', // screen background, cards sit on it
  cardEdge: '#243233',
  controlEdge: '#4C5A5B', // buttons
  inputEdge: '#6B7778',
  controlShade: '#2A3637', // darker bottom edge on controls
  rule: '#2A3637', // dividers inside cards
  white: '#FFFFFF', // titles on the console
  text: '#E7ECED',
  muted: '#A3AEAF',
  console: '#051515', // audio surfaces and the swipe card
  console2: '#0D2122',
  consoleRule: '#203839',
  consoleMuted: '#97A9A9',
  consoleEdge: '#0F2A2B', // around the swipe card
  stack: '#243A3B', // the two cards that peek out below it
  stackBack: '#1A2C2D',
  onStrong: '#00282A', // text on aqua
  danger: '#FA887D',
  success: '#5ACF90',
  scrim: 'rgba(5,21,21,0.7)', // console, over the screen below a sheet
} as const;

export const space = { 1: 4, 2: 8, 3: 12, 4: 16, 5: 24, 6: 32, 7: 48, 8: 64 } as const;

export const radius = { sm: 6, md: 8, lg: 12, xl: 16, xxl: 20 } as const;

export const shadow = {
  card: 'inset 0 1px 0 rgba(255,255,255,0.04), 0 1px 2px rgba(0,0,0,0.45)',
  raised: '0 1px 2px rgba(0,0,0,0.5), 0 12px 32px -12px rgba(0,0,0,0.7)', // the swipe card, toasts
} as const;

// Every weight is its own font family. React Native can't set the width of a variable font, and
// Android would make a font bolder by itself if it also got a fontWeight.
export const fonts = {
  'ArchivoExpanded-ExtraBold': require('../../assets/fonts/ArchivoExpanded-ExtraBold.ttf'),
  'ArchivoExpanded-Black': require('../../assets/fonts/ArchivoExpanded-Black.ttf'),
  'IBMPlexSans-Regular': require('../../assets/fonts/IBMPlexSans-Regular.ttf'),
  'IBMPlexSans-Medium': require('../../assets/fonts/IBMPlexSans-Medium.ttf'),
  'IBMPlexSans-SemiBold': require('../../assets/fonts/IBMPlexSans-SemiBold.ttf'),
  'IBMPlexMono-Medium': require('../../assets/fonts/IBMPlexMono-Medium.ttf'),
};

const font = (family: keyof typeof fonts, fontSize: number, lineHeight: number): TextStyle => ({
  fontFamily: family,
  fontSize,
  lineHeight,
});

// The styles of DESIGN.md, with the sizes of the phone wireframes where those differ.
export const type = {
  displayXl: font('ArchivoExpanded-Black', 52, 47), // track titles on the swipe card
  display: font('ArchivoExpanded-ExtraBold', 30, 34), // screen titles
  wordmark: { ...font('ArchivoExpanded-ExtraBold', 20, 24), letterSpacing: -0.4 },
  title: font('IBMPlexSans-SemiBold', 17, 23), // rows in a card
  action: font('IBMPlexSans-SemiBold', 15, 20), // buttons, field labels
  body: font('IBMPlexSans-Regular', 15, 22),
  small: font('IBMPlexSans-Regular', 14, 19),
  label: font('IBMPlexSans-SemiBold', 13, 17),
  readout: font('IBMPlexMono-Medium', 24, 28),
  data: font('IBMPlexMono-Medium', 16, 21),
  dataSmall: font('IBMPlexMono-Medium', 14, 19),
} as const;
