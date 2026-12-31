import { AbsoluteFill, Img, Sequence, useCurrentFrame } from 'remotion';
import { Captions } from './Captions';
import { EndCard } from './EndCard';
import { Extra } from './Extras';
import { Festival } from './Festival';
import { PLAIN } from './fonts';
import { Hook } from './Hook';
import { F, outExpo, type Props, ramp } from './shared';

export type { Props } from './shared';

/** Name and logo for the first three seconds: a light runs across, the name opens out from the logo. */
function Bug({ p }: { p: Props }) {
  const f = useCurrentFrame();
  const open = outExpo((f - 3) / 12) * ramp(f, 76, 86, 1, 0);
  const pop = outExpo(f / 9) * ramp(f, 82, 90, 1, 0);
  const { primary, dark } = p.style.palette;
  return (
    <div style={{ position: 'absolute', top: 280, left: 65, display: 'flex', alignItems: 'center', height: 78 }}>
      {p.brand.logo
        ? <Img src={p.brand.logo} style={{ height: 62, maxWidth: 150, objectFit: 'contain', background: '#fff', borderRadius: 18, padding: 8, transform: `scale(${pop}) rotate(${(1 - pop) * -90}deg)`, zIndex: 1, boxShadow: '0 8px 22px rgba(0,0,0,.35)' }} />
        : <div style={{ width: 10, height: 62 * pop, background: primary, borderRadius: 5, zIndex: 1 }} />}
      <div style={{ overflow: 'hidden', clipPath: `inset(0 ${100 - open * 100}% 0 0)`, marginLeft: -4, position: 'relative' }}>
        <div style={{ fontFamily: PLAIN, fontWeight: 700, fontSize: 35, lineHeight: '58px', color: '#fff', padding: '0 26px 0 22px', background: `linear-gradient(90deg, ${dark}CC, ${dark}66)`, borderRadius: '0 18px 18px 0', whiteSpace: 'nowrap', transform: `translateX(${(1 - open) * -40}px)` }}>{p.brand.name}</div>
        <div style={{ position: 'absolute', top: -20, bottom: -20, width: 46, left: -80 + ramp(f, 14, 36) * 700, background: 'linear-gradient(90deg, transparent, rgba(255,255,255,.55), transparent)', transform: 'rotate(18deg)' }} />
      </div>
    </div>
  );
}

export const Reel = (p: Props) => {
  const under = (t: string) => t === 'kinetic' || t === 'ribbon';
  const row = (o: Props['overlays'][number], i: number) => <Sequence key={i} from={F(o.s)} durationInFrames={Math.max(1, F(o.e - o.s))}><Extra p={p} o={o} /></Sequence>;
  return (
    <AbsoluteFill>
      {p.festival && <Sequence durationInFrames={Math.max(F(p.hook?.e ?? 3), 75)}><Festival {...p.festival} colour={p.style.palette.primary} /></Sequence>}
      {p.overlays.map((o, i) => (under(o.type) ? row(o, i) : null))}
      {p.captions && <Sequence durationInFrames={Math.max(1, F(p.voice + 0.1))}><Captions p={p} /></Sequence>}
      {p.overlays.map((o, i) => (under(o.type) ? null : row(o, i)))}
      {p.bug && <Sequence from={4} durationInFrames={92}><Bug p={p} /></Sequence>}
      {p.hook && <Sequence durationInFrames={F(p.hook.e)}><Hook p={p} /></Sequence>}
      {p.end && <Sequence from={F(p.voice)}><EndCard p={p} />{p.festival && <Festival {...p.festival} colour={p.style.palette.primary} />}</Sequence>}
    </AbsoluteFill>
  );
};
