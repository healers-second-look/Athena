export function Card({ children, onClick, className = '', as: Tag = onClick ? 'button' : 'div', ...rest }) {
  const isInteractive = Boolean(onClick)
  return (
    <Tag
      type={Tag === 'button' ? 'button' : undefined}
      className={`ws-card ${isInteractive ? 'ws-card--clickable' : ''} ${className}`}
      onClick={onClick}
      onKeyDown={
        isInteractive
          ? (e) => {
              if (e.key === 'Enter' || e.key === ' ') {
                e.preventDefault()
                onClick(e)
              }
            }
          : undefined
      }
      {...rest}
    >
      {children}
    </Tag>
  )
}