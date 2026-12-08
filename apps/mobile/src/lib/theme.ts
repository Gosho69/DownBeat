// Design tokens. Keep in sync with apps/web/src/app/globals.css.
export const colors = {
  background: '#FFFFFF',
  surface: '#F9FAFB',
  line: '#E5E7EB',
  text: '#111827',
  muted: '#4B5563',
  primary: '#0369A1', // sky: main actions, deck A
  secondary: '#7C3AED', // violet: deck B
  tertiary: '#DB2777', // pink: highlights
  onColor: '#FFFFFF', // text on primary, secondary and tertiary
  danger: '#B91C1C',
  success: '#15803D',
} as const;

export const space = { 1: 4, 2: 8, 3: 12, 4: 16, 5: 24, 6: 32, 7: 48, 8: 64 } as const;

export const radius = { sm: 6, md: 10, lg: 14, xl: 24, full: 9999 } as const;
