import { AskPanel } from '../../ask/AskPanel.jsx'

export function AskTab({ caseId, summary }) {
  return <AskPanel caseId={caseId} summary={summary} fullTab />
}