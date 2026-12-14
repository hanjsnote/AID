import type { DiagnosisRecord, FeedbackFilter } from '../types/diagnosis'
import { SessionExpiredError } from './authApi'

// 실행 목록을 불러오고, 진단을 실행 목록에 추가하는 API를 호출하는 파일

// 원인을 알 수 없는 실패일 때 보여 줄 문구
const RECORD_FAILED_MESSAGE = '실행 목록에 추가하지 못했어요. 잠시 후 다시 시도해 주세요.'

// 실행 목록을 불러오지 못했을 때 보여 줄 문구
const LOAD_FAILED_MESSAGE = '실행 목록을 불러오지 못했어요.'

// 실행 목록을 최신 진단부터 불러옴 (signal로 요청을 취소할 수 있음)
export async function fetchDiagnoses(
  feedback: FeedbackFilter,
  signal?: AbortSignal,
): Promise<DiagnosisRecord[]> {
  let response: Response
  try {
    response = await fetch(`/api/diagnoses?feedback=${feedback}`, { signal })
  } catch {
    throw new Error(LOAD_FAILED_MESSAGE)
  }

  if (response.status === 401) {
    throw new SessionExpiredError()
  }

  if (response.status !== 200) {
    throw new Error(LOAD_FAILED_MESSAGE)
  }

  try {
    return (await response.json()) as DiagnosisRecord[]
  } catch {
    throw new Error(LOAD_FAILED_MESSAGE)
  }
}

// 진단을 실행 목록에 추가 (성공하면 204. 실패하면 화면에 보여 줄 문구를 담은 에러를 던짐)
export async function recordDiagnosis(diagnosisId: number): Promise<void> {
  let response: Response
  try {
    response = await fetch(`/api/diagnoses/${diagnosisId}/record`, { method: 'POST' })
  } catch {
    throw new Error(RECORD_FAILED_MESSAGE)
  }

  if (response.status === 204) return

  if (response.status === 401) {
    throw new SessionExpiredError()
  }

  // 404·409는 서버가 알려 준 이유를 그대로 보여 줌
  if (response.status === 404 || response.status === 409) {
    const data = await response.json().catch(() => null)
    if (typeof data?.detail === 'string') {
      throw new Error(data.detail)
    }
  }

  throw new Error(RECORD_FAILED_MESSAGE)
}
