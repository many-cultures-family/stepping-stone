"""L1(app/llm.infer_fields) 오타 교정·형식 일관성을 실제 LLM(OpenAI) 호출로 측정한다.

pytest 기본 실행(pytest.ini testpaths = tests)에 안 걸리게 scripts/ 에 둔다.
OPENAI_API_KEY·OPENAI_MODEL은 환경 변수로만 읽고, 값은 이 스크립트가 출력·저장하지 않는다.

사용법 (backend/ 에서, venv 활성화 후):
  OPENAI_API_KEY=... OPENAI_MODEL=... python -m scripts.l1_consistency_check
  OPENAI_API_KEY=... OPENAI_MODEL=... python -m scripts.l1_consistency_check --runs 20 --samples typo_labels

main과 t50(#87)+t51(#88)을 합친 상태를 비교하려면, backend/app/llm.py만 그 커밋으로
바꿔 두고(예: 로컬에 머지한 브랜치를 체크아웃) 같은 명령을 두 번 돌려 출력을 비교한다.
"""

import argparse
import os
import subprocess
import sys
import time
from collections import Counter
from pathlib import Path
from statistics import median

from app import llm

BACKEND_DIR = Path(__file__).resolve().parent.parent
FIXTURES_DIR = BACKEND_DIR / "tests" / "fixtures" / "llm_samples"

# app/llm.py _call_llm의 20초 urlopen 타임아웃에 근접하는지 보는 기준(초)
NEAR_TIMEOUT_SECONDS = 15

# 분당 요청·토큰 한도를 넘으면 429(Too Many Requests)가 난다 (Gemini 무료 등급 때 만든 장치,
# OpenAI에서도 429·503은 같은 뜻이라 그대로 둔다). 호출 사이 기본 대기(--sleep)와 429/503
# 재시도(--max-retries, --retry-delay)로 쿼터 창을 피해 간다.
RETRYABLE_STATUS_CODES = ("429", "503")

# PR #97 리뷰 [P3](sjy0128): 10번 중 1번만 성공해도 그 1번이 정상이면 통과했다.
# 성공 표본이 너무 적으면 판정 자체가 우연(쿼터 눈치껏 한 번 통과)에 좌우되기
# 쉬우므로, 절반 미만이면 표본이 불충분하다고 보고 실패 처리한다.
MIN_SUCCESS_RATIO = 0.5

SAMPLES = [
    {
        "name": "typo_labels",
        "file": "typo_labels.txt",
        "desc": "OCR 오타 라벨(생년원일·이데일·점수번호) 교정률",
        "typo_targets": {
            "생년원일": "생년월일",
            "이데일": "이메일",
            "점수번호": "접수번호",
        },
    },
    {
        "name": "rare_real_label",
        "file": "rare_real_label.txt",
        "desc": "진짜 낱말이지만 드문 라벨의 과잉교정 여부",
        "protect_labels": ["출신국가", "배우자 유무", "통번역 지원 필요 여부"],
    },
    {
        "name": "format_conflict",
        "file": "format_conflict.txt",
        "desc": "날짜·서명이 한 줄에 있을 때 format_code 일관성",
        "conflict_line_hint": "작성일",
    },
]


def git_commit():
    try:
        return subprocess.check_output(
            ["git", "rev-parse", "--short", "HEAD"], cwd=BACKEND_DIR, text=True
        ).strip()
    except subprocess.CalledProcessError, OSError:
        return "unknown"


def load_sample_text(filename):
    return (FIXTURES_DIR / filename).read_text(encoding="utf-8")


def summarize_fields(fields):
    return [
        {"label": f.get("label"), "format_code": f.get("format_code")} for f in fields
    ]


def classify_failure(message):
    # 재시도 대상(429/503)과 별개로 실패 유형을 집계한다 — read timeout은
    # 쿼터 초과와 증상이 다르므로(응답 자체가 안 옴 vs 바로 거절) 구분해 둔다.
    if "timed out" in message.lower():
        return "timeout"
    if "429" in message:
        return "429"
    if "503" in message:
        return "503"
    return "other"


def call_with_retry(text, language, max_retries, retry_delay):
    """L1을 호출하고 (최종 결과 dict, 시도별 응답 시간 기록 리스트)를 돌려준다.

    재시도로 여러 번 호출해도 예외를 던지지 않고 마지막 시도 결과를 담아 돌려준다 —
    run_sample이 성공/실패와 무관하게 모든 시도의 응답 시간을 모을 수 있게 한다."""
    attempt = 0
    timings = []
    while True:
        start = time.monotonic()
        try:
            fields = llm.infer_fields(masked_text=text, language=language)
        except llm.LLMCallError as exc:
            elapsed = time.monotonic() - start
            category = classify_failure(str(exc))
            timings.append({"ok": False, "elapsed": elapsed, "category": category})
            if category not in RETRYABLE_STATUS_CODES or attempt >= max_retries:
                return {
                    "ok": False,
                    "category": category,
                    "message": str(exc),
                }, timings
            attempt += 1
            print(f"    재시도 {attempt}/{max_retries} ({exc}) — {retry_delay}초 대기")
            time.sleep(retry_delay)
        else:
            elapsed = time.monotonic() - start
            timings.append({"ok": True, "elapsed": elapsed})
            return {"ok": True, "fields": fields}, timings


def run_sample(sample, runs, language, sleep_seconds, max_retries, retry_delay):
    text = load_sample_text(sample["file"])
    results = []
    for i in range(runs):
        if i > 0:
            time.sleep(sleep_seconds)
        result, timings = call_with_retry(text, language, max_retries, retry_delay)
        result["timings"] = timings
        results.append(result)
        if result["ok"]:
            fields = result["fields"]
            last_elapsed = timings[-1]["elapsed"]
            print(
                f"  [{i + 1}/{runs}] 항목 {len(fields)}개 ({last_elapsed:.1f}초):"
                f" {summarize_fields(fields)}"
            )
        else:
            print(
                f"  [{i + 1}/{runs}] 호출 실패({result['category']}): {result['message']}"
            )
    return results


def report_sample(sample, results):
    ok = [r["fields"] for r in results if r["ok"]]
    failed = [r for r in results if not r["ok"]]
    print(f"  성공 {len(ok)}/{len(results)}회")
    if failed:
        failure_counts = Counter(r["category"] for r in failed)
        print(f"  실패 유형별 개수: {dict(failure_counts)}")

    all_timings = [t for r in results for t in r["timings"]]
    success_elapsed = sorted(t["elapsed"] for t in all_timings if t["ok"])
    near_timeout = sum(1 for t in all_timings if t["elapsed"] >= NEAR_TIMEOUT_SECONDS)
    if success_elapsed:
        print(
            f"  성공 호출 응답 시간(초): 최소 {success_elapsed[0]:.1f},"
            f" 중앙값 {median(success_elapsed):.1f}, 최대 {success_elapsed[-1]:.1f}"
        )
    print(
        f"  {NEAR_TIMEOUT_SECONDS}초 이상 걸린 호출(앱 타임아웃 20초 근접):"
        f" {near_timeout}/{len(all_timings)}건(재시도 포함)"
    )

    if not ok:
        return

    counts = Counter(len(r) for r in ok)
    print(f"  항목 수 분포: {dict(counts)}")

    order_signatures = Counter(tuple(f.get("label") for f in r) for r in ok)
    print(f"  라벨 순서·구성 종류: {len(order_signatures)}가지")
    for signature, count in order_signatures.most_common():
        print(f"    {count}회: {signature}")

    for typo, fixed in sample.get("typo_targets", {}).items():
        fixed_count = sum(1 for r in ok if any(f.get("label") == fixed for f in r))
        typo_count = sum(1 for r in ok if any(f.get("label") == typo for f in r))
        other_count = len(ok) - fixed_count - typo_count
        print(
            f"  '{typo}' -> '{fixed}' 교정률: {fixed_count}/{len(ok)}"
            f" (그대로 '{typo}' {typo_count}회, 그 외 라벨 {other_count}회)"
        )

    for label in sample.get("protect_labels", []):
        kept_count = sum(1 for r in ok if any(f.get("label") == label for f in r))
        changed_count = len(ok) - kept_count
        print(
            f"  '{label}' 그대로 유지: {kept_count}/{len(ok)} (과잉교정 의심 {changed_count}회)"
        )

    hint = sample.get("conflict_line_hint")
    if hint:
        combos = []
        for r in ok:
            matched = [f for f in r if hint in (f.get("label") or "")]
            combos.append(
                tuple(sorted((f.get("label"), f.get("format_code")) for f in matched))
            )
        combo_counts = Counter(combos)
        print(f"  '{hint}' 줄의 (label, format_code) 조합: {len(combo_counts)}가지")
        for combo, count in combo_counts.most_common():
            print(f"    {count}회: {combo}")


def judge_sample(sample, results):
    """성공 응답마다 기대 결과를 전부 만족해야 통과한다 — 하나라도 어기면 실패.

    PR #90 리뷰 코멘트(sjy0128): main()이 통계만 출력하고 항상 0을 반환해서
    오타가 매번 그대로 나오거나 format_code가 호출마다 달라져도 자동 검사가
    성공으로 끝났다. (통과 여부, 실패 이유 목록)을 돌려준다 — 통과하면 이유는 빈 리스트.
    """
    ok = [r["fields"] for r in results if r["ok"]]
    reasons = []

    # PR #97 리뷰 [P3]: 성공 호출이 너무 적으면(쿼터 문제로 1번만 통과해도 그
    # 1번이 정상이면 전체가 통과하던 문제) 표본 부족으로 보고 실패 처리한다.
    if results and ok and len(ok) / len(results) < MIN_SUCCESS_RATIO:
        reasons.append(
            f"성공 호출이 {len(ok)}/{len(results)}건으로 최소 기준"
            f"({MIN_SUCCESS_RATIO:.0%}) 미만"
        )

    if not ok:
        reasons.append("성공한 호출이 없어 비교할 결과가 없음")
        return False, reasons

    for typo, fixed in sample.get("typo_targets", {}).items():
        # 오타 라벨이 하나라도 남거나, 교정된 라벨이 하나라도 없으면 실패.
        # 둘 다 봐야 하는 이유(PR #97 재리뷰 [P2]): 오타만 보면 "성명만 반환"처럼
        # 오타도 교정 라벨도 없는 응답, 또는 다른 교정 라벨만 누락된 응답을 놓친다.
        typo_count = sum(1 for r in ok if any(f.get("label") == typo for f in r))
        if typo_count > 0:
            reasons.append(
                f"'{typo}' 오타 라벨이 성공 호출 {len(ok)}건 중 {typo_count}건에서 남음"
                f"(-> '{fixed}'로 교정 안 됨)"
            )
        fixed_missing_count = sum(
            1 for r in ok if not any(f.get("label") == fixed for f in r)
        )
        if fixed_missing_count > 0:
            reasons.append(
                f"교정된 라벨 '{fixed}'가 성공 호출 {len(ok)}건 중"
                f" {fixed_missing_count}건에서 없음"
            )

    hint = sample.get("conflict_line_hint")
    if hint:
        missing_count = sum(
            1 for r in ok if not any(hint in (f.get("label") or "") for f in r)
        )
        if missing_count == len(ok):
            reasons.append(f"'{hint}' 줄이 성공 호출 {len(ok)}건 전부에서 빠짐")
        elif missing_count > 0:
            reasons.append(
                f"'{hint}' 줄이 성공 호출 {len(ok)}건 중 {missing_count}건에서 빠짐"
            )

        # 빠진 응답은 위에서 이미 잡았으니, 있는 응답들끼리 형식이 같은지만 본다
        combos = set()
        for r in ok:
            matched = [f for f in r if hint in (f.get("label") or "")]
            if matched:
                combos.add(
                    tuple(
                        sorted((f.get("label"), f.get("format_code")) for f in matched)
                    )
                )
        if len(combos) >= 2:
            reasons.append(
                f"'{hint}' 줄의 (label, format_code) 조합이 호출마다 달라짐: {sorted(combos)}"
            )

    for label in sample.get("protect_labels", []):
        # 오타 판정과 같은 기준: 성공 응답 중 하나라도 원래 이름으로 안 나오면 실패
        missing_count = sum(
            1 for r in ok if not any(f.get("label") == label for f in r)
        )
        if missing_count > 0:
            reasons.append(
                f"'{label}' 라벨이 성공 호출 {len(ok)}건 중 {missing_count}건에서"
                " 원래 이름으로 안 나타남(과잉교정 또는 누락 의심)"
            )

    return not reasons, reasons


def parse_args(argv):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--runs", type=int, default=10, help="샘플별 반복 호출 횟수 (기본 10)"
    )
    parser.add_argument(
        "--samples",
        nargs="*",
        default=None,
        help="돌릴 샘플 이름만 고르기 (기본: 전체 — {})".format(
            ", ".join(s["name"] for s in SAMPLES)
        ),
    )
    parser.add_argument(
        "--language", default="ko", help="L1에 보낼 language 코드 (기본 ko)"
    )
    parser.add_argument(
        "--sleep",
        type=float,
        default=20.0,
        help="같은 샘플 안 호출 사이 대기 초 (기본 20 — 무료 쿼터 분당 제한 회피)",
    )
    parser.add_argument(
        "--max-retries",
        type=int,
        default=5,
        help="429/503 응답 재시도 최대 횟수 (기본 5)",
    )
    parser.add_argument(
        "--retry-delay",
        type=float,
        default=30.0,
        help="재시도 전 대기 초 (기본 30)",
    )
    return parser.parse_args(argv)


def main(argv=None):
    args = parse_args(argv)

    if not os.environ.get("OPENAI_API_KEY") or not os.environ.get("OPENAI_MODEL"):
        print(
            "OPENAI_API_KEY 또는 OPENAI_MODEL 환경 변수가 없습니다. "
            "이 스크립트는 그 값을 출력·저장하지 않으니 호출 전에 셸에서 설정하세요.",
            file=sys.stderr,
        )
        return 1

    samples = [s for s in SAMPLES if not args.samples or s["name"] in args.samples]
    if not samples:
        print(f"'{args.samples}'에 맞는 샘플이 없습니다.", file=sys.stderr)
        return 1

    total_calls = len(samples) * args.runs
    print(f"커밋: {git_commit()}")
    print(f"모델: {os.environ['OPENAI_MODEL']}")
    print(
        f"샘플 {len(samples)}개 x {args.runs}회 = 총 {total_calls}회 LLM 호출 예정"
        f" (호출 사이 {args.sleep}초 대기, 429/503은 최대 {args.max_retries}회 재시도)\n"
    )

    all_passed = True
    for sample in samples:
        print(f"=== {sample['name']} — {sample['desc']} ({args.runs}회) ===")
        results = run_sample(
            sample,
            args.runs,
            args.language,
            args.sleep,
            args.max_retries,
            args.retry_delay,
        )
        report_sample(sample, results)
        passed, reasons = judge_sample(sample, results)
        if passed:
            print("  판정: 통과")
        else:
            print(f"  판정: 실패 — {'; '.join(reasons)}")
            all_passed = False
        print()

    return 0 if all_passed else 1


if __name__ == "__main__":
    raise SystemExit(main())
