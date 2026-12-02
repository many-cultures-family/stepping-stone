"""L1(app/llm.infer_fields) 오타 교정·형식 일관성을 실제 Gemini 호출로 측정한다.

pytest 기본 실행(pytest.ini testpaths = tests)에 안 걸리게 scripts/ 에 둔다.
GEMINI_API_KEY·GEMINI_MODEL은 환경 변수로만 읽고, 값은 이 스크립트가 출력·저장하지 않는다.

사용법 (backend/ 에서, venv 활성화 후):
  GEMINI_API_KEY=... GEMINI_MODEL=... python -m scripts.l1_consistency_check
  GEMINI_API_KEY=... GEMINI_MODEL=... python -m scripts.l1_consistency_check --runs 20 --samples typo_labels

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

from app import llm

BACKEND_DIR = Path(__file__).resolve().parent.parent
FIXTURES_DIR = BACKEND_DIR / "tests" / "fixtures" / "llm_samples"

# 무료 등급 Gemini 쿼터가 분당 요청 수를 엄격히 제한해 연속 호출이면 곧바로
# 429(Too Many Requests)가 난다. 호출 사이 기본 대기(--sleep)와 429/503
# 재시도(--max-retries, --retry-delay)로 쿼터 창을 피해 간다.
RETRYABLE_STATUS_CODES = ("429", "503")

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
    attempt = 0
    while True:
        try:
            return llm.infer_fields(masked_text=text, language=language)
        except llm.LLMCallError as exc:
            retryable = any(code in str(exc) for code in RETRYABLE_STATUS_CODES)
            if not retryable or attempt >= max_retries:
                raise
            attempt += 1
            print(f"    재시도 {attempt}/{max_retries} ({exc}) — {retry_delay}초 대기")
            time.sleep(retry_delay)


def run_sample(sample, runs, language, sleep_seconds, max_retries, retry_delay):
    text = load_sample_text(sample["file"])
    results = []
    for i in range(runs):
        if i > 0:
            time.sleep(sleep_seconds)
        try:
            fields = call_with_retry(text, language, max_retries, retry_delay)
        except llm.LLMCallError as exc:
            category = classify_failure(str(exc))
            print(f"  [{i + 1}/{runs}] 호출 실패({category}): {exc}")
            results.append({"ok": False, "category": category, "message": str(exc)})
            continue
        results.append({"ok": True, "fields": fields})
        print(f"  [{i + 1}/{runs}] 항목 {len(fields)}개: {summarize_fields(fields)}")
    return results


def report_sample(sample, results):
    ok = [r["fields"] for r in results if r["ok"]]
    failed = [r for r in results if not r["ok"]]
    print(f"  성공 {len(ok)}/{len(results)}회")
    if failed:
        failure_counts = Counter(r["category"] for r in failed)
        print(f"  실패 유형별 개수: {dict(failure_counts)}")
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

    if not os.environ.get("GEMINI_API_KEY") or not os.environ.get("GEMINI_MODEL"):
        print(
            "GEMINI_API_KEY 또는 GEMINI_MODEL 환경 변수가 없습니다. "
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
    print(f"모델: {os.environ['GEMINI_MODEL']}")
    print(
        f"샘플 {len(samples)}개 x {args.runs}회 = 총 {total_calls}회 Gemini 호출 예정"
        f" (호출 사이 {args.sleep}초 대기, 429/503은 최대 {args.max_retries}회 재시도)\n"
    )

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
        print()

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
