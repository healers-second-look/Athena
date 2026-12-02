export function Skeleton({ className = '', style }) {
  return <div className={`ws-skeleton ${className}`} aria-hidden style={style} />
}