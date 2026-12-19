import { createRoot } from 'react-dom/client'
import '@fontsource-variable/inter'
import './styles.css'
import Account from './components/Account'

createRoot(document.getElementById('root')!).render(<Account />)
