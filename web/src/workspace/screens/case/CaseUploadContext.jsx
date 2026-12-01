import { createContext, useCallback, useContext, useState } from 'react'
import { UploadPanel } from './review/UploadPanel.jsx'
import { t } from '../../i18n/index.js'

const CaseUploadContext = createContext({ openUpload: () => {} })

export function CaseUploadProvider({ caseId, onRefresh, children }) {
  const [open, setOpen] = useState(false)
  const [overlay, setOverlay] = useState(false)
  const [dragDepth, setDragDepth] = useState(0)
  const [initialFiles, setInitialFiles] = useState(null)

  const onDragEnter = useCallback((e) => {
    if (!e.dataTransfer?.types?.includes('Files')) return
    e.preventDefault()
    setDragDepth((d) => d + 1)
    setOverlay(true)
  }, [])

  const onDragLeave = useCallback(() => {
    setDragDepth((d) => {
      const next = Math.max(0, d - 1)
      if (next === 0) setOverlay(false)
      return next
    })
  }, [])

  const onDrop = useCallback((e) => {
    e.preventDefault()
    setDragDepth(0)
    setOverlay(false)
    if (e.dataTransfer?.files?.length) {
      setInitialFiles([...e.dataTransfer.files])
      setOpen(true)
    }
  }, [])

  const onDragOver = useCallback((e) => {
    if (e.dataTransfer?.types?.includes('Files')) e.preventDefault()
  }, [])

  return (
    <CaseUploadContext.Provider
      value={{
        openUpload: () => {
          setInitialFiles(null)
          setOpen(true)
        },
      }}
    >
      <div
        className="ws-case-upload-host"
        onDragEnter={onDragEnter}
        onDragLeave={onDragLeave}
        onDragOver={onDragOver}
        onDrop={onDrop}
      >
        {overlay ? <div className="ws-drop-overlay">{t('review.upload.dropOverlay')}</div> : null}
        {children}
        <UploadPanel
          open={open}
          onClose={() => {
            setOpen(false)
            setInitialFiles(null)
          }}
          caseId={caseId}
          initialFiles={initialFiles}
          onUploaded={onRefresh}
          onReviewNow={() => setOpen(false)}
        />
      </div>
    </CaseUploadContext.Provider>
  )
}

export function useCaseUpload() {
  return useContext(CaseUploadContext)
}