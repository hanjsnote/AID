import type { InsightRow } from '../types/insight'
import { SessionExpiredError } from './authApi'

// 인사이트 통계를 불러오는 API를 호출하는 파일

// 통계를 불러오지 못했을 때 보여 줄 문구
const LOAD_FAILED_MESSAGE = '인사이트 통계를 불러오지 못했어요.'

// 서버가 알려 준 이유를 그대로 보여 주는 상태 코드
const DETAIL_STATUSES = [403, 404, 409, 422]

// 패턴별 통계를 서버가 준 순서대로 불러옴 (signal로 요청을 취소할 수 있음)
export async function fetchInsights(signal?: AbortSignal): Promise<InsightRow[]> {
  let response: Response
  try {
    response = await fetch('/api/insights', { signal })
  } catch {
    throw new Error(LOAD_FAILED_MESSAGE)
  }

  if (response.status === 401) {
    throw new SessionExpiredError()
  }

  if (DETAIL_STATUSES.includes(response.status)) {
    const data = await response.json().catch(() => null)
    if (typeof data?.detail === 'string') {
      throw new Error(data.detail)
    }
  }

  if (response.status !== 200) {
    throw new Error(LOAD_FAILED_MESSAGE)
  }

  try {
    return (await response.json()) as InsightRow[]
  } catch {
    throw new Error(LOAD_FAILED_MESSAGE)
  }
}
