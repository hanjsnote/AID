import { useEffect, useId, type ReactNode } from 'react'

// 확인·취소를 묻는 모달 컴포넌트 파일 (여러 기능에서 같이 씀)

// 모달이 받는 값: 열림 여부, 문구, 확인·취소 동작, 요청 중 여부, 실패 안내 문구, 확인 버튼 색
type ConfirmModalProps = {
  isOpen: boolean
  title: string
  message: string
  confirmText: string
  cancelText: string
  onConfirm: () => void
  onCancel: () => void
  isConfirming: boolean
  errorMessage?: string
  // danger는 빨간 버튼, primary는 검정 버튼
  confirmVariant?: 'danger' | 'primary'
  // 본문 문구 아래에 더 보여 줄 내용 (입력칸 등)
  children?: ReactNode
  // true면 취소 버튼을 그리지 않음
  hideCancel?: boolean
}

// 화면을 덮는 확인 창. 바깥 클릭·Esc·취소 버튼으로 닫히며, 요청 중에는 닫히지 않음
function ConfirmModal({
  isOpen,
  title,
  message,
  confirmText,
  cancelText,
  onConfirm,
  onCancel,
  isConfirming,
  errorMessage,
  confirmVariant = 'danger',
  children,
  hideCancel = false,
}: ConfirmModalProps) {
  // 모달 상자와 제목을 연결하는 id
  const titleId = useId()

  // 모달이 열려 있을 때만 Esc 감시를 켜고, 닫히면 해제
  useEffect(() => {
    if (!isOpen) return

    const handleKeyDown = (event: KeyboardEvent) => {
      if (event.key === 'Escape' && !isConfirming) onCancel()
    }

    document.addEventListener('keydown', handleKeyDown)

    return () => {
      document.removeEventListener('keydown', handleKeyDown)
    }
  }, [isOpen, isConfirming, onCancel])

  if (!isOpen) return null

  // 모달 바깥을 누르면 닫음 (요청 중에는 무시)
  const handleOverlayClick = () => {
    if (!isConfirming) onCancel()
  }

  return (
    <div className="modal-overlay" onClick={handleOverlayClick}>
      <div
        className="modal"
        role="dialog"
        aria-modal="true"
        aria-labelledby={titleId}
        onClick={(event) => event.stopPropagation()}
      >
        <h2 id={titleId} className="modal-title">
          {title}
        </h2>
        <p className="confirm-message">{message}</p>
        {children}
        {errorMessage && <p className="confirm-error">{errorMessage}</p>}
        <div className="confirm-buttons">
          {!hideCancel && (
            <button
              type="button"
              className="confirm-cancel-button"
              disabled={isConfirming}
              onClick={onCancel}
            >
              {cancelText}
            </button>
          )}
          <button
            type="button"
            className={
              confirmVariant === 'primary'
                ? 'confirm-ok-button confirm-ok-button-primary'
                : 'confirm-ok-button'
            }
            disabled={isConfirming}
            onClick={onConfirm}
          >
            {confirmText}
          </button>
        </div>
      </div>
    </div>
  )
}

export default ConfirmModal
