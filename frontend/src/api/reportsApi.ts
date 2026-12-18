import type { ChatMessage } from '../types/chat'
import { SessionExpiredError } from './authApi'
import { toChatMessage } from './messagesApi'

// 엑셀·PDF 보고서를 서버에 올리고 분석 결과를 받는 API 파일

// 올릴 수 있는 파일 크기 상한 (서버와 같음)
export const MAX_REPORT_BYTES = 5 * 1024 * 1024

export const UNSUPPORTED_FILE_MESSAGE = '엑셀(.xlsx)이나 PDF 파일만 올릴 수 있어요'
export const TOO_LARGE_MESSAGE = '보고서가 너무 커서 분석할 수 없어요'
export const AI_FAILED_MESSAGE = 'AI 분석에 실패했어요. 잠시 후 다시 올려 주세요.'
export const UPLOAD_FAILED_MESSAGE = '보고서를 분석하지 못했어요.'

// 화면에 그대로 보여 줄 문구를 message로 가진 업로드 실패 에러
export class ReportUploadError extends Error {}

// 서버로 보내기 전에 파일 종류와 크기를 확인. 문제가 있으면 안내 문구, 통과하면 null
export function validateReportFile(file: File): string | null {
  const lowerName = file.name.toLowerCase()
  if (!lowerName.endsWith('.xlsx') && !lowerName.endsWith('.pdf')) return UNSUPPORTED_FILE_MESSAGE
  if (file.size > MAX_REPORT_BYTES) return TOO_LARGE_MESSAGE
  return null
}

// 보고서 파일을 올리고, 서버에 저장된 질문(파일 이름)과 분석 답변을 받아옴
export async function postReport(
  file: File,
): Promise<{ userMessage: ChatMessage; assistantMessage: ChatMessage }> {
  const formData = new FormData()
  formData.append('file', file)

  // Content-Type은 브라우저가 boundary와 함께 붙이므로 직접 넣지 않음
  const response = await fetch('/api/reports', { method: 'POST', body: formData })

  if (response.status === 401) throw new SessionExpiredError()
  if (response.status === 502) throw new ReportUploadError(AI_FAILED_MESSAGE)

  let data: unknown
  try {
    data = await response.json()
  } catch {
    throw new ReportUploadError(UPLOAD_FAILED_MESSAGE)
  }

  if (response.status === 422 || response.status === 429) {
    const detail = (data as { detail?: unknown } | null)?.detail
    if (typeof detail === 'string') throw new ReportUploadError(detail)
    throw new ReportUploadError(UPLOAD_FAILED_MESSAGE)
  }

  if (response.status !== 201 || !data) throw new ReportUploadError(UPLOAD_FAILED_MESSAGE)

  const body = data as {
    userMessage: Parameters<typeof toChatMessage>[0]
    assistantMessage: Parameters<typeof toChatMessage>[0]
  }
  return {
    userMessage: toChatMessage(body.userMessage),
    assistantMessage: toChatMessage(body.assistantMessage),
  }
}
