# F-02 리뷰: LLM 응답(_call_llm 반환값)을 서버가 실제로 어떻게 처리하는지 확인한다.
# tests/test_llm.py와 같은 방식(함수형, 클래스 없음, _call_llm monkeypatch)을 쓰되,
# 여기서는 /api/drafts/{id}/fields:infer 엔드포인트를 통해 llm.infer_fields의 실제 검증
# (_validate_field_shape 등) + app/fields.py의 저장·오류 표시 로직까지 같이 거친다.
# 프롬프트 문자열이나 "LLM이 잘 고쳐 준다"는 가정은 검사하지 않는다 — 주어진 응답에
# 서버가 실제로 하는 일(저장·거절·오류 표시)만 확인한다. 실제 LLM은 부르지 않는다.
import json

import pytest
from conftest import insert_document, insert_draft, insert_form_field

from app import llm

INFER_PATH = "/api/drafts/{}/fields:infer"


def infer(client, draft_id, body=None):
    if body is None:
        return client.post(INFER_PATH.format(draft_id))
    return client.post(INFER_PATH.format(draft_id), json=body)


def _llm_returns(monkeypatch, fields):
    monkeypatch.setattr(llm, "_call_llm", lambda prompt: json.dumps(fields))


# ── 1. 재분석: label만 바뀐 응답이 기존 항목의 id·format_code 매핑을 깨지 않는지 ──
# (재분석은 기존 행을 지우고 새로 넣으므로 id 자체는 보존되지 않는다 — AUTOINCREMENT라서
# 새 id는 항상 이전보다 크다. 여기서 확인하는 것은 "표시 안 한 항목의 format_code가 다른
# 항목 것과 뒤섞이지 않는지"다)
def test_reanalysis_label_only_change_keeps_other_field_format_code_mapped(
    client, db, seed_user_id, monkeypatch
):
    draft_id = insert_draft(db, seed_user_id, "수정", "field_check")
    insert_document(db, draft_id, masked_text="문서 내용")
    phone_id = insert_form_field(
        db, draft_id, label="보호자 연락처", format_code="phone", required=1
    )
    email_id = insert_form_field(
        db, draft_id, label="이매일 주소", format_code="email", required=1
    )

    _llm_returns(
        monkeypatch,
        [
            {
                "label": "보호자 연락처",  # 표시 안 한 항목: 받은 그대로
                "format_code": "phone",
                "required": True,
                "description": "설명",
                "bbox": {"page": 1, "x": 0.1, "y": 0.1, "w": 0.2, "h": 0.02},
            },
            {
                "label": "이메일 주소",  # 표시한 항목: 오타 고침, format_code는 그대로
                "format_code": "email",
                "required": True,
                "description": "설명",
                "bbox": {"page": 1, "x": 0.1, "y": 0.2, "w": 0.2, "h": 0.02},
            },
        ],
    )

    res = infer(client, draft_id, {"flagged_field_ids": [email_id]})

    assert res.status_code == 200
    fields = res.json()["fields"]
    assert len(fields) == 2
    assert fields[0]["format_code"] == "phone"
    assert fields[0]["label"] == "보호자 연락처"
    assert fields[1]["format_code"] == "email"
    assert fields[1]["label"] == "이메일 주소"
    assert fields[0]["id"] not in (phone_id, email_id)
    assert fields[1]["id"] not in (phone_id, email_id)
    assert (
        db.execute(
            "SELECT COUNT(*) FROM form_field WHERE id IN (?, ?)",
            (phone_id, email_id),
        ).fetchone()[0]
        == 0
    )


# ── 2. 규칙 위반 응답: _validate_field_shape 등이 실제로 어떻게 처리하는지 고정한다 ──


# (a) 허용되지 않은 format_code: llm.py는 format_code를 문자열이기만 하면 통과시키고
# (주석 "format_code·required가 허용 목록 안인지는 app/fields.py compute_errors 몫"),
# app/fields.py가 저장은 그대로 한 뒤 조회 때마다 errors로 표시한다 — 거절하지 않는다
def test_infer_accepts_unknown_format_code_and_reports_it_as_error(
    client, db, seed_user_id, monkeypatch
):
    draft_id = insert_draft(db, seed_user_id, "수정", "field_check")
    insert_document(db, draft_id, masked_text="문서 내용")
    _llm_returns(
        monkeypatch,
        [
            {
                "label": "주민등록번호",
                "format_code": "resident_no",  # input_format 허용 목록 밖
                "required": True,
                "description": "설명",
                "bbox": {"page": 1, "x": 0, "y": 0, "w": 0.1, "h": 0.1},
            }
        ],
    )

    res = infer(client, draft_id)

    assert res.status_code == 200
    body = res.json()
    field_id = body["fields"][0]["id"]
    assert body["fields"][0]["format_code"] == "resident_no"
    assert body["errors"] == [{"field_id": field_id, "code": "FORMAT_CODE_INVALID"}]


# (b) 잘못된 타입: _validate_field_shape가 타입을 보고 LLMCallError를 내면 라우터가
# 502 LLM_CALL_FAILED로 바꾸고, 저장은 전혀 일어나지 않는다(검증이 저장보다 먼저다)
def test_infer_rejects_wrong_type_field_without_saving_anything(
    client, db, seed_user_id, monkeypatch
):
    draft_id = insert_draft(db, seed_user_id, "수정", "field_check")
    insert_document(db, draft_id, masked_text="문서 내용")
    _llm_returns(
        monkeypatch,
        [
            {
                "label": "이름",
                "format_code": "name",
                "required": "false",  # 참거짓이 아닌 문자열
                "description": "설명",
                "bbox": {"page": 1, "x": 0, "y": 0, "w": 0.1, "h": 0.1},
            }
        ],
    )

    res = infer(client, draft_id)

    assert res.status_code == 502
    assert res.json() == {"detail": {"code": "LLM_CALL_FAILED"}}
    assert (
        db.execute(
            "SELECT COUNT(*) FROM form_field WHERE draft_id = ?", (draft_id,)
        ).fetchone()[0]
        == 0
    )


# (c) 빠진 필드: _validate_field_shape는 "있으면 타입만" 보므로 label·bbox가 아예
# 없어도 통과하고, app/fields.py는 빈 문자열/빈 객체로 저장한다. compute_errors가
# 이런 항목을 LABEL_MISSING·BBOX_MISSING으로 표시하는지 확인한다 (t67).
# compute_errors는 항목당 오류 하나만 내므로(elif), 둘 다 빠지면 LABEL_MISSING이 먼저다
_BBOX = {"page": 1, "x": 0.1, "y": 0.1, "w": 0.2, "h": 0.02}


@pytest.mark.parametrize(
    ("missing", "expected_code"),
    [
        (("label", "bbox"), "LABEL_MISSING"),
        (("label",), "LABEL_MISSING"),
        (("bbox",), "BBOX_MISSING"),
    ],
    ids=["label_and_bbox_missing", "label_only_missing", "bbox_only_missing"],
)
def test_infer_flags_error_when_label_or_bbox_is_missing(
    client, db, seed_user_id, monkeypatch, missing, expected_code
):
    draft_id = insert_draft(db, seed_user_id, "수정", "field_check")
    insert_document(db, draft_id, masked_text="문서 내용")
    item = {
        "label": "성명",
        "format_code": "name",
        "required": True,
        "description": "설명",
        "bbox": _BBOX,
    }
    for key in missing:
        del item[key]
    _llm_returns(monkeypatch, [item])

    res = infer(client, draft_id)

    assert res.status_code == 200
    body = res.json()
    field = body["fields"][0]
    assert field["label"] == ("" if "label" in missing else "성명")
    assert field["bbox"] == ({} if "bbox" in missing else _BBOX)
    assert body.get("errors") == [{"field_id": field["id"], "code": expected_code}]


# (d) 오타 라벨이 그대로인 응답: 재분석 응답이 표시한 항목의 내용을 바꾸지 않고 그대로
# 돌려줘도, 서버는 "표시한 항목의 내용이 실제로 바뀌었는지"는 비교하지 않는다.
# 모양(타입)과 개수만 맞으면 그대로 저장하고 재분석 횟수를 그대로 소진한다
def test_reanalysis_accepts_flagged_item_returned_unchanged(
    client, db, seed_user_id, monkeypatch
):
    draft_id = insert_draft(db, seed_user_id, "수정", "field_check")
    insert_document(db, draft_id, masked_text="문서 내용")
    field_id = insert_form_field(
        db, draft_id, label="이매일 주소", format_code="email", required=1
    )

    _llm_returns(
        monkeypatch,
        [
            {
                "label": "이매일 주소",  # 표시된 항목인데 오타가 그대로
                "format_code": "email",
                "required": True,
                "description": "설명",
                "bbox": {"page": 1, "x": 0, "y": 0, "w": 0.1, "h": 0.1},
            }
        ],
    )

    res = infer(client, draft_id, {"flagged_field_ids": [field_id]})

    assert res.status_code == 200
    body = res.json()
    assert body["fields"][0]["label"] == "이매일 주소"
    assert body["draft"]["reanalysis_count"] == 1
    assert "errors" not in body


# ── 3. 연속 재분석: 이전 재분석이 지운 예전 id를 다음 요청이 그대로 보내면 ──
# (화면은 응답을 그대로 전체 교체하고 재분석 버튼을 처리 중에 비활성화하므로 정상 사용으로는
# 안 일어나지만, 여러 탭·새로고침 지연 등으로 화면이 예전 id를 들고 재분석을 또 요청할 수 있다.
# known_ids는 요청마다 DB에서 새로 읽으므로, 1차 재분석이 지운 예전 id는 2차 요청에서
# "아예 없던 id"와 똑같이 404로 거절된다 — 엉뚱한 항목에 붙거나 조용히 무시되지 않는다)
def test_second_reanalysis_rejects_id_deleted_by_first_reanalysis(
    client, db, seed_user_id, monkeypatch
):
    draft_id = insert_draft(db, seed_user_id, "수정", "field_check")
    insert_document(db, draft_id, masked_text="문서 내용")
    old_id = insert_form_field(
        db, draft_id, label="항목1", format_code="name", required=1
    )

    _llm_returns(
        monkeypatch,
        [
            {
                "label": "항목1(1차 재추론)",
                "format_code": "name",
                "required": True,
                "description": "설명",
                "bbox": {"page": 1, "x": 0, "y": 0, "w": 0.1, "h": 0.1},
            }
        ],
    )
    res1 = infer(client, draft_id, {"flagged_field_ids": [old_id]})
    assert res1.status_code == 200
    new_id = res1.json()["fields"][0]["id"]
    assert new_id != old_id

    # 2차 요청: 1차가 이미 지운 old_id를 화면이 계속 들고 보낸 경우
    res2 = infer(client, draft_id, {"flagged_field_ids": [old_id]})

    assert res2.status_code == 404
    assert res2.json() == {"detail": {"code": "FIELD_NOT_FOUND"}}
    # 거절됐으니 1차 결과는 그대로 남고, 재분석 횟수도 더 늘지 않는다
    row = db.execute(
        "SELECT reanalysis_count FROM draft WHERE id = ?", (draft_id,)
    ).fetchone()
    assert row["reanalysis_count"] == 1
    remaining = db.execute(
        "SELECT id FROM form_field WHERE draft_id = ?", (draft_id,)
    ).fetchall()
    assert [r["id"] for r in remaining] == [new_id]


# (c-2) #98 후속: label이 공백뿐인 응답. 빈 문자열과 똑같이 LABEL_MISSING이어야 한다
# (compute_errors가 strip() 뒤 비었는지 본다). 저장은 받은 그대로 한다
@pytest.mark.parametrize("blank_label", [" ", "   ", "\t", "\n", "　"])
def test_infer_flags_label_missing_when_label_is_whitespace_only(
    client, db, seed_user_id, monkeypatch, blank_label
):
    draft_id = insert_draft(db, seed_user_id, "수정", "field_check")
    insert_document(db, draft_id, masked_text="문서 내용")
    _llm_returns(
        monkeypatch,
        [
            {
                "label": blank_label,
                "format_code": "name",
                "required": True,
                "description": "설명",
                "bbox": _BBOX,
            }
        ],
    )

    res = infer(client, draft_id)

    assert res.status_code == 200
    body = res.json()
    field = body["fields"][0]
    assert field["label"] == blank_label
    assert body["errors"] == [{"field_id": field["id"], "code": "LABEL_MISSING"}]


# (c-3) #98 후속: bbox가 객체이긴 하지만 안이 L1 스키마 모양이 아닌 응답.
# _validate_field_shape는 bbox가 객체인지만 보므로 저장까지 가고, compute_errors의
# _has_bbox가 page·x·y·w·h 각각이 숫자(bool 제외)인지 보고 BBOX_MISSING을 낸다
@pytest.mark.parametrize(
    "bad_bbox",
    [
        {"page": 1, "x": 0.1, "y": 0.1, "w": 0.2},  # h 누락
        {"x": 0.1, "y": 0.1, "w": 0.2, "h": 0.02},  # page 누락
        {"page": 1, "x": 0.1, "y": 0.1, "w": 0.2, "h": None},  # null
        {"page": 1, "x": "0.1", "y": 0.1, "w": 0.2, "h": 0.02},  # 숫자 문자열
        {"page": "1", "x": 0.1, "y": 0.1, "w": 0.2, "h": 0.02},
        {"page": 1, "x": True, "y": 0.1, "w": 0.2, "h": 0.02},  # bool은 int지만 거절
        {"page": True, "x": 0.1, "y": 0.1, "w": 0.2, "h": 0.02},
        {"page": 1, "x": [0.1], "y": 0.1, "w": 0.2, "h": 0.02},
    ],
    ids=[
        "h_missing",
        "page_missing",
        "h_null",
        "x_string",
        "page_string",
        "x_bool",
        "page_bool",
        "x_list",
    ],
)
def test_infer_flags_bbox_missing_when_bbox_values_are_partial_or_not_numbers(
    client, db, seed_user_id, monkeypatch, bad_bbox
):
    draft_id = insert_draft(db, seed_user_id, "수정", "field_check")
    insert_document(db, draft_id, masked_text="문서 내용")
    _llm_returns(
        monkeypatch,
        [
            {
                "label": "성명",
                "format_code": "name",
                "required": True,
                "description": "설명",
                "bbox": bad_bbox,
            }
        ],
    )

    res = infer(client, draft_id)

    assert res.status_code == 200
    body = res.json()
    field = body["fields"][0]
    assert field["bbox"] == bad_bbox
    assert body["errors"] == [{"field_id": field["id"], "code": "BBOX_MISSING"}]


# (c-4) 반대쪽: 정수 좌표와 추가 키가 있어도 정상 bbox다 (숫자면 int·float 모두 받는다)
def test_infer_accepts_integer_bbox_values_and_extra_keys(
    client, db, seed_user_id, monkeypatch
):
    draft_id = insert_draft(db, seed_user_id, "수정", "field_check")
    insert_document(db, draft_id, masked_text="문서 내용")
    _llm_returns(
        monkeypatch,
        [
            {
                "label": "성명",
                "format_code": "name",
                "required": True,
                "description": "설명",
                "bbox": {"page": 1, "x": 0, "y": 0, "w": 1, "h": 1, "extra": "x"},
            }
        ],
    )

    res = infer(client, draft_id)

    assert res.status_code == 200
    # 오류가 없으면 errors 키 자체를 넣지 않는다 (_fields_response)
    assert "errors" not in res.json()
