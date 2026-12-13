import { SessionExpiredError } from './authApi'

// 진단을 실행 목록에 추가하는 API를 호출하는 파일

// 원인을 알 수 없는 실패일 때 보여 줄 문구
const RECORD_FAILED_MESSAGE = '실행 목록에 추가하지 못했어요. 잠시 후 다시 시도해 주세요.'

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
