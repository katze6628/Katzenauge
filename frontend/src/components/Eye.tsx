import { useId } from "react";

const OUTLINE = "M4 46C22 12 76 2 116 28 100 70 40 88 4 46Z";

/** The cat's eye. A narrow pupil means the AI is off, a wide one means it is ready. */
export function Eye({ awake, className }: { awake: boolean; className?: string }) {
  const clip = useId();
  return (
    <svg viewBox="0 0 120 84" className={className} aria-hidden="true">
      <clipPath id={clip}><path d={OUTLINE} /></clipPath>
      <path
        d={OUTLINE}
        fill={awake ? "#e3a93c" : "var(--raised)"}
        stroke={awake ? "none" : "var(--soft)"}
        strokeWidth="2"
        style={{ transition: "fill 700ms" }}
      />
      <g clipPath={`url(#${clip})`}>
      <ellipse
        className="pupil" cx="60" cy="43" rx="20" ry="29"
        fill={awake ? "#191817" : "var(--soft)"}
        style={{ transform: `scaleX(${awake ? 1 : 0.16})` }}
      />
      </g>
      {awake && <circle cx="68" cy="30" r="4.5" fill="#efebe3" />}
    </svg>
  );
}
