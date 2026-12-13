import { createRoot } from 'react-dom/client'
import { App } from './App'
import { bootstrapToken } from './api'
import './styles.css'

const root = document.getElementById('root')
if (root) createRoot(root).render(<App initialToken={bootstrapToken()} />)
