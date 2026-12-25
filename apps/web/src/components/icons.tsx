// The few icons we use, from Lucide (https://lucide.dev, ISC licence).

function Icon({
  children,
  className = 'size-5',
}: {
  children: React.ReactNode;
  className?: string;
}) {
  return (
    <svg
      aria-hidden="true"
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth="1.75"
      strokeLinecap="round"
      strokeLinejoin="round"
      className={`shrink-0 ${className}`}
    >
      {children}
    </svg>
  );
}

type Props = { className?: string };

export const LibraryIcon = (props: Props) => (
  <Icon {...props}>
    <path d="m16 6 4 14M12 6v14M8 8v12M4 4v16" />
  </Icon>
);

export const StudioIcon = (props: Props) => (
  <Icon {...props}>
    <circle cx="9" cy="9" r="7" />
    <circle cx="15" cy="15" r="7" />
  </Icon>
);

export const SetsIcon = (props: Props) => (
  <Icon {...props}>
    <path d="M16 5H3M11 12H3M11 19H3M21 16V5" />
    <circle cx="18" cy="16" r="3" />
  </Icon>
);

export const SearchIcon = (props: Props) => (
  <Icon {...props}>
    <circle cx="11" cy="11" r="8" />
    <path d="m21 21-4.3-4.3" />
  </Icon>
);

export const ChevronDownIcon = (props: Props) => (
  <Icon {...props}>
    <path d="m6 9 6 6 6-6" />
  </Icon>
);

export const LogOutIcon = (props: Props) => (
  <Icon {...props}>
    <path d="M9 21H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h4M16 17l5-5-5-5M21 12H9" />
  </Icon>
);

export const ArrowLeftIcon = (props: Props) => (
  <Icon {...props}>
    <path d="m12 19-7-7 7-7M19 12H5" />
  </Icon>
);

export const ArrowUpIcon = (props: Props) => (
  <Icon {...props}>
    <path d="m5 12 7-7 7 7M12 19V5" />
  </Icon>
);

export const ArrowDownIcon = (props: Props) => (
  <Icon {...props}>
    <path d="m19 12-7 7-7-7M12 5v14" />
  </Icon>
);

export const CloseIcon = (props: Props) => (
  <Icon {...props}>
    <path d="M18 6 6 18M6 6l12 12" />
  </Icon>
);

export const AlertIcon = (props: Props) => (
  <Icon {...props}>
    <path d="m21.73 18-8-14a2 2 0 0 0-3.48 0l-8 14A2 2 0 0 0 4 21h16a2 2 0 0 0 1.73-3M12 9v4M12 17h.01" />
  </Icon>
);

export const ClockIcon = (props: Props) => (
  <Icon {...props}>
    <circle cx="12" cy="12" r="10" />
    <path d="M12 6v6l4 2" />
  </Icon>
);

export const SpinnerIcon = ({ className = 'size-5' }: Props) => (
  <Icon className={`animate-spin ${className}`}>
    <path d="M21 12a9 9 0 1 1-6.219-8.56" />
  </Icon>
);

export const PlayIcon = ({ className = 'size-6' }: Props) => (
  <svg aria-hidden="true" viewBox="0 0 24 24" fill="currentColor" className={className}>
    <path d="M7 4v16l13-8z" />
  </svg>
);

export const PauseIcon = ({ className = 'size-6' }: Props) => (
  <svg aria-hidden="true" viewBox="0 0 24 24" fill="currentColor" className={className}>
    <path d="M6 4h4v16H6zM14 4h4v16h-4z" />
  </svg>
);
