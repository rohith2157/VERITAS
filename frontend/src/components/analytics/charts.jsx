import React, { useState } from 'react';

/** Rounds up to an even step, so that axis labels stay whole numbers. */
function axisTop(max) {
  if (max <= 4) return Math.max(max, 1);
  const power = 10 ** Math.floor(Math.log10(max));
  return [1, 2, 4, 6, 8, 10].map((n) => n * power).find((n) => n >= max);
}

/**
 * Columns on one baseline. Hover, focus, and arrow keys show the value of a column.
 * bars: [{ key, start, width, value, tone, title, detail }], where start and width are percent of the plot.
 */
export function ColumnChart({ label, bars, height = 200, children }) {
  const [active, setActive] = useState(null);
  const [stop, setStop] = useState(0);
  const top = axisTop(Math.max(...bars.map((b) => b.value)));
  const ticks = top === 1 ? [0, 1] : [0, top / 2, top].filter(Number.isInteger);
  const shown = active === null ? null : bars[active];

  const onKeyDown = (e) => {
    const next = { ArrowRight: stop + 1, ArrowLeft: stop - 1, Home: 0, End: bars.length - 1 }[e.key];
    if (e.key === 'Escape') setActive(null);
    if (next === undefined) return;
    e.preventDefault();
    e.currentTarget.children[Math.max(0, Math.min(bars.length - 1, next))].focus();
  };

  return (
    <div className="vz-chart">
      <div className="vz-plot" style={{ height }}>
        {ticks.map((tick) => (
          <div key={tick} className="vz-grid" style={{ bottom: `${(tick / top) * 100}%` }} aria-hidden="true"><span>{tick}</span></div>
        ))}
        <div className="vz-bars" role="group" aria-label={`${label}. Use the arrow keys to read each column.`} onKeyDown={onKeyDown} onMouseLeave={() => setActive(null)}>
          {bars.map((bar, i) => (
            <div
              key={bar.key}
              className="vz-band"
              role="img"
              aria-label={`${bar.title}: ${bar.detail}`}
              tabIndex={i === Math.min(stop, bars.length - 1) ? 0 : -1}
              data-active={active === i || undefined}
              style={{ left: `${bar.start}%`, width: `${bar.width}%` }}
              onMouseEnter={() => setActive(i)}
              onFocus={() => { setActive(i); setStop(i); }}
              onBlur={() => setActive(null)}
            >
              {bar.value > 0 && <span className={`vx-fill-${bar.tone}`} style={{ height: `${(bar.value / top) * 100}%` }} />}
            </div>
          ))}
        </div>
        {shown && (
          <div
            className="vz-tip"
            aria-hidden="true"
            style={{
              left: `${shown.start + shown.width / 2}%`,
              bottom: `calc(${(shown.value / top) * 100}% + 10px)`,
              translate: `${-(shown.start + shown.width / 2)}% 0`,
            }}
          >
            <strong>{shown.detail}</strong>
            <span>{shown.title}</span>
          </div>
        )}
      </div>
      {children}
    </div>
  );
}

/** The same numbers as the chart, for readers who prefer a table. */
export function DataTable({ columns, rows }) {
  return (
    <details className="vz-data">
      <summary>Show as a table</summary>
      <div className="vx-table-wrap">
        <table className="vx-table">
          <thead><tr>{columns.map((c, i) => <th key={c} scope="col" className={i ? 'vx-num' : undefined}>{c}</th>)}</tr></thead>
          <tbody>
            {rows.map(([name, ...cells]) => (
              <tr key={name}><td>{name}</td>{cells.map((cell, i) => <td key={columns[i + 1]} className="vx-num">{cell}</td>)}</tr>
            ))}
          </tbody>
        </table>
      </div>
    </details>
  );
}

/** One row per category. The bar shows the share of `total`. The number is always visible. */
export function ShareRows({ rows, total }) {
  return (
    <ul className="vz-shares">
      {rows.map(({ key, label, note, count, tone }) => {
        const share = total ? Math.round((count / total) * 100) : 0;
        return (
          <li key={key}>
            <span className="vz-share-name">{label}{note && <small>{note}</small>}</span>
            <span className="vz-share-count">{count}<small>{share}%</small></span>
            <span className="vz-track" aria-hidden="true"><span className={`vx-fill-${tone}`} style={{ width: `${total ? (count / total) * 100 : 0}%` }} /></span>
          </li>
        );
      })}
    </ul>
  );
}
