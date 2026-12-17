import { MutationCache, QueryCache, QueryClient } from '@tanstack/react-query'
import { ApiError } from '@/api/client'
import type { AppDispatch } from '@/store'
import { pushToast } from '@/store/toastsSlice'

declare module '@tanstack/react-query' {
  interface Register {
    mutationMeta: { silent?: boolean }
  }
}

/**
 * One QueryClient for the app. A failed change shows a toast, unless the screen shows the
 * problem itself next to the form (meta.silent). Failed reads are shown by the page.
 */
export function makeQueryClient(dispatch: AppDispatch) {
  return new QueryClient({
    queryCache: new QueryCache(),
    mutationCache: new MutationCache({
      onError: (error, _vars, _ctx, mutation) => {
        if (mutation.meta?.silent) return
        if (error instanceof DOMException && error.name === 'AbortError') return
        const message = error instanceof ApiError ? error.message : 'Something went wrong.'
        dispatch(pushToast('error', 'Could not finish that', message))
      },
    }),
    defaultOptions: {
      queries: {
        staleTime: 15_000,
        refetchOnWindowFocus: true,
        retry: (count, error) => !(error instanceof ApiError && error.status >= 400 && error.status < 500) && count < 2,
      },
      mutations: { retry: false },
    },
  })
}
