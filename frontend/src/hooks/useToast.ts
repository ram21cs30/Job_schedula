import { useMemo } from 'react'
import { useAppDispatch } from '@/store'
import { pushToast } from '@/store/toastsSlice'

/** Short helpers to show a message in the corner. The messages live in the Redux store. */
export function useToast() {
  const dispatch = useAppDispatch()
  return useMemo(
    () => ({
      success: (title: string, message?: string) => dispatch(pushToast('success', title, message)),
      error: (title: string, message?: string) => dispatch(pushToast('error', title, message)),
      info: (title: string, message?: string) => dispatch(pushToast('info', title, message)),
    }),
    [dispatch],
  )
}
