import { createSlice, type PayloadAction } from '@reduxjs/toolkit'

// Text you are typing into a post editor but have not saved yet. Keeping it here means
// switching page or tab never loses your edits.

const draftsSlice = createSlice({
  name: 'drafts',
  initialState: {} as Record<number, string>,
  reducers: {
    setDraft(state, action: PayloadAction<{ postId: number; text: string }>) {
      state[action.payload.postId] = action.payload.text
    },
    clearDraft(state, action: PayloadAction<number>) {
      delete state[action.payload]
    },
  },
})

export const { setDraft, clearDraft } = draftsSlice.actions
export default draftsSlice.reducer
