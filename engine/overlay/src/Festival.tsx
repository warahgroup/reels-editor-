import { useCurrentFrame, useVideoConfig, spring } from 'remotion';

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

const Garland = ({ f }: { f: number }) => (
  <svg viewBox="0 0 1080 230" width={1080} height={230} style={{ position: 'absolute', top: 0, left: 0 }}>
    {Array.from({ length: 28 }, (_, i) => {
      const x = i * 40, y = 26 + Math.sin((i / 27) * Math.PI * 4 - Math.PI / 2) * 22 + 22 + Math.sin(f / 22 + i / 3) * 2;
      const c = i % 3 ? '#F59A1B' : '#F7C52B';
      return <g key={i} transform={`translate(${x},${y}) rotate(${i * 37})`}>{Array.from({ length: 8 }, (_, k) => <ellipse key={k} rx={8} ry={16} cy={-13} fill={k % 2 ? c : '#E97C0C'} transform={`rotate(${k * 45})`} />)}<circle r={8} fill="#C65A05" /></g>;
    })}
    {Array.from({ length: 9 }, (_, i) => {
      const x = 60 + i * 120, s = Math.sin(f / 26 + i) * 4;
      return <g key={i} transform={`translate(${x},70) rotate(${s})`}><path d="M0 0 C26 34 24 92 0 132 C-24 92 -26 34 0 0Z" fill="#3E8E3A" /><path d="M0 6V122" stroke="#2B6B2A" strokeWidth={3} /></g>;
    })}
  </svg>
);
const Lamp = ({ f, x, s = 1 }: { f: number; x: number; s?: number }) => (
  <g transform={`translate(${x},0) scale(${s})`}>
    <ellipse cx={0} cy={-120} rx={110} ry={130} fill="url(#glow)" opacity={0.8 + 0.15 * Math.sin(f / 4 + x)} />
    <path d={`M0 -${150 + Math.sin(f / 3 + x) * 7} C24 -112 20 -86 0 -80 C-20 -86 -24 -112 0 -${150 + Math.sin(f / 3 + x) * 7}Z`} fill="#FF9E1F" />
    <path d="M0 -126 C11 -106 10 -92 0 -86 C-10 -92 -11 -106 0 -126Z" fill="#FFF0B0" />
    <path d="M-104 -78 C-60 -92 60 -92 104 -78 C92 -22 48 0 0 0 C-48 0 -92 -22 -104 -78Z" fill="#B3541E" />
    <path d="M-104 -78 C-60 -92 60 -92 104 -78 C60 -64 -60 -64 -104 -78Z" fill="#7C3512" />
    {[-60, -30, 0, 30, 60].map((d) => <circle key={d} cx={d} cy={-38 + Math.abs(d) * -0.18} r={6} fill="#F7C52B" />)}
  </g>
);
const Pot = () => (
  <g>
    <path d="M-92 -196 C-120 -214 -60 -246 -40 -222 C-20 -252 24 -250 36 -224 C62 -246 116 -210 92 -196Z" fill="#FFFDF3" />
    <rect x={-84} y={-198} width={168} height={24} rx={10} fill="#8E3F16" />
    <path d="M-74 -176 H74 C140 -140 140 -20 62 0 H-62 C-140 -20 -140 -140 -74 -176Z" fill="#B9541D" />
    <path d="M-117 -96 Q0 -66 117 -96" stroke="#FFF3D6" strokeWidth={8} fill="none" />
    {[-78, -39, 0, 39, 78].map((x) => <path key={x} d={`M${x} ${-66 - Math.abs(x) * 0.12} l12 18 l-12 18 l-12 -18z`} fill="#F7C52B" />)}
    <path d="M-60 -186 C-120 -190 -140 -150 -130 -120 C-108 -132 -84 -150 -60 -186Z M60 -186 C120 -190 140 -150 130 -120 C108 -132 84 -150 60 -186Z" fill="#3E8E3A" />
  </g>
);
const Cane = ({ f, flip }: { f: number; flip?: boolean }) => (
  <g transform={`scale(${flip ? -1 : 1},1) rotate(${4 + Math.sin(f / 40) * 0.8})`}>
    {Array.from({ length: 9 }, (_, i) => <g key={i} transform={`translate(0,${-i * 92})`}><rect x={-17} y={-90} width={34} height={90} rx={8} fill={i % 2 ? '#7B3F74' : '#8D4C84'} /><rect x={-19} y={-8} width={38} height={9} rx={4} fill="#D9C08A" /></g>)}
    {[-46, -20, 8, 34, 58].map((a) => <path key={a} d="M0 0 C16 -90 12 -190 -6 -270 C-24 -190 -18 -90 0 0Z" fill={a % 4 ? '#4E9A3F' : '#3B8133'} transform={`translate(0,-820) rotate(${a})`} />)}
  </g>
);
const Kolam = ({ f, c }: { f: number; c: string }) => {
  const p = Math.min(1, f / 40);
  return (
    <g fill="none" stroke={c} strokeWidth={7} strokeLinecap="round">
      {[0, 45, 90, 135].map((r) => <ellipse key={r} rx={150} ry={56} transform={`rotate(${r})`} pathLength={1} strokeDasharray={1} strokeDashoffset={1 - p} />)}
      <circle r={168} pathLength={1} strokeDasharray={1} strokeDashoffset={1 - p} />
      {Array.from({ length: 8 }, (_, i) => <circle key={i} cx={Math.cos((i * Math.PI) / 4) * 104} cy={Math.sin((i * Math.PI) / 4) * 104} r={8} fill={c} stroke="none" opacity={p} />)}
      <circle r={12} fill={c} stroke="none" opacity={p} />
    </g>
  );
};

/** Festival drawings sit at the edges, where they frame the picture and cover no text. */
export const Festival = ({ name, elements, colour }: { name: string; elements: string; colour: string }) => {
  const f = useCurrentFrame();
  const { fps } = useVideoConfig();
  const set = pick(name, elements);
  const rise = spring({ frame: f, fps, config: { damping: 15 } });
  const low = (1 - rise) * 500;
  return (
    <>
      {set.has('garland') && <div style={{ transform: `translateY(${(rise - 1) * 260}px)` }}><Garland f={f} /></div>}
      <svg viewBox="0 0 1080 1920" width={1080} height={1920} style={{ position: 'absolute', inset: 0 }}>
        <defs><radialGradient id="glow"><stop offset="0" stopColor="#FFC94A" stopOpacity={0.75} /><stop offset="1" stopColor="#FFC94A" stopOpacity={0} /></radialGradient></defs>
        {set.has('kolam') && <><g transform="translate(60,1700)"><Kolam f={f} c={colour} /></g><g transform="translate(1020,1700)"><Kolam f={f} c={colour} /></g></>}
        {set.has('stars') && Array.from({ length: 16 }, (_, i) => <path key={i} transform={`translate(${(i * 271) % 1080},${40 + ((i * 97) % 200)}) scale(${0.7 + 0.35 * Math.sin(f / 9 + i * 2)})`} d="M0 -26 L6 -6 L26 0 L6 6 L0 26 L-6 6 L-26 0 L-6 -6Z" fill="#FFE9A8" />)}
        {set.has('sparks') && Array.from({ length: 34 }, (_, i) => { const t = ((f + i * 11) % 60) / 60; const a = i * 2.4; const cx = i % 2 ? 160 : 920; return <circle key={i} cx={cx + Math.cos(a) * 230 * t} cy={150 + Math.sin(a) * 170 * t + 90 * t * t} r={7 * (1 - t)} fill={i % 3 ? '#FFD45E' : '#FF8A3D'} />; })}
        <g transform={`translate(0,${low})`}>
          {set.has('cane') && <><g transform="translate(52,1930)"><Cane f={f} flip /></g><g transform="translate(1028,1930)"><Cane f={f} /></g></>}
          {set.has('pot') && <g transform="translate(540,1890) scale(1.15)"><Pot /></g>}
          {set.has('lamp') && <g transform="translate(0,1880)"><Lamp f={f} x={190} /><Lamp f={f} x={890} />{!set.has('pot') && <Lamp f={f} x={540} s={1.25} />}</g>}
        </g>
      </svg>
    </>
  );
};
