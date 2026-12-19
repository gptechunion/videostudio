import {Editorial, EditorialPlan} from './editorial';
import React from 'react';
import {AbsoluteFill, Audio, Composition, Sequence, continueRender, delayRender, registerRoot, staticFile,
  useCurrentFrame, useVideoConfig} from 'remotion';
import '@fontsource/inter-tight/700.css';
import '@fontsource/inter/400.css';
import '@fontsource/inter/500.css';
import '@fontsource/inter/600.css';
import {Stage, PopWord} from '../../style-library/namo-motion-studio/components';
import {fadeOut, progress} from '../../style-library/namo-motion-studio/motion-system';
import design from '../../style-library/namo-motion-studio/design-system.json';
import {Block, Node, SceneContext, estimate, span as widthOf} from './blocks';

type Scene = {id: string; startFrame: number; endFrame: number; title: string; blocks: Node[];
  events: Array<{frame: number; action: string}>};
type Caption = {start: number; end: number; text: string};
type Plan = {profile?:'classic'; fps: number; durationFrames: number; scenes: Scene[]; captions?: Caption[]};

// Layout reverse-engineered from the approved reference: heading on top, infographic zone, subtitles below it.
const HEAD = {top: 236, height: 200, size: 84};
const ZONE = {top: 452, height: 760};
const SUBS = {top: 1236, height: 170, size: 46};

// Fonts must be ready before the first frame is captured, otherwise frames fall back to system fonts.
const fonts = delayRender('fonts');
Promise.all(['900 120px Inter','700 80px "Inter Tight"', '400 40px Inter', '500 40px Inter', '600 40px Inter']
  .map(f => document.fonts.load(f, 'Аа1'))).then(() => continueRender(fonts), () => continueRender(fonts));

const bare = (w: string) => w.replace(/[*.,!?:;—–-]/g, '').toLowerCase();

// The heading grows with the voice, as in the reference: «Меньше клиентов.» → «Меньше клиентов. Больше выручки.»
// Words shared with the previous scene's heading stay still; added words pop when the voice reaches them (cue).
const Heading: React.FC<{scene: Scene; previous?: Scene}> = ({scene, previous}) => {
  const words = scene.title.split(/\s+/);
  const before = previous ? previous.title.split(/\s+/) : [];
  let kept = 0;
  while (kept < words.length && kept < before.length && bare(words[kept]) === bare(before[kept])) kept++;
  if (kept < before.length) kept = 0;  // a different heading replaces the old one entirely
  const still = kept === words.length;
  const grows = kept > 0;
  const plain = words.map(w => w.replace(/\*/g, ''));
  // *Marked words* (one or several in a row) take the orange accent.
  let open = false;
  const accent = words.map(w => {
    const starts = w.startsWith('*'), ends = /\*[,.!?:;]*$/.test(w) && (w.length > 1 || open);
    const on = open || starts;
    open = on && !ends;
    return on;
  });
  const longest = Math.max(...plain.map(w => w.length));
  const size = Math.min(HEAD.size, 1700 / Math.max(plain.join(' ').length / 2, longest));
  const start = (i: number) => {
    if (still || i < kept) return -10000;
    const cue = scene.events[0].frame - scene.startFrame;
    if (grows) return cue + (i - kept) * 4;
    // A new heading pops with the cut: the scene opens on a sentence that states this topic.
    if (scene.events[0].action !== 'word') return scene.startFrame === 0 ? -60 : 0;
    const event = scene.events[i] ?? scene.events[0];
    return scene.startFrame === 0 && event.frame === 0 ? -60 : event.frame - scene.startFrame;
  };
  return <div style={{position: 'absolute', left: 90, right: 90, top: HEAD.top, height: HEAD.height, display: 'flex',
    flexWrap: 'wrap', justifyContent: 'center', alignContent: 'center', columnGap: size * 0.24, rowGap: 6}}>
    {words.map((w, i) => <PopWord key={i} text={plain[i]} size={size} start={start(i)} accent={accent[i]} />)}
  </div>;
};

// Objects that do not continue into the next scene leave before the cut, as in the reference: a short fade,
// shrink and lift, so the next scene's objects enter on a clean stage instead of a hard swap.
const Leave: React.FC<React.PropsWithChildren<{node: Node; length: number}>> = ({node, length, children}) => {
  const f = useCurrentFrame();
  const {fps} = useVideoConfig();
  const span = Math.round(fps * 0.22);
  const t = node.exit ? progress(f, length - span, span) : 0;
  return <div style={{opacity: 1 - t, transform: `translateY(${-24 * t}px) scale(${1 - 0.08 * t})`}}>{children}</div>;
};

const Shot: React.FC<{scene: Scene; previous?: Scene; next?: Scene}> = ({scene, previous, next}) => {
  const {fps} = useVideoConfig();
  const f = useCurrentFrame();
  const length = scene.endFrame - scene.startFrame;
  // A heading that the next scene replaces fades with the leaving objects; a kept or growing heading stays.
  const nextWords = next ? next.title.split(/\s+/).map(bare) : [];
  const keeps = next && scene.title.split(/\s+/).map(bare).every((w, i) => nextWords[i] === w);
  const span = Math.round(fps * 0.22);
  const headFade = next && !keeps ? progress(f, length - span, span) : 0;
  const need = scene.blocks.reduce((sum, b) => sum + estimate(b), 0) + 44 * (scene.blocks.length - 1);
  // Shrink a crowded scene; enlarge a sparse one (small cards, a lone stat) up to 1.4× while it fits the width.
  const widest = Math.max(1, ...scene.blocks.map(b => widthOf(b)));
  const scale = Math.min(1.4, ZONE.height / Math.max(1, need), Math.max(1, 980 / widest));
  return <Stage background={design.colors.white}>
    <div style={{opacity: 1 - headFade}}><Heading scene={scene} previous={previous} /></div>
    <SceneContext.Provider value={{opening: scene.startFrame === 0, fps}}>
      <div style={{position: 'absolute', left: 0, right: 0, top: ZONE.top, height: ZONE.height, display: 'flex',
        alignItems: 'center', justifyContent: 'center'}}>
        <div style={{display: 'flex', flexDirection: 'column', alignItems: 'center', gap: 44, transform: `scale(${scale})`}}>
          {scene.blocks.map((b, i) => <Leave key={i} node={b} length={length}><Block node={b} /></Leave>)}
        </div>
      </div>
    </SceneContext.Provider>
  </Stage>;
};

const Subtitles: React.FC<{captions: Caption[]}> = ({captions}) => {
  const f = useCurrentFrame();
  const cap = captions.find(c => f >= c.start && f < c.end);
  if (!cap) return null;
  const opacity = Math.min(progress(f, cap.start, 4), fadeOut(f, cap.end - 4, 4));
  return <div style={{position: 'absolute', left: 90, right: 90, top: SUBS.top, height: SUBS.height, display: 'flex',
    alignItems: 'center', justifyContent: 'center', textAlign: 'center', fontFamily: 'Inter, sans-serif', fontWeight: 400,
    fontSize: SUBS.size, lineHeight: 1.3, color: design.colors.ink, opacity}}>{cap.text}</div>;
};

const Movie: React.FC<{plan: Plan|EditorialPlan}> = ({plan}) => plan.profile==='editorial'? <Editorial plan={plan}/>: <AbsoluteFill style={{background: design.colors.white}}>
  <Audio src={staticFile('voiceover.wav')} />
  {plan.scenes.map((scene, i) => <Sequence key={scene.id} from={scene.startFrame}
    durationInFrames={scene.endFrame - scene.startFrame}><Shot scene={scene} previous={plan.scenes[i - 1]} next={plan.scenes[i + 1]} /></Sequence>)}
  {plan.captions && <Subtitles captions={plan.captions} />}
</AbsoluteFill>;

function Root() {
  return <Composition id="Main" component={Movie} width={design.canvas.width} height={design.canvas.height}
    fps={design.canvas.finalFps} durationInFrames={1}
    defaultProps={{plan: {fps: 60, durationFrames: 1, scenes: []}} as {plan: Plan|EditorialPlan}}
    calculateMetadata={({props}) => ({fps: props.plan.fps, durationInFrames: props.plan.durationFrames})} />;
}
registerRoot(Root);
