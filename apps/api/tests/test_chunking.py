from app.chunking import chunk_text
from app.knowledge import rrf_merge


def test_short_text_is_one_chunk():
    chunks = chunk_text("# SOP\n\nStart aspirin 324 mg.")
    assert len(chunks) == 1 and chunks[0].heading == "SOP"


def test_long_text_splits_with_overlap_and_headings():
    para = "Troponin must be repeated at three hours. " * 20  # ~840 chars
    text = (
        "# Triage\n\n" + "\n\n".join([para] * 6) + "\n\n## Escalation\n\n" + "\n\n".join([para] * 6)
    )
    chunks = chunk_text(text)
    assert len(chunks) >= 3
    assert all(len(c.content) <= 2000 + 250 for c in chunks)  # limit + overlap carry-over
    assert [c.index for c in chunks] == list(range(len(chunks)))
    assert chunks[0].heading == "Triage" and chunks[-1].heading == "Escalation"
    # overlap: each chunk after the first starts with text from the end of the previous one
    assert chunks[1].content[:40] in chunks[0].content


def test_giant_single_block_is_hard_split():
    chunks = chunk_text("x" * 9000)
    assert len(chunks) >= 4


def test_empty_text():
    assert chunk_text("  \n\n ") == []


def test_rrf_scores_and_fusion():
    scores = rrf_merge([["a", "b", "c"], ["c", "a"]])
    assert scores["a"] == 1 / 61 + 1 / 62
    assert scores["c"] == 1 / 63 + 1 / 61
    assert scores["b"] == 1 / 62
    assert max(scores, key=scores.__getitem__) == "a"
