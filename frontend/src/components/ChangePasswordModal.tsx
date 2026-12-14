import { useState } from 'react'
import { changePassword, SessionExpiredError } from '../api/authApi'
import ConfirmModal from './ConfirmModal'

// 내 비밀번호를 바꾸는 모달 파일. 입력 단계에서 성공하면 같은 모달이 완료 단계로 바뀜

// 모달이 받는 값
type ChangePasswordModalProps = {
  isOpen: boolean
  onClose: () => void
  // 로그인이 만료됐을 때 부름
  onSessionExpired: () => void
}

// 열려 있을 때만 내용을 그림. 닫히면 내용이 사라지면서 입력값·에러·단계도 함께 지워짐
function ChangePasswordModal({ isOpen, ...props }: ChangePasswordModalProps) {
  return isOpen ? <PasswordDialog {...props} /> : null
}

// 입력칸 하나가 받는 값
type PasswordFieldProps = {
  label: string
  value: string
  autoComplete: 'current-password' | 'new-password'
  disabled: boolean
  onChange: (value: string) => void
}

// 이름표가 붙은 비밀번호 입력칸
function PasswordField({ label, value, autoComplete, disabled, onChange }: PasswordFieldProps) {
  return (
    <label className="modal-field">
      {label}
      <input
        type="password"
        value={value}
        autoComplete={autoComplete}
        disabled={disabled}
        onChange={(event) => onChange(event.target.value)}
      />
    </label>
  )
}

// 열려 있는 모달의 내용. 입력값을 관리하고 변경을 요청함
function PasswordDialog({ onClose, onSessionExpired }: Omit<ChangePasswordModalProps, 'isOpen'>) {
  const [currentPassword, setCurrentPassword] = useState('')
  const [newPassword, setNewPassword] = useState('')
  const [confirmPassword, setConfirmPassword] = useState('')

  // 변경을 요청 중인지 저장
  const [isSubmitting, setIsSubmitting] = useState(false)

  // 모달에 보여 줄 실패 문구
  const [errorMessage, setErrorMessage] = useState('')

  // 변경에 성공해 완료 단계인지 저장
  const [isDone, setIsDone] = useState(false)

  // 입력값을 바꾸면서 실패 문구를 지우는 함수를 만듦
  const handleChange = (setValue: (value: string) => void) => (value: string) => {
    setValue(value)
    setErrorMessage('')
  }

  // 새 비밀번호 두 칸이 같으면 서버에 변경을 요청함
  const handleSubmit = async () => {
    if (newPassword !== confirmPassword) {
      setErrorMessage('새 비밀번호가 서로 달라요')
      return
    }

    setIsSubmitting(true)
    setErrorMessage('')

    try {
      await changePassword(currentPassword, newPassword)
      setCurrentPassword('')
      setNewPassword('')
      setConfirmPassword('')
      setIsDone(true)
    } catch (error) {
      if (error instanceof SessionExpiredError) {
        onClose()
        onSessionExpired()
      } else {
        setErrorMessage((error as Error).message)
      }
    } finally {
      setIsSubmitting(false)
    }
  }

  return (
    <ConfirmModal
      isOpen
      title="비밀번호 변경"
      message={
        isDone
          ? '비밀번호를 바꿨어요. 다른 기기에서는 새 비밀번호로 다시 로그인해야 해요.'
          : '바꾸면 다른 기기에서는 로그아웃돼요.'
      }
      confirmText={isDone ? '확인' : '변경'}
      cancelText="취소"
      confirmVariant="primary"
      hideCancel={isDone}
      onConfirm={isDone ? onClose : handleSubmit}
      onCancel={onClose}
      isConfirming={isSubmitting}
      errorMessage={errorMessage}
    >
      {!isDone && (
        <div className="modal-fields">
          <PasswordField
            label="현재 비밀번호"
            value={currentPassword}
            autoComplete="current-password"
            disabled={isSubmitting}
            onChange={handleChange(setCurrentPassword)}
          />
          <PasswordField
            label="새 비밀번호"
            value={newPassword}
            autoComplete="new-password"
            disabled={isSubmitting}
            onChange={handleChange(setNewPassword)}
          />
          <PasswordField
            label="새 비밀번호 확인"
            value={confirmPassword}
            autoComplete="new-password"
            disabled={isSubmitting}
            onChange={handleChange(setConfirmPassword)}
          />
        </div>
      )}
    </ConfirmModal>
  )
}

export default ChangePasswordModal
