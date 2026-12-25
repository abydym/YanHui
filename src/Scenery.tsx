export function Mark({ size = 36 }: { size?: number }) {
  return (
    <svg
      width={size}
      height={size}
      viewBox="0 0 40 40"
      aria-hidden="true"
      fill="var(--accent)"
    >
      <path d="M0 8L20 15 39 2 25 30 17 24 9 36 11 21Z" />
      <path fill="var(--paper)" opacity=".42" d="M0 8L20 15 11 21Z" />
      <path fill="var(--heading)" d="M9 36L16 21 39 2 11 21Z" />
    </svg>
  );
}
