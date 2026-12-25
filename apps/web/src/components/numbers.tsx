/** A sentence with its numbers in the mono font, like 97, 1:23, 1.6 and the key 8A. */
export function Numbers({ text }: { text: string }) {
  // Splitting at a group keeps the numbers: they are every second part.
  return text.split(/([+-]?\d+(?:[.:]\d+)*(?:[AB]\b)?)/).map((part, i) =>
    i % 2 === 1 ? (
      <span key={i} className="font-mono">
        {part}
      </span>
    ) : (
      part
    ),
  );
}
