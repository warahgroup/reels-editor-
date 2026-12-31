import { spring, useCurrentFrame, useVideoConfig } from 'remotion';

const has = (s: string, r: RegExp) => r.test(s);
function pick(name: string, elements: string) {
  const e = elements.toLowerCase();
  const all = `${name} ${elements}`.toLowerCase();
  const out = new Set<string>();
  if (has(e, /pot|பானை|பொங்கல்|kalash/)) out.add('pot');
  if (has(e, /sugar ?cane|karumbu|கரும்பு|गन्ना/)) out.add('cane');
  if (has(e, /lamp|diya|vilakku|விளக்கு|दिया/)) out.add('lamp');
  if (has(e, /kolam|rangoli|கோலம்|रंगोली/)) out.add('kolam');
  if (has(e, /flower|garland|marigold|thoranam|பூ|மாலை|फूल/)) out.add('garland');
  if (has(e, /cracker|firework|sparkl|பட்டாசு|पटाखे/)) out.add('sparks');
  if (has(e, /star|moon|crescent|நட்சத்திர/)) out.add('stars');
  if (!out.size) {
    if (has(all, /pongal|sankranti|பொங்கல்/)) ['pot', 'cane', 'kolam', 'garland'].forEach((x) => out.add(x));
    else if (has(all, /diwali|deepavali|தீபாவளி|दिवाली|karthigai/)) ['lamp', 'sparks', 'kolam'].forEach((x) => out.add(x));
    else if (has(all, /christmas|eid|ramzan|ramadan|new year/)) ['stars', 'sparks'].forEach((x) => out.add(x));
    else ['garland', 'lamp'].forEach((x) => out.add(x));
  }
  return out;
}


const TAU = Math.PI * 2;
const rnd = (i: number, k = 1) => { const x = Math.sin(i * 127.1 * k + 311.7 * k) * 43758.5453; return x - Math.floor(x); };

/** Colours with light and shade, shared by all drawings. */
const Paints = () => (
  <defs>
    <radialGradient id="glow"><stop offset="0" stopColor="#FFE2A0" stopOpacity={0.95} /><stop offset="0.35" stopColor="#FFB93A" stopOpacity={0.5} /><stop offset="1" stopColor="#FF9A1F" stopOpacity={0} /></radialGradient>
    <radialGradient id="petalA" cx="0.5" cy="0.1" r="1"><stop offset="0" stopColor="#C95204" /><stop offset="0.55" stopColor="#F28A12" /><stop offset="1" stopColor="#FFB53C" /></radialGradient>
    <radialGradient id="petalB" cx="0.5" cy="0.1" r="1"><stop offset="0" stopColor="#D98A06" /><stop offset="0.55" stopColor="#F9C22B" /><stop offset="1" stopColor="#FFE27A" /></radialGradient>
    <linearGradient id="leaf"><stop offset="0" stopColor="#245C22" /><stop offset="0.48" stopColor="#4FA446" /><stop offset="0.52" stopColor="#3A8636" /><stop offset="1" stopColor="#1E4F1D" /></linearGradient>
    <linearGradient id="clay"><stop offset="0" stopColor="#6E2C0B" /><stop offset="0.28" stopColor="#D8722F" /><stop offset="0.42" stopColor="#F09A57" /><stop offset="0.62" stopColor="#B9541D" /><stop offset="1" stopColor="#5B2208" /></linearGradient>
    <linearGradient id="caneA"><stop offset="0" stopColor="#4A1D45" /><stop offset="0.35" stopColor="#A8629D" /><stop offset="0.6" stopColor="#7B3F74" /><stop offset="1" stopColor="#3B1537" /></linearGradient>
    <radialGradient id="milk" cx="0.4" cy="0.25" r="0.9"><stop offset="0" stopColor="#FFFFFF" /><stop offset="0.7" stopColor="#FFF8E6" /><stop offset="1" stopColor="#E3D3B2" /></radialGradient>
    <radialGradient id="flame" cx="0.5" cy="0.78" r="0.75"><stop offset="0" stopColor="#FFFDEB" /><stop offset="0.35" stopColor="#FFD34D" /><stop offset="0.75" stopColor="#FF8A14" /><stop offset="1" stopColor="#F0560A" stopOpacity={0.6} /></radialGradient>
    <filter id="lift" x="-30%" y="-30%" width="160%" height="160%"><feDropShadow dx={0} dy={9} stdDeviation={9} floodColor="#000" floodOpacity={0.42} /></filter>
    <filter id="steam" x="-60%" y="-60%" width="220%" height="220%"><feGaussianBlur stdDeviation={13} /></filter>
    <filter id="lit" x="-60%" y="-60%" width="220%" height="220%"><feGaussianBlur stdDeviation={6} result="b" /><feMerge><feMergeNode in="b" /><feMergeNode in="b" /><feMergeNode in="SourceGraphic" /></feMerge></filter>
  </defs>
);

/** A marigold: three rings of petals, darker towards the heart. */
const Bloom = ({ r, a, kind }: { r: number; a: number; kind: 'A' | 'B' }) => (
  <g transform={`rotate(${a}) scale(${r / 26})`}>
    {[[13, 22, 11], [10, 15.5, 9], [7, 9, 7]].map(([n, d, w], ring) => Array.from({ length: n }, (_, k) => <ellipse key={`${ring}-${k}`} rx={w * 0.52} ry={w * 0.95} cy={-d + w * 0.45} fill={`url(#petal${kind})`} stroke={kind === 'A' ? '#B94A00' : '#C98A00'} strokeWidth={0.6} transform={`rotate(${(k * 360) / n + ring * 14})`} />))}
    <circle r={4} fill={kind === 'A' ? '#A84300' : '#C07C00'} />
  </g>
);

const Garland = ({ f }: { f: number }) => (
  <svg viewBox="0 0 1080 300" width={1080} height={300} style={{ position: 'absolute', top: 0, left: 0 }}>
    <Paints />
    {Array.from({ length: 10 }, (_, i) => {
      const x = i * 120, sway = Math.sin(f / 24 + i * 0.9) * 5;
      return <g key={i} filter="url(#lift)" transform={`translate(${x},62) rotate(${sway})`}><path d="M0 0 C30 34 28 100 0 150 C-28 100 -30 34 0 0Z" fill="url(#leaf)" /><path d="M0 8V140 M0 40 L14 26 M0 40 L-14 26 M0 72 L18 54 M0 72 L-18 54 M0 104 L14 88 M0 104 L-14 88" stroke="#1C4A1B" strokeWidth={1.8} opacity={0.65} fill="none" /></g>;
    })}
    <g filter="url(#lift)">{Array.from({ length: 34 }, (_, i) => {
      const x = i * 33 - 5, y = 34 + 40 * Math.sin(((x % 270) / 270) * Math.PI) + Math.sin(f / 24 + i / 4) * 3;
      return <g key={i} transform={`translate(${x},${y})`}><Bloom r={i % 2 ? 25 : 28} a={i * 37} kind={i % 3 ? 'A' : 'B'} /></g>;
    })}</g>
  </svg>
);

/** A few loose petals fall and turn in front of the picture. */
const Petals = ({ f }: { f: number }) => (
  <g>{Array.from({ length: 16 }, (_, i) => {
    const sp = 3.4 + rnd(i) * 3.6, y = ((f * sp + rnd(i, 2) * 2100) % 2100) - 90, x = (rnd(i, 3) < 0.5 ? rnd(i, 4) * 230 : 850 + rnd(i, 4) * 230) + Math.sin(f / 18 + i) * 34;
    return <ellipse key={i} rx={9 + rnd(i, 5) * 6} ry={(17 + rnd(i, 5) * 8) * (0.35 + 0.65 * Math.abs(Math.cos(f / 11 + i)))} fill={`url(#petal${i % 3 ? 'A' : 'B'})`} opacity={0.92} transform={`translate(${x},${y}) rotate(${f * (2 + rnd(i, 6) * 3) + i * 50})`} />;
  })}</g>
);

const Lamp = ({ f, x, s = 1 }: { f: number; x: number; s?: number }) => {
  const w = Math.sin(f / 2.7 + x) * 5 + Math.sin(f / 1.3 + x * 2) * 3, h = 74 + Math.sin(f / 3.1 + x) * 9;
  return (
    <g transform={`translate(${x},0) scale(${s})`}>
      <ellipse cx={0} cy={-120} rx={230} ry={230} fill="url(#glow)" opacity={0.75 + 0.2 * Math.sin(f / 4 + x)} />
      <g filter="url(#lift)">
        <path d="M-112 -78 C-66 -96 66 -96 112 -78 C100 -20 54 4 0 4 C-54 4 -100 -20 -112 -78Z" fill="url(#clay)" />
        <path d="M-112 -78 C-66 -98 66 -98 112 -78 C66 -60 -66 -60 -112 -78Z" fill="#4D1D07" />
        <path d="M-92 -77 C-54 -90 54 -90 92 -77 C54 -65 -54 -65 -92 -77Z" fill="#F0A02A" opacity={0.75} />
        {[-72, -48, -24, 0, 24, 48, 72].map((d) => <g key={d}><circle cx={d} cy={-36 + Math.abs(d) * -0.2} r={7} fill="#FFD65A" /><circle cx={d - 2} cy={-38 + Math.abs(d) * -0.2} r={2.4} fill="#FFF6CF" /></g>)}
        <path d="M-58 -14 Q0 6 58 -14" fill="none" stroke="#FFD65A" strokeWidth={4} strokeDasharray="1 11" strokeLinecap="round" />
      </g>
      <path d="M0 -70 V-88" stroke="#3a2413" strokeWidth={6} strokeLinecap="round" />
      <path d={`M${w} ${-84 - h} C${24 + w * 0.4} ${-84 - h * 0.45} 25 -88 0 -80 C-25 -88 ${-24 + w * 0.4} ${-84 - h * 0.45} ${w} ${-84 - h}Z`} fill="url(#flame)" filter="url(#lit)" />
    </g>
  );
};

/** The Pongal pot boils over: foam rises, runs down the sides, and steam lifts off. */
const Pot = ({ f }: { f: number }) => {
  const up = Math.min(1, Math.max(0, (f - 12) / 34)), e = up * up * (3 - 2 * up);
  const bub = (i: number) => Math.sin(f / 4.2 + i * 1.9) * 5;
  return (
    <g>
      {Array.from({ length: 5 }, (_, i) => { const t = ((f / 46 + i / 5) % 1); return <ellipse key={i} cx={Math.sin(i * 2.2 + t * 5) * 46} cy={-250 - t * 260} rx={30 + t * 44} ry={36 + t * 50} fill="#fff" opacity={0.34 * Math.sin(Math.PI * t) * e} filter="url(#steam)" />; })}
      <g filter="url(#lift)">
        <path d="M-74 -176 H74 C148 -140 146 -16 62 0 H-62 C-146 -16 -148 -140 -74 -176Z" fill="url(#clay)" />
        <path d="M-122 -100 Q0 -66 122 -100" stroke="#FFF3D6" strokeWidth={9} fill="none" /><path d="M-116 -46 Q0 -12 116 -46" stroke="#FFF3D6" strokeWidth={5} fill="none" strokeDasharray="2 14" strokeLinecap="round" />
        {[-80, -40, 0, 40, 80].map((x) => <path key={x} d={`M${x} ${-72 - Math.abs(x) * 0.12} l13 19 l-13 19 l-13 -19z`} fill="#FFD65A" stroke="#C98A00" strokeWidth={2} />)}
        <rect x={-88} y={-202} width={176} height={30} rx={13} fill="url(#clay)" /><rect x={-88} y={-202} width={176} height={7} rx={4} fill="#FFC48E" opacity={0.6} />
        {[-1, 1].map((d) => <g key={d} transform={`scale(${d},1)`}><path d="M58 -190 C126 -200 158 -152 140 -112 C112 -124 82 -150 58 -190Z" fill="url(#leaf)" /><path d="M62 -188 C96 -176 122 -150 138 -116" stroke="#1C4A1B" strokeWidth={2.5} fill="none" /><path d="M30 -186 C44 -150 36 -126 22 -108 C12 -130 14 -160 30 -186Z" fill="url(#leaf)" /></g>)}
        {[[-62, 66], [-30, 24], [44, 40], [70, 82]].map(([x, L], i) => <path key={i} d={`M${x - 13} -196 V${-196 + L * e} a13 13 0 0 0 26 0 V-196Z`} fill="url(#milk)" />)}
        {Array.from({ length: 11 }, (_, i) => { const a = (i - 5) / 5; return <circle key={i} cx={a * 82} cy={-198 - (1 - a * a) * 40 * e + bub(i) * e + (1 - e) * 20} r={(24 + (i % 3) * 6) * (0.55 + 0.45 * e)} fill="url(#milk)" />; })}
      </g>
    </g>
  );
};

const Cane = ({ f, flip }: { f: number; flip?: boolean }) => (
  <g transform={`scale(${flip ? -1 : 1},1) rotate(${4 + Math.sin(f / 34) * 1.3})`} filter="url(#lift)">
    {[0, 1].map((b) => <g key={b} transform={`translate(${b * -34},${b * 40}) rotate(${b * -4}) scale(${1 - b * 0.1})`}>
      {[-64, -44, -24, -6, 12, 32, 52, 72].map((a, i) => { const s = Math.sin(f / 26 + i + b) * 2.6; return <path key={a} d="M-7 0 C-24 -100 -14 -210 34 -300 C22 -200 22 -96 7 0Z" fill="url(#leaf)" transform={`translate(0,-820) rotate(${a + s})`} />; })}
      {Array.from({ length: 9 }, (_, i) => <g key={i} transform={`translate(0,${-i * 92})`}><rect x={-18} y={-91} width={36} height={91} rx={9} fill="url(#caneA)" /><rect x={-20} y={-9} width={40} height={10} rx={5} fill="#E9D3A0" /><rect x={-20} y={-2} width={40} height={4} rx={2} fill="#8C6A3A" /></g>)}
    </g>)}
  </g>
);

const Kolam = ({ f, c }: { f: number; c: string }) => {
  const p = Math.min(1, f / 38), q = Math.min(1, Math.max(0, (f - 14) / 30));
  const draw = (v: number) => ({ pathLength: 1, strokeDasharray: 1, strokeDashoffset: 1 - v });
  const art = (
    <>
      {Array.from({ length: 6 }, (_, i) => <ellipse key={i} rx={158} ry={48} transform={`rotate(${i * 30})`} {...draw(p)} />)}
      <circle r={176} {...draw(p)} /><circle r={62} {...draw(q)} />
      {Array.from({ length: 12 }, (_, i) => <path key={i} d="M0 -176 C26 -204 20 -236 0 -250 C-20 -236 -26 -204 0 -176Z" transform={`rotate(${i * 30})`} {...draw(q)} />)}
    </>
  );
  return (
    <g fill="none" strokeLinecap="round" transform={`rotate(${f * 0.12})`}>
      <g stroke={c} strokeWidth={16} opacity={0.28} filter="url(#lit)">{art}</g>
      <g stroke="#FFFFFF" strokeWidth={6}>{art}</g>
      {Array.from({ length: 12 }, (_, i) => { const s = Math.min(1, Math.max(0, (f - 16 - i * 1.6) / 6)); return <circle key={i} cx={Math.cos((i / 12) * TAU) * 118} cy={Math.sin((i / 12) * TAU) * 118} r={10 * s} fill={i % 2 ? c : '#FF5C8A'} />; })}
      <circle r={16 * q} fill={c} />
    </g>
  );
};

/** Rocket trails, a flash, then sparks that spread, fall and fade. */
const Fireworks = ({ f }: { f: number }) => (
  <g style={{ mixBlendMode: 'screen' }}>{Array.from({ length: 5 }, (_, b) => {
    const period = 62, life = f + b * 23, run = Math.floor(life / period), t = life % period;
    const id = b * 7 + run * 13, x = b % 2 ? 90 + rnd(id) * 260 : 730 + rnd(id) * 260, y = 120 + rnd(id, 2) * 210;
    const hue = [['#FFD45E', '#FF8A3D'], ['#FF6FA5', '#FFC1DA'], ['#7FE3FF', '#E8FBFF'], ['#B7FF8A', '#F4FFD9']][Math.floor(rnd(id, 3) * 4)];
    if (t < 14) { const k = t / 14, yy = 900 + (y - 900) * (1 - (1 - k) ** 2); return <g key={b} filter="url(#lit)"><path d={`M${x} ${yy + 110} L${x} ${yy}`} stroke="#FFE7A8" strokeWidth={4} opacity={1 - k * 0.5} strokeLinecap="round" /></g>; }
    const k = (t - 14) / 48, go = 1 - (1 - k) ** 3, R = 190 + rnd(id, 4) * 70;
    return (
      <g key={b}>
        {k < 0.16 && <circle cx={x} cy={y} r={150} fill="url(#glow)" opacity={1 - k / 0.16} />}
        <g filter="url(#lit)">{Array.from({ length: 34 }, (_, i) => {
          const a = (i / 34) * TAU + rnd(i, 5) * 0.2, d = R * (0.55 + 0.45 * rnd(i + id, 6));
          const at = (g: number) => [x + Math.cos(a) * d * g, y + Math.sin(a) * d * g + 95 * k * k];
          const [x1, y1] = at(go), [x0, y0] = at(Math.max(0, go - 0.13 * (1 - k)));
          return <path key={i} d={`M${x0} ${y0} L${x1} ${y1}`} stroke={hue[i % 2]} strokeWidth={5 * (1 - k) + 1.2} strokeLinecap="round" opacity={(1 - k) ** 0.8 * (k > 0.55 && (i + f) % 3 === 0 ? 0.25 : 1)} />;
        })}</g>
      </g>
    );
  })}</g>
);

/** Soft lights out of focus behind sharp, glinting stars. */
const Stars = ({ f }: { f: number }) => (
  <g>
    {Array.from({ length: 20 }, (_, i) => <circle key={`b${i}`} cx={rnd(i) * 1080 + Math.sin(f / 50 + i) * 20} cy={rnd(i, 2) * 330} r={16 + rnd(i, 3) * 38} fill={['#FFD98A', '#FFF3CF', '#FFB866'][i % 3]} opacity={0.12 + 0.12 * Math.sin(f / 16 + i * 2)} />)}
    <g filter="url(#lit)">{Array.from({ length: 18 }, (_, i) => {
      const tw = Math.max(0, Math.sin(f / 8 + i * 1.7)) ** 3, s = 0.45 + rnd(i, 4) * 0.8;
      return <g key={i} transform={`translate(${rnd(i, 5) * 1040 + 20},${30 + rnd(i, 6) * 260}) scale(${s * (0.5 + 0.7 * tw)}) rotate(${f * 0.5})`} opacity={0.45 + 0.55 * tw}><path d="M0 -44 L5 -5 L44 0 L5 5 L0 44 L-5 5 L-44 0 L-5 -5Z" fill="#FFF3C4" /><path d="M0 -18 L3 -3 L18 0 L3 3 L0 18 L-3 3 L-18 0 L-3 -3Z" fill="#fff" transform="rotate(45)" /></g>;
    })}</g>
  </g>
);

/** Festival drawings sit at the edges, where they frame the picture and cover no text. */
export const Festival = ({ name, elements, colour }: { name: string; elements: string; colour: string }) => {
  const f = useCurrentFrame();
  const { fps } = useVideoConfig();
  const set = pick(name, elements);
  const rise = (d: number) => spring({ frame: f - d, fps, config: { damping: 13, stiffness: 110 } });
  const low = (d: number) => (1 - rise(d)) * 520;
  return (
    <>
      <svg viewBox="0 0 1080 1920" width={1080} height={1920} style={{ position: 'absolute', inset: 0 }}>
        <Paints />
        {set.has('stars') && <Stars f={f} />}
        {set.has('sparks') && <Fireworks f={f} />}
        {set.has('kolam') && <><g transform="translate(70,1690)"><Kolam f={f} c={colour} /></g><g transform="translate(1010,1690)"><Kolam f={f} c={colour} /></g></>}
        {set.has('cane') && <><g transform={`translate(58,${1930 + low(0)})`}><Cane f={f} flip /></g><g transform={`translate(1022,${1930 + low(3)})`}><Cane f={f} /></g></>}
        {set.has('pot') && <g transform={`translate(540,${1890 + low(5)}) scale(1.2)`}><Pot f={f} /></g>}
        {set.has('lamp') && <><g transform={`translate(0,${1885 + low(2)})`}><Lamp f={f} x={190} /></g><g transform={`translate(0,${1885 + low(6)})`}><Lamp f={f} x={890} /></g>{!set.has('pot') && <g transform={`translate(0,${1885 + low(4)})`}><Lamp f={f} x={540} s={1.25} /></g>}</>}
        {set.has('garland') && <Petals f={f} />}
      </svg>
      {set.has('garland') && <div style={{ transform: `translateY(${(rise(0) - 1) * 320}px)` }}><Garland f={f} /></div>}
    </>
  );
};
