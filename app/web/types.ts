import type { Approval } from '../shared/cast.ts';
export interface FileInfo { id: string; brand_id: string; job_id: string; kind: string; name: string; mime: string; size: number; meta: Record<string, any>; created_at: number }
export interface Kit { about?: string; colours?: string[]; logo?: string; font?: string; text_lang?: string; must_words?: string; tagline?: string; phone?: string; whatsapp?: string; location?: string; cta?: string }
export interface Style { palette: Record<string, string>; font: string; caption: string; caps: boolean; transitions: string[]; shot_seconds: number; energy: string; look: string; music: string; effects: string[]; from: string; grade: Record<string, number> }
export interface Brand { id: string; name: string; kit: Kit; style: Style | null; grade: object | null; created_at: number }
export interface BrandFull extends Brand { files: FileInfo[]; taste: { id: number; kind: string; text: string; ts: number }[]; jobs: { id: string; title: string; status: string; stage: string; created_at: number }[] }
export interface JobRow { id: string; brand_id: string; brand: string; title: string; status: string; stage: string; label: string; approval: Approval | null; spent_usd: number; cap_inr: number; demo: boolean; error: string | null; created_at: number; updated_at: number }
export interface PlanItem { id: string; kind: string; title: string; s: number; e: number; reel?: number; reason: string; said: string; preview?: string; user?: boolean }
export interface PlanShot { id: string; s: number; e: number; what: string; shot: string; effect: string; transition: string; said: string; reason: string; from: string; speed: number }
export interface Docs {
  view_audio?: { file: string; duration: number; was: number; note: string; warn: string; song: string; tempo: number; cuts: { id: string; text: string; why: string }[]; lines: { s: number; said: string; text: string }[]; round: number };
  view_ideas?: { ideas: { id: string; title: string; detail: string; ok: boolean; why: string; by?: string; pick: boolean }[]; round: number };
  plan_view?: { summary: string; note: string; items: PlanItem[]; shots: PlanShot[]; hooks: { reel: number; text: string; type: string }[]; total: number; sheet: string; round: number };
  view_teaser?: { file: string; parts: [number, number][]; round: number; note: string };
  checks?: Record<string, { tech: { name: string; ok: boolean; detail: string }[]; ad: { score: number; good: string[]; problems: { at: number; what: string; fix: string }[]; facts_right: boolean; verdict: string } | null }>;
  extras?: { posts: { caption: string; hashtags: string[] }[]; credits: { text: string; url: string }[]; ai_images: boolean; fix_note?: string };
  results?: Record<string, { views: number; enquiries: number; note: string }>;
  brief?: { message: string; offer: string }; brain_notes?: string[]; state?: { done: string[] };
}
export interface JobFull extends JobRow { docs: Docs; files: FileInfo[]; costs: { step: string; provider: string; usd: number }[]; brand: any; rate: number; input: Record<string, any>; talk: { agent: string; short: string; full: string }[] }
export interface Me { settings: Record<string, any>; keys: Record<string, boolean>; engine: boolean }
