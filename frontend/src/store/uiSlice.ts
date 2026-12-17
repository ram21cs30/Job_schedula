import { createSlice, type PayloadAction } from '@reduxjs/toolkit'
import type { JobFilters } from '@/api/types'

// Redux holds the state that belongs to the screen (which filters are set, which item is open),
// so it survives moving between pages. Data from the server lives in React Query instead.

export const emptyJobFilters: JobFilters = { company: '', title: '', location: '', source: '', status: '' }

export interface GeneratorState {
  jobId: number | null
  style: string // '' means automatic
  platform: string
  roundupJobIds: number[]
}

interface UiState {
  sidebarCollapsed: boolean
  mobileNavOpen: boolean
  jobFilters: JobFilters
  selectedJobId: number | null
  generator: GeneratorState
}

const STORAGE_KEY = 'ui.sidebarCollapsed'

function readCollapsed(): boolean {
  try {
    return localStorage.getItem(STORAGE_KEY) === '1'
  } catch {
    return false
  }
}

export const initialUiState = (): UiState => ({
  sidebarCollapsed: readCollapsed(),
  mobileNavOpen: false,
  jobFilters: emptyJobFilters,
  selectedJobId: null,
  generator: { jobId: null, style: '', platform: 'linkedin', roundupJobIds: [] },
})

const uiSlice = createSlice({
  name: 'ui',
  initialState: initialUiState,
  reducers: {
    toggleSidebar(state) {
      state.sidebarCollapsed = !state.sidebarCollapsed
      try {
        localStorage.setItem(STORAGE_KEY, state.sidebarCollapsed ? '1' : '0')
      } catch {
        /* storage can be blocked, the toggle still works for this visit */
      }
    },
    setMobileNav(state, action: PayloadAction<boolean>) {
      state.mobileNavOpen = action.payload
    },
    setJobFilter(state, action: PayloadAction<Partial<JobFilters>>) {
      state.jobFilters = { ...state.jobFilters, ...action.payload }
    },
    resetJobFilters(state) {
      state.jobFilters = emptyJobFilters
    },
    selectJob(state, action: PayloadAction<number | null>) {
      state.selectedJobId = action.payload
    },
    setGenerator(state, action: PayloadAction<Partial<GeneratorState>>) {
      state.generator = { ...state.generator, ...action.payload }
    },
  },
})

export const { toggleSidebar, setMobileNav, setJobFilter, resetJobFilters, selectJob, setGenerator } = uiSlice.actions
export default uiSlice.reducer
