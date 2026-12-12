from aid.server import is_docs_enabled

# 서버 설정(/docs 켜기·끄기)을 확인하는 테스트

# docs관련
# ENABLE_DOCS가 "true"면 문서 화면을 켜는지 확인
def test_docs_enabled_when_env_true(monkeypatch):
    monkeypatch.setenv("ENABLE_DOCS", "true")

    assert is_docs_enabled() is True

# ENABLE_DOCS가 없으면 문서 화면을 끄는지 확인
def test_docs_disabled_when_env_missing(monkeypatch):
    monkeypatch.delenv("ENABLE_DOCS", raising=False)

    assert is_docs_enabled() is False

# ENABLE_DOCS가 "true"가 아닌 값이면 끄는지 확인
def test_docs_disabled_when_env_other_value(monkeypatch):
    monkeypatch.setenv("ENABLE_DOCS", "yes")

    assert is_docs_enabled() is False
