import { useId } from "react";

export function Brand() {
  const lobe = useId();
  return <><svg className="brain" viewBox="0 0 64 64" fill="none" stroke="currentColor" strokeWidth="1.45" strokeLinecap="round" aria-hidden="true">
    <defs><g id={lobe}>
      <path d="M30 43V10C30 2 19 3 17 9Q8 9 8 19C1 21 1 30 6 33C3 40 9 45 14 45C16 54 30 53 30 43ZM8 19L15 23M6 33L12 31L19 38M17 9L17 16L24 20V29L30 33M14 45L20 43L23 37M24 29L19 27"/>
      <circle cx="15" cy="23" r="1.8"/><circle cx="24" cy="20" r="1.5"/><circle cx="23" cy="37" r="1.8"/><circle cx="19" cy="27" r="1.5"/>
    </g></defs>
    <use href={"#" + lobe}/><use href={"#" + lobe} transform="translate(64) scale(-1 1)"/>
    <path d="M28 48Q29 55 36 62M39 51V60M32 2V0M56 10L59 6M7 48L4 51"/><circle cx="60" cy="5" r="1.8"/>
  </svg><span><strong>AI 数字病人</strong><small>临床思维训练系统</small></span></>;
}

export function Network() {
  return <svg className="network" viewBox="0 0 280 220" aria-hidden="true">
    <g stroke="currentColor" strokeWidth=".7" fill="none">
      <path d="M0 106H93L145 87L166 120L246 83L280 85M0 150L31 132H71L116 156L166 120L223 111L280 138M0 185L49 154H116L130 182L215 148L280 161M145 87L223 24H280M116 156L190 178L280 198"/>
      {[0,1,2,3,4,5].map(i => <path key={i} opacity=".45" transform={`translate(0 ${i*15})`} strokeDasharray="2 4" d="M0 103L110 130L223 42H280"/>)}
    </g>
    {[[31,132],[71,132],[93,106],[145,87],[166,120],[246,83],[116,156],[130,182],[215,148],[223,24]].map(([x,y]) => <circle key={x} cx={x} cy={y} r="2.7" fill="currentColor"/>)}
  </svg>;
}
