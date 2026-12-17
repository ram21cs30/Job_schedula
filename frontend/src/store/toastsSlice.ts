import { createSlice, nanoid, type PayloadAction } from '@reduxjs/toolkit'

export type ToastKind = 'success' | 'error' | 'info'
export interface Toast {
  id: string
  kind: ToastKind
  title: string
  message?: string
}

const MAX_TOASTS = 4

const toastsSlice = createSlice({
  name: 'toasts',
  initialState: [] as Toast[],
  reducers: {
    pushToast: {
      reducer(state, action: PayloadAction<Toast>) {
        state.push(action.payload)
        if (state.length > MAX_TOASTS) state.shift()
      },
      prepare(kind: ToastKind, title: string, message?: string) {
        return { payload: { id: nanoid(), kind, title, message } }
      },
    },
    dismissToast(state, action: PayloadAction<string>) {
      return state.filter((t) => t.id !== action.payload)
    },
  },
})

export const { pushToast, dismissToast } = toastsSlice.actions
export default toastsSlice.reducer
