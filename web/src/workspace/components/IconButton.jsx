import { Button } from './Button.jsx'
import { Icon } from './Icon.jsx'

export function IconButton({
  icon,
  label,
  size = 'md',
  variant = 'ghost',
  className = '',
  ...rest
}) {
  return (
    <Button
      variant={variant}
      size={size}
      iconOnly
      className={className}
      aria-label={label}
      {...rest}
    >
      <Icon name={icon} aria-hidden />
    </Button>
  )
}