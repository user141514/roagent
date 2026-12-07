import { useId } from "react";

/**
 * Original RoAgent ink-sweep mark, drawn as pressure-shaped Bézier ribbons.
 *
 * Thin entry and tapered exit contours carry the calligraphy. Translucent
 * violet washes sit behind the ink instead of forming a heavy solid flower.
 * The only texture filter is used for the large, still welcome mark; compact
 * streaming avatars remain filter-free.
 *
 * No vendor logo, proprietary asset, font, or path data is used.
 */
export function WatercolorMark({
  active = false, size = 46, className = "",
}: {
  active?: boolean;
  size?: number;
  className?: string;
}) {
  const id = useId().replaceAll(":", "");
  const primary = "ro-ink-primary-" + id;
  const violet = "ro-ink-violet-" + id;
  const bloom = "ro-ink-wash-" + id;
  const dryBrush = "ro-ink-grain-" + id;
  const detailed = size >= 60 && !active;

  return (
    <span
      className={"ro-watercolor-mark " + (active ? "active " : "") + className}
      role="img"
      aria-label={active ? "RoAgent is generating" : "RoAgent"}
      data-stroke-style="tapered-calligraphy"
    >
      <svg width={size} height={size} viewBox="0 0 96 96"
        aria-hidden="true" focusable="false">
        <defs>
          <linearGradient id={primary} x1="15%" y1="85%" x2="81%" y2="12%">
            <stop offset="0%" stopColor="#4f2b95" stopOpacity=".91" />
            <stop offset="43%" stopColor="#8758d7" stopOpacity=".96" />
            <stop offset="100%" stopColor="#b79ae9" stopOpacity=".68" />
          </linearGradient>
          <linearGradient id={violet} x1="80%" y1="18%" x2="15%" y2="86%">
            <stop offset="0%" stopColor="#5d309f" stopOpacity=".91" />
            <stop offset="54%" stopColor="#a17ae4" stopOpacity=".85" />
            <stop offset="100%" stopColor="#d0b2fb" stopOpacity=".27" />
          </linearGradient>
          <radialGradient id={bloom} cx="43%" cy="51%" r="62%">
            <stop offset="0%" stopColor="#aa82e7" stopOpacity=".22" />
            <stop offset="67%" stopColor="#a78ce8" stopOpacity=".14" />
            <stop offset="100%" stopColor="#d0b8f5" stopOpacity="0" />
          </radialGradient>
          {detailed ? (
            <filter id={dryBrush} x="-15%" y="-15%" width="130%" height="130%">
              <feTurbulence type="fractalNoise" baseFrequency=".046"
                numOctaves="1" seed="11" result="paper" />
              <feDisplacementMap in="SourceGraphic" in2="paper"
                scale="2.8" xChannelSelector="R" yChannelSelector="G" />
            </filter>
          ) : null}
        </defs>

        {/* Asymmetric dry-paper pigment; not a solid enclosing circle. */}
        <g className="ro-ink-wash" aria-hidden="true">
          <path d="M15 53C14 34 31 17 52 15c19-2 34 11 33 31-1 18-17 33-34 38C31 88 13 74 15 53Z"
            fill={"url(#" + bloom + ")"} opacity=".78" />
          <path d="M18 62C14 44 25 30 40 25c18-7 30 2 37 15-8-7-17-8-28-4-14 6-18 19-15 31-7 4-12 3-16-5Z"
            fill="#a787ed" opacity=".11"
            filter={detailed ? "url(#" + dryBrush + ")" : undefined} />
        </g>

        {/* Variable-pressure ribbons: slim entrance, loaded belly, fine exit. */}
        <g className="ro-ink-sweep" aria-hidden="true">
          <path className="ro-ink-ribbon"
            d="M13 60C16 38 30 23 48 19c15-4 28 2 33 14-8-7-19-10-29-6C36 33 26 45 23 58c-2 9 1 15 5 19-9-4-14-10-15-17Z"
            fill={"url(#" + primary + ")"} />
          <path className="ro-ink-ribbon"
            d="M78 30c8 13 3 28-9 39-11 10-26 13-36 5-7-5-10-13-7-22 0 12 10 19 22 16 15-4 26-20 30-38Z"
            fill={"url(#" + violet + ")"} />
          <path className="ro-ink-ribbon"
            d="M29 62c-2-11 5-21 16-26 10-5 24-2 28 8-8-7-19-6-27 0-8 7-10 16-5 23 2 3 5 5 9 6-12-1-19-4-21-11Z"
            fill={"url(#" + primary + ")"} opacity=".84" />
        </g>

        {/* Hairline transitions and tapered exit flicks add hand movement. */}
        <g className="ro-ink-hairlines" aria-hidden="true">
          <path d="M17 48C22 30 42 16 58 17"
            fill="none" stroke="#8050c8" strokeOpacity=".52"
            strokeWidth="1.15" strokeLinecap="round" />
          <path d="M67 19c9 5 13 12 12 21"
            fill="none" stroke="#9d6de6" strokeOpacity=".58"
            strokeWidth=".9" strokeLinecap="round" />
          <path d="M20 72c13 15 35 17 53-1"
            fill="none" stroke="#6842b2" strokeOpacity=".59"
            strokeWidth="1.35" strokeLinecap="round" />
          <path d="M45 39c10-5 19-3 23 3"
            fill="none" stroke="#ddc9fc" strokeOpacity=".85"
            strokeWidth="1" strokeLinecap="round" />
        </g>
        <path className="ro-ink-terminal"
          d="M21 72c7 12 17 16 27 16-13 2-24-4-27-16Z"
          fill="#7451c1" opacity=".55" />
      </svg>
    </span>
  );
}
