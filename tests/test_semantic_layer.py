import yaml

from aact_sl.semantic_layer import semantic_layer_text


def test_returns_nonempty_text() -> None:
    assert semantic_layer_text().strip()


def test_is_valid_yaml_with_expected_sections() -> None:
    data = yaml.safe_load(semantic_layer_text())
    assert "general_rules" in data
    assert "definitions" in data


def test_two_calls_return_identical_text() -> None:
    assert semantic_layer_text() == semantic_layer_text()


def test_schema_block_matches_condition_a() -> None:
    from aact_sl.schema import raw_schema_text

    data = yaml.safe_load(semantic_layer_text())
    assert data["schema"].rstrip() == raw_schema_text().rstrip()
