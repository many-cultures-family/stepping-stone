# L1 호출 함수 단위 테스트 (app/llm.py). 실제 LLM(OpenAI)을 부르지 않는다 (CLAUDE.md 111행)
import json

import pytest

from app import llm


def test_llm_infer_fields_raises_when_env_not_configured(monkeypatch):
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    monkeypatch.delenv("OPENAI_MODEL", raising=False)

    with pytest.raises(llm.LLMCallError):
        llm.infer_fields(masked_text="문서 내용", language="vi")


def test_llm_infer_fields_raises_on_non_json_response(monkeypatch):
    monkeypatch.setattr(llm, "_call_llm", lambda prompt: "이건 JSON이 아니다")

    with pytest.raises(llm.LLMCallError):
        llm.infer_fields(masked_text="문서 내용", language="vi")


def test_llm_infer_fields_returns_parsed_list(monkeypatch):
    fake_fields = [
        {
            "label": "보호자 연락처",
            "format_code": "phone",
            "required": True,
            "prior_info_key": "phone",
            "description": "보호자 전화번호를 적습니다",
            "bbox": {"page": 1, "x": 0.1, "y": 0.3, "w": 0.4, "h": 0.04},
        }
    ]
    monkeypatch.setattr(llm, "_call_llm", lambda prompt: json.dumps(fake_fields))

    result = llm.infer_fields(masked_text="문서 내용", language="vi")

    assert result == fake_fields


# F-02 리뷰: L1 출력을 믿지 말고 검증한다
def test_llm_infer_fields_rejects_non_dict_item(monkeypatch):
    monkeypatch.setattr(llm, "_call_llm", lambda prompt: json.dumps(["문자열 항목"]))

    with pytest.raises(llm.LLMCallError):
        llm.infer_fields(masked_text="문서 내용", language="vi")


def test_llm_infer_fields_rejects_required_as_string(monkeypatch):
    fake_fields = [
        {
            "label": "이름",
            "format_code": "name",
            "required": "false",  # 참거짓이 아닌 문자열 — truthy라 True로 오저장될 뻔했다
            "description": "이름을 적습니다",
            "bbox": {"page": 1, "x": 0, "y": 0, "w": 0.1, "h": 0.1},
        }
    ]
    monkeypatch.setattr(llm, "_call_llm", lambda prompt: json.dumps(fake_fields))

    with pytest.raises(llm.LLMCallError):
        llm.infer_fields(masked_text="문서 내용", language="vi")


def test_llm_infer_fields_rejects_options_not_a_list(monkeypatch):
    fake_fields = [
        {
            "label": "선택형",
            "format_code": "choice",
            "required": True,
            "description": "하나를 고르세요",
            "options": "보기1,보기2",
            "bbox": {"page": 1, "x": 0, "y": 0, "w": 0.1, "h": 0.1},
        }
    ]
    monkeypatch.setattr(llm, "_call_llm", lambda prompt: json.dumps(fake_fields))

    with pytest.raises(llm.LLMCallError):
        llm.infer_fields(masked_text="문서 내용", language="vi")


# F-02 리뷰: 재분석 때 표시 안 한 항목이 응답에서 빠지면(= 사라지면) 거절한다
def test_llm_infer_fields_rejects_reanalysis_response_with_dropped_items(monkeypatch):
    existing_fields = [
        {"id": 1, "label": "항목1"},
        {"id": 2, "label": "항목2"},
    ]
    # L1이 flagged 항목 하나만 돌려주고 나머지를 빠뜨린 경우
    short_response = [
        {
            "label": "항목1(재추론)",
            "format_code": "name",
            "required": True,
            "description": "설명",
            "bbox": {"page": 1, "x": 0, "y": 0, "w": 0.1, "h": 0.1},
        }
    ]
    monkeypatch.setattr(llm, "_call_llm", lambda prompt: json.dumps(short_response))

    with pytest.raises(llm.LLMCallError):
        llm.infer_fields(
            masked_text="문서 내용",
            language="vi",
            existing_fields=existing_fields,
            flagged_field_ids=[1],
        )


# ── _call_llm: OpenAI Chat Completions 요청·응답 (AI-plan #161 안건 1 a~c) ──
# 실제 OpenAI는 부르지 않고 urllib.request.urlopen을 가짜로 바꾼다


class _FakeResponse:
    def __init__(self, body):
        self._body = body

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def read(self):
        return (
            self._body
            if isinstance(self._body, bytes)
            else json.dumps(self._body).encode()
        )


def _chat_reply(content, finish_reason="stop", refusal=None):
    message = {"role": "assistant", "content": content, "refusal": refusal}
    return {
        "choices": [{"index": 0, "message": message, "finish_reason": finish_reason}]
    }


@pytest.fixture
def openai_env(monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "sk-test-secret")
    monkeypatch.setenv("OPENAI_MODEL", "gpt-5.4-mini")


@pytest.fixture
def fake_urlopen(monkeypatch):
    """응답(dict·bytes) 또는 예외를 정해 두면 그대로 돌려준다. 보낸 요청은 captured에 남는다"""
    state = {"reply": _chat_reply("{}"), "captured": {}}

    def _urlopen(request, timeout=None):
        state["captured"].update(
            url=request.full_url,
            headers={k.lower(): v for k, v in request.header_items()},
            body=json.loads(request.data),
            timeout=timeout,
        )
        if isinstance(state["reply"], Exception):
            raise state["reply"]
        return _FakeResponse(state["reply"])

    monkeypatch.setattr("app.llm.urllib.request.urlopen", _urlopen)
    return state


def test_call_llm_sends_openai_chat_request_with_strict_schema(
    openai_env, fake_urlopen
):
    fake_urlopen["reply"] = _chat_reply(json.dumps({"items": []}))

    llm._call_llm("프롬프트")

    sent = fake_urlopen["captured"]
    assert sent["url"] == "https://api.openai.com/v1/chat/completions"
    assert sent["headers"]["authorization"] == "Bearer sk-test-secret"
    assert sent["timeout"] == llm.LLM_TIMEOUT_SECONDS
    body = sent["body"]
    assert body["model"] == "gpt-5.4-mini"
    assert body["messages"] == [{"role": "user", "content": "프롬프트"}]
    response_format = body["response_format"]
    assert response_format["type"] == "json_schema"
    assert response_format["json_schema"]["strict"] is True
    # 최상위 배열은 strict 모드가 받지 않아 {"items": 배열}로 감싸 보낸다
    schema = response_format["json_schema"]["schema"]
    assert schema["type"] == "object"
    assert schema["properties"]["items"] == llm.RESPONSE_SCHEMA
    # temperature·reasoning_effort는 보내지 않는다 (#161 안건 1 g: t75 뒤 결정)
    assert "temperature" not in body
    assert "reasoning_effort" not in body


def test_call_llm_unwraps_array_response_to_json_text(openai_env, fake_urlopen):
    fields = [{"label": "성명", "format_code": "name"}]
    fake_urlopen["reply"] = _chat_reply(
        json.dumps({"items": fields}, ensure_ascii=False)
    )

    assert json.loads(llm._call_llm("프롬프트")) == fields


def test_call_llm_sends_object_schema_unwrapped(openai_env, fake_urlopen):
    fake_urlopen["reply"] = _chat_reply('{"explanation": "풀이"}')

    text = llm._call_llm("프롬프트", schema=llm.EXPLAIN_SCHEMA)

    sent_schema = fake_urlopen["captured"]["body"]["response_format"]["json_schema"][
        "schema"
    ]
    assert sent_schema == llm.EXPLAIN_SCHEMA
    assert json.loads(text) == {"explanation": "풀이"}


def _assert_strict(schema, path="$"):
    """strict 모드 규칙: 객체는 모든 속성이 required에 있고 additionalProperties가 false"""
    types = schema["type"] if isinstance(schema["type"], list) else [schema["type"]]
    assert all(t == t.lower() for t in types), (
        f"{path}: 타입은 소문자 (Gemini식 대문자 아님)"
    )
    assert "nullable" not in schema, f"{path}: 빈 값은 type에 null로 적는다"
    if "object" in types:
        assert schema.get("additionalProperties") is False, path
        assert set(schema["required"]) == set(schema["properties"]), path
        for key, sub in schema["properties"].items():
            _assert_strict(sub, f"{path}.{key}")
    if "array" in types:
        _assert_strict(schema["items"], f"{path}[]")
    if "enum" in schema and "null" in types:
        assert None in schema["enum"], f"{path}: null을 허용하면 enum에도 None"


@pytest.mark.parametrize(
    "name", ["RESPONSE_SCHEMA", "EXPLAIN_SCHEMA", "REVIEW_RESPONSE_SCHEMA"]
)
def test_response_schemas_follow_openai_strict_rules(name):
    _assert_strict(getattr(llm, name))


def _http_error(code, reason):
    import io
    import urllib.error

    return urllib.error.HTTPError(
        "https://api.openai.com/v1/chat/completions",
        code,
        reason,
        {},
        io.BytesIO(b"{}"),
    )


def _timeout_error():
    import urllib.error

    return urllib.error.URLError(TimeoutError("timed out"))


# 실패 종류 → LLMCallError 메시지 앞부분. 호출부는 ':' 앞(원인 종류)만 로그에 남기고 502 LLM_CALL_FAILED로 바꾼다
LLM_FAILURES = [
    pytest.param(
        lambda: _http_error(401, "Unauthorized"), "OpenAI 오류 응답 401", id="401"
    ),
    pytest.param(
        lambda: _http_error(429, "Too Many Requests"), "OpenAI 오류 응답 429", id="429"
    ),
    pytest.param(_timeout_error, "OpenAI 호출 시간 초과", id="timeout"),
    pytest.param(
        lambda: TimeoutError("timed out"), "OpenAI 호출 시간 초과", id="read-timeout"
    ),
    pytest.param(
        lambda: b"<html>not json", "OpenAI 응답이 JSON이 아님", id="broken-body"
    ),
    pytest.param(
        lambda: _chat_reply("이건 JSON이 아니다"),
        "OpenAI 응답이 스키마와 다름",
        id="broken-content",
    ),
    pytest.param(
        lambda: _chat_reply(None, refusal="거절"),
        "OpenAI가 응답을 거절함",
        id="refusal",
    ),
    pytest.param(
        lambda: _chat_reply('{"items": [', finish_reason="length"),
        "OpenAI 응답이 길이 제한으로 잘림",
        id="length",
    ),
    pytest.param(lambda: {"error": "x"}, "OpenAI 응답 형식이 다름", id="no-choices"),
]


@pytest.mark.parametrize(("make_reply", "prefix"), LLM_FAILURES)
def test_call_llm_failures_raise_llm_call_error(
    openai_env, fake_urlopen, make_reply, prefix
):
    fake_urlopen["reply"] = make_reply()

    with pytest.raises(llm.LLMCallError) as exc_info:
        llm._call_llm("프롬프트")

    message = str(exc_info.value)
    assert message.startswith(prefix)
    assert "sk-test-secret" not in message


@pytest.mark.parametrize("missing", ["OPENAI_API_KEY", "OPENAI_MODEL"])
def test_call_llm_raises_without_env(openai_env, fake_urlopen, monkeypatch, missing):
    monkeypatch.delenv(missing)

    with pytest.raises(llm.LLMCallError, match="설정되지 않음"):
        llm._call_llm("프롬프트")
    assert fake_urlopen["captured"] == {}


@pytest.mark.parametrize(
    "make_reply",
    [
        LLM_FAILURES[0].values[0],
        LLM_FAILURES[1].values[0],
        _timeout_error,
        LLM_FAILURES[4].values[0],
    ],
    ids=["401", "429", "timeout", "broken-body"],
)
def test_infer_endpoint_maps_openai_failures_to_502(
    client, db, seed_user_id, openai_env, fake_urlopen, make_reply, caplog
):
    from conftest import insert_document, insert_draft

    draft_id = insert_draft(db, seed_user_id, "수정", "field_check")
    insert_document(db, draft_id, masked_text="문서 내용")
    fake_urlopen["reply"] = make_reply()

    res = client.post(f"/api/drafts/{draft_id}/fields:infer")

    assert res.status_code == 502
    assert res.json()["detail"] == {"code": "LLM_CALL_FAILED"}
    assert "sk-test-secret" not in caplog.text


# 날짜줄('년 월 일')·서명란('(인)')도 입력 항목으로 잡게 지시한다 (2026-11-23 실측: 지시 없이는 L1이 버림)
def test_prompt_asks_for_date_line_and_signature_fields(monkeypatch):
    captured = {}

    def fake_call(prompt):
        captured["prompt"] = prompt
        return "[]"

    monkeypatch.setattr(llm, "_call_llm", fake_call)
    llm.infer_fields(masked_text="@p1 0.45,0.40,0.24,0.02 | 년 월 일", language="vi")

    prompt = captured["prompt"]
    assert "'년 월 일'" in prompt and "date" in prompt
    assert "(인)" in prompt and "signature" in prompt
    assert (
        "signature" in llm.RESPONSE_SCHEMA["items"]["properties"]["format_code"]["enum"]
    )


# 2026-11-23 실측: 스키마에 options가 없어 동의서의 동의 여부 칸 3개가 보기 없이 왔다
def test_schema_has_options_and_prompt_explains_checkboxes(monkeypatch):
    captured = {}

    def fake_call(prompt):
        captured["prompt"] = prompt
        return "[]"

    monkeypatch.setattr(llm, "_call_llm", fake_call)
    llm.infer_fields(
        masked_text="@p1 0.36,0.29,0.28,0.02 | 동의합니다 다 동의하지 않습니다 n",
        language="ko",
    )
    assert llm.RESPONSE_SCHEMA["items"]["properties"]["options"]["type"] == [
        "array",
        "null",
    ]
    assert "□" in captured["prompt"] and "options" in captured["prompt"]


def test_consent_choice_without_options_gets_yes_no(monkeypatch):
    fake_fields = [
        {
            "label": "개인정보 수집 이용 동의",
            "format_code": "choice",
            "required": True,
            "description": "동의 여부",
            "options": None,
            "bbox": {"page": 1, "x": 0.36, "y": 0.29, "w": 0.28, "h": 0.02},
        },
        {
            "label": "자녀와의 관계",
            "format_code": "choice",
            "required": True,
            "description": "관계",
            "bbox": {"page": 1, "x": 0.1, "y": 0.1, "w": 0.1, "h": 0.02},
        },
    ]
    monkeypatch.setattr(llm, "_call_llm", lambda prompt: json.dumps(fake_fields))
    fields = llm.infer_fields(masked_text="문서 내용", language="ko")
    assert fields[0]["options"] == ["동의합니다", "동의하지 않습니다"]
    # 동의가 아닌 선택형은 보기를 지어내지 않는다
    assert fields[1].get("options") is None


# ── L3 서술형 답변 검토 (PR #26 테스트 틀을 form_field_id·masked_text에 맞춤) ──

L3_ANSWERS = [
    {
        "form_field_id": 31,
        "label": "신청 사유",
        "guide_text": "이유를 쓰세요",
        "masked_text": "저는 [이름1]입니다",
    }
]


def _fake_l3(monkeypatch, suggestions, seen=None):
    def fake(prompt, schema=None):
        if seen is not None:
            seen.update(prompt=prompt, schema=schema)
        return (
            json.dumps(suggestions) if not isinstance(suggestions, str) else suggestions
        )

    monkeypatch.setattr(llm, "_call_llm", fake)


def test_review_answers_returns_empty_without_calling_llm_when_no_answers(monkeypatch):
    def fail_if_called(prompt, schema=None):
        raise AssertionError("답변이 없으면 L3을 부르면 안 된다")

    monkeypatch.setattr(llm, "_call_llm", fail_if_called)
    assert llm.review_answers([], language="vi") == []


def test_review_answers_returns_parsed_list(monkeypatch):
    fake = [
        {
            "form_field_id": 31,
            "kind": "맞춤법",
            "suggested_text": "고친 답변",
            "explanation": " 설명 ",
        },
        {"form_field_id": 31, "kind": "보충", "explanation": "더 쓰세요"},
    ]
    seen = {}
    _fake_l3(monkeypatch, fake, seen)
    assert llm.review_answers(L3_ANSWERS, language="vi") == [
        {
            "form_field_id": 31,
            "kind": "맞춤법",
            "suggested_text": "고친 답변",
            "explanation": "설명",
        },
        {
            "form_field_id": 31,
            "kind": "보충",
            "suggested_text": None,
            "explanation": "더 쓰세요",
        },
    ]
    assert seen["schema"] == llm.REVIEW_RESPONSE_SCHEMA


def test_review_prompt_sends_masked_answer_and_token_rule(monkeypatch):
    seen = {}
    _fake_l3(monkeypatch, [], seen)
    llm.review_answers(L3_ANSWERS, language="vi")
    prompt = seen["prompt"]
    assert "저는 [이름1]입니다" in prompt and "이유를 쓰세요" in prompt
    assert "토큰은 글자 하나 바꾸지 말고 그대로 둔다" in prompt
    assert "베트남어" in prompt


@pytest.mark.parametrize(
    "item",
    [
        {
            "form_field_id": 999,
            "kind": "맞춤법",
            "explanation": "설명",
        },  # 보내지 않은 id
        {"form_field_id": True, "kind": "맞춤법", "explanation": "설명"},
        {"form_field_id": 31, "kind": "오타", "explanation": "설명"},  # 허용 목록 밖
        {"form_field_id": 31, "kind": "질문 의도", "explanation": ""},
        {
            "form_field_id": 31,
            "kind": "문법",
            "suggested_text": 3,
            "explanation": "설명",
        },
        "문자열 항목",
    ],
)
def test_review_answers_rejects_bad_item(monkeypatch, item):
    _fake_l3(monkeypatch, [item])
    with pytest.raises(llm.LLMCallError):
        llm.review_answers(L3_ANSWERS, language="vi")


@pytest.mark.parametrize("reply", ["not json", '{"a": 1}'])
def test_review_answers_rejects_non_list(monkeypatch, reply):
    _fake_l3(monkeypatch, reply)
    with pytest.raises(llm.LLMCallError):
        llm.review_answers(L3_ANSWERS, language="vi")


# L1 방향 결정 1절 (AI-plan docs/decisions/l1-direction-and-optional-long-text.md):
# OCR 오타 라벨은 프롬프트에서 바로잡게 한다. 실측 사례: 생년원일·이데일·점수번호
def _captured_l1_prompt(monkeypatch, masked_text, **kwargs):
    captured = {}

    def fake_call(prompt):
        captured["prompt"] = prompt
        return "[]"

    monkeypatch.setattr(llm, "_call_llm", fake_call)
    llm.infer_fields(masked_text=masked_text, language="vi", **kwargs)
    return captured["prompt"]


def test_prompt_asks_to_fix_ocr_typo_labels(monkeypatch):
    prompt = _captured_l1_prompt(monkeypatch, "@p1 0.1,0.2,0.3,0.02 | 생년원일")
    assert "OCR" in prompt and "오타" in prompt
    for typo, fixed in [
        ("생년원일", "생년월일"),
        ("이데일", "이메일"),
        ("점수번호", "접수번호"),
    ]:
        assert typo in prompt and fixed in prompt
    # 고친 라벨도 확정값이 아니다 (R2). 문서에 없는 항목을 지어내지 않게 한다
    assert "새 항목을 만들지" in prompt


def test_reanalysis_prompt_also_asks_to_fix_ocr_typo_labels(monkeypatch):
    existing = [{"id": 1, "label": "생년원일", "format_code": "date"}]

    def fake_call(prompt):
        fake_call.prompt = prompt
        return json.dumps(
            [
                {
                    "label": "생년월일",
                    "format_code": "date",
                    "required": True,
                    "prior_info_key": "birth_date",
                    "description": "설명",
                    "bbox": {"page": 1, "x": 0.1, "y": 0.2, "w": 0.3, "h": 0.02},
                }
            ]
        )

    monkeypatch.setattr(llm, "_call_llm", fake_call)
    llm.infer_fields(
        masked_text="@p1 0.1,0.2,0.3,0.02 | 생년원일",
        language="vi",
        existing_fields=existing,
        flagged_field_ids=[1],
    )
    assert "오타" in fake_call.prompt


# L1 방향 결정 1절: 같은 입력에 형식이 바뀌는 문제는 temperature가 아니라 프롬프트의 형식 규칙으로 잡는다
def test_prompt_fixes_format_code_rules(monkeypatch):
    captured = {}

    def fake_call(prompt):
        captured["prompt"] = prompt
        return "[]"

    monkeypatch.setattr(llm, "_call_llm", fake_call)
    llm.infer_fields(masked_text="@p1 0.1,0.2,0.3,0.02 | 연락처", language="vi")
    prompt = captured["prompt"]

    assert "format_code 고르는 규칙" in prompt
    # 형식마다 고르는 기준이 하나씩 있다
    for code in llm.FORMAT_CODES:
        assert f"{code}:" in prompt
    # 항목 순서·label 모양도 정해 둔다
    assert "문서에 나오는 순서" in prompt
    assert "콜론" in prompt
