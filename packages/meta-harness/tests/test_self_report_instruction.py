from pathlib import Path


def test_self_report_instruction_defines_fields_without_scoring_terms() -> None:
    instruction_path = Path(__file__).resolve().parents[1] / "config" / "self-report-instruction.md"
    instruction = instruction_path.read_text(encoding="utf-8")

    assert "[skill-self-report]" in instruction
    assert '"ambiguities"' in instruction
    assert '"discretion_fills"' in instruction
    assert '"retries"' in instruction

    normalized_instruction = instruction.casefold()
    assert "score" not in normalized_instruction
    assert "penalty" not in normalized_instruction
    assert "incentive" not in normalized_instruction
