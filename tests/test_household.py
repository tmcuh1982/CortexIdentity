import pytest
from pydantic import ValidationError

from cortexidentity.household import Context, LocalModel, Selection


@pytest.mark.parametrize(
    "tag",
    [
        "model",
        "foo:cloud",
        "foo:1-cloud",
        "host/foo:1",
        "foo:1\n",
        "https://example.org",
    ],
)
def test_explicit_tag(tag):
    with pytest.raises(ValidationError):
        LocalModel(tag=tag, digest="a" * 64)


def test_no_extra_routes_or_history():
    with pytest.raises(ValidationError):
        LocalModel.model_validate(
            {"tag": "demo:1", "digest": "a" * 64, "url": "http://example.org"}
        )
    assert "fixture" not in repr(Context(notes=("fixture",)))
    for extra in ("tools", "history", "cache", "messages", "summary", "user"):
        with pytest.raises(ValidationError) as error:
            Context.model_validate({"notes": ("fixture",), extra: "marker"})
        assert "marker" not in str(error.value)


@pytest.mark.parametrize(
    "payload",
    ["[1,1]", "[true]", "[-1]", "[2]", '["1"]', "[1.0]", "[0,1,2,3]", '[],"tools":[]'],
)
def test_output_is_only_distinct_in_range_indices(payload):
    with pytest.raises(ValueError):
        Selection.parse('{"indices":' + payload + "}", 2)
    assert Selection.parse('{"indices":[1,0]}', 2) == (1, 0)
