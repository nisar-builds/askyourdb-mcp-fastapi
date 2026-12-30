import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { ask, fetchHistory, fetchHistoryEntry, type ApiError } from './client'
import type { AskRequest, AskResponse, HistoryEntry, HistoryItem } from './types'

export const historyKeys = {
  all: ['history'] as const,
  list: () => [...historyKeys.all, 'list'] as const,
  entry: (id: number) => [...historyKeys.all, 'entry', id] as const,
}

export function useAsk() {
  const queryClient = useQueryClient()
  return useMutation<AskResponse, ApiError, AskRequest>({
    mutationFn: ask,
    // A failed /ask has already been retried on the server.
    retry: false,
    onSuccess: (result) => {
      // The new question goes to the top of the sidebar.
      void queryClient.invalidateQueries({ queryKey: historyKeys.list() })
      if (result.id !== null) {
        queryClient.setQueryData<HistoryEntry>(historyKeys.entry(result.id), {
          ...result,
          id: result.id,
          created_at: new Date().toISOString(),
        })
      }
    },
  })
}

export function useHistory() {
  return useQuery<HistoryItem[], ApiError>({
    queryKey: historyKeys.list(),
    queryFn: () => fetchHistory(),
  })
}

export function useHistoryEntry(id: number | null) {
  return useQuery<HistoryEntry, ApiError>({
    queryKey: historyKeys.entry(id ?? -1),
    queryFn: () => fetchHistoryEntry(id!),
    enabled: id !== null,
    // A saved answer never changes.
    staleTime: Infinity,
  })
}
