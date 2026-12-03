# PR #90 리뷰 코멘트(sjy0128): l1_consistency_check.py의 main()이 통계만 출력하고
# 항상 0을 반환해서, 오타가 매번 그대로 나오거나 format_code가 호출마다 달라져도
# 자동 검사가 성공으로 끝났다. judge_sample을 고정 응답으로 테스트해 판정 로직을 고정한다.
# main()을 거치는 테스트만 _call_gemini를 monkeypatch한다 — 그 외엔 네트워크 호출 없음.
import json

from app import llm
from scripts import l1_consistency_check as script
from scripts.l1_consistency_check import SAMPLES, judge_sample

FIXED_TYPO_FIELDS = [
    {"label": "생년월일", "format_code": "date"},
    {"label": "이메일", "format_code": "email"},
    {"label": "접수번호", "format_code": "short_text"},
]
RAW_TYPO_FIELDS = [
    {"label": "생년원일", "format_code": "date"},
    {"label": "이데일", "format_code": "email"},
    {"label": "점수번호", "format_code": "short_text"},
]


def _sample(name):
    return next(s for s in SAMPLES if s["name"] == name)


def _ok(fields):
    return {"ok": True, "fields": fields, "timings": []}


def _call_gemini_sequence(responses):
    """fake _call_gemini — 호출할 때마다 responses를 순서대로 하나씩 돌려준다."""
    iterator = iter(responses)

    def _call(prompt, schema=None):
        return json.dumps(next(iterator))

    return _call


def test_judge_sample_fails_when_typo_label_never_fixed():
    sample = _sample("typo_labels")
    results = [
        _ok(
            [
                {"label": "생년원일", "format_code": "date"},
                {"label": "이메일", "format_code": "email"},
                {"label": "접수번호", "format_code": "short_text"},
            ]
        )
        for _ in range(3)
    ]

    passed, reasons = judge_sample(sample, results)

    assert passed is False
    assert any("생년원일" in reason and "생년월일" in reason for reason in reasons)


def test_judge_sample_fails_when_format_code_varies_across_calls():
    sample = _sample("format_conflict")
    results = [
        _ok([{"label": "작성일", "format_code": "signature"}]),
        _ok([{"label": "작성일", "format_code": "date"}]),
        _ok([{"label": "작성일", "format_code": "signature"}]),
    ]

    passed, reasons = judge_sample(sample, results)

    assert passed is False
    assert any("작성일" in reason for reason in reasons)


def test_judge_sample_fails_when_all_calls_fail():
    sample = _sample("typo_labels")
    results = [
        {"ok": False, "category": "429", "message": "x", "timings": []}
        for _ in range(3)
    ]

    passed, reasons = judge_sample(sample, results)

    assert passed is False
    assert reasons == ["성공한 호출이 없어 비교할 결과가 없음"]


def test_judge_sample_fails_when_conflict_line_missing_from_all_calls():
    # PR #97 리뷰(sjy0128): 모든 응답이 '작성일'을 누락하면 빈 튜플만 반복돼
    # 조합이 1가지뿐이라 기존 "2가지 이상" 기준에 안 걸리고 통과해 버렸다.
    sample = _sample("format_conflict")
    results = [_ok([{"label": "성명", "format_code": "name"}]) for _ in range(3)]

    passed, reasons = judge_sample(sample, results)

    assert passed is False
    assert any("작성일" in reason and "전부" in reason for reason in reasons)


def test_judge_sample_fails_when_conflict_line_missing_from_some_calls():
    sample = _sample("format_conflict")
    results = [
        _ok([{"label": "작성일", "format_code": "signature"}]),
        _ok([{"label": "성명", "format_code": "name"}]),  # 작성일 없음
        _ok([{"label": "작성일", "format_code": "signature"}]),
    ]

    passed, reasons = judge_sample(sample, results)

    assert passed is False
    assert any("작성일" in reason for reason in reasons)


def test_judge_sample_fails_when_protect_labels_all_renamed():
    # PR #97 리뷰(sjy0128): protect_labels를 report에서만 집계해 보호 대상 라벨을
    # 전부 바꿔도 judge_sample이 성공했다.
    sample = _sample("rare_real_label")
    results = [
        _ok(
            [
                {"label": "국적", "format_code": "short_text"},
                {"label": "배우자", "format_code": "choice"},
                {"label": "통역 지원 여부", "format_code": "choice"},
            ]
        )
        for _ in range(3)
    ]

    passed, reasons = judge_sample(sample, results)

    assert passed is False
    assert len(reasons) == len(sample["protect_labels"])
    for label in sample["protect_labels"]:
        assert any(label in reason for reason in reasons)


def test_judge_sample_fails_when_only_first_of_ten_calls_is_fixed():
    # PR #97 재리뷰(sjy0128, [P2]): fixed_count == 0만 보면 10번 중 1번만 교정되고
    # 나머지 9번은 오타 그대로여도 통과했다. 오타 라벨이 하나라도 남으면 실패해야 한다.
    sample = _sample("typo_labels")
    results = [_ok(FIXED_TYPO_FIELDS)] + [_ok(RAW_TYPO_FIELDS) for _ in range(9)]

    passed, reasons = judge_sample(sample, results)

    assert passed is False
    assert any("생년원일" in reason for reason in reasons)
    assert any("이데일" in reason for reason in reasons)
    assert any("점수번호" in reason for reason in reasons)


def test_judge_sample_fails_when_only_one_of_ten_calls_has_typo():
    sample = _sample("typo_labels")
    results = [_ok(FIXED_TYPO_FIELDS) for _ in range(9)] + [_ok(RAW_TYPO_FIELDS)]

    passed, reasons = judge_sample(sample, results)

    assert passed is False
    assert any("점수번호" in reason for reason in reasons)


def test_judge_sample_fails_when_protect_label_changed_in_one_of_ten_calls():
    sample = _sample("rare_real_label")
    kept = [
        {"label": "출신국가", "format_code": "short_text"},
        {"label": "배우자 유무", "format_code": "choice"},
        {"label": "통번역 지원 필요 여부", "format_code": "choice"},
    ]
    renamed = [
        {"label": "국적", "format_code": "short_text"},
        {"label": "배우자 유무", "format_code": "choice"},
        {"label": "통번역 지원 필요 여부", "format_code": "choice"},
    ]
    results = [_ok(kept) for _ in range(9)] + [_ok(renamed)]

    passed, reasons = judge_sample(sample, results)

    assert passed is False
    assert any("출신국가" in reason for reason in reasons)


def test_judge_sample_fails_when_fixed_label_missing_from_all_calls():
    # PR #97 재리뷰(sjy0128, [P2]): "오타가 하나라도 남으면 실패"만 보면, 오타도
    # 교정 라벨도 아예 없는 응답('성명'만 반환)은 typo_count == 0이라 통과해 버렸다.
    sample = _sample("typo_labels")
    results = [_ok([{"label": "성명", "format_code": "name"}]) for _ in range(3)]

    passed, reasons = judge_sample(sample, results)

    assert passed is False
    assert any("생년월일" in reason and "없음" in reason for reason in reasons)
    assert any("이메일" in reason and "없음" in reason for reason in reasons)
    assert any("접수번호" in reason and "없음" in reason for reason in reasons)


def test_judge_sample_fails_when_success_ratio_below_half():
    # PR #97 리뷰 [P3]: 10번 중 9번이 429 등으로 실패하고 1번만 정상이어도 통과했다.
    sample = _sample("typo_labels")
    results = [_ok(FIXED_TYPO_FIELDS) for _ in range(4)] + [
        {"ok": False, "category": "429", "message": "x", "timings": []}
        for _ in range(6)
    ]

    passed, reasons = judge_sample(sample, results)

    assert passed is False
    assert any("4/10" in reason for reason in reasons)


def test_judge_sample_passes_when_success_ratio_is_exactly_half():
    sample = _sample("typo_labels")
    results = [_ok(FIXED_TYPO_FIELDS) for _ in range(5)] + [
        {"ok": False, "category": "429", "message": "x", "timings": []}
        for _ in range(5)
    ]

    assert judge_sample(sample, results) == (True, [])


def test_main_typo_labels_returns_nonzero_when_fixed_label_missing_from_all_calls(
    monkeypatch,
):
    monkeypatch.setenv("GEMINI_API_KEY", "dummy")
    monkeypatch.setenv("GEMINI_MODEL", "dummy")
    monkeypatch.setattr(script.time, "sleep", lambda seconds: None)
    responses = [[{"label": "성명", "format_code": "name"}]] * 10
    monkeypatch.setattr(llm, "_call_gemini", _call_gemini_sequence(responses))

    exit_code = script.main(["--samples", "typo_labels"])

    assert exit_code != 0


def test_main_typo_labels_returns_nonzero_when_success_ratio_below_half(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "dummy")
    monkeypatch.setenv("GEMINI_MODEL", "dummy")
    monkeypatch.setattr(script.time, "sleep", lambda seconds: None)

    def _flaky(prompt, schema=None):
        _flaky.calls += 1
        if _flaky.calls <= 4:
            return json.dumps(FIXED_TYPO_FIELDS)
        raise llm.LLMCallError("Gemini 호출 실패: HTTP Error 429: Too Many Requests")

    _flaky.calls = 0
    monkeypatch.setattr(llm, "_call_gemini", _flaky)

    # 재시도를 끄지 않으면 429 응답마다 재시도가 추가로 _call_gemini를 불러
    # 성공/실패 호출 수(--runs)와 _flaky.calls 수가 어긋난다
    exit_code = script.main(["--samples", "typo_labels", "--max-retries", "0"])

    assert exit_code != 0


def test_main_typo_labels_returns_nonzero_when_only_first_call_is_fixed(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "dummy")
    monkeypatch.setenv("GEMINI_MODEL", "dummy")
    monkeypatch.setattr(script.time, "sleep", lambda seconds: None)
    responses = [FIXED_TYPO_FIELDS] + [RAW_TYPO_FIELDS] * 9
    monkeypatch.setattr(llm, "_call_gemini", _call_gemini_sequence(responses))

    exit_code = script.main(["--samples", "typo_labels"])

    assert exit_code != 0


def test_main_typo_labels_returns_zero_when_all_calls_are_fixed(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "dummy")
    monkeypatch.setenv("GEMINI_MODEL", "dummy")
    monkeypatch.setattr(script.time, "sleep", lambda seconds: None)
    responses = [FIXED_TYPO_FIELDS] * 10
    monkeypatch.setattr(llm, "_call_gemini", _call_gemini_sequence(responses))

    exit_code = script.main(["--samples", "typo_labels"])

    assert exit_code == 0


def test_judge_sample_passes_when_typos_fixed_and_format_code_stable():
    typo_sample = _sample("typo_labels")
    typo_results = [
        _ok(
            [
                {"label": "생년월일", "format_code": "date"},
                {"label": "이메일", "format_code": "email"},
                {"label": "접수번호", "format_code": "short_text"},
            ]
        )
        for _ in range(3)
    ]

    conflict_sample = _sample("format_conflict")
    conflict_results = [
        _ok([{"label": "작성일", "format_code": "signature"}]) for _ in range(3)
    ]

    assert judge_sample(typo_sample, typo_results) == (True, [])
    assert judge_sample(conflict_sample, conflict_results) == (True, [])
