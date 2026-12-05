import { useEffect, useState } from 'react';

// Interpolate in local device time, including the night interval across midnight.
function skyAtTime(date: Date) {
  const hour = date.getHours() + date.getMinutes() / 60;
  const stops = [
    { hour: 0, phase: 'night' }, { hour: 5, phase: 'night' },
    { hour: 6.5, phase: 'dawn' }, { hour: 9, phase: 'day' },
    { hour: 16.5, phase: 'day' }, { hour: 18.5, phase: 'dusk' },
    { hour: 21, phase: 'night' }, { hour: 24, phase: 'night' },
  ];
  const end = stops.findIndex(stop => stop.hour > hour);
  const a = stops[Math.max(0, end - 1)];
  const b = stops[end < 0 ? stops.length - 1 : end];
  const mix = a.phase === b.phase ? 0 : (hour - a.hour) / (b.hour - a.hour);
  const weights: Record<string, number> = { day: 0, dawn: 0, dusk: 0, night: 0 };
  weights[a.phase] += 1 - mix;
  weights[b.phase] += mix;
  return weights;
}

export function SkyCanvas() {
  const [sky, setSky] = useState(() => skyAtTime(new Date()));
  useEffect(() => {
    const refresh = () => setSky(skyAtTime(new Date()));
    const timer = window.setInterval(refresh, 60_000);
    document.addEventListener('visibilitychange', refresh);
    return () => { clearInterval(timer); document.removeEventListener('visibilitychange', refresh); };
  }, []);
  useEffect(() => {
    document.documentElement.dataset.theme = sky.night > .5 ? 'dark' : 'light';
    document.querySelector('meta[name="theme-color"]')?.setAttribute('content', sky.night > .5 ? '#192137' : '#477da6');
  }, [sky]);
  return <div id="sky-root" aria-hidden="true">{Object.entries(sky).map(([phase, opacity]) => <div key={phase} className={`sky-layer sky-${phase}`} style={{ opacity }} />)}</div>;
}
