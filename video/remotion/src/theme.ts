export const C = {
  ink: '#0B0E13',
  ink2: '#11151C',
  gold: '#C9A227',
  goldSoft: '#E3C766',
  celadon: '#7FA8A0',
  moon: '#F2EFE9',
  dim: '#9AA0A8',
  faint: '#5A6068',
  blue: '#4A7BA6',
  line: 'rgba(201,162,39,0.28)',
};

export const SERIF = "'Noto Serif SC', 'Songti SC', serif";
export const SANS = "'Noto Sans SC', 'Microsoft YaHei', sans-serif";
export const ITALIC = "Georgia, 'Times New Roman', serif";

export const easeOut = (t: number) => 1 - Math.pow(1 - t, 3);
export const easeInOut = (t: number) => (t < 0.5 ? 4 * t * t * t : 1 - Math.pow(-2 * t + 2, 3) / 2);
export const clamp01 = (t: number) => Math.max(0, Math.min(1, t));
export const prog = (frame: number, start: number, dur: number) => clamp01((frame - start) / dur);