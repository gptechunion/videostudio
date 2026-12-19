import React from 'react';

// Line icons on a 64×64 grid: strings are paths, tuples are circles [cx, cy, r].
type Part = string | [number, number, number];
const ICONS: Record<string, Part[]> = {
  coffee: ['M24 6c-3 4 3 6 0 10', 'M32 6c-3 4 3 6 0 10', 'M40 6c-3 4 3 6 0 10',
    'M12 24h38v10a16 16 0 0 1-16 16h-6a16 16 0 0 1-16-16z', 'M50 28h3a7 7 0 0 1 0 14h-5', 'M8 58h46'],
  burger: ['M10 30c0-10 10-18 22-18s22 8 22 18z', 'M8 38h48', 'M12 46h40v2a8 8 0 0 1-8 8H20a8 8 0 0 1-8-8z'],
  fries: ['M16 28h32l-4 28H20z', 'M22 28l-3-18', 'M28 28l-1-20', 'M35 28l1-20', 'M42 28l3-18'],
  drink: ['M17 18h30l-4 40H21z', 'M14 18h36', 'M36 18l4-12h8'],
  cart: ['M4 10h8l7 32h31l6-22H16'], bag: ['M12 22h40l-3 34H15z', 'M24 22v-6a8 8 0 0 1 16 0v6'],
  receipt: ['M16 6h32v52l-5-4-5 4-6-4-5 4-6-4-5 4z', 'M24 20h16', 'M24 30h16', 'M24 40h10'],
  tag: ['M34 6h22v22L30 54 10 34z'], coin: ['M32 16v32', 'M39 21H29a5 5 0 0 0 0 10h6a5 5 0 0 1 0 10H25'],
  wallet: ['M8 18h44a4 4 0 0 1 4 4v28a4 4 0 0 1-4 4H12a4 4 0 0 1-4-4z', 'M8 18l32-10v10', 'M56 30H45a5 5 0 0 0 0 10h11'],
  card: ['M13 14h38a5 5 0 0 1 5 5v26a5 5 0 0 1-5 5H13a5 5 0 0 1-5-5V19a5 5 0 0 1 5-5z', 'M8 25h48', 'M16 40h12'],
  user: ['M12 56a20 20 0 0 1 40 0'], users: ['M6 54a16 16 0 0 1 32 0', 'M40 38a15 15 0 0 1 18 16'],
  store: ['M10 26l4-14h36l4 14z', 'M14 26v28h36V26', 'M28 54V40h8v14'],
  phone: ['M24 6h16a6 6 0 0 1 6 6v40a6 6 0 0 1-6 6H24a6 6 0 0 1-6-6V12a6 6 0 0 1 6-6z', 'M28 50h8'],
  laptop: ['M15 12h34a3 3 0 0 1 3 3v25H12V15a3 3 0 0 1 3-3z', 'M5 46h54l-4 8H9z'],
  chart: ['M8 56h48', 'M18 56V36', 'M30 56V22', 'M42 56V30', 'M54 56V14'],
  growth: ['M6 50l16-16 10 10 24-24', 'M42 20h14v14'], clock: ['M32 18v14l10 6'],
  calendar: ['M13 12h38a5 5 0 0 1 5 5v34a5 5 0 0 1-5 5H13a5 5 0 0 1-5-5V17a5 5 0 0 1 5-5z', 'M8 25h48', 'M20 6v12', 'M44 6v12'],
  gift: ['M10 24h44v12H10z', 'M14 36v20h36V36', 'M32 24v32',
    'M32 24c-4-10-16-12-14-2 2 4 14 2 14 2z', 'M32 24c4-10 16-12 14-2-2 4-14 2-14 2z'],
  star: ['M32 6l7.6 16 17.4 2.4-12.6 12 3.2 17.6L32 45.6 16.4 54l3.2-17.6-12.6-12L24.4 22z'],
  heart: ['M32 54S8 40 8 24a12 12 0 0 1 24-4 12 12 0 0 1 24 4c0 16-24 30-24 30z'],
  check: ['M12 34l12 12 28-28'], cross: ['M16 16l32 32', 'M48 16L16 48'],
  question: ['M22 22a10 10 0 1 1 14 9c-3 1-4 3-4 7v2'], bolt: ['M36 6L14 36h16l-4 22 24-32H34z'],
  target: [], repeat: ['M14 28a18 18 0 0 1 32-8', 'M47 10v11H36', 'M50 36a18 18 0 0 1-32 8', 'M17 54V43h11'],
  chat: ['M8 12h48v32H26L14 54V44H8z'], lock: ['M18 28h28a4 4 0 0 1 4 4v20a4 4 0 0 1-4 4H18a4 4 0 0 1-4-4V32a4 4 0 0 1 4-4z', 'M22 28v-8a10 10 0 0 1 20 0v8'],
  gear: ['M32 6v8', 'M32 50v8', 'M6 32h8', 'M50 32h8', 'M13.6 13.6l5.6 5.6', 'M44.8 44.8l5.6 5.6', 'M13.6 50.4l5.6-5.6', 'M44.8 19.2l5.6-5.6'],
  rocket: ['M32 6c10 8 14 20 12 34H20C18 26 22 14 32 6z', 'M20 40l-8 10h10', 'M44 40l8 10H42', 'M28 46l4 10 4-10'],
  box: ['M8 20l24-12 24 12v26L32 58 8 46z', 'M8 20l24 12 24-12', 'M32 32v26'],
  percent: ['M14 50L50 14'], mail: ['M12 14h40a4 4 0 0 1 4 4v28a4 4 0 0 1-4 4H12a4 4 0 0 1-4-4V18a4 4 0 0 1 4-4z', 'M8 18l24 18 24-18'],
  eye: ['M4 32s10-18 28-18 28 18 28 18-10 18-28 18S4 32 4 32z'],
  hand: ['M26 32V12a4 4 0 0 1 8 0v18', 'M34 26a4 4 0 0 1 8 0v6', 'M42 30a4 4 0 0 1 8 0v8c0 12-8 18-16 18h-4c-6 0-10-4-14-10l-6-10a4 4 0 0 1 7-4l5 6V32'],
};
const CIRCLES: Record<string, [number, number, number][]> = {
  cart: [[24, 52, 4], [46, 52, 4]], tag: [[46, 16, 3]], coin: [[32, 32, 25]], user: [[32, 22, 11]],
  users: [[22, 24, 9], [44, 22, 7]], clock: [[32, 32, 25]], target: [[32, 32, 25], [32, 32, 15], [32, 32, 5]],
  question: [[32, 50, 1.5]], gear: [[32, 32, 16], [32, 32, 6]], rocket: [[32, 24, 5]],
  percent: [[20, 20, 6], [44, 44, 6]], eye: [[32, 32, 8]],
};

export const Icon: React.FC<{name: string; size: number; color: string; weight?: number}> = ({name, size, color, weight = 4}) =>
  <svg width={size} height={size} viewBox="0 0 64 64" fill="none" stroke={color} strokeWidth={weight}
    strokeLinecap="round" strokeLinejoin="round" style={{display: 'block', overflow: 'visible'}}>
    {(ICONS[name] ?? ICONS.question).map((d, i) => typeof d === 'string' ? <path key={i} d={d} /> : null)}
    {(CIRCLES[name] ?? []).map(([cx, cy, r], i) => <circle key={'c' + i} cx={cx} cy={cy} r={r} />)}
  </svg>;
