import type { MouseEvent, ReactNode } from 'react'
import { VIEW_PATHS, type View } from '../view'

// 화면을 옮기는 링크와 헤더의 [채팅] [실행 목록] [인사이트 통계] 묶음

// 링크 하나가 받는 값: 갈 화면, 누르면 할 동작, 모양, 지금 화면인지 여부
type ViewLinkProps = {
  to: View
  onNavigate: (view: View) => void
  className?: string
  isCurrent?: boolean
  children: ReactNode
}

// 일반 클릭은 페이지를 새로 읽지 않고 화면만 바꾸고, 새 탭 열기 같은 클릭은 브라우저에 맡김
export function ViewLink({ to, onNavigate, className, isCurrent, children }: ViewLinkProps) {
  // 링크를 눌렀을 때 일반 클릭인지 확인하고 화면을 옮김
  const handleClick = (event: MouseEvent<HTMLAnchorElement>) => {
    if (event.button !== 0 || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) {
      return
    }

    event.preventDefault()
    onNavigate(to)
  }

  return (
    <a
      href={VIEW_PATHS[to]}
      className={className}
      aria-current={isCurrent ? 'page' : undefined}
      onClick={handleClick}
    >
      {children}
    </a>
  )
}

// 헤더 링크 묶음이 받는 값: 지금 화면과 이동 동작
type NavLinksProps = {
  view: View
  onNavigate: (view: View) => void
}

// [채팅] [실행 목록] [인사이트 통계] 링크를 보여주고 지금 화면을 표시함
function NavLinks({ view, onNavigate }: NavLinksProps) {
  return (
    <nav className="nav-links">
      <ViewLink to="chat" className="nav-link" isCurrent={view === 'chat'} onNavigate={onNavigate}>
        채팅
      </ViewLink>
      <ViewLink
        to="records"
        className="nav-link"
        isCurrent={view === 'records'}
        onNavigate={onNavigate}
      >
        실행 목록
      </ViewLink>
      <ViewLink
        to="insights"
        className="nav-link"
        isCurrent={view === 'insights'}
        onNavigate={onNavigate}
      >
        인사이트 통계
      </ViewLink>
    </nav>
  )
}

export default NavLinks
