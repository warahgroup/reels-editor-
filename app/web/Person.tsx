import { memo } from 'react';
import type { AgentId } from '../shared/cast.ts';

interface Look {
  skin: string; robe: string; trim: string; hair: string; woman?: boolean;
  head: 'peacock' | 'tall' | 'low' | 'band' | 'turban' | 'veil' | 'flowers' | 'bun';
  beard?: 'full' | 'long' | 'point' | 'tache' | 'bigtache'; big?: boolean;
  prop?: 'flute' | 'dice' | 'bow' | 'mace' | 'scroll' | 'sun' | 'comb' | 'spear' | 'lamp' | 'sword' | 'pen' | 'mike' | 'mirror';
}
export const LOOKS: Record<AgentId, Look> = {
  brain: { skin: '#5d92c9', robe: '#f0b429', trim: '#c2371f', hair: '#1c1a2b', head: 'peacock', prop: 'flute' },
  supervisor: { skin: '#c98f5f', robe: '#2f5d3a', trim: '#c9a13b', hair: '#17130f', head: 'turban', beard: 'point', prop: 'dice' },
  voice: { skin: '#a8683f', robe: '#c22a3a', trim: '#f3c14b', hair: '#17110e', woman: true, head: 'flowers', prop: 'mike' },
  music: { skin: '#b97a4a', robe: '#2b6cb0', trim: '#f0d27a', hair: '#1b1512', head: 'tall', beard: 'tache', prop: 'bow' },
  style: { skin: '#c98d60', robe: '#d9568f', trim: '#ffe08a', hair: '#231712', woman: true, head: 'bun', prop: 'mirror' },
  footage: { skin: '#b57a4e', robe: '#e07a2b', trim: '#fff0c9', hair: '#1b1512', head: 'low', prop: 'scroll' },
  creative: { skin: '#c08552', robe: '#e2a11d', trim: '#a92c16', hair: '#1b1512', head: 'tall', beard: 'tache', prop: 'sun' },
  fixer: { skin: '#a96b3e', robe: '#8c3a1f', trim: '#e9b949', hair: '#17110e', head: 'low', beard: 'full', big: true, prop: 'mace' },
  colour: { skin: '#cf9868', robe: '#1d9a98', trim: '#ffd97d', hair: '#241812', head: 'band', prop: 'comb' },
  sound: { skin: '#a8703f', robe: '#6e1f4e', trim: '#e3b23c', hair: '#120d0b', head: 'tall', beard: 'bigtache', big: true, prop: 'mace' },
  tech: { skin: '#c18a5b', robe: '#f4ead2', trim: '#c49a2f', hair: '#2a1d15', head: 'low', beard: 'tache', prop: 'spear' },
  ad: { skin: '#c69772', robe: '#f7f5ef', trim: '#9aa5ad', hair: '#e9e9e6', head: 'low', beard: 'long' },
  trend: { skin: '#b3784b', robe: '#5b4bb5', trim: '#8fe0b0', hair: '#1a1310', woman: true, head: 'band', prop: 'sword' },
  writer: { skin: '#c39068', robe: '#efe2c8', trim: '#a5673f', hair: '#8d8781', woman: true, head: 'veil', prop: 'pen' },
};

const Prop = ({ p }: { p: Look['prop'] }) => {
  switch (p) {
    case 'flute': return <g transform="rotate(-24 78 88)"><rect x={56} y={85} width={44} height={5} rx={2.5} fill="#c98a3a" /><path d="M66 87.500h.1M74 87.500h.1M82 87.500h.1" stroke="#5a3512" strokeWidth={2.4} strokeLinecap="round" /></g>;
    case 'dice': return <g><rect x={78} y={86} width={11} height={11} rx={2.500} fill="#fffaf0" stroke="#3a2a18" /><rect x={88} y={94} width={10} height={10} rx={2.500} fill="#fffaf0" stroke="#3a2a18" /><path d="M83.500 91.500h.1M91 97h.1M95 101h.1" stroke="#b3261e" strokeWidth={2.600} strokeLinecap="round" /></g>;
    case 'bow': return <g fill="none"><path d="M84 54c18 14 18 44 0 60" stroke="#8a5a22" strokeWidth={3.600} strokeLinecap="round" /><path d="M84 54v60" stroke="#fff6dd" strokeWidth={1.200} /></g>;
    case 'mace': return <g><path d="M86 74v40" stroke="#8a6a2a" strokeWidth={5} strokeLinecap="round" /><circle cx={86} cy={66} r={12} fill="#d9a62e" /><path d="M75 66h22M86 54v24" stroke="#9c7114" strokeWidth={2} /></g>;
    case 'scroll': return <g><rect x={76} y={82} width={24} height={17} rx={2} fill="#fff3d2" stroke="#b98d4a" /><path d="M80 88h16M80 93h11" stroke="#b98d4a" strokeWidth={1.500} /></g>;
    case 'sun': return <g transform="translate(50 92)"><circle r={7} fill="#ffcf3f" />{Array.from({ length: 8 }, (_, i) => <path key={i} d="M0-9v-4" stroke="#ffcf3f" strokeWidth={2.200} strokeLinecap="round" transform={`rotate(${i * 45})`} />)}</g>;
    case 'comb': return <g><circle cx={86} cy={88} r={4.500} fill="#e4483a" /><circle cx={93} cy={95} r={4.500} fill="#f2b632" /><circle cx={83} cy={98} r={4.500} fill="#3a7bd5" /></g>;
    case 'spear': return <g><path d="M88 48v68" stroke="#8a5a22" strokeWidth={3.400} strokeLinecap="round" /><path d="M88 32l6 16h-12z" fill="#dfe4e8" stroke="#8d979f" /></g>;
    case 'sword': return <g><path d="M86 60l3 40h-6z" fill="#e6ecef" stroke="#8d979f" /><path d="M79 101h14M86 101v10" stroke="#c99a2e" strokeWidth={3.600} strokeLinecap="round" /></g>;
    case 'pen': return <path d="M78 102l14-26 5 3-15 25-5 3z" fill="#2d6f8f" />;
    case 'mike': return <g><path d="M84 86v18" stroke="#3b3b45" strokeWidth={4} strokeLinecap="round" /><circle cx={84} cy={80} r={7} fill="#c9ccd4" stroke="#3b3b45" strokeWidth={2} /></g>;
    case 'mirror': return <g><circle cx={87} cy={82} r={9} fill="#d8f1f5" stroke="#d3a02c" strokeWidth={3} /><path d="M87 92v13" stroke="#d3a02c" strokeWidth={4} strokeLinecap="round" /></g>;
    default: return null;
  }
};

const GOLD = '#e8b02f';
const Head = ({ l }: { l: Look }) => {
  switch (l.head) {
    case 'tall': return <g><path d="M27 32Q50 20 73 32L67 14 58 20 50 0 42 20 33 14Z" fill={GOLD} stroke="#a87710" strokeWidth={1.400} /><circle cx={50} cy={21} r={3.600} fill="#c2371f" /></g>;
    case 'low': return <g><path d="M27 32Q50 19 73 32L69 20 59 24 50 11 41 24 31 20Z" fill={GOLD} stroke="#a87710" strokeWidth={1.400} /><circle cx={50} cy={23} r={3} fill="#1d7a6a" /></g>;
    case 'band': return <g><path d="M26 33Q50 22 74 33L73 27Q50 16 27 27Z" fill={GOLD} stroke="#a87710" /><circle cx={50} cy={23} r={4} fill={l.trim} stroke="#a87710" /></g>;
    case 'peacock': return <g><path d="M64 20C70 2 86-2 88 2 90 8 80 20 68 26Z" fill="#1f8a5b" /><ellipse cx={81} cy={8} rx={6} ry={7} fill="#e9b72f" transform="rotate(35 81 8)" /><ellipse cx={81} cy={8} rx={3.600} ry={4.500} fill="#1c4fa0" transform="rotate(35 81 8)" /><path d="M27 32Q50 19 73 32L68 18 59 23 50 7 41 23 32 18Z" fill={GOLD} stroke="#a87710" strokeWidth={1.400} /><circle cx={50} cy={21} r={3.600} fill="#c2371f" /></g>;
    case 'turban': return <g><path d="M24 34C20 8 80 8 76 34 62 24 38 24 24 34Z" fill={l.robe} /><path d="M26 28C40 14 60 14 74 28M31 19C44 10 58 11 69 19" stroke={l.trim} strokeWidth={2.400} fill="none" /><path d="M50 24c-5-6-2-13 2-18 3 6 4 12-2 18z" fill={l.trim} /></g>;
    case 'veil': return <path d="M22 78C14 20 34 8 50 8S86 20 78 78L70 76C76 40 66 24 50 24S24 40 30 76Z" fill={l.robe} stroke={l.trim} strokeWidth={2} />;
    case 'flowers': return <g>{[30, 38, 46, 54, 62, 70].map((x, i) => <circle key={x} cx={x} cy={21 - Math.sin((i / 5) * Math.PI) * 7} r={4} fill={i % 2 ? '#fff' : '#ffb53b'} />)}</g>;
    case 'bun': return <g><circle cx={50} cy={10} r={10} fill={l.hair} /><path d="M41 15Q50 21 59 15" stroke="#ffb53b" strokeWidth={4} strokeLinecap="round" fill="none" /></g>;
  }
};

/** One character, drawn from the same small set of parts. Legs and arms are animated from office.css. */
export const Person = memo(function Person({ id, asleep }: { id: AgentId; asleep?: boolean }) {
  const l = LOOKS[id];
  const w = l.big ? 1.14 : 1;
  const dark = '#2a1a12';
  return (
    <svg className="person-svg" viewBox="0 -8 100 142" aria-hidden="true">
      <g className="legs"><rect className="leg l" x={38} y={112} width={9} height={18} rx={4} fill={l.skin} /><rect className="leg r" x={53} y={112} width={9} height={18} rx={4} fill={l.skin} /></g>
      <g className="torso">
        {l.woman && l.head !== 'veil' && <path d="M27 40C20 74 24 92 32 98H68C76 92 80 74 73 40Z" fill={l.hair} />}
        <g transform={`translate(${50 - 50 * w} 0) scale(${w} 1)`}>
          <path d={l.woman ? 'M36 72Q50 66 64 72L74 120Q50 128 26 120Z' : 'M32 72Q50 65 68 72L70 118Q50 125 30 118Z'} fill={l.robe} />
          <path d={l.woman ? 'M37 72Q58 88 74 118L66 122Q52 92 34 82Z' : 'M34 72 L62 118 L70 116 L44 70Z'} fill={l.trim} />
          <path d={l.woman ? 'M27 117Q50 125 73 117' : 'M31 104Q50 110 69 104'} stroke={l.trim} strokeWidth={3.500} fill="none" />
          <path d="M41 71Q50 80 59 71" stroke={GOLD} strokeWidth={3} fill="none" />
          <g className="arm l"><path d="M34 76Q24 88 29 101" stroke={l.skin} strokeWidth={8} strokeLinecap="round" fill="none" /><path d="M28 87l7 3" stroke={GOLD} strokeWidth={3} /></g>
          <g className="arm r"><path d="M66 76Q76 88 71 101" stroke={l.skin} strokeWidth={8} strokeLinecap="round" fill="none" /><path d="M72 87l-7 3" stroke={GOLD} strokeWidth={3} /></g>
        </g>
        <Prop p={l.prop} />
        <g className="head">
          <rect x={44} y={60} width={12} height={12} fill={l.skin} />
          {!l.woman && <path d="M24 40C20 66 28 70 32 70V34H68V70C72 70 80 66 76 40 76 14 24 14 24 40Z" fill={l.hair} />}
          <ellipse cx={50} cy={43} rx={24} ry={25} fill={l.skin} />
          {l.woman ? <path d="M26 42C24 14 76 14 74 42 68 30 58 25 50 20 42 25 32 30 26 42Z" fill={l.hair} /> : <path d="M26 38C28 18 72 18 74 38 62 28 38 28 26 38Z" fill={l.hair} />}
          <circle cx={26} cy={50} r={3} fill={GOLD} /><circle cx={74} cy={50} r={3} fill={GOLD} />
          {l.beard === 'full' && <path d="M27 48C28 76 72 76 73 48 66 58 60 55 50 56 40 55 34 58 27 48Z" fill={l.hair} />}
          {l.beard === 'long' && <path d="M27 47C26 78 42 94 50 96 58 94 74 78 73 47 66 57 60 54 50 55 40 54 34 57 27 47Z" fill={l.hair} />}
          {l.beard === 'point' && <path d="M38 58Q50 55 62 58L50 79Z" fill={l.hair} />}
          <path d="M36 35.500Q40 33 44 35.500M56 35.500Q60 33 64 35.500" stroke={l.beard === 'long' ? '#c9c9c4' : l.hair === '#e9e9e6' ? '#bbb' : dark} strokeWidth={2.200} fill="none" strokeLinecap="round" transform={id === 'supervisor' || id === 'sound' ? 'rotate(0)' : undefined} />
          {asleep
            ? <path d="M35 43Q40 47 45 43M55 43Q60 47 65 43" stroke={dark} strokeWidth={2.200} fill="none" strokeLinecap="round" />
            : <g className="eyes"><ellipse cx={40} cy={43} rx={4.600} ry={5} fill="#fff" /><ellipse cx={60} cy={43} rx={4.600} ry={5} fill="#fff" /><circle cx={40.500} cy={43.500} r={2.800} fill={dark} /><circle cx={60.500} cy={43.500} r={2.800} fill={dark} />{l.woman && <path d="M34.500 40Q40 36.500 45.500 40M54.500 40Q60 36.500 65.500 40" stroke={dark} strokeWidth={1.800} fill="none" />}</g>}
          {l.woman ? <circle cx={50} cy={34} r={2.300} fill="#b3261e" /> : <path d="M50 29v7" stroke={id === 'brain' ? '#ffd34d' : '#b3261e'} strokeWidth={2.600} strokeLinecap="round" />}
          {(l.beard === 'tache' || l.beard === 'full' || l.beard === 'point') && <path d="M40 54Q45 50 50 53 55 50 60 54 55 56 50 55 45 56 40 54Z" fill={l.beard === 'full' || l.beard === 'point' ? dark : l.hair} />}
          {l.beard === 'bigtache' && <path d="M32 50Q38 57 50 53 62 57 68 50 66 60 56 59 50 57 44 59 34 60 32 50Z" fill={l.hair} />}
          {l.beard !== 'bigtache' && <path className="mouth" d="M45 59.500Q50 63.500 55 59.500" stroke={l.beard === 'long' || l.beard === 'full' ? '#a34a3a' : '#7a2c20'} strokeWidth={2.200} fill="none" strokeLinecap="round" />}
          <Head l={l} />
        </g>
      </g>
    </svg>
  );
});
