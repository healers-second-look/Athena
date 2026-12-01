import { useState } from 'react'
import { t } from '../i18n/index.js'
import { Icon } from './Icon.jsx'
import { Dialog } from './Dialog.jsx'

const VARIANTS = {
  primary: 'ws-btn--primary',
  secondary: 'ws-btn--secondary',
  ghost: 'ws-btn--ghost',
  danger: 'ws-btn--danger',
}

const SIZES = {
  sm: 'ws-btn--sm',
  md: 'ws-btn--md',
  lg: 'ws-btn--lg',
}

export function Button({
  children,
  variant = 'primary',
  size = 'md',
  iconOnly = false,
  loading = false,
  disabled = false,
  type = 'button',
  onClick,
  risk = 'low',
  confirmTitle,
  confirmBody,
  className = '',
  ...rest
}) {
  const [confirmOpen, setConfirmOpen] = useState(false)

  const handleClick = (e) => {
    if (risk === 'high') {
      setConfirmOpen(true)
      return
    }
    onClick?.(e)
  }

  const confirm = () => {
    setConfirmOpen(false)
    onClick?.()
  }

  return (
    <>
      <button
        type={type}
        className={`ws-btn ${VARIANTS[variant] || ''} ${SIZES[size] || SIZES.md} ${iconOnly ? 'ws-btn--icon-only' : ''} ${className}`}
        disabled={disabled || loading}
        onClick={handleClick}
        data-risk={risk}
        {...rest}
      >
        {loading ? <Icon name="progress_activity" className="ws-spin" aria-hidden /> : null}
        {iconOnly ? children : <span className="ws-btn__label">{children}</span>}
      </button>
      {risk === 'high' ? (
        <Dialog
          open={confirmOpen}
          title={confirmTitle || t('dialog.confirmTitle')}
          body={confirmBody || t('dialog.confirmBody')}
          onCancel={() => setConfirmOpen(false)}
          onConfirm={confirm}
        />
      ) : null}
    </>
  )
}