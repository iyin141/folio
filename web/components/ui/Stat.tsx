import Panel from "./Panel";

/** A number that must line up: condensed display face, tabular figures, small caption below. */
export default function Stat({ label, value, caption, unit }: { label: string; value: string | number; caption?: string; unit?: string }) {
  return (
    <Panel label={label} className="stat">
      <div className="v">{value}{unit && <small>{unit}</small>}</div>
      {caption && <div className="c">{caption}</div>}
    </Panel>
  );
}
