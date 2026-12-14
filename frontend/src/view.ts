// 화면 종류(채팅 / 실행 목록 / 인사이트 통계 / 계정 관리)와 주소의 대응을 정하는 파일

// 화면 값
export type View = 'chat' | 'records' | 'insights' | 'accounts'

// 화면마다의 주소
export const VIEW_PATHS: Record<View, string> = {
  chat: '/',
  records: '/?view=records',
  insights: '/?view=insights',
  accounts: '/?view=accounts',
}

// 주소의 view 값을 읽어 화면을 정함. 모르는 값이면 주소를 "/"로 정리하고 채팅으로 봄
export function readViewFromUrl(): View {
  const value = new URLSearchParams(window.location.search).get('view')
  if (value === 'records') return 'records'
  if (value === 'insights') return 'insights'
  if (value === 'accounts') return 'accounts'

  if (value !== null) window.history.replaceState(null, '', VIEW_PATHS.chat)
  return 'chat'
}
