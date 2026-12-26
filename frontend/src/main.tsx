import { Skeleton } from './Skeleton'
import { lazy, StrictMode, Suspense, useLayoutEffect, useState } from 'react'
import { createRoot } from 'react-dom/client'
import { Site } from './Site'
import { Workspace } from './Workspace'
import './styles.css'
import './feedback.css'
import { hosted } from './api'
import { workspaceRoute } from './access'

const PrivateWorkspace = import.meta.env.MODE === 'sandbox' ? null : lazy(() => import('./PrivateWorkspace'))
function App() {
  const [page, setPage] = useState(location.hash.slice(1))
  useLayoutEffect(() => {
    const change = () => setPage(location.hash.slice(1))
    addEventListener('hashchange', change)
    return () => removeEventListener('hashchange', change)
  }, [])
  useLayoutEffect(() => {
    if (page === 'workflow' || page === 'faq' || page === 'product')
      document.getElementById(page)?.scrollIntoView()
    else window.scrollTo(0, 0)
  }, [page])
  const route = page.split('?')[0]
  const access = workspaceRoute(page, hosted)
  if (PrivateWorkspace && access === 'private') {
    return <Suspense fallback={<div className="local"><Skeleton label="Opening workspace" /></div>}>
      <PrivateWorkspace page={route} />
    </Suspense>
  }
  return access === 'site' ? <Site /> : <Workspace page={access === 'sandbox' ? 'sandbox' : route} />
}
createRoot(document.getElementById('root')!).render(
  <StrictMode>
    <App />
  </StrictMode>,
)
