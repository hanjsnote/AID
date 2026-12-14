// 계정 관리에서 쓰는 계정 정보 모양을 정의한 파일

// 서버(/api/admin/users)가 돌려주는 계정 1건
export type Account = {
  id: number
  username: string
  role: 'master' | 'staff'
  isActive: boolean
  createdAt: string
}
