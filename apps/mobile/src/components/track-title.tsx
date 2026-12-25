import { lineHeight, titleFont, titleSize } from '@/lib/format';
import { colors } from '@/lib/theme';
import { Text } from './text';

const ACCENT = 0.15; // of the font size

type Props = { title: string; width: number; height: number; largest?: number };

/** The huge title of a song, as large as fits into the space. */
export function TrackTitle({ title, width, height, largest }: Props) {
  const fontSize = titleSize(title, width, height, largest);
  return (
    <Text
      kind="displayXl"
      numberOfLines={Math.max(1, Math.floor(height / lineHeight(fontSize)))}
      allowFontScaling={false} // it already takes all the space there is
      style={{
        color: colors.white,
        fontSize,
        lineHeight: lineHeight(fontSize),
        // The lines are so close that the accent of an É on the first one would be cut off.
        paddingTop: fontSize * ACCENT,
        marginTop: -fontSize * ACCENT,
        textTransform: 'uppercase',
        ...titleFont(title),
      }}
    >
      {title}
    </Text>
  );
}
