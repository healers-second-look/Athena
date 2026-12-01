import { useState } from 'react'
import { CorrectionBar } from '../correction/CorrectionBar.jsx'
import { ReadBackSheet } from '../correction/ReadBackSheet.jsx'
import { TranscriptStep } from '../correction/TranscriptStep.jsx'
import { defaultSelection } from '../correction/planUtils.js'

const mockPlan = {
  plan_token: 'dev',
  proposal_ids: ['p1', 'p2'],
  edits: [{ proposal_id: 'p1', field: 'value', before: '3+', after: '2+' }],
  accept: [{ proposal_id: 'p2' }],
  reject: [],
  new: [{ event_type: 'COMORBIDITY', fields: { condition: 'Type 2 diabetes' } }],
  unclear: 'Also check liver labs',
  drops: [{ kind: 'drop', detail: 'ALT', reason: 'not_on_screen' }],
}

export function CorrectionDevPreview({ state = 'idle' }) {
  const [sel] = useState(() => defaultSelection(mockPlan))
  if (state === 'transcript') {
    return (
      <TranscriptStep
        open
        transcript="HER2 is two plus, not three plus"
        onUse={() => {}}
        onDiscard={() => {}}
      />
    )
  }
  if (state === 'readback') {
    return (
      <ReadBackSheet
        open
        onClose={() => {}}
        plan={mockPlan}
        safetyDrops={[{ kind: 'safety', detail: 'HER2 off view', reason: 'safety' }]}
        selection={sel}
        proposalsById={{
          p1: { id: 'p1', event_type: 'BIOMARKER_MEASURED', payload: { name: 'HER2', value: '3+' } },
          p2: {
            id: 'p2',
            event_type: 'PERFORMANCE_STATUS',
            payload: { scale: 'ECOG', value: 1 },
          },
        }}
        onToggle={() => {}}
        onConfirm={() => {}}
        onTryAgain={() => {}}
        applying={false}
      />
    )
  }
  if (state === 'recording') {
    return (
      <CorrectionBar
        typedText=""
        onTypedChange={() => {}}
        onTypedSubmit={() => {}}
        onMicDown={() => {}}
        onMicUp={() => {}}
        onMicToggle={() => {}}
        recording
        recordingSeconds={12}
        level={0.4}
        showCountdown={false}
        remainingS={108}
        micPressed
        liveMessage=""
      />
    )
  }
  return (
    <CorrectionBar
      typedText=""
      onTypedChange={() => {}}
      onTypedSubmit={() => {}}
      onMicDown={() => {}}
      onMicUp={() => {}}
      onMicToggle={() => {}}
      recording={false}
      recordingSeconds={0}
      level={0}
      showCountdown={false}
      remainingS={120}
      micPressed={false}
      liveMessage=""
    />
  )
}