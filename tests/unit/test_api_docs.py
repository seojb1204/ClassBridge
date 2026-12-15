"""Generated references must describe the actual running application."""
import json

import pytest

from scripts.gen_api_doc import KO, ROOT, SPECIAL_ACCESS, generate


def test_generated_reference_and_schema_match_code():
    markdown, schema = generate()
    assert (ROOT / "docs/api.md").read_text(encoding="utf-8") == markdown, "Run python scripts/gen_api_doc.py"
    assert json.loads((ROOT / "docs/openapi.json").read_text(encoding="utf-8")) == schema, (
        "Run python scripts/gen_api_doc.py using the pinned dependencies"
    )
    for path, operations in schema["paths"].items():
        for verb in operations.keys() & {"get", "post", "put", "patch", "delete"}:
            assert f"| {verb.upper()} | `{path}` |" in markdown
    assert "3시간 전" not in markdown and "booking_deadline_minutes" in markdown
    assert "X-Survey-CSRF" in markdown and "X-Anonymous-Submit" in markdown
    assert "| POST | `/api/lectures` | slot:manage | 평일 강의 등록" in markdown
    assert "| POST | `/api/support/tickets` | slot:view | 계정에 연결된 개발자 문의" in markdown
    assert "| POST | `/api/suggestions/receipt` | 확인 토큰 |" in markdown


@pytest.mark.parametrize("mapping,key", [(KO, "inbox.target"), (SPECIAL_ACCESS, "public_surveys.submit")])
def test_generator_does_not_label_unknown_endpoints_as_public(monkeypatch, mapping, key):
    monkeypatch.delitem(mapping, key)
    with pytest.raises(ValueError, match=key):
        generate()
