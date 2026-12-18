import { useEffect, useLayoutEffect, useRef, useState } from 'react'
import { SessionExpiredError } from '../api/authApi'
import { fetchDiagnoses, removeRecord, revertFeedback, selectFeedback } from '../api/diagnosesApi'
import type { DiagnosisRecord, FeedbackFilter } from '../types/diagnosis'
import ConfirmModal from './ConfirmModal'
import Pagination from './Pagination'
import RecordCard, { type RecordAction } from './RecordCard'

// 실행 목록 화면 파일. 탭을 고르면 그 목록을 불러와 카드로 나눠 보여 주고,
// 카드의 버튼을 누르면 확인 모달을 거쳐 처리한 뒤 목록을 다시 불러옴

// 한 페이지에 보여 주는 카드 개수
const PAGE_SIZE = 10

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

// 확인을 기다리는 동작과 대상 카드
type ModalTarget = { action: RecordAction; record: DiagnosisRecord }

// 효과를 선택할 때 모달 본문 뒤에 붙는 안내
const SELECT_NOTICE = '선택하면 인사이트 통계에 반영되고, 이후에는 마스터만 되돌릴 수 있어요.'

// 동작과 대상 카드에 맞는 모달의 제목·본문·확인 글자·버튼 색을 돌려줌
function getModalContent({ action, record }: ModalTarget) {
  switch (action) {
    case 'effective':
      return {
        title: '효과 있음 선택',
        message: `이 진단에 '효과 있음'을 선택할까요? ${SELECT_NOTICE}`,
        confirmText: '선택',
        confirmVariant: 'primary' as const,
      }
    case 'not_effective':
      return {
        title: '효과 없음 선택',
        message: `이 진단에 '효과 없음'을 선택할까요? ${SELECT_NOTICE}`,
        confirmText: '선택',
        confirmVariant: 'primary' as const,
      }
    case 'remove':
      return {
        title: '실행 목록에서 삭제',
        message: record.feedback
          ? '이 진단을 실행 목록에서 삭제할까요? 선택된 효과도 함께 삭제되고 인사이트 통계에서 빠집니다.'
          : '이 진단을 실행 목록에서 삭제할까요?',
        confirmText: '삭제',
        confirmVariant: 'danger' as const,
      }
    case 'revert':
      return {
        title: '효과 되돌리기',
        message:
          "선택된 효과를 지울까요? 이 진단은 '효과 확인 전'으로 돌아가고 인사이트 통계에서 빠집니다.",
        confirmText: '되돌리기',
        confirmVariant: 'danger' as const,
      }
  }
}

// 동작에 맞는 API를 호출
function runAction(action: RecordAction, diagnosisId: number): Promise<void> {
  if (action === 'remove') return removeRecord(diagnosisId)
  if (action === 'revert') return revertFeedback(diagnosisId)
  return selectFeedback(diagnosisId, action)
}

// 화면이 받는 값
type RecordsViewProps = {
  // 로그인한 사용자가 마스터인지
  isMaster: boolean
  // 로그인이 만료됐을 때 부름 (렌더마다 바뀌지 않는 함수여야 함)
  onSessionExpired: () => void
  // 카드의 대화 보기를 눌렀을 때 그 메시지 id와 진단 id를 넘김
  onOpenMessage: (messageId: number, diagnosisId: number) => void
  // 목록에서 빼기에 성공했을 때 그 진단 id를 넘김
  onRecordRemoved: (diagnosisId: number) => void
}

// 제목, 탭 두 개, 고른 탭의 진단 목록(한 페이지씩), 확인 모달을 보여 줌
function RecordsView(props: RecordsViewProps) {
  const { isMaster, onSessionExpired, onOpenMessage, onRecordRemoved } = props
  const [tab, setTab] = useState<FeedbackFilter>('pending')

  // 다시 불러오기를 요청한 횟수 (바뀌면 다시 불러옴)
  const [reloadCount, setReloadCount] = useState(0)

  // 확인 모달에서 묻는 중인 동작과 대상 (null이면 모달이 닫혀 있음)
  const [modal, setModal] = useState<ModalTarget | null>(null)

  // 모달의 요청이 진행 중인지
  const [isSubmitting, setIsSubmitting] = useState(false)

  // 요청에 실패했을 때 모달에 보여 줄 문구
  const [modalError, setModalError] = useState('')

  const [list, setList] = useState<ListState>({ status: 'loading' })

  // 지금 보고 있는 페이지 (1부터)
  const [page, setPage] = useState(1)

  // 목록이 스크롤되는 영역
  const scrollRef = useRef<HTMLDivElement>(null)

  // 목록이 줄어 지금 페이지가 없어졌으면 마지막 페이지로 맞춤
  if (list.status === 'ok') {
    const lastPage = Math.max(Math.ceil(list.records.length / PAGE_SIZE), 1)
    if (page > lastPage) setPage(lastPage)
  }

  // 페이지가 바뀌면 목록을 맨 위로 올림
  useLayoutEffect(() => {
    if (scrollRef.current) scrollRef.current.scrollTop = 0
  }, [page])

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
    setPage(1)
    setTab(next)
  }

  // 지금 카드와 페이지를 그대로 둔 채 다시 불러옴 (응답이 오면 목록만 바뀜)
  const refreshList = () => {
    setReloadCount((count) => count + 1)
  }

  // 같은 탭을 1페이지부터 다시 불러옴
  const handleReload = () => {
    setList({ status: 'loading' })
    setPage(1)
    refreshList()
  }

  // 이전 실패 문구를 지우고 확인 모달을 엶
  const handleOpenModal = (action: RecordAction, record: DiagnosisRecord) => {
    setModalError('')
    setModal({ action, record })
  }

  // 모달을 닫음. 실패한 뒤에 닫으면 바뀐 상태가 있을 수 있어 목록을 다시 불러옴
  const handleCancelModal = () => {
    if (modalError) refreshList()
    setModal(null)
    setModalError('')
  }

  // 모달의 동작을 처리. 성공하면 목록을 다시 불러오고, 세션 만료면 로그인 화면으로, 그 밖의 실패면 모달에 안내
  const handleConfirmModal = async () => {
    if (!modal) return
    const { action } = modal
    const targetId = modal.record.id

    setIsSubmitting(true)
    setModalError('')

    try {
      await runAction(action, targetId)
      if (action === 'remove') onRecordRemoved(targetId)
      setModal(null)
      refreshList()
    } catch (error) {
      if (error instanceof SessionExpiredError) {
        setModal(null)
        onSessionExpired()
      } else {
        setModalError((error as Error).message)
      }
    } finally {
      setIsSubmitting(false)
    }
  }

  const modalContent = modal && getModalContent(modal)

  return (
    <div className="records-view" ref={scrollRef}>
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
        <>
          <ul className="records-list">
            {list.records.slice((page - 1) * PAGE_SIZE, page * PAGE_SIZE).map((record) => (
              <RecordCard
                key={record.id}
                record={record}
                isMaster={isMaster}
                onAction={(action) => handleOpenModal(action, record)}
                onOpenMessage={onOpenMessage}
              />
            ))}
          </ul>
          <Pagination
            totalPages={Math.ceil(list.records.length / PAGE_SIZE)}
            currentPage={page}
            onPageChange={setPage}
          />
        </>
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
          isConfirming={isSubmitting}
          errorMessage={modalError}
        />
      )}
    </div>
  )
}

export default RecordsView
