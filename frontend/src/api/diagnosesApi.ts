import type { DiagnosisFeedback, DiagnosisRecord, FeedbackFilter } from '../types/diagnosis'
import { SessionExpiredError } from './authApi'

// 실행 목록을 불러오고, 진단을 실행 목록에 추가·빼고, 효과를 선택·되돌리는 API를 호출하는 파일

// 원인을 알 수 없는 실패일 때 보여 줄 문구
const RECORD_FAILED_MESSAGE = '실행 목록에 추가하지 못했어요. 잠시 후 다시 시도해 주세요.'

// 이미 실행 목록에 있는 진단이라는 409 응답을 나타내는 에러 (화면에서는 성공과 같게 다룸)
export class AlreadyRecordedError extends Error {
  constructor(message: string) {
    super(message)
    this.name = 'AlreadyRecordedError'
  }
}

// 실행 목록을 불러오지 못했을 때 보여 줄 문구
const LOAD_FAILED_MESSAGE = '실행 목록을 불러오지 못했어요.'

// 효과 선택·되돌리기·빼기가 원인을 알 수 없이 실패했을 때 보여 줄 문구
const ACTION_FAILED_MESSAGE = '요청을 처리하지 못했어요. 잠시 후 다시 시도해 주세요.'

// 서버가 알려 준 이유를 그대로 보여 주는 상태 코드
const DETAIL_STATUSES = [403, 404, 409, 422]

// 실행 목록 카드의 요청을 보냄. 성공 코드가 아니면 화면에 보여 줄 문구를 담은 에러를 던짐
async function sendAction(url: string, init: RequestInit, successStatus: number): Promise<void> {
  let response: Response
  try {
    response = await fetch(url, init)
  } catch {
    throw new Error(ACTION_FAILED_MESSAGE)
  }

  if (response.status === successStatus) return

  if (response.status === 401) {
    throw new SessionExpiredError()
  }

  if (DETAIL_STATUSES.includes(response.status)) {
    const data = await response.json().catch(() => null)
    if (typeof data?.detail === 'string') {
      throw new Error(data.detail)
    }
  }

  throw new Error(ACTION_FAILED_MESSAGE)
}

// 진단의 효과(효과 있음/없음)를 선택
export async function selectFeedback(
  diagnosisId: number,
  result: DiagnosisFeedback['result'],
): Promise<void> {
  await sendAction(
    `/api/diagnoses/${diagnosisId}/feedback`,
    {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ result }),
    },
    201,
  )
}

// 선택한 효과를 지움 (마스터만 가능)
export async function revertFeedback(diagnosisId: number): Promise<void> {
  await sendAction(`/api/diagnoses/${diagnosisId}/feedback`, { method: 'DELETE' }, 204)
}

// 진단을 실행 목록에서 뺌
export async function removeRecord(diagnosisId: number): Promise<void> {
  await sendAction(`/api/diagnoses/${diagnosisId}/record`, { method: 'DELETE' }, 204)
}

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

  // 409는 이미 실행 목록에 있다는 뜻이라 전용 에러로 알림
  if (response.status === 409) {
    const data = await response.json().catch(() => null)
    throw new AlreadyRecordedError(
      typeof data?.detail === 'string' ? data.detail : RECORD_FAILED_MESSAGE,
    )
  }

  // 404는 서버가 알려 준 이유를 그대로 보여 줌
  if (response.status === 404) {
    const data = await response.json().catch(() => null)
    if (typeof data?.detail === 'string') {
      throw new Error(data.detail)
    }
  }

  throw new Error(RECORD_FAILED_MESSAGE)
}
