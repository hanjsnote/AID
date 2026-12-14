import type { Account } from '../types/account'
import { SessionExpiredError } from './authApi'

// 마스터용 계정 관리 API(계정 목록 조회, 직원 추가·비활성화·재활성화)를 호출하는 파일

// 목록을 불러오지 못했을 때 보여 줄 문구
const LOAD_FAILED_MESSAGE = '계정 목록을 불러오지 못했어요.'

// 계정을 만들지 못했을 때 보여 줄 문구
const CREATE_FAILED_MESSAGE = '계정을 만들지 못했어요.'

// 계정을 비활성화·재활성화하지 못했을 때 보여 줄 문구
const STATUS_FAILED_MESSAGE = '계정 상태를 바꾸지 못했어요.'

// 서버가 알려 준 이유를 그대로 보여 주는 상태 코드
const DETAIL_STATUSES = [403, 404, 409, 422]

// 요청을 보내고, 기대한 상태 코드면 응답을 돌려주고 아니면 알맞은 에러를 던짐
async function sendRequest(
  url: string,
  init: RequestInit,
  successStatus: number,
  failedMessage: string,
): Promise<Response> {
  let response: Response
  try {
    response = await fetch(url, init)
  } catch {
    throw new Error(failedMessage)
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

  if (response.status !== successStatus) {
    throw new Error(failedMessage)
  }

  return response
}

// 계정 목록·추가 API를 부르고 응답 본문을 돌려줌
async function requestAccounts<T>(
  init: RequestInit,
  successStatus: number,
  failedMessage: string,
): Promise<T> {
  const response = await sendRequest('/api/admin/users', init, successStatus, failedMessage)

  try {
    return (await response.json()) as T
  } catch {
    throw new Error(failedMessage)
  }
}

// 전체 계정을 서버가 준 순서대로 불러옴 (signal로 요청을 취소할 수 있음)
export async function fetchAccounts(signal?: AbortSignal): Promise<Account[]> {
  return requestAccounts<Account[]>({ signal }, 200, LOAD_FAILED_MESSAGE)
}

// 직원 계정을 하나 만들고 만들어진 계정을 돌려줌
export async function createAccount(username: string, password: string): Promise<Account> {
  return requestAccounts<Account>(
    {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ username, password }),
    },
    201,
    CREATE_FAILED_MESSAGE,
  )
}

// 직원 계정의 활성 상태를 바꾸는 요청을 보냄 (DELETE는 비활성화, POST는 재활성화)
async function changeActive(id: number, method: 'DELETE' | 'POST'): Promise<void> {
  await sendRequest(`/api/admin/users/${id}/active`, { method }, 204, STATUS_FAILED_MESSAGE)
}

// 직원 계정을 비활성화함
export async function deactivateAccount(id: number): Promise<void> {
  await changeActive(id, 'DELETE')
}

// 비활성화한 직원 계정을 다시 활성화함
export async function activateAccount(id: number): Promise<void> {
  await changeActive(id, 'POST')
}
