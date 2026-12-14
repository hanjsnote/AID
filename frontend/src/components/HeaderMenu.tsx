import { useEffect, useRef, useState } from 'react'

// 헤더 오른쪽의 ⋯ 메뉴 버튼과 드롭다운(로그아웃, 대화 내역 삭제, 마스터용 계정 관리, 비밀번호 변경)

// 메뉴가 받는 값: 항목별 동작과 비활성 여부
type HeaderMenuProps = {
  onLogout: () => void
  isLogoutDisabled: boolean
  onClearMessages: () => void
  isClearDisabled: boolean
  // 마스터일 때만 계정 관리 항목을 보여 줌
  isMaster: boolean
  onOpenAccounts: () => void
  onChangePassword: () => void
}

// ⋯ 버튼을 누르면 메뉴가 열리고, 바깥 클릭·Esc·항목 클릭으로 닫힘
function HeaderMenu({
  onLogout,
  isLogoutDisabled,
  onClearMessages,
  isClearDisabled,
  isMaster,
  onOpenAccounts,
  onChangePassword,
}: HeaderMenuProps) {
  // 메뉴가 열려 있는지 저장
  const [isOpen, setIsOpen] = useState(false)

  // 바깥 클릭인지 판단하기 위한 메뉴 영역
  const wrapperRef = useRef<HTMLDivElement>(null)

  // 메뉴가 열려 있을 때만 바깥 클릭·Esc 감시를 켜고, 닫히면 해제
  useEffect(() => {
    if (!isOpen) return

    const handleMouseDown = (event: MouseEvent) => {
      if (wrapperRef.current && !wrapperRef.current.contains(event.target as Node)) {
        setIsOpen(false)
      }
    }

    const handleKeyDown = (event: KeyboardEvent) => {
      if (event.key === 'Escape') setIsOpen(false)
    }

    document.addEventListener('mousedown', handleMouseDown)
    document.addEventListener('keydown', handleKeyDown)

    return () => {
      document.removeEventListener('mousedown', handleMouseDown)
      document.removeEventListener('keydown', handleKeyDown)
    }
  }, [isOpen])

  // 로그아웃 항목을 누르면 메뉴를 닫고 로그아웃 실행
  const handleLogoutClick = () => {
    setIsOpen(false)
    onLogout()
  }

  // 대화 내역 삭제 항목을 누르면 메뉴를 닫고 삭제 확인을 요청
  const handleClearClick = () => {
    setIsOpen(false)
    onClearMessages()
  }

  // 계정 관리 항목을 누르면 메뉴를 닫고 계정 관리 화면으로 이동
  const handleAccountsClick = () => {
    setIsOpen(false)
    onOpenAccounts()
  }

  // 비밀번호 변경 항목을 누르면 메뉴를 닫고 변경 모달을 요청
  const handlePasswordClick = () => {
    setIsOpen(false)
    onChangePassword()
  }

  return (
    <div className="menu-wrapper" ref={wrapperRef}>
      <button
        type="button"
        className="menu-button"
        aria-label="메뉴"
        aria-haspopup="menu"
        aria-expanded={isOpen}
        onClick={() => setIsOpen((prev) => !prev)}
      >
        ⋯
      </button>
      {isOpen && (
        <div className="menu-dropdown" role="menu">
          <button
            type="button"
            className="menu-item"
            role="menuitem"
            disabled={isLogoutDisabled}
            onClick={handleLogoutClick}
          >
            로그아웃
          </button>
          <button
            type="button"
            className="menu-item"
            role="menuitem"
            disabled={isClearDisabled}
            onClick={handleClearClick}
          >
            대화 내역 삭제
          </button>
          {isMaster && (
            <button
              type="button"
              className="menu-item"
              role="menuitem"
              onClick={handleAccountsClick}
            >
              계정 관리
            </button>
          )}
          <button
            type="button"
            className="menu-item"
            role="menuitem"
            onClick={handlePasswordClick}
          >
            비밀번호 변경
          </button>
        </div>
      )}
    </div>
  )
}

export default HeaderMenu
