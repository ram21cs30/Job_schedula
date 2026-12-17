import { QueryClientProvider } from '@tanstack/react-query'
import { MotionConfig } from 'framer-motion'
import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import { Provider } from 'react-redux'
import { BrowserRouter } from 'react-router-dom'
import { Root } from './Root'
import { ThemeProvider } from './context/ThemeContext'
import { makeQueryClient } from './lib/queryClient'
import { makeStore } from './store'
import './styles.css'

// Redux Toolkit: screen state. React Query: server data. Context API: theme, login, timezone.
const store = makeStore()
const queryClient = makeQueryClient(store.dispatch)

createRoot(document.getElementById('root')!).render(
  <StrictMode>
    <Provider store={store}>
      <QueryClientProvider client={queryClient}>
        <ThemeProvider>
          <MotionConfig reducedMotion="user">
            <BrowserRouter>
              <Root />
            </BrowserRouter>
          </MotionConfig>
        </ThemeProvider>
      </QueryClientProvider>
    </Provider>
  </StrictMode>,
)
