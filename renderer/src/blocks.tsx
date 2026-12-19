import React from 'react';
import {useCurrentFrame, useVideoConfig} from 'remotion';
import {pop, progress} from '../../style-library/namo-motion-studio/motion-system';
import design from '../../style-library/namo-motion-studio/design-system.json';
import {Icon} from './icons';

/* eslint-disable @typescript-eslint/no-explicit-any */
export type Node = {[key: string]: any};
const C = design.colors;
// Derived neutral for secondary labels and unknown values; the palette tokens stay unchanged.
export const MUTED = '#A6A6A6';
export const tone = (color?: string, fallback = C.ink) =>
  color === 'orange' ? C.orange : color === 'muted' ? MUTED : color === 'ink' ? C.ink : fallback;
const NUM = 'Inter Tight, sans-serif';
const GREEN = '#2FB45A';
const TINT = '#FCE6D1';
const LitContext = React.createContext(0);
// Keep short word cues visible even in 24 fps drafts.
const useLit = (node: Node) => {
  const f = useCurrentFrame();
  const {fps} = useVideoConfig();
  const outer = React.useContext(LitContext);
  const own = ((node.lit ?? []) as number[][]).reduce((m, [s, e]) => {
    const fade = Math.max(1, Math.min(Math.round(fps * 0.13), Math.floor((e - s) / 3)));
    return Math.max(m, Math.min(progress(f, s, fade), 1 - progress(f, e - fade, fade)));
  }, 0);
  return Math.max(outer, own);
};
const BODY = 'Inter, sans-serif';

// Scene-relative entry frame; the opening scene shows its frame-0 objects from the first frame (visual hook).
export const SceneContext = React.createContext({opening: false, fps: 60});
const useStart = (node: Node) => {
  const {opening} = React.useContext(SceneContext);
  if (node.persist) return -10000;
  return opening && node.frame === 0 ? -60 : node.frame ?? 0;
};
const Enter: React.FC<React.PropsWithChildren<{node: Node; style?: React.CSSProperties}>> = ({node, style, children}) => {
  const f = useCurrentFrame();
  const {fps} = useVideoConfig();
  return <div style={{...style, ...pop(f, useStart(node), fps)}}>{children}</div>;
};

// Digits of the final value decide the precision, so a counter never flashes fractions on its way to an integer.
const format = (v: number, decimals: number) => {
  const [int, frac] = Math.abs(v).toFixed(decimals).split('.');
  return (v < 0 && Number(Math.abs(v).toFixed(decimals)) !== 0 ? '−' : '') +
    int.replace(/\B(?=(\d{3})+(?!\d))/g, ' ') + (frac ? ',' + frac : '');
};
const places = (v: number) => (String(v).split('.')[1] ?? '').length;
// Count from the previous scene's value (or 0) to the new one, starting at the node's cue.
const useCount = (node: Node) => {
  const f = useCurrentFrame();
  const {fps} = useVideoConfig();
  const {opening} = React.useContext(SceneContext);
  if (typeof node.value !== 'number') return String(node.value ?? '');
  const from = typeof node.from === 'number' ? node.from : node.persist ? node.value : 0;
  const start = opening && node.frame === 0 && !node.persist ? -60 : node.frame ?? 0;
  const t = node.exact ? (f >= start ? 1 : 0) : progress(f, start, Math.round(fps * 0.7));
  // Money with cents reads as $3,50, not $3,5.
  const money = /[$€₽£]/.test(`${node.prefix ?? ''}${node.suffix ?? ''}`) && places(node.value) > 0;
  return format(from + (node.value - from) * t, node.decimals ?? (money ? 2 : Math.min(2, places(node.value))));
};
const Value: React.FC<{node: Node; size: number; color: string}> = ({node, size, color}) =>
  <span style={{fontFamily: NUM, fontWeight: 700, fontSize: size, letterSpacing: '-0.04em', lineHeight: 1, color,
    whiteSpace: 'nowrap', fontVariantNumeric: 'tabular-nums'}}>
    {node.prefix ?? ''}{useCount(node)}{node.suffix ? <span style={{fontSize: size * 0.62}}>{' ' + node.suffix}</span> : null}
  </span>;

const SIZES = {l: [168, 40], m: [120, 34], s: [76, 28]} as const;
// Width available to a block: rows and cards narrow it for the numbers inside them.
const Room = React.createContext(880);
const mix = (a: string, b: string, t: number) => {
  if (t <= 0) return a;
  const p = (c: string) => [1, 3, 5].map(i => parseInt(c.slice(i, i + 2), 16));
  const [x, y] = [p(a), p(b)];
  return `rgb(${x.map((v, i) => Math.round(v + (y[i] - v) * t)).join(',')})`;
};
const Stat: React.FC<{node: Node; compact?: boolean}> = ({node, compact}) => {
  const room = React.useContext(Room);
  const lit = useLit(node);
  const [base, l] = SIZES[(compact ? 's' : node.size ?? 'l') as 'l' | 'm' | 's'];
  // Long numbers shrink to their column instead of spilling over neighbours and card borders.
  const chars = `${node.prefix ?? ''}${typeof node.value === 'number' ? node.value.toFixed(places(node.value) ? 2 : 0) : node.value ?? ''}${node.suffix ?? ''}`.length;
  const v = Math.min(base, Math.floor(Math.min(room, compact ? 230 : 880) / (Math.max(chars, 1) * 0.62)));
  const unknown = typeof node.value === 'string' && /^\?+$/.test(node.value);
  const leadingLabel = /(?:^|\s)(?:от|до|за)$/i.test(node.label ?? '');
  return <Enter node={node} style={{display: 'flex', flexDirection: 'column', alignItems: 'center', gap: 8}}>
    {node.caption && <span style={{fontFamily: BODY, fontWeight: 500, fontSize: l, color: C.ink}}>{node.caption}</span>}
    {leadingLabel &&
      <span style={{fontFamily: BODY, fontSize: l, color: C.ink}}>{node.label}</span>}
    <Value node={node} size={v} color={mix(unknown ? '#D0D0D0' : tone(node.color), C.orange, lit)} />
    {node.label && !leadingLabel && <span style={{fontFamily: BODY, fontSize: l, color: unknown ? MUTED : C.ink, marginTop: -4}}>{node.label}</span>}
  </Enter>;
};

const Text: React.FC<{node: Node; compact?: boolean}> = ({node, compact}) =>
  <Enter node={node} style={{fontFamily: BODY, fontWeight: 500, fontSize: compact ? 26 : 42, lineHeight: 1.25,
    color: tone(node.color), textAlign: 'center', maxWidth: 860}}>{node.text}</Enter>;

const Dots: React.FC<{node: Node; compact?: boolean}> = ({node, compact}) => {
  const f = useCurrentFrame();
  const {fps} = useVideoConfig();
  const start = useStart({...node, persist: false});
  const n = node.count as number;
  const cols = node.columns ?? Math.max(1, Math.ceil(Math.sqrt(n * 1.1)));
  const rows = Math.ceil(n / cols);
  const step = Math.min(compact ? 18 : 34, (compact ? 300 : 560) / cols, (compact ? 200 : 380) / rows);
  const shown = node.persist ? (node.fromCount ?? n) : 0;
  const color = tone(node.color);
  const spread = Math.round(fps * 0.6);
  return <div style={{display: 'flex', flexDirection: 'column', alignItems: 'center', gap: 10}}>
    <svg width={cols * step} height={rows * step}>
      {Array.from({length: n}, (_, i) => {
        const appear = i < shown ? 1 : progress(f, start + Math.round(((i - shown) / Math.max(1, n - shown)) * spread), 5);
        const accent = node.accent && i >= n - node.accent;
        return <circle key={i} cx={(i % cols + 0.5) * step} cy={(Math.floor(i / cols) + 0.5) * step}
          r={step * 0.36 * appear} fill={accent ? C.orange : color} />;
      })}
    </svg>
    {node.label && <Enter node={node}><span style={{fontFamily: BODY, fontSize: compact ? 24 : 34, color: C.ink}}>{node.label}</span></Enter>}
  </div>;
};

const Meter: React.FC<{node: Node; compact?: boolean}> = ({node, compact}) => {
  const f = useCurrentFrame();
  const {fps} = useVideoConfig();
  const start = node.frame ?? 0;
  const max = node.max ?? node.value;
  const from = typeof node.from === 'number' ? node.from : 0;
  const t = node.persist && node.from === undefined ? 1 : progress(f, start, Math.round(fps * 0.7));
  const share = Math.max(0, Math.min(1, (from + (node.value - from) * t) / max));
  const width = compact ? 330 : 640;
  const color = mix(tone(node.color), C.orange, useLit(node));
  return <Enter node={node} style={{width, display: 'flex', flexDirection: 'column', gap: 8}}>
    <div style={{display: 'flex', justifyContent: 'space-between', alignItems: 'baseline'}}>
      <Value node={node} size={compact ? 40 : 64} color={color} />
      {node.label && <span style={{fontFamily: BODY, fontSize: compact ? 22 : 32, color: C.ink}}>{node.label}</span>}
    </div>
    <div style={{height: compact ? 12 : 18, borderRadius: 9, background: C.soft, overflow: 'hidden'}}>
      <div style={{height: '100%', width: `${share * 100}%`, background: color, borderRadius: 9}} />
    </div>
    {node.caption && <span style={{fontFamily: BODY, fontSize: compact ? 20 : 28, color: MUTED, textAlign: 'center'}}>{node.caption}</span>}
  </Enter>;
};

const Tile: React.FC<{item: Node; w: number}> = ({item, w}) => {
  const lit = useLit(item);
  const base = item.active ? tone(item.color) : C.soft;
  return <Enter node={item} style={{width: w, height: w * 0.9, borderRadius: 30,
    background: mix(item.active ? C.white : C.soft, TINT, lit), border: `3px solid ${mix(base.startsWith('#') ? base : C.soft, C.orange, lit)}`,
    display: 'flex', flexDirection: 'column', alignItems: 'center', justifyContent: 'center', gap: 20}}>
    <Icon name={item.icon} size={w * 0.42} color={mix(tone(item.color), C.orange, lit)} />
    <span style={{fontFamily: BODY, fontWeight: 600, fontSize: 34, color: C.ink}}>{item.label}</span>
  </Enter>;
};
const Tiles: React.FC<{node: Node}> = ({node}) => {
  const items: Node[] = node.items;
  const w = items.length === 3 ? 270 : 330;
  return <div style={{display: 'flex', flexDirection: 'column', alignItems: 'center', gap: 22}}>
    <div style={{display: 'flex', gap: 30}}>
      {items.map((item, i) => <Tile key={i} item={item} w={w} />)}
    </div>
    {node.caption && <Enter node={{...node, frame: Math.max(...items.map(i => i.frame ?? 0), node.frame ?? 0)}}
      style={{display: 'flex', flexDirection: 'column', alignItems: 'center', gap: 14}}>
      <svg width={items.length * (w + 30) - 30 - w * 0.6} height={26}><path
        d={`M2 2v12h${items.length * (w + 30) - 34 - w * 0.6}V2M${(items.length * (w + 30) - 30 - w * 0.6) / 2} 14v10`}
        fill="none" stroke={C.border} strokeWidth={3} /></svg>
      <span style={{fontFamily: BODY, fontSize: 36, color: C.ink}}>{node.caption}</span>
    </Enter>}
  </div>;
};

const Card: React.FC<{item: Node; width: number}> = ({item, width}) => {
  const f = useCurrentFrame();
  const {fps} = useVideoConfig();
  const accent = tone(item.color);
  // A card that becomes the answer lights up at its cue instead of switching between frames.
  const was = item.persist && item.fromActive !== undefined ? !!item.fromActive : !!item.active;
  const t = was === !!item.active ? 1 : progress(f, item.frame ?? 0, Math.round(fps * 0.4));
  const lit = useLit(item);
  const on = Math.max(item.active ? t : 1 - t, lit);
  return <LitContext.Provider value={lit}><Enter node={item} style={{width, borderRadius: 26, padding: '22px 24px 28px', background: C.white,
    border: `3px solid ${mix(C.border, accent.startsWith('#') ? accent : C.orange, on)}`, display: 'flex', flexDirection: 'column', gap: 18}}>
    {(item.title || item.icon) && <div style={{display: 'flex', flexDirection: 'column', alignItems: 'center',
      justifyContent: 'center', textAlign: 'center', gap: 8, paddingBottom: 14, borderBottom: '2px solid ' + C.border}}>
      {item.icon && <Icon name={item.icon} size={40} color={accent} weight={5} />}
      {item.title && <span style={{fontFamily: BODY, fontWeight: 600, maxWidth: '100%', overflowWrap: 'anywhere',
        fontSize: width < 320 ? 26 : width < 500 ? 32 : 42, lineHeight: 1.1,
        color: mix(C.ink, C.orange, lit)}}>{item.title}</span>}
      {item.caption && <span style={{fontFamily: BODY, fontSize: width < 320 ? 21 : 26, color: C.ink}}>{item.caption}</span>}
    </div>}
    <div style={{display: 'flex', flexDirection: 'column', alignItems: 'center', gap: 18, minHeight: item.rows ? 0 : 160}}>
      {/* Neighbouring icons are one set of things (a combo on a tray): they stand side by side, not in a column. */}
      {((item.rows ?? []) as Node[]).reduce<Node[][]>((groups, row) => {
        const lastGroup = groups[groups.length - 1];
        if (row.type === 'icon' && lastGroup && lastGroup[0].type === 'icon') lastGroup.push(row);
        else groups.push([row]);
        return groups;
      }, []).map((group, i) => group.length > 1
        ? <div key={i} style={{display: 'flex', gap: 10, justifyContent: 'center', padding: '14px 16px', borderRadius: 20,
            background: C.soft}}>
            {group.map((row, j) => <Block key={j} node={row} compact />)}
          </div>
        : <Block key={i} node={group[0]} compact />)}
    </div>
  </Enter></LitContext.Provider>;
};
const Cards: React.FC<{node: Node}> = ({node}) => {
  const items: Node[] = node.items;
  return <div style={{display: 'flex', gap: 28, alignItems: 'stretch'}}>
    {items.map((item, i) => <Card key={i} item={item} width={items.length === 1 ? 640 : items.length === 2 ? 440 : 292} />)}
  </div>;
};

const Bars: React.FC<{node: Node; compact?: boolean}> = ({node, compact}) => {
  const f = useCurrentFrame();
  const {fps} = useVideoConfig();
  const items: Node[] = node.items;
  const lit = items.map(item => useLit(item));  // fixed number of items per block: hook order is stable
  const max = node.max ?? Math.max(...items.map(i => i.value), 1);
  // Shared baseline and scale. Keep both the units and exact values visible.
  const width = compact ? 230 : 880;
  const track = node.delta && !compact ? 550 : width;
  return <Enter node={node} style={{display: 'flex', flexDirection: 'column', gap: 18, width}}>
    {node.title && <span style={{fontFamily: BODY, fontWeight: 600, fontSize: compact ? 24 : 34, color: C.ink}}>{node.title}</span>}
    <div style={{display: 'flex', flexDirection: compact ? 'column' : 'row', alignItems: 'center', justifyContent: 'space-between', gap: 24}}>
      <div style={{display: 'flex', flexDirection: 'column', gap: 18}}>
        {items.map((item, i) => {
          const from = typeof item.from === 'number' ? item.from : item.persist ? item.value : 0;
          const t = progress(f, item.frame ?? 0, Math.round(fps * 0.6));
          const share = Math.max(0, Math.min(1, (from + (item.value - from) * t) / max));
          const color = mix(tone(item.color), C.orange, lit[i]);
          return <div key={i} style={{display: 'flex', flexDirection: 'column', width: track, gap: 10, ...pop(f, item.persist ? -10000 : item.frame ?? 0, fps)}}>
            <div style={{display: 'flex', alignItems: 'baseline', justifyContent: 'space-between', gap: 12}}>
              <span style={{fontFamily: NUM, fontWeight: 700, fontSize: compact ? 22 : 38, color, overflowWrap: 'anywhere'}}>{item.label}</span>
              <Value node={item} size={compact ? 24 : 46} color={color} />
            </div>
            <div style={{display: 'flex', flexDirection: 'column', gap: 6}}>
              <div style={{width: track, height: compact ? 16 : 30, borderRadius: 16, background: C.soft}}>
                <div style={{width: track * share, height: '100%', borderRadius: 16, background: color}} />
              </div>
              {item.caption && <span style={{fontFamily: BODY, fontSize: compact ? 18 : 28, color}}>{item.caption}</span>}
            </div>
          </div>;
        })}
      </div>
      {/* A worded suffix («к чеку») goes under the number: inline it pushes the delta off the frame. */}
      {node.delta && (() => {
        const worded = /[a-zа-яё]/i.test(node.delta.suffix ?? '');
        const value = worded ? {...node.delta, suffix: undefined} : node.delta;
        const color = tone(node.delta.color, C.orange);
        return <Enter node={node.delta} style={{display: 'flex', flexDirection: 'column', alignItems: 'center', gap: 4}}>
          {node.delta.qualifier && <span style={{fontFamily: BODY, fontSize: compact ? 20 : 32}}>{node.delta.qualifier}</span>}
          <Value node={value} size={Math.min(compact ? 46 : 92, 430 / (String(value.value).length + 2))} color={color} />
          {worded && <span style={{fontFamily: BODY, fontSize: 28, color}}>{node.delta.suffix}</span>}
        </Enter>;
      })()}
    </div>
  </Enter>;
};

const Equation: React.FC<{node: Node}> = ({node}) => {
  const terms: Node[] = node.terms;
  const size = terms.length >= 4 ? 62 : terms.length === 3 ? 76 : 96;
  const part = (item: Node, color: string) => <Enter node={item} style={{display: 'flex', flexDirection: 'column', alignItems: 'center', gap: 6}}>
    <Value node={item} size={size} color={color} />
    {item.label && <span style={{fontFamily: BODY, fontSize: 28, color: C.ink}}>{item.label}</span>}
  </Enter>;
  const sign = (s: string, frame: number) => <Enter node={{frame}} style={{fontFamily: NUM, fontWeight: 700, fontSize: size * 0.8, color: MUTED, alignSelf: 'flex-start'}}>{s}</Enter>;
  return <div style={{display: 'flex', alignItems: 'flex-start', gap: 20, flexWrap: 'nowrap'}}>
    {terms.map((t, i) => <React.Fragment key={i}>{i > 0 && sign(node.operator ?? '+', t.frame ?? 0)}{part(t, tone(t.color))}</React.Fragment>)}
    {sign('=', node.result.frame ?? 0)}{part(node.result, tone(node.result.color, C.orange))}
  </div>;
};

const ReceiptLine: React.FC<{item: Node; strong: boolean}> = ({item, strong}) => {
  const lit = useLit(item);
  return <Enter node={item} style={{display: 'flex', justifyContent: 'space-between', alignItems: 'baseline'}}>
    <span style={{fontFamily: BODY, fontWeight: strong ? 600 : 400, fontSize: strong ? 38 : 34, color: mix(C.ink, C.orange, lit)}}>{item.label}</span>
    <Value node={item} size={strong ? 64 : 42} color={mix(tone(item.color, strong ? C.orange : C.ink), C.orange, lit)} />
  </Enter>;
};
const Receipt: React.FC<{node: Node}> = ({node}) => {
  const lines: Node[] = node.items;
  const line = (item: Node, strong = false) => <ReceiptLine key={item.label} item={item} strong={strong} />;
  return <Enter node={node} style={{width: 640, padding: '30px 40px', border: `3px solid ${C.border}`, borderRadius: 26,
    display: 'flex', flexDirection: 'column', gap: 18, background: C.white}}>
    {node.title && <div style={{display: 'flex', alignItems: 'center', gap: 14}}><Icon name="receipt" size={40} color={C.ink} weight={5} />
      <span style={{fontFamily: BODY, fontWeight: 600, fontSize: 32}}>{node.title}</span></div>}
    {lines.map(item => line(item))}
    {node.total && <><div style={{borderTop: `3px dashed ${C.border}`}} />{line(node.total, true)}</>}
  </Enter>;
};

const ListItem: React.FC<{item: Node; compact?: boolean}> = ({item, compact}) => {
      const lit = useLit(item);
      const mark = item.ok === false ? 'cross' : item.ok === true ? 'check' : item.icon ?? 'check';
      const color = item.ok === false ? MUTED : tone(item.color, C.orange);
      return <Enter node={item} style={{display: 'flex', alignItems: 'center', gap: 20}}>
        <div style={{width: compact ? 36 : 64, height: compact ? 36 : 64, borderRadius: 40, background: C.soft, display: 'flex',
          alignItems: 'center', justifyContent: 'center', flexShrink: 0}}><Icon name={mark} size={compact ? 22 : 38} color={color} weight={6} /></div>
        <span style={{fontFamily: BODY, fontWeight: 500, fontSize: compact ? 24 : 40, color: mix(item.ok === false ? MUTED : C.ink, C.orange, lit),
          textDecoration: item.ok === false ? 'line-through' : 'none'}}>{item.text}</span>
      </Enter>;
};
const List: React.FC<{node: Node; compact?: boolean}> = ({node, compact}) =>
  <div style={{display: 'flex', flexDirection: 'column', gap: compact ? 12 : 22, width: compact ? 320 : 820}}>
    {(node.items as Node[]).map((item, i) => <ListItem key={i} item={item} compact={compact} />)}
  </div>;

const Cycle: React.FC<{node: Node}> = ({node}) => {
  const f = useCurrentFrame();
  const {fps} = useVideoConfig();
  const start = useStart(node);
  const draw = node.persist ? 1 : progress(f, start, Math.round(fps * 0.8));
  const color = tone(node.color, C.orange);
  const R = 130;
  const dots = node.chain ?? 0;
  return <div style={{display: 'flex', alignItems: 'center', gap: 26}}>
    {dots > 0 && <Enter node={{...node, frame: Math.max(0, (node.frame ?? 0) - 6)}} style={{display: 'flex', alignItems: 'center', gap: 22}}>
      {Array.from({length: dots}, (_, i) => <div key={i} style={{width: 16, height: 16, borderRadius: 8, background: C.ink}} />)}
      <svg width={24} height={30}><path d="M4 3l14 12L4 27" fill="none" stroke={C.ink} strokeWidth={4} strokeLinecap="round" strokeLinejoin="round" /></svg>
    </Enter>}
    <div style={{display: 'flex', flexDirection: 'column', alignItems: 'center', gap: 16}}>
      <Enter node={node} style={{position: 'relative', width: R * 2 + 20, height: R * 2 + 20}}>
        <svg width={R * 2 + 20} height={R * 2 + 20} style={{position: 'absolute'}}>
          <circle cx={R + 10} cy={R + 10} r={R} fill={C.soft} />
          <circle cx={R + 10} cy={R + 10} r={R} fill="none" stroke={color} strokeWidth={8} strokeLinecap="round"
            pathLength={1} strokeDasharray="0.92 1" strokeDashoffset={0.92 * (1 - draw)} transform={`rotate(-80 ${R + 10} ${R + 10})`} />
          <path d={`M${R + 10} 0l22 10-22 10`} fill="none" stroke={color} strokeWidth={8} strokeLinecap="round" strokeLinejoin="round"
            opacity={draw > 0.95 ? 1 : 0} />
          {/* A dot keeps running the loop: the metaphor of returning again and again. */}
          {draw > 0.95 && (() => {
            const a = ((f - start) / (fps * 2.4)) * Math.PI * 2 - Math.PI / 2;
            return <circle cx={R + 10 + R * Math.cos(a)} cy={R + 10 + R * Math.sin(a)} r={13} fill={color} />;
          })()}
        </svg>
        <div style={{position: 'absolute', inset: 0, display: 'flex', alignItems: 'center', justifyContent: 'center'}}>
          <Icon name={node.icon} size={110} color={C.ink} />
        </div>
      </Enter>
      {node.label && <Enter node={node}><span style={{fontFamily: BODY, fontWeight: 600, fontSize: 36, color}}>{node.label}</span></Enter>}
    </div>
  </div>;
};

const IconBlock: React.FC<{node: Node; compact?: boolean}> = ({node, compact}) => {
  const box = compact ? 120 : node.size === 's' ? 180 : 280;
  const lit = useLit(node);
  return <Enter node={node} style={{display: 'flex', flexDirection: 'column', alignItems: 'center', gap: 18}}>
    <div style={{width: box, height: box, borderRadius: box / 2, background: mix(C.soft, TINT, lit), display: 'flex', alignItems: 'center', justifyContent: 'center'}}>
      <Icon name={node.icon} size={box * 0.55} color={mix(tone(node.color), C.orange, lit)} />
    </div>
    {node.label && <span style={{fontFamily: BODY, fontWeight: 600, textAlign: 'center',
      fontSize: compact ? 24 : 36, color: mix(C.ink, C.orange, lit)}}>{node.label}</span>}
  </Enter>;
};

const Option: React.FC<{item: Node; big: boolean; pick: number; check: number; lit: number}> = ({item, big, pick, check, lit}) => {
  const icons: string[] = item.rows ? (item.rows as Node[]).map(r => r.icon) : [item.icon];
  const size = icons.length === 1 ? 150 : icons.length === 2 ? 110 : 92;
  const glow = Math.max(pick, lit);
  return <div style={{position: 'relative', width: 400, padding: '34px 24px 30px', borderRadius: 34, background: C.white,
    border: `4px solid ${mix(C.border, C.orange, glow)}`, display: 'flex', flexDirection: 'column', alignItems: 'center', gap: 22}}>
    <div style={{display: 'flex', gap: 14, padding: icons.length > 1 ? '18px 22px' : 0, borderRadius: 26,
      background: icons.length > 1 ? mix(C.soft, TINT, glow) : 'transparent'}}>
      {icons.map((name, i) => <Icon key={i} name={name} size={size} color={mix(C.ink, C.orange, glow)} />)}
    </div>
    <span style={{fontFamily: BODY, fontWeight: 600, fontSize: big ? 40 : 36, color: mix(C.ink, C.orange, glow)}}>{item.label}</span>
    {check > 0 && <div style={{position: 'absolute', top: -30, right: -30, width: 76, height: 76, borderRadius: 38, background: GREEN,
      display: 'flex', alignItems: 'center', justifyContent: 'center', transform: `scale(${check})`}}>
      <Icon name="check" size={48} color={C.white} weight={8} /></div>}
  </div>;
};
const Choice: React.FC<{node: Node}> = ({node}) => {
  const f = useCurrentFrame();
  const {fps} = useVideoConfig();
  const {opening} = React.useContext(SceneContext);
  const [a, b]: Node[] = node.items;
  // The second option keeps its final state only when it already played (it may replay after a late cue).
  const kept = !!b.persist;
  const enter = kept ? -10000 : b.frame ?? 0;
  const move = kept ? 1 : progress(f, enter, Math.round(fps * 0.5));
  const ease = move;  // progress() is already eased
  const winner = b.active ? 1 : a.active ? 0 : -1;
  const decide = enter + Math.round(fps * 0.45);
  const tick = kept ? 1 : progress(f, decide, Math.round(fps * 0.25));
  const glow = kept ? 1 : progress(f, decide + Math.round(fps * 0.15), Math.round(fps * 0.35));
  const check = tick < 1 ? Math.min(1.15, tick * 1.15) : 1;
  const shift = 230 * ease;
  // The choice has its own highlight (check and orange on the chosen option); word focus would light the loser.
  const lits = [0, 0];
  const first: {opacity?: number; transform?: string} = node.persist || a.persist ? {} : pop(f, opening && (a.frame ?? 0) === 0 ? -60 : a.frame ?? 0, fps);
  return <div style={{position: 'relative', width: 940, height: 460}}>
    <div style={{position: 'absolute', left: 470 - 200, top: 10, ...first,
      transform: `translateX(${-shift}px) scale(${1.3 - 0.3 * ease}) ${first.transform ?? ''}`,
      opacity: (first.opacity ?? 1) * (winner === 1 ? 1 - 0.45 * glow : 1)}}>
      <Option item={a} big={move < 1} pick={winner === 0 ? glow : 0} check={winner === 0 ? check : 0} lit={lits[0]} />
    </div>
    {move > 0 && <div style={{position: 'absolute', left: 470 - 200, top: 10, ...pop(f, enter, fps),
      transform: `translateX(${shift}px) ${pop(f, enter, fps).transform ?? ''}`}}>
      <Option item={b} big={false} pick={winner === 1 ? glow : 0} check={winner === 1 ? check : 0} lit={lits[1]} />
    </div>}
  </div>;
};

const Row: React.FC<{node: Node}> = ({node}) => {
  const items: Node[] = node.blocks;
  return <div style={{display: 'flex', alignItems: 'flex-start', justifyContent: 'center'}}>
    {items.map((child, i) => <React.Fragment key={i}>
      {/* The divider enters with the item after it, so an empty line never stands alone on screen. */}
      {i > 0 && <Enter node={{...child, frame: Math.max(child.frame ?? 0, node.frame ?? 0)}}
        style={{width: node.divider === false ? 40 : 3, alignSelf: 'stretch', background: node.divider === false ? 'transparent' : C.border, margin: '0 36px'}} />}
      <div style={{width: items.length === 3 ? 260 : 400, display: 'flex', justifyContent: 'center'}}>
        <Room.Provider value={items.length === 3 ? 250 : 390}><Block node={child} compact={items.length === 3} /></Room.Provider></div>
    </React.Fragment>)}
  </div>;
};

const Shape: React.FC<{node: Node}> = ({node}) => {
  const f = useCurrentFrame();
  const {fps} = useVideoConfig();
  const draw = node.persist ? 1 : progress(f, useStart(node), Math.round(fps * 0.6));
  return <svg width={640} height={480} viewBox="0 0 400 300">
    {(node.paths as Node[]).map((p, i) => <path key={i} d={p.d} fill={p.fill === 'none' ? 'none' : (C as any)[p.fill]}
      fillOpacity={draw} stroke={p.stroke === 'none' ? 'none' : (C as any)[p.stroke]} strokeWidth={5}
      strokeLinecap="round" strokeLinejoin="round" pathLength={1} strokeDasharray="1 1" strokeDashoffset={1 - draw} />)}
  </svg>;
};

export const Block: React.FC<{node: Node; compact?: boolean}> = ({node, compact}) => {
  switch (node.type) {
    case 'stat': return <Stat node={node} compact={compact} />;
    case 'text': return <Text node={node} compact={compact} />;
    case 'dots': return <Dots node={node} compact={compact} />;
    case 'meter': return <Meter node={node} compact={compact} />;
    case 'tiles': return <Tiles node={node} />;
    case 'cards': return <Cards node={node} />;
    case 'bars': return <Bars node={node} compact={compact} />;
    case 'equation': return <Equation node={node} />;
    case 'receipt': return <Receipt node={node} />;
    case 'list': return <List node={node} compact={compact} />;
    case 'cycle': return <Cycle node={node} />;
    case 'icon': return <IconBlock node={node} compact={compact} />;
    case 'row': return <Row node={node} />;
    case 'shape': return <Shape node={node} />;
    case 'choice': return <Choice node={node} />;
    default: return null;
  }
};

// Rough widths: a sparse scene is enlarged until its widest object nearly fills the frame.
export const span = (node: Node): number => {
  switch (node.type) {
    case 'cards': { const n = node.items.length; return n * (n === 1 ? 640 : n === 2 ? 440 : 292) + 28 * (n - 1); }
    case 'bars': return 880;
    case 'list': case 'receipt': case 'text': return 820;
    case 'tiles': return 900;
    case 'row': return node.blocks.length * 330 + 60;
    case 'equation': return 860;
    case 'choice': return 940;
    case 'stat': return 620;
    default: return 560;
  }
};

// Rough heights used to shrink a crowded scene so nothing leaves the graphic zone.
export const estimate = (node: Node, compact = false): number => {
  switch (node.type) {
    case 'stat': { const [v, l] = SIZES[(compact ? 's' : node.size ?? 'l') as 'l' | 'm' | 's'];
      return v + (node.label ? l + 8 : 0) + (node.caption ? l + 8 : 0); }
    case 'text': return Math.ceil(String(node.text).length / (compact ? 22 : 32)) * (compact ? 33 : 53);
    case 'dots': { const n = node.count, cols = node.columns ?? Math.ceil(Math.sqrt(n * 1.1)), rows = Math.ceil(n / cols);
      return Math.min((compact ? 300 : 560) / cols * rows, compact ? 200 : 380, (compact ? 18 : 34) * rows) + (node.label ? 46 : 0); }
    case 'meter': return compact ? 90 : 130;
    case 'tiles': return (node.items.length === 3 ? 243 : 297) + (node.caption ? 100 : 0);
    case 'cards': return Math.max(...node.items.map((c: Node) => 130 + (c.icon ? 48 : 0) + (c.caption ? 40 : 0) + (c.rows ?? []).reduce((s: number, r: Node, i: number, rows: Node[]) =>
      // Neighbouring icons share one line (the tray), so only the first of them adds height.
      r.type === 'icon' && rows[i - 1]?.type === 'icon' ? s : s + estimate(r, true) + 18 + (r.type === 'icon' && rows[i + 1]?.type === 'icon' ? 28 : 0), 0)));
    case 'bars': return (node.title ? 52 : 0) + node.items.length * (compact ? 78 : 112) + (compact && node.delta ? 90 : 0);
    case 'equation': return 140;
    case 'receipt': return 120 + node.items.length * 58 + (node.total ? 100 : 0);
    case 'list': return node.items.length * (compact ? 48 : 86);
    case 'cycle': return 340;
    case 'icon': return (compact ? 120 : node.size === 's' ? 180 : 280) + (node.label ? 60 : 0);
    case 'row': return Math.max(...node.blocks.map((b: Node) => estimate(b, node.blocks.length === 3)));
    case 'shape': return 480;
    case 'choice': return 470;
    default: return 0;
  }
};
