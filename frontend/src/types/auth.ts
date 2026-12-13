// 로그인한 사용자의 정보 모양을 정의한 파일

// 서버(/api/auth/me)가 돌려주는 현재 사용자
export type CurrentUser = {
  username: string
  role: 'master' | 'staff'
}
