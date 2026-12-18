import { memo } from 'react'

// Each ridge is a separate translucent layer so the horizon scales with the window.
export default memo(function Backdrop() {
  const ridges = [
    'M-10 340 C220 290 290 120 510 228 S815 425 1050 225 S1330 125 1450 85',
    'M-10 115 C225 195 300 335 535 335 S825 225 1020 318 S1290 310 1450 212',
    'M-10 298 C230 170 345 272 585 417 S960 342 1180 276 S1350 204 1450 238',
    'M-10 476 C225 245 456 380 730 474 S1112 398 1450 302',
    'M-10 370 C280 412 480 593 838 504 S1160 344 1450 424',
  ]
  return (
    <svg className="horizon" aria-hidden="true" viewBox="0 0 1440 620" preserveAspectRatio="none">
      <defs>
        <linearGradient id="skyline">
          <stop stopColor="#69ddff" /><stop offset=".46" stopColor="#6090ff" />
          <stop offset=".78" stopColor="#b794ff" /><stop offset="1" stopColor="#ffb5bd" />
        </linearGradient>
        {['#444cac','#2957ba','#5043bd','#2856bb','#182d61'].map((color, i) =>
          <linearGradient id={`ridge${i}`} x2="0" y2="1" key={color}>
            <stop stopColor={color}/><stop offset=".65" stopColor="#101931"/><stop offset="1" stopColor="#090f20"/>
          </linearGradient>)}
      </defs>
      {ridges.map((d,i) => <g key={d}>
        <path d={`${d} V625 H-10Z`} fill={`url(#ridge${i})`} opacity=".85"/>
        <path d={d} fill="none" stroke="url(#skyline)" strokeWidth="2" opacity=".58"/>
        {Array.from({length: 20}, (_,n) => <path key={n} d={d} transform={`translate(0 ${n*n/3})`}
          fill="none" stroke="url(#skyline)" opacity={.16-n*.008} strokeWidth=".8"/>)}
      </g>)}
    </svg>
  )
})
