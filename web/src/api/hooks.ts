import { useMutation } from '@tanstack/react-query'
import { ask, type ApiError } from './client'
import type { AskRequest, AskResponse } from './types'

export function useAsk() {
  return useMutation<AskResponse, ApiError, AskRequest>({
    mutationFn: ask,
    // A failed /ask has already been retried on the server.
    retry: false,
  })
}
