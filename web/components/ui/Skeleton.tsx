/** Shimmer block while loading. */
export default function Skeleton({ h = 16, w = "100%" }: { h?: number; w?: number | string }) {
  return <div className="skeleton" style={{ height: h, width: w }} aria-hidden />;
}

export function SkeletonRows({ n = 4, h = 18 }: { n?: number; h?: number }) {
  return <div className="stack" role="status" aria-label="Loading">{Array.from({ length: n }, (_, i) => <Skeleton key={i} h={h} w={`${100 - (i % 3) * 12}%`} />)}</div>;
}
