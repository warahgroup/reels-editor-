/** The office cast. Agent ids are the contract with engine/sabha/cast.py. */
export type AgentId =
  | 'brain' | 'supervisor' | 'voice' | 'music' | 'style' | 'footage' | 'creative' | 'fixer'
  | 'colour' | 'sound' | 'tech' | 'ad' | 'trend' | 'writer';

export interface Cast { id: AgentId; name: string; tamil: string; role: string; job: string }

export const CAST: Cast[] = [
  { id: 'brain', name: 'Krishnan', tamil: 'கிருஷ்ணன்', role: 'CEO, the Brain', job: 'Makes the visual plan, talks to everyone, and answers you.' },
  { id: 'supervisor', name: 'Shakuni', tamil: 'சகுனி', role: 'Supervisor', job: 'Checks the work, sends fixes back, picks the best ideas.' },
  { id: 'voice', name: 'Draupadi', tamil: 'திரௌபதி', role: 'Voice agent', job: 'Cleans the voiceover and times every word.' },
  { id: 'music', name: 'Arjuna', tamil: 'அர்ஜுனன்', role: 'Music agent', job: 'Finds the beats and fits the song under the voice.' },
  { id: 'style', name: 'Subhadra', tamil: 'சுபத்ரை', role: 'Style Scout', job: 'Studies your sample reels and writes the style sheet.' },
  { id: 'footage', name: 'Sahadeva', tamil: 'சகாதேவன்', role: 'Footage Reader', job: 'Watches the raw footage and logs every shot.' },
  { id: 'creative', name: 'Karna', tamil: 'கர்ணன்', role: 'Creative agent', job: 'Gives every idea the reel could use.' },
  { id: 'fixer', name: 'Bhima', tamil: 'பீமன்', role: 'Footage Fixer', job: 'Steadies, brightens and reframes shots.' },
  { id: 'colour', name: 'Nakula', tamil: 'நகுலன்', role: 'Colour agent', job: 'Gives every shot the brand’s colour grade.' },
  { id: 'sound', name: 'Duryodhana', tamil: 'துரியோதனன்', role: 'Sound Design', job: 'Adds whooshes, risers and hits.' },
  { id: 'tech', name: 'Yudhishthira', tamil: 'யுதிஷ்டிரன்', role: 'Tech Checker', job: 'Checks loudness, safe areas and export quality.' },
  { id: 'ad', name: 'Bhishma', tamil: 'பீஷ்மர்', role: 'Ad Checker', job: 'Judges the reel like a customer scrolling past.' },
  { id: 'trend', name: 'Chitrangada', tamil: 'சித்திராங்கதை', role: 'Trend Scout', job: 'Updates the reels playbook every week.' },
  { id: 'writer', name: 'Kunti', tamil: 'குந்தி', role: 'Caption writer', job: 'Writes captions, hashtags and picks the cover.' },
];
export const castOf = (id?: string | null) => CAST.find((c) => c.id === id);

/** Stages in the order the engine runs them. Approval stages stop the job. */
export const STAGES: { id: string; label: string; approval?: Approval }[] = [
  { id: 'voice', label: 'Cleaning the voiceover' },
  { id: 'music', label: 'Fitting the music' },
  { id: 'audio_check', label: 'Checking voice and music' },
  { id: 'approve_audio', label: 'Your yes: voice and music', approval: 'audio' },
  { id: 'style', label: 'Studying the sample reels' },
  { id: 'footage', label: 'Reading the footage' },
  { id: 'discuss', label: 'Team discussion' },
  { id: 'ideas', label: 'Collecting ideas' },
  { id: 'approve_ideas', label: 'Your yes: idea list', approval: 'ideas' },
  { id: 'assets', label: 'Gathering images and cut-outs' },
  { id: 'plan', label: 'Making the visual plan' },
  { id: 'approve_plan', label: 'Your yes: visual plan', approval: 'plan' },
  { id: 'teaser', label: 'Making the teaser' },
  { id: 'approve_teaser', label: 'Your yes: teaser', approval: 'teaser' },
  { id: 'reels', label: 'Making the 3 reels' },
  { id: 'checks', label: 'Checking the reels' },
  { id: 'extras', label: 'Captions, covers, beat-only versions' },
];
export type Approval = 'audio' | 'ideas' | 'plan' | 'teaser';
export const APPROVAL_TITLES: Record<Approval, string> = {
  audio: 'Voice and music', ideas: 'Idea list', plan: 'Visual plan', teaser: 'Teaser',
};
