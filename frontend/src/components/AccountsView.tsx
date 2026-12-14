import { useEffect, useRef, useState, type SubmitEvent } from 'react'
import { activateAccount, createAccount, deactivateAccount, fetchAccounts } from '../api/adminApi'
import { SessionExpiredError } from '../api/authApi'
import type { Account } from '../types/account'
import ConfirmModal from './ConfirmModal'

// 마스터 전용 계정 관리 화면 파일. 직원 계정을 추가하는 폼과 전체 계정 목록을 보여 주고,
// 직원 계정을 비활성화·재활성화함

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

// 확인 모달에서 묻는 동작과 대상 계정
type ModalTarget = { action: 'deactivate' | 'activate'; account: Account }

// 동작과 대상에 맞는 모달 문구와 확인 버튼 색을 돌려줌
function getModalContent({ action, account }: ModalTarget) {
  if (action === 'deactivate') {
    return {
      title: '계정 비활성화',
      message: `${account.username} 계정을 비활성화할까요? 바로 로그아웃되고 더 이상 로그인할 수 없어요. 진단·실행 목록·인사이트 통계 기록은 그대로 남아요.`,
      confirmText: '비활성화',
      confirmVariant: 'danger' as const,
    }
  }

  return {
    title: '계정 다시 활성화',
    message: `${account.username} 계정을 다시 활성화할까요? 이전 비밀번호로 로그인할 수 있어요.`,
    confirmText: '활성화',
    confirmVariant: 'primary' as const,
  }
}

// 화면이 받는 값
type AccountsViewProps = {
  // 로그인이 만료됐을 때 부름 (렌더마다 바뀌지 않는 함수여야 함)
  onSessionExpired: () => void
}

// 제목, 직원 추가 폼, 계정 목록, 확인 모달을 보여 줌
function AccountsView({ onSessionExpired }: AccountsViewProps) {
  // 다시 불러오기를 요청한 횟수 (바뀌면 다시 불러옴)
  const [reloadCount, setReloadCount] = useState(0)

  const [list, setList] = useState<AccountsState>({ status: 'loading' })

  // 확인 모달에서 묻는 중인 동작과 대상 (null이면 모달이 닫혀 있음)
  const [modal, setModal] = useState<ModalTarget | null>(null)

  // 모달의 요청이 진행 중인지
  const [isModalSubmitting, setIsModalSubmitting] = useState(false)

  // 요청에 실패했을 때 모달에 보여 줄 문구
  const [modalError, setModalError] = useState('')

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

  // 이전 실패 문구를 지우고 확인 모달을 엶
  const handleOpenModal = (action: ModalTarget['action'], account: Account) => {
    setModalError('')
    setModal({ action, account })
  }

  // 모달을 닫음. 실패한 뒤에 닫으면 바뀐 상태가 있을 수 있어 목록을 다시 불러옴
  const handleCancelModal = () => {
    if (modalError) setReloadCount((count) => count + 1)
    setModal(null)
    setModalError('')
  }

  // 모달의 동작을 처리. 성공하면 목록을 다시 불러오고, 세션 만료면 로그인 화면으로, 그 밖의 실패면 모달에 안내
  const handleConfirmModal = async () => {
    if (!modal) return
    const { action } = modal
    const targetId = modal.account.id

    setIsModalSubmitting(true)
    setModalError('')

    try {
      if (action === 'deactivate') await deactivateAccount(targetId)
      else await activateAccount(targetId)
      setModal(null)
      setReloadCount((count) => count + 1)
    } catch (error) {
      if (error instanceof SessionExpiredError) {
        setModal(null)
        onSessionExpired()
      } else {
        setModalError((error as Error).message)
      }
    } finally {
      setIsModalSubmitting(false)
    }
  }

  const modalContent = modal && getModalContent(modal)

  return (
    <div className="records-view accounts-view">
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
              {account.role !== 'master' && (
                <button
                  type="button"
                  className="account-action-button"
                  onClick={() =>
                    handleOpenModal(account.isActive ? 'deactivate' : 'activate', account)
                  }
                >
                  {account.isActive ? '비활성화' : '다시 활성화'}
                </button>
              )}
            </li>
          ))}
        </ul>
      )}

      {modalContent && (
        <ConfirmModal
          isOpen
          title={modalContent.title}
          message={modalContent.message}
          confirmText={modalContent.confirmText}
          cancelText="취소"
          confirmVariant={modalContent.confirmVariant}
          onConfirm={handleConfirmModal}
          onCancel={handleCancelModal}
          isConfirming={isModalSubmitting}
          errorMessage={modalError}
        />
      )}
    </div>
  )
}

export default AccountsView
