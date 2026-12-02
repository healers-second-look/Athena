export function FloatingActionButton({ children, onClick, label, className = '' }) {
  return (
    <button type="button" className={`ws-fab ${className}`} onClick={onClick} aria-label={label}>
      {children}
    </button>
  )
}