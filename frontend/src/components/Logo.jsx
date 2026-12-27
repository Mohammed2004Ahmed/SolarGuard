// SolarGuard logo rebuilt with real SVG elements (spec §9.1: sun, tilted solar panel, green arc).

function lerp(a, b, t) {
  return [a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t];
}

// Panel corners (bottom-left, bottom-right, top-right, top-left) -> cell polygons with small gaps.
function panelCells(bl, br, tr, tl, cols, rows, gap = 0.06) {
  const point = (u, v) => lerp(lerp(bl, br, u), lerp(tl, tr, u), v);
  const cells = [];
  for (let c = 0; c < cols; c += 1) {
    for (let r = 0; r < rows; r += 1) {
      const u0 = (c + gap / 2) / cols;
      const u1 = (c + 1 - gap / 2) / cols;
      const v0 = (r + gap) / rows;
      const v1 = (r + 1 - gap) / rows;
      cells.push([point(u0, v0), point(u1, v0), point(u1, v1), point(u0, v1)].map((p) => p.join(",")).join(" "));
    }
  }
  return cells;
}

function Sun({ cx, cy, r, id }) {
  const rays = [-160, -125, -90, -55, -20, 15].map((deg) => {
    const a = (deg * Math.PI) / 180;
    const tip = [cx + Math.cos(a) * (r + 16), cy + Math.sin(a) * (r + 16)];
    const b1 = [cx + Math.cos(a - 0.17) * (r + 4), cy + Math.sin(a - 0.17) * (r + 4)];
    const b2 = [cx + Math.cos(a + 0.17) * (r + 4), cy + Math.sin(a + 0.17) * (r + 4)];
    return [tip, b1, b2].map((p) => p.join(",")).join(" ");
  });
  return (
    <g>
      <defs>
        <radialGradient id={id} cx="40%" cy="35%" r="70%">
          <stop offset="0%" stopColor="#ffd84a" />
          <stop offset="100%" stopColor="#f59e0b" />
        </radialGradient>
      </defs>
      {rays.map((pts) => (
        <polygon key={pts} points={pts} fill="#f8b31c" />
      ))}
      <circle cx={cx} cy={cy} r={r} fill={`url(#${id})`} />
    </g>
  );
}

/** Large logo of the Login screen: emblem, "SolarGuard", tagline between two thin rules. */
export function LoginLogo() {
  const cells = panelCells([22, 112], [122, 98], [150, 50], [62, 62], 5, 2);
  return (
    <div className="flex flex-col items-center" aria-label="SolarGuard">
      <svg viewBox="0 0 230 125" className="h-[140px] w-auto" aria-hidden="true">
        <Sun cx={160} cy={52} r={24} id="sg-sun-login" />
        <polygon points="20,114 124,100 153,48 60,60" fill="#0f2f7a" />
        {cells.map((pts) => (
          <polygon key={pts} points={pts} fill="#1f5fd6" />
        ))}
        <path d="M118 104 Q 168 46 222 88" fill="none" stroke="#2e8b3a" strokeWidth="7" strokeLinecap="round" />
      </svg>
      <div className="-mt-2 text-[68px] font-bold leading-none tracking-tight">
        <span className="text-brand-blue">Solar</span>
        <span className="text-brand-green">Guard</span>
      </div>
      <div className="mt-4 flex w-full items-center gap-5">
        <span className="h-px flex-1 bg-slate-300" />
        <span className="flex items-center gap-3 text-[24px] font-medium text-slate-600">
          Monitor<span className="text-[14px]">•</span>Detect<span className="text-[14px]">•</span>Protect
        </span>
        <span className="h-px flex-1 bg-slate-300" />
      </div>
    </div>
  );
}

/** Sidebar logo: "Solar" white, "Guard" yellow, no tagline (spec §8). */
export function SidebarLogo() {
  const cells = panelCells([4, 50], [52, 44], [66, 22], [22, 27], 4, 2, 0.09);
  return (
    <div className="flex items-center gap-2.5" aria-label="SolarGuard">
      <svg viewBox="0 0 80 56" className="h-[46px] w-auto" aria-hidden="true">
        <Sun cx={46} cy={20} r={11} id="sg-sun-sidebar" />
        <polygon points="3,51 53,45 68,21 21,26" fill="#0f2f7a" />
        {cells.map((pts) => (
          <polygon key={pts} points={pts} fill="#3b82f6" />
        ))}
      </svg>
      <span className="text-[25px] font-bold tracking-tight">
        <span className="text-white">Solar</span>
        <span className="text-brand-yellow">Guard</span>
      </span>
    </div>
  );
}
