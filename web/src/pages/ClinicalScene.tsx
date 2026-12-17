import { memo, useEffect, useState } from "react";

// Two strands share a central axis. Varying radius and opacity suggest depth
// without running a particle simulation on the main thread.
function strand(index: number, side: number) {
  const phase = index / 16;
  const depth = (1 + side * Math.cos(phase)) / 2;
  return { x: index * 6, y: 180 + side * 115 * Math.sin(phase), depth };
}
const pairs = Array.from({ length: 241 }, (_, i) => [strand(i, 1), strand(i, -1)]);
const Scene = memo(function Scene() {
  return <div className="clinical-scene" aria-hidden="true">
    <svg className="genome" viewBox="0 0 1440 360" fill="none">
      <defs>
        <radialGradient id="nucleotide">
          <stop stopColor="white"/><stop offset=".18" stopColor="#aefff9"/>
          <stop offset=".4" stopColor="#41e6fb" stopOpacity=".6"/><stop offset="1" stopColor="#0095ff" stopOpacity="0"/>
        </radialGradient>
      </defs>
      {pairs.map(([a,b], i) => <g key={i}>
        {i % 3 === 0 && <path d={`M${a.x} ${a.y} V${b.y}`} stroke="#65e4ff" opacity=".48" strokeDasharray="1 3" strokeWidth="2"/>}
        {[a,b].map(({x,y,depth}, k) => <g key={k} opacity={.32 + .68 * depth}>
          <circle cx={x} cy={y} r={4 + depth * 10} fill="url(#nucleotide)"/>
          <circle cx={x + 17 * Math.sin(i)} cy={y + 60 * Math.cos(i * 7)} r={.5 + depth} fill="#b9ffff" opacity=".55"/>
        </g>)}
      </g>)}
    </svg>
    <svg className="tide" viewBox="0 0 1500 460" preserveAspectRatio="none" fill="none">
      {Array.from({ length: 48 }, (_, i) => <path key={i}
        d={`M-20 ${72+i*4} C450 ${594-i*10} 720 ${-160+i*10} 1020 ${204+i*4} S1380 ${320-i*6} 1540 ${120-i*2}`}
        stroke={i % 5 ? "#3ddaea" : "#b7fffb"} strokeOpacity={i % 5 ? .24 : .54} strokeWidth=".8"
        strokeDasharray={i % 5 ? undefined : "1 5"}/>)}
    </svg>
  </div>;
});

export function ClinicalScene() {
  const [paused, setPaused] = useState(false);
  const [hidden, setHidden] = useState(document.hidden);
  useEffect(() => {
    const changed = () => setHidden(document.hidden);
    document.addEventListener("visibilitychange", changed);
    return () => document.removeEventListener("visibilitychange", changed);
  }, []);
  return <>
    <div className="scene-wrap" data-paused={paused || hidden}><Scene/></div>
    <button className="scene-toggle" type="button" onClick={() => setPaused(!paused)}>
      <svg viewBox="0 0 20 20" fill="currentColor" width="16" aria-hidden="true">
        <path d={paused ? "M5 3V17L17 10Z" : "M4 3H8V17H4ZM12 3H16V17H12Z"}/>
      </svg>{paused ? "播放背景" : "暂停背景"}
    </button>
  </>;
}
