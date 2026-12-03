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
