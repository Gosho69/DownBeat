// The few icons we use, from Lucide (https://lucide.dev, ISC licence).
import type { ColorValue } from 'react-native';
import Svg, { Circle, Path } from 'react-native-svg';
import { colors } from '@/lib/theme';

type Props = { color?: ColorValue; size?: number };

function Icon({ color = colors.text, size = 20, children }: Props & { children: React.ReactNode }) {
  return (
    <Svg
      width={size}
      height={size}
      viewBox="0 0 24 24"
      fill="none"
      stroke={color}
      strokeWidth={1.75}
      strokeLinecap="round"
      strokeLinejoin="round"
    >
      {children}
    </Svg>
  );
}

export const SettingsIcon = (props: Props) => (
  <Icon {...props}>
    <Path d="M9.671 4.136a2.34 2.34 0 0 1 4.659 0 2.34 2.34 0 0 0 3.319 1.915 2.34 2.34 0 0 1 2.33 4.033 2.34 2.34 0 0 0 0 3.831 2.34 2.34 0 0 1-2.33 4.033 2.34 2.34 0 0 0-3.319 1.915 2.34 2.34 0 0 1-4.659 0 2.34 2.34 0 0 0-3.32-1.915 2.34 2.34 0 0 1-2.33-4.033 2.34 2.34 0 0 0 0-3.831A2.34 2.34 0 0 1 6.35 6.051a2.34 2.34 0 0 0 3.319-1.915" />
    <Circle cx={12} cy={12} r={3} />
  </Icon>
);

export const ChevronLeftIcon = (props: Props) => (
  <Icon {...props}>
    <Path d="m15 18-6-6 6-6" />
  </Icon>
);

export const AlertIcon = (props: Props) => (
  <Icon {...props}>
    <Path d="m21.73 18-8-14a2 2 0 0 0-3.48 0l-8 14A2 2 0 0 0 4 21h16a2 2 0 0 0 1.73-3M12 9v4M12 17h.01" />
  </Icon>
);

// The three tab icons are drawn as in our wireframes. They are a little simpler than Lucide's.
export const DiscoverIcon = (props: Props) => (
  <Icon {...props}>
    <Path d="M12 3v10M8 9l4 4 4-4M5 17c2 3 12 3 14 0" />
  </Icon>
);

export const OrganiseIcon = (props: Props) => (
  <Icon {...props}>
    <Path d="M5 12l5 5 9-10" />
  </Icon>
);

export const CratesIcon = (props: Props) => (
  <Icon {...props}>
    <Path d="M4 8h16v11H4zM6 8V5h12v3M10 12h4" />
  </Icon>
);
