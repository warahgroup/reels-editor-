import { useEffect, useLayoutEffect, useMemo, useRef, useState } from 'react';
import { CAST, APPROVAL_TITLES, type AgentId, type Approval } from '../shared/cast.ts';
import { Person } from './Person.tsx';
import './office.css';

export interface OfficeEvent { id: number; ts: number; kind: string; agent: AgentId | null; to: AgentId | 'room' | null; short: string; full?: string }
export interface OfficeData {
  job: { ref: string; title: string; status: string; stage: string; label: string; step: number; steps: number; approval: Approval | null; screen: string | null; spent_usd?: number; cap_inr?: number; demo?: boolean } | null;
  agents: { agent: AgentId; state: string; topic: string }[]; events: OfficeEvent[]; last: number;
}
interface XY { x: number; y: number }
interface Room { w: number; h: number; seats: Record<AgentId, XY>; hall: { x: number; y: number; rx: number; ry: number }; wall: number; tv: { x: number; y: number; w: number; h: number } }

const ORDER: AgentId[] = ['supervisor', 'voice', 'music', 'style', 'footage', 'creative', 'fixer', 'colour', 'sound', 'tech', 'ad', 'trend', 'writer'];
function room(tall: boolean): Room {
  const seats = {} as Record<AgentId, XY>;
  if (tall) {
    seats.brain = { x: 320, y: 344 };
    ORDER.forEach((id, i) => { seats[id] = { x: 112 + (i % 3) * 208, y: 510 + Math.floor(i / 3) * 172 }; });
    seats.writer = { x: 320, y: 510 + 4 * 172 };
    return { w: 640, h: 1730, seats, hall: { x: 320, y: 1574, rx: 270, ry: 104 }, wall: 190, tv: { x: 320, y: 22, w: 250, h: 142 } };
  }
  seats.brain = { x: 450, y: 338 };
  ORDER.forEach((id, i) => {
    const r = i < 5 ? 0 : i < 9 ? 1 : 2;
    const k = r === 0 ? i : r === 1 ? i - 5 : i - 9;
    seats[id] = { x: r === 0 ? 100 + k * 176 : 188 + k * 176, y: 494 + r * 188 };
  });
  return { w: 1320, h: 918, seats, hall: { x: 1106, y: 610, rx: 160, ry: 142 }, wall: 178, tv: { x: 450, y: 18, w: 250, h: 142 } };
}
const hallSeat = (r: Room, i: number, n: number): XY => {
  const a = -Math.PI / 2 + (i / n) * Math.PI * 2;
  return { x: r.hall.x + Math.cos(a) * r.hall.rx * 0.86, y: r.hall.y + 26 + Math.sin(a) * r.hall.ry * 0.86 };
};
const wait = (ms: number) => new Promise<void>((r) => setTimeout(r, ms));
const SPEED = 330; // office pixels per second

interface Move { at: XY; ms: number; walking: boolean; left: boolean }

/** The live office. It only plays back what the agents already wrote, so watching costs nothing. */
export function Office({ data, owner, speak, onPick, picked }: { data: OfficeData | null; owner: boolean; speak?: string; onPick?: (id: AgentId) => void; picked?: AgentId | null }) {
  const box = useRef<HTMLDivElement>(null);
  const [width, setWidth] = useState(0);
  useLayoutEffect(() => {
    const o = new ResizeObserver(([e]) => setWidth(e.contentRect.width));
    o.observe(box.current!);
    return () => o.disconnect();
  }, []);
  const tall = width > 0 && width < 720;
  const R = useMemo(() => room(tall), [tall]);
  const k = width / R.w;

  const [moves, setMoves] = useState<Partial<Record<AgentId, Move>>>({});
  const [bubble, setBubble] = useState<{ who: AgentId; text: string } | null>(null);
  const [meet, setMeet] = useState<{ topic: string; members: AgentId[] } | null>(null);
  const live = useRef({ R, moves, meet, queue: [] as OfficeEvent[], busy: false, gone: false, job: '' });
  live.current.R = R; live.current.moves = moves; live.current.meet = meet;

  const home = (id: AgentId): XY => live.current.R.seats[id];
  const walk = (id: AgentId, to: XY | null) => {
    const L = live.current;
    const from = L.moves[id]?.at ?? home(id);
    const at = to ?? home(id);
    const still = matchMedia('(prefers-reduced-motion: reduce)').matches;
    const ms = still ? 0 : Math.min(2600, (Math.hypot(at.x - from.x, at.y - from.y) / SPEED) * 1000);
    setMoves((m) => ({ ...m, [id]: { at, ms, walking: ms > 60, left: at.x < from.x } }));
    setTimeout(() => setMoves((m) => {
      if (m[id]?.at !== at) return m; // started another walk meanwhile
      const n = { ...m };
      if (to) n[id] = { ...m[id]!, walking: false }; else delete n[id];
      return n;
    }), ms);
    return ms;
  };

  // Play events one by one, so a burst of messages is still easy to follow.
  useEffect(() => {
    const L = live.current;
    L.gone = false;
    const play = async () => {
      if (L.busy) return;
      L.busy = true;
      while (L.queue.length && !L.gone) {
        const e = L.queue.shift()!;
        const quick = L.queue.length > 14 ? 0.45 : L.queue.length > 6 ? 0.7 : 1;
        if (e.kind === 'meeting_start') {
          const members = (e.full?.split(',') ?? ['supervisor', 'voice', 'music', 'style', 'footage', 'creative', 'brain']).filter((m) => m in L.R.seats) as AgentId[];
          setMeet({ topic: e.short, members });
          await wait(Math.max(...members.map((m, i) => walk(m, hallSeat(L.R, i, members.length)))) + 250);
        } else if (e.kind === 'meeting_end') {
          await wait(900 * quick);
          (L.meet?.members ?? []).forEach((m) => walk(m, null));
          setMeet(null);
          await wait(700);
        } else if (e.kind === 'say' && e.agent && e.agent in L.R.seats) {
          const inHall = L.meet?.members.includes(e.agent);
          let back = false;
          if (e.to && e.to !== 'room' && e.to !== e.agent && !inHall) {
            const t = home(e.to);
            const side = home(e.agent).x < t.x ? -62 : 62;
            await wait(walk(e.agent, { x: Math.max(50, Math.min(L.R.w - 50, t.x + side)), y: t.y + 14 }) + 80);
            back = true;
          }
          setBubble({ who: e.agent, text: e.short });
          await wait((1500 + e.short.length * 32) * quick);
          setBubble(null);
          if (back) { walk(e.agent, null); await wait(220); }
        }
      }
      L.busy = false;
    };
    if (data) {
      const ref = data.job?.ref ?? '';
      const fresh = ref !== L.job;
      if (fresh) { L.job = ref; L.queue = []; setMeet(null); setMoves({}); setBubble(null); }
      let ev = data.events.filter((e) => e.kind !== 'log');
      if (fresh) {
        // On opening, show only the last few seconds, and join a meeting already in progress.
        const cut = Date.now() - 25000;
        const start = ev.map((e) => e.kind).lastIndexOf('meeting_start');
        const open = start >= 0 && !ev.slice(start).some((e) => e.kind === 'meeting_end') && data.job?.status === 'running';
        ev = open ? ev.slice(start) : ev.filter((e) => e.ts > cut);
      }
      L.queue.push(...ev);
      void play();
    }
  }, [data]);
  useEffect(() => () => { live.current.gone = true; }, []);
  // A new room shape changes every seat, so clear walks that aim at old places.
  useEffect(() => { setMoves({}); live.current.queue = live.current.queue.slice(-3); }, [tall]);

  const job = data?.job;
  const stateOf = (id: AgentId): { state: string; topic: string } => {
    if (meet?.members.includes(id)) return { state: 'meeting', topic: '' };
    const s = data?.agents.find((a) => a.agent === id);
    if (job?.status === 'running' && s && (s.state === 'working' || s.state === 'thinking')) return { state: 'working', topic: s.topic };
    if (id === 'brain') {
      if (job?.status === 'waiting') return { state: 'waiting', topic: `Waiting for your yes: ${job.approval ? APPROVAL_TITLES[job.approval] : ''}` };
      if (job?.status === 'paused_cap') return { state: 'waiting', topic: 'Paused at the cost limit' };
      if (job?.status === 'failed') return { state: 'waiting', topic: 'Something needs a look' };
      if (job?.status === 'running') return { state: 'awake', topic: 'Watching the team' };
      if (job?.status === 'done') return { state: 'awake', topic: 'Reels are ready' };
      return { state: 'awake', topic: 'Ready for a job' };
    }
    return { state: 'sleeping', topic: '' };
  };
  const text = speak ? { who: 'brain' as AgentId, text: speak } : bubble;
  const pct = job ? Math.round((job.status === 'done' ? 1 : Math.max(0, job.step - 1) / job.steps) * 100) : 0;

  return (
    <div className="office" ref={box} style={{ height: width ? R.h * k : 500 }}>
      <div className={`stage ${tall ? 'tall' : ''}`} style={{ width: R.w, height: R.h, transform: `scale(${k})` }}>
        <Backdrop r={R} />
        <div className="tv" style={{ left: R.tv.x - R.tv.w / 2, top: R.tv.y, width: R.tv.w, height: R.tv.h }}>
          {owner && job?.screen
            ? <video key={job.screen} src={`/api/files/${job.screen}/raw`} muted loop autoPlay playsInline />
            : null}
          <div className="tv-info"><b>{job ? job.label : 'No job running'}</b>{job && job.stage !== 'fix' && <><span className="tv-bar"><i style={{ width: `${pct}%` }} /></span><span>{job.status === 'done' ? 'Finished' : `Step ${Math.max(1, job.step)} of ${job.steps}`}</span></>}</div>
        </div>
        <div className={`hall-board ${meet ? 'on' : ''}`} style={{ left: R.hall.x, top: tall ? R.hall.y - R.hall.ry - 212 : R.wall + 34 }}>
          <small>Discussion hall</small><b>{meet ? meet.topic : 'Empty now'}</b>
        </div>
        {CAST.map((c) => {
          const seat = R.seats[c.id];
          const s = stateOf(c.id);
          const m = moves[c.id];
          const at = m?.at ?? seat;
          const asleep = s.state === 'sleeping' && !m;
          return (
            <div key={c.id}>
              <button type="button" className={`person ${s.state} ${asleep ? 'asleep' : ''} ${m?.walking ? 'walking' : ''} ${m ? 'away' : ''} ${c.id === 'brain' ? 'boss' : ''} ${picked === c.id ? 'picked' : ''}`}
                style={{ left: at.x, top: at.y, zIndex: Math.round(at.y), transitionDuration: `${m?.ms ?? 0}ms` }}
                onClick={() => onPick?.(c.id)} aria-label={`${c.name}, ${c.role}. ${s.topic || (asleep ? 'Sleeping' : '')}`}>
                <span className={m?.left ? 'flip' : ''}><Person id={c.id} asleep={asleep} /></span>
                {asleep && <span className="zzz" aria-hidden="true"><i>z</i><i>z</i><i>z</i></span>}
              </button>
              <div className={`desk ${c.id === 'brain' ? 'boss' : ''} ${s.state === 'working' ? 'lit' : ''} ${asleep || m ? 'shut' : ''}`} style={{ left: seat.x, top: seat.y, zIndex: Math.round(seat.y) + 1 }}>
                <span className="laptop" /><span className="plate"><b>{c.name}</b><small lang="ta">{c.tamil}</small><em>{c.role}</em></span>
              </div>
              {s.topic && !(text?.who === c.id) && <div className={`topic ${s.state}`} style={{ left: at.x, top: at.y - (c.id === 'brain' ? 150 : 131), zIndex: 2000, transitionDuration: `${m?.ms ?? 0}ms` }}>{s.topic}</div>}
              {text?.who === c.id && <div className="bubble" role="status" style={{ left: Math.max(120, Math.min(R.w - 120, at.x)), top: at.y - (c.id === 'brain' ? 148 : 129), zIndex: 3000 }}>{text.text}</div>}
            </div>
          );
        })}
      </div>
    </div>
  );
}

function Backdrop({ r }: { r: Room }) {
  const arches = Math.round(r.w / 128);
  const step = r.w / arches;
  return (
    <svg className="backdrop" viewBox={`0 0 ${r.w} ${r.h}`} width={r.w} height={r.h} aria-hidden="true">
      <defs>
        <pattern id="tile" width="88" height="44" patternUnits="userSpaceOnUse"><rect width="88" height="44" fill="#ead9b8" /><path d="M44 0 88 22 44 44 0 22Z" fill="#e4d0a9" /></pattern>
        <linearGradient id="sky" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stopColor="#7fc4c9" /><stop offset="1" stopColor="#f7dfae" /></linearGradient>
        <radialGradient id="rug"><stop offset="0" stopColor="#b5452f" /><stop offset="1" stopColor="#8f2f22" /></radialGradient>
      </defs>
      <rect width={r.w} height={r.h} fill="url(#tile)" />
      <rect width={r.w} height={r.wall} fill="#14595c" />
      {Array.from({ length: arches }, (_, i) => {
        const x = i * step + step / 2;
        const hide = Math.abs(x - r.tv.x) < r.tv.w / 2 + 34;
        return hide ? null : (
          <g key={i} transform={`translate(${x},0)`}>
            <path d="M-38 150V78C-38 44 -14 40 0 22 14 40 38 44 38 78V150Z" fill="url(#sky)" stroke="#e8b84a" strokeWidth={4} />
            <path d="M-38 120Q-20 104 0 118T38 116V150H-38Z" fill="#5f9a6b" /><path d="M0 24V150" stroke="#e8b84a" strokeWidth={1.500} opacity={0.6} />
            <g transform="translate(0,132)"><path d="M-11 0Q0 9 11 0 8 9 0 9T-11 0Z" fill="#a3551f" /><path className="flame" d="M0-13C5-6 4-2 0-1-4-2-5-6 0-13Z" fill="#ffc83d" /></g>
          </g>
        );
      })}
      {Array.from({ length: arches + 1 }, (_, i) => Math.abs(i * step - r.tv.x) < r.tv.w / 2 - 10 ? null : <g key={i} transform={`translate(${i * step},0)`}><rect x={-7} width={14} height={r.wall} fill="#0f4649" /><rect x={-11} y={0} width={22} height={12} fill="#e8b84a" /><rect x={-11} y={r.wall - 14} width={22} height={14} fill="#e8b84a" /></g>)}
      <rect y={r.wall} width={r.w} height={9} fill="#c99a3a" /><rect y={r.wall + 9} width={r.w} height={7} fill="rgba(60,30,10,.16)" />
      <ellipse cx={r.seats.brain.x} cy={r.seats.brain.y + 14} rx={128} ry={36} fill="#0f4649" opacity={0.9} /><ellipse cx={r.seats.brain.x} cy={r.seats.brain.y + 8} rx={118} ry={31} fill="#1a6d70" stroke="#e8b84a" strokeWidth={3} />
      <g>
        <ellipse cx={r.hall.x} cy={r.hall.y} rx={r.hall.rx * 1.18} ry={r.hall.ry * 1.24} fill="url(#rug)" stroke="#e8b84a" strokeWidth={5} />
        <ellipse cx={r.hall.x} cy={r.hall.y} rx={r.hall.rx * 1.05} ry={r.hall.ry * 1.08} fill="none" stroke="#f3d489" strokeWidth={2} strokeDasharray="3 9" />
        <ellipse cx={r.hall.x} cy={r.hall.y + 10} rx={r.hall.rx * 0.5} ry={r.hall.ry * 0.42} fill="#4f2a15" /><ellipse cx={r.hall.x} cy={r.hall.y} rx={r.hall.rx * 0.5} ry={r.hall.ry * 0.42} fill="#8a5229" stroke="#6b3d1c" strokeWidth={3} />
        <g transform={`translate(${r.hall.x},${r.hall.y - 2})`}><path d="M-16 0Q0 12 16 0 12 13 0 13T-16 0Z" fill="#d9a62e" /><path className="flame" d="M0-20C8-9 6-2 0-1-6-2-8-9 0-20Z" fill="#ffd34d" /></g>
      </g>
    </svg>
  );
}
