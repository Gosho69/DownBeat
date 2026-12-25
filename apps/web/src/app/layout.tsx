import type { Metadata } from 'next';
import { Archivo, IBM_Plex_Mono, IBM_Plex_Sans, Roboto_Flex } from 'next/font/google';
import { Providers } from '@/components/providers';
import './globals.css';

// Display: Archivo (expanded). Body: IBM Plex Sans. Numbers: IBM Plex Mono.
const display = Archivo({
  subsets: ['latin'],
  axes: ['wdth'],
  variable: '--font-archivo',
  adjustFontFallback: false, // that fallback is Arial, and would draw the Cyrillic letters
});
// Archivo has no Cyrillic. Roboto Flex is nearly as wide and heavy. It only loads for Cyrillic titles.
const cyrillic = Roboto_Flex({
  axes: ['wdth'],
  variable: '--font-roboto-flex',
  preload: false,
  adjustFontFallback: false,
});
const body = IBM_Plex_Sans({ subsets: ['latin'], variable: '--font-plex-sans' });
const mono = IBM_Plex_Mono({ subsets: ['latin'], weight: ['500'], variable: '--font-plex-mono' });

export const metadata: Metadata = {
  title: { default: 'DownBeat', template: '%s - DownBeat' },
  description: 'AI-assisted DJ mixing studio',
};

export default function RootLayout({ children }: LayoutProps<'/'>) {
  return (
    <html
      lang="en"
      className={`${display.variable} ${cyrillic.variable} ${body.variable} ${mono.variable} h-full antialiased`}
    >
      <body className="flex min-h-full flex-col">
        <Providers>{children}</Providers>
      </body>
    </html>
  );
}
