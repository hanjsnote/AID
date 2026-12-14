import { useEffect, useState } from 'react'
import { SessionExpiredError } from '../api/authApi'
import { fetchDiagnoses } from '../api/diagnosesApi'
import type { DiagnosisRecord, FeedbackFilter } from '../types/diagnosis'
import RecordCard from './RecordCard'

// 실행 목록 화면 파일. 탭을 고르면 그 목록을 불러와 카드로 보여 줌

// 탭에 쓰는 값·이름·빈 목록 문구
const TABS: { filter: FeedbackFilter; label: string; emptyText: string }[] = [
  {
    filter: 'pending',
    label: '효과 확인 전',
    emptyText: '효과를 확인할 진단이 없어요. 채팅에서 [실행 목록에 추가]로 올려 주세요.',
  },
  { filter: 'done', label: '효과 확인 완료', emptyText: '효과를 확인한 진단이 없어요.' },
]

// 목록의 지금 상태: 불러오는 중 / 실패 / 불러옴
type ListState =
  | { status: 'loading' }
  | { status: 'error'; message: string }
  | { status: 'ok'; records: DiagnosisRecord[] }

// 화면이 받는 값
type RecordsViewProps = {
  // 로그인이 만료됐을 때 부름 (렌더마다 바뀌지 않는 함수여야 함)
  onSessionExpired: () => void
}

// 제목, 탭 두 개, 고른 탭의 진단 목록을 보여 줌
function RecordsView({ onSessionExpired }: RecordsViewProps) {
  const [tab, setTab] = useState<FeedbackFilter>('pending')

  // [다시 시도]를 누른 횟수 (바뀌면 다시 불러옴)
  const [reloadCount, setReloadCount] = useState(0)

  const [list, setList] = useState<ListState>({ status: 'loading' })

  // 화면에 들어오거나 탭을 바꾸면 불러옴. 그 사이 취소된 예전 요청의 응답은 무시
  useEffect(() => {
    const controller = new AbortController()

    const load = async () => {
      try {
        const records = await fetchDiagnoses(tab, controller.signal)
        if (controller.signal.aborted) return
        setList({ status: 'ok', records })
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
  }, [tab, reloadCount, onSessionExpired])

  // 다른 탭을 누르면 이전 목록을 치우고 그 탭을 불러옴. 같은 탭이면 아무것도 하지 않음
  const handleSelectTab = (next: FeedbackFilter) => {
    if (next === tab) return

    setList({ status: 'loading' })
    setTab(next)
  }

  // 같은 탭을 다시 불러옴
  const handleReload = () => {
    setList({ status: 'loading' })
    setReloadCount((count) => count + 1)
  }

  return (
    <div className="records-view">
      <h2 className="records-title">실행 목록</h2>
      <div className="records-tabs">
        {TABS.map(({ filter, label }) => (
          <button
            key={filter}
            type="button"
            className="records-tab"
            aria-pressed={tab === filter}
            onClick={() => handleSelectTab(filter)}
          >
            {label}
          </button>
        ))}
      </div>

      {list.status === 'loading' && <p className="records-empty">불러오는 중…</p>}

      {list.status === 'error' && (
        <div className="records-error">
          <p>{list.message}</p>
          <button type="button" className="records-retry-button" onClick={handleReload}>
            다시 시도
          </button>
        </div>
      )}

      {list.status === 'ok' && list.records.length === 0 && (
        <p className="records-empty">{TABS.find(({ filter }) => filter === tab)?.emptyText}</p>
      )}

      {list.status === 'ok' && list.records.length > 0 && (
        <ul className="records-list">
          {list.records.map((record) => (
            <RecordCard key={record.id} record={record} />
          ))}
        </ul>
      )}
    </div>
  )
}

export default RecordsView
