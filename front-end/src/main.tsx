import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import { RecordingConsole } from './RecordingConsole'
import './styles.css'
const root = document.getElementById('root')
if (!root) throw new Error('Missing app root')

createRoot(root).render(
  <StrictMode>
    <RecordingConsole />
  </StrictMode>,
)
