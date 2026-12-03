import { useState, type SubmitEvent } from 'react'

// 비밀번호를 입력받는 화면 파일

// 부모(App)에게서 받는 값
type PasswordFormProps = {
  onSubmit: (password: string) => void
  errorMessage: string
}

// 비밀번호 입력창을 보여주고, 입력한 값을 부모에게 전달
function PasswordForm(props: PasswordFormProps) {
  const [password, setPassword] = useState('')

  // 확인 버튼이나 Enter를 누르면 실행
  const handleSubmit = (event: SubmitEvent) => {
    event.preventDefault()
    if (!password.trim()) return

    props.onSubmit(password.trim())
  }

  return (
    <form className="password-form" onSubmit={handleSubmit}>
      <input
        type="password"
        value={password}
        onChange={(event) => setPassword(event.target.value)}
        placeholder="비밀번호"
      />
      <button type="submit">확인</button>
      {props.errorMessage && <p>{props.errorMessage}</p>}
    </form>
  )
}

export default PasswordForm