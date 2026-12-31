import { AbsoluteFill, Easing, Img, interpolate, useCurrentFrame } from 'remotion';
import type { CSSProperties } from 'react';
import { fontOf, layout, PLAIN, widthOf } from './fonts';
import { face, mixHex, on, outExpo, type Props, ramp, sp } from './shared';

const ICON: Record<string, string> = {
  phone: 'M6.6 10.8a15 15 0 0 0 6.6 6.6l2.2-2.2a1 1 0 0 1 1-.25 11.4 11.4 0 0 0 3.6.57 1 1 0 0 1 1 1V20a1 1 0 0 1-1 1A17 17 0 0 1 3 4a1 1 0 0 1 1-1h3.5a1 1 0 0 1 1 1c0 1.25.2 2.45.57 3.57a1 1 0 0 1-.25 1z',
  chat: 'M12 3a9 9 0 0 0-7.7 13.6L3 21l4.5-1.2A9 9 0 1 0 12 3zm-3.4 5h1.7l.8 2-.9 1.1a7 7 0 0 0 2.8 2.7l1.2-1 2 .9v1.6c-3.8 1.6-9.2-3.6-7.6-7.3z',
  pin: 'M12 2a7 7 0 0 0-7 7c0 5.2 7 13 7 13s7-7.8 7-13a7 7 0 0 0-7-7zm0 9.5A2.5 2.5 0 1 1 12 6.500a2.5 2.5 0 0 1 0 5z',
};

/** The last seconds: who, what to do, how to reach them. Four layouts, one per kind of brand. */
export function EndCard({ p }: { p: Props }) {
  const frame = useCurrentFrame();
  const f = fontOf(p.style.font);
  const { primary, accent, dark } = p.style.palette;
  const b = p.brand;
  const kind = p.endDesign ?? 'classic';
  const at = (d: number) => sp(frame - d, 'snap');
  const cta = b.cta || (b.whatsapp && !b.phone ? 'WhatsApp us today' : b.phone ? 'Call now' : 'Message us today');
  const one = b.phone && b.whatsapp && b.phone.replace(/\D/g, '') === b.whatsapp.replace(/\D/g, '');
  const rows = [b.phone && ['phone', b.phone, one ? 'Call or WhatsApp' : ''], b.whatsapp && !one && ['chat', b.whatsapp, 'WhatsApp'], b.location && ['pin', b.location, '']].filter(Boolean) as [string, string, string][];
  const fit = (s: string, max: number, start: number, lines = 1, min = 40) => layout(s.split(/\s+/), f, max, start, lines, min).size;
  const lock: CSSProperties = { position: 'absolute', left: 65, right: 65, top: 270, height: 978, display: 'flex', flexDirection: 'column', alignItems: 'center', justifyContent: 'center' };
  const beat = 1 + 0.025 * Math.max(0, Math.sin(Math.max(0, frame - 26) / 4.6));

  const Logo = ({ h, d = 2 }: { h: number; d?: number }) => b.logo ? <Img src={b.logo} style={{ maxHeight: h, maxWidth: 420, objectFit: 'contain', background: '#fff', borderRadius: h * 0.15, padding: h * 0.1, boxShadow: '0 18px 44px rgba(0,0,0,.35)', transform: `perspective(900px) rotateY(${(1 - at(d)) * 90}deg) scale(${0.6 + 0.4 * at(d)})` }} /> : null;
  const Name = ({ size, colour, d = 5 }: { size: number; colour: string; d?: number }) => (
    <div style={{ ...face(f), fontSize: fit(b.name, 900, size, 2, 56), color: colour, textAlign: 'center' }}>
      {b.name.split(/\s+/).map((w, i, a) => { const q = outExpo((frame - d - i * 2.5) / 10); return <span key={i} style={{ display: 'inline-block', marginRight: i < a.length - 1 ? '0.26em' : 0, clipPath: 'inset(-10% -20% -8% -20%)' }}><span style={{ display: 'inline-block', transform: `translateY(${(1 - q) * 120}%) rotate(${(1 - q) * 6}deg)`, transformOrigin: '0 100%' }}>{w}</span></span>; })}
    </div>
  );
  const Button = ({ bg, size = 80, d = 10 }: { bg: string; size?: number; d?: number }) => (
    <div style={{ ...face(f), position: 'relative', overflow: 'hidden', fontSize: fit(cta, 760, size), background: bg, color: on(bg, dark), padding: '20px 58px', borderRadius: 28, boxShadow: `0 18px 44px rgba(0,0,0,.35), inset 0 2px 0 rgba(255,255,255,.45)`, transform: `scale(${at(d) * beat})`, whiteSpace: 'nowrap' }}>
      {cta}
      <span style={{ position: 'absolute', top: -60, bottom: -60, width: 90, left: -160 + ramp(frame, d + 12, d + 32) * 1200, background: 'linear-gradient(90deg, transparent, rgba(255,255,255,.6), transparent)', transform: 'rotate(20deg)' }} />
    </div>
  );
  const Contacts = ({ colour, chip, d = 14, big = 58 }: { colour: string; chip: string; d?: number; big?: number }) => (
    <div style={{ display: 'flex', flexDirection: 'column', gap: 20, alignItems: 'flex-start' }}>
      {rows.map(([k, v, note], i) => { const q = at(d + i * 4); return (
        <div key={k} style={{ display: 'flex', alignItems: 'center', gap: 22, opacity: Math.min(1, q * 1.5), transform: `translateX(${(1 - q) * -80}px)` }}>
          <svg viewBox="0 0 24 24" width={76} height={76} style={{ background: chip, borderRadius: 22, padding: 15, flexShrink: 0, transform: k === 'phone' ? `rotate(${Math.sin(frame * 1.5) * 9 * (frame % 34 > 24 ? 1 : 0)}deg)` : undefined }}><path d={ICON[k]} fill={on(chip, dark)} /></svg>
          <span style={{ fontFamily: PLAIN, fontWeight: 700, fontSize: Math.min(big, 740 / (widthOf(v, 100, PLAIN, 700) / 100 + 0.05)), lineHeight: 1.2, color: colour, whiteSpace: 'nowrap' }}>{v}{note && <span style={{ display: 'block', fontSize: 34, fontWeight: 600, opacity: 0.85 }}>{note}</span>}</span>
        </div>); })}
    </div>
  );

  if (kind === 'split') {
    const up = outExpo(frame / 14);
    const ink = on(primary, dark);
    return <AbsoluteFill style={{ opacity: Math.min(1, frame / 3) }}>
      <AbsoluteFill style={{ background: `${dark}73` }} />
      <div style={{ position: 'absolute', left: 0, right: 0, top: 640, bottom: 0, transform: `translateY(${(1 - up) * 1300}px)` }}>
        <div style={{ position: 'absolute', inset: '-46px -80px 0', background: accent, transform: 'rotate(-3.5deg)', transformOrigin: '0 0' }} />
        <div style={{ position: 'absolute', inset: '0 -80px -100px', background: `linear-gradient(180deg, ${primary}, ${mixHex(primary, '#000000', 0.18)})`, transform: 'rotate(-3.5deg)', transformOrigin: '0 0' }} />
      </div>
      <div style={{ ...lock, height: 350, top: 280, gap: 22 }}><Logo h={170} /><Name size={132} colour="#FFFFFF" /></div>
      <div style={{ ...lock, top: 700, height: 560, gap: 40 }}><Button bg={dark} d={9} /><Contacts colour={ink} chip={dark} d={13} /></div>
    </AbsoluteFill>;
  }
  if (kind === 'bold') {
    const ws = cta.toUpperCase().split(/\s+/);
    const lines = ws.length > 2 ? [ws.slice(0, Math.ceil(ws.length / 2)).join(' '), ws.slice(Math.ceil(ws.length / 2)).join(' ')] : ws;
    const ink = on(primary, dark);
    const R = outExpo(frame / 13);
    return <AbsoluteFill>
      <AbsoluteFill style={{ background: accent, clipPath: `circle(${R * 130}% at 50% 40%)` }} />
      <AbsoluteFill style={{ background: primary, clipPath: `circle(${outExpo((frame - 3) / 13) * 130}% at 50% 40%)` }}>
        <svg viewBox="-540 -760 1080 1920" style={{ position: 'absolute', inset: 0 }}>{Array.from({ length: 18 }, (_, i) => <path key={i} d="M0 0 L-110 -1900 L110 -1900Z" fill={mixHex(primary, '#ffffff', 0.4)} opacity={0.32} transform={`rotate(${i * 20 + frame * 0.35})`} />)}</svg>
      </AbsoluteFill>
      <div style={{ ...lock, gap: 30 }}>
        <Logo h={150} d={4} />
        {!b.logo && <Name size={76} colour={ink} d={6} />}
        <div style={{ transform: `rotate(-4deg) scale(${beat})` }}>{lines.map((l, i) => { const q = sp(frame - 7 - i * 4, 'slam'); return <div key={i} style={{ ...face(f), textAlign: 'center', whiteSpace: 'nowrap', color: ink, fontSize: Math.min(270, 900 / (widthOf(l, 100, f.family, f.weight, f.stretch) / 100 + 0.05)), lineHeight: f.line * 0.86, transform: `scale(${2.2 - 1.2 * q})`, opacity: Math.min(1, q * 3), filter: q < 0.85 ? `blur(${(1 - q) * 14}px)` : undefined }}>{l}</div>; })}</div>
        <div style={{ background: dark, borderRadius: 40, padding: '30px 44px', transform: `translateY(${(1 - at(15)) * 200}px)`, opacity: at(15), boxShadow: '0 24px 60px rgba(0,0,0,.35)' }}><Contacts colour="#FFFFFF" chip={primary} d={17} big={52} /></div>
      </div>
    </AbsoluteFill>;
  }
  if (kind === 'ticket') {
    const e = sp(frame, 'soft');
    return <AbsoluteFill style={{ opacity: Math.min(1, frame / 3) }}>
      <AbsoluteFill style={{ background: `${dark}99` }} />
      <div style={{ ...lock }}><div style={{ width: 860, filter: 'drop-shadow(0 40px 60px rgba(0,0,0,.5))', transform: `perspective(1600px) translateY(${(1 - e) * 900}px) rotateX(${(1 - e) * -35}deg) rotate(${-2 + (1 - e) * 8 + Math.sin(frame / 22) * 0.5}deg)` }}>
        <div style={{ background: '#FFFDF7', color: dark, borderRadius: '44px 44px 0 0', padding: '48px 40px 44px', display: 'flex', flexDirection: 'column', alignItems: 'center', gap: 24, WebkitMaskImage: 'radial-gradient(circle 34px at 0 100%, transparent 98%, #000), radial-gradient(circle 34px at 100% 100%, transparent 98%, #000)', WebkitMaskSize: '51% 100%', WebkitMaskPosition: '0 0, 100% 0', WebkitMaskRepeat: 'no-repeat' } as CSSProperties}>
          <Logo h={170} d={6} /><Name size={118} colour={dark} d={7} />
        </div>
        <div style={{ background: primary, borderRadius: '0 0 44px 44px', padding: '50px 40px 48px', display: 'flex', flexDirection: 'column', alignItems: 'center', gap: 34, position: 'relative', WebkitMaskImage: 'radial-gradient(circle 34px at 0 0, transparent 98%, #000), radial-gradient(circle 34px at 100% 0, transparent 98%, #000)', WebkitMaskSize: '51% 100%', WebkitMaskPosition: '0 0, 100% 0', WebkitMaskRepeat: 'no-repeat' } as CSSProperties}>
          <div style={{ position: 'absolute', top: -3, left: 56, right: 56, borderTop: `6px dotted ${on(primary, dark)}66` }} />
          <Button bg={dark} size={72} d={12} /><Contacts colour={on(primary, dark)} chip={dark} d={16} big={52} />
        </div>
      </div></div>
    </AbsoluteFill>;
  }
  const wipe = interpolate(frame, [0, 11], [0, 1], { extrapolateRight: 'clamp', easing: Easing.out(Easing.cubic) });
  return (
    <AbsoluteFill>
      <AbsoluteFill style={{ background: primary, clipPath: `circle(${ramp(wipe, 0, 1) * 130}% at 50% 40%)`, opacity: ramp(frame, 9, 16, 1, 0) }} />
      <AbsoluteFill style={{ clipPath: `circle(${outExpo((frame - 2) / 12) * 125}% at 50% 40%)` }}>
        <AbsoluteFill style={{ background: `radial-gradient(circle at 50% 36%, ${dark}B8, ${dark}F2)` }} />
        <div style={{ ...lock, gap: 36 }}><Logo h={220} /><Name size={132} colour="#FFFFFF" /><Button bg={primary} /><Contacts colour="#FFFFFF" chip={accent} /></div>
      </AbsoluteFill>
    </AbsoluteFill>
  );
}
