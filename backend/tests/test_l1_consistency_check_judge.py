# PR #90 리뷰 코멘트(sjy0128): l1_consistency_check.py의 main()이 통계만 출력하고
# 항상 0을 반환해서, 오타가 매번 그대로 나오거나 format_code가 호출마다 달라져도
# 자동 검사가 성공으로 끝났다. judge_sample을 고정 응답으로 테스트해 판정 로직을 고정한다.
# 네트워크 호출은 하지 않는다.
from scripts.l1_consistency_check import SAMPLES, judge_sample


def _sample(name):
    return next(s for s in SAMPLES if s["name"] == name)


def _ok(fields):
    return {"ok": True, "fields": fields, "timings": []}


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
