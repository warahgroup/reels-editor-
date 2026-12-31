import { Composition, registerRoot } from 'remotion';
import { Title } from './Extras';
import { Reel, type Props } from './Reel';

const demo: Props = {
  total: 6, voice: 3.2, style: { palette: { primary: '#F2B632', accent: '#E4572E', text: '#FFFFFF', dark: '#14110F' }, font: 'modern', caps: false },
  brand: { name: 'Demo', phone: '', whatsapp: '', location: '', cta: '' }, hook: null, captions: null, overlays: [], bug: false, end: true, festival: null,
};
registerRoot(() => (
  <>
    <Composition id="Reel" component={Reel} width={1080} height={1920} fps={30} durationInFrames={180} defaultProps={demo}
      calculateMetadata={({ props }) => ({ durationInFrames: Math.max(1, Math.round(props.total * 30)) })} />
    <Composition id="Title" component={Title} width={1080} height={1000} fps={30} durationInFrames={1} defaultProps={{ text: 'WOW', font: 'poster' }} />
  </>
));
