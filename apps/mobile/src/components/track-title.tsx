import { lineHeight, titleSize } from '@/lib/format';
import { colors } from '@/lib/theme';
import { Text } from './text';

type Props = { title: string; width: number; height: number; largest?: number };

// Archivo has only Latin letters. In a title like "Нощен град" the phone would use its own thin font.
const NOT_LATIN = /[^\u0000-\u024f\u1e00-\u1eff\u2000-\u20bf]/;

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
        textTransform: 'uppercase',
        ...(NOT_LATIN.test(title) && { fontFamily: 'IBMPlexSans-SemiBold' }),
      }}
    >
      {title}
    </Text>
  );
}
