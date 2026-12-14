import { useEffect, useRef, useState, type SubmitEvent } from 'react'
import { createAccount, fetchAccounts } from '../api/adminApi'
import { SessionExpiredError } from '../api/authApi'
import type { Account } from '../types/account'

// 마스터 전용 계정 관리 화면 파일. 직원 계정을 추가하는 폼과 전체 계정 목록을 보여 줌

// 서버의 UTC 시각을 사용자 컴퓨터 시간 기준 YY/MM/DD로 바꿈
function formatDate(isoText: string): string {
  const date = new Date(isoText)
  const two = (value: number) => String(value).padStart(2, '0')
  return `${two(date.getFullYear() % 100)}/${two(date.getMonth() + 1)}/${two(date.getDate())}`
}

// 목록의 지금 상태: 불러오는 중 / 실패 / 불러옴
type AccountsState =
  | { status: 'loading' }
  | { status: 'error'; message: string }
  | { status: 'ok'; accounts: Account[] }

// 추가 요청의 결과 문구 (ok가 false면 실패)
type AddResult = { ok: boolean; message: string }

// 화면이 받는 값
type AccountsViewProps = {
  // 로그인이 만료됐을 때 부름 (렌더마다 바뀌지 않는 함수여야 함)
  onSessionExpired: () => void
}

// 제목, 직원 추가 폼, 계정 목록을 보여 줌
function AccountsView({ onSessionExpired }: AccountsViewProps) {
  // 다시 불러오기를 요청한 횟수 (바뀌면 다시 불러옴)
  const [reloadCount, setReloadCount] = useState(0)

  const [list, setList] = useState<AccountsState>({ status: 'loading' })

  // 추가 폼에 입력한 값
  const [username, setUsername] = useState('')
  const [password, setPassword] = useState('')

  // 비밀번호를 글자로 보여 주는지 저장
  const [isPasswordVisible, setIsPasswordVisible] = useState(false)

  // 추가 요청 중인지 저장 (중복 제출 방지)
  const [isSubmitting, setIsSubmitting] = useState(false)

  // 폼 아래에 보여 줄 결과 문구 (없으면 null)
  const [result, setResult] = useState<AddResult | null>(null)

  // 추가에 성공하면 커서를 되돌릴 아이디 입력칸
  const usernameRef = useRef<HTMLInputElement>(null)

  const isSubmitDisabled = isSubmitting || !username.trim() || !password

  // 화면에 들어오거나 다시 불러오기를 요청하면 불러옴. 그 사이 취소된 예전 요청의 응답은 무시
  useEffect(() => {
    const controller = new AbortController()

    // 계정 목록을 불러와 결과에 맞게 화면 상태를 바꿈
    const load = async () => {
      try {
        const accounts = await fetchAccounts(controller.signal)
        if (controller.signal.aborted) return
        setList({ status: 'ok', accounts })
      } catch (error) {
        if (controller.signal.aborted) return

        if (error instanceof SessionExpiredError) {
          onSessionExpired()
        } else {
          setList({ status: 'error', message: (error as Error).message })
        }
      }
    }

    load()

    return () => {
      controller.abort()
    }
  }, [reloadCount, onSessionExpired])

  // 불러오는 중 표시로 바꾸고 다시 불러옴
  const handleReload = () => {
    setList({ status: 'loading' })
    setReloadCount((count) => count + 1)
  }

  // 직원 계정을 만듦. 성공하면 입력칸을 비우고 목록을 조용히 다시 불러옴
  const handleSubmit = async (event: SubmitEvent) => {
    event.preventDefault()
    if (isSubmitDisabled) return

    setIsSubmitting(true)
    setResult(null)

    try {
      const account = await createAccount(username.trim(), password)
      setUsername('')
      setPassword('')
      setIsPasswordVisible(false)
      setResult({ ok: true, message: `${account.username} 계정을 만들었어요` })
      usernameRef.current?.focus()
      setReloadCount((count) => count + 1)
    } catch (error) {
      if (error instanceof SessionExpiredError) {
        onSessionExpired()
      } else {
        setResult({ ok: false, message: (error as Error).message })
      }
    } finally {
      setIsSubmitting(false)
    }
  }

  return (
    <div className="records-view">
      <h2 className="records-title">계정 관리</h2>

      <form className="account-form" onSubmit={handleSubmit}>
        <input
          ref={usernameRef}
          type="text"
          className="account-input"
          value={username}
          onChange={(event) => {
            setUsername(event.target.value)
            setResult(null)
          }}
          placeholder="아이디"
          aria-label="아이디"
          autoComplete="off"
        />
        <div className="account-password">
          <input
            type={isPasswordVisible ? 'text' : 'password'}
            className="account-input"
            value={password}
            onChange={(event) => {
              setPassword(event.target.value)
              setResult(null)
            }}
            placeholder="비밀번호"
            aria-label="비밀번호"
            autoComplete="new-password"
          />
          <button
            type="button"
            className="account-toggle"
            onClick={() => setIsPasswordVisible((prev) => !prev)}
          >
            {isPasswordVisible ? '숨기기' : '보기'}
          </button>
        </div>
        <button type="submit" className="account-submit" disabled={isSubmitDisabled}>
          추가
        </button>
      </form>

      {result && (
        <p className={result.ok ? 'account-result' : 'account-result account-result-error'}>
          {result.message}
        </p>
      )}

      {list.status === 'loading' && <p className="records-empty">불러오는 중…</p>}

      {list.status === 'error' && (
        <div className="records-error">
          <p>{list.message}</p>
          <button type="button" className="records-retry-button" onClick={handleReload}>
            다시 시도
          </button>
        </div>
      )}

      {list.status === 'ok' && (
        <ul className="account-list">
          {list.accounts.map((account) => (
            <li key={account.id} className="account-row">
              <div className="account-info">
                <span>{account.username}</span>
                {account.role === 'master' && <span className="account-badge">마스터</span>}
                {!account.isActive && <span className="record-muted">(비활성)</span>}
                <span className="account-date">{formatDate(account.createdAt)}</span>
              </div>
            </li>
          ))}
        </ul>
      )}
    </div>
  )
}

export default AccountsView
