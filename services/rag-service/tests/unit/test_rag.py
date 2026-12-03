from app.pipeline import Embedder, chunk_pages, cosine


def test_chunker_tracks_sections_and_pages():
    pages = ["Section 1 - About\nThis policy covers cars.\nSection 4 - Exclusions\nWear and tear.", "Drunk driving.\nSection 7 - How to claim\nCall us."]
    chunks = chunk_pages(pages, "Car wording")
    secs = [c.section_path for c in chunks]
    assert secs == ["Section 1 - About", "Section 4 - Exclusions", "Section 7 - How to claim"]
    excl = chunks[1]
    assert excl.page_from == 1 and excl.page_to == 2 and "Drunk driving" in excl.content


def test_long_sections_are_windowed():
    text = "Section 9 - Long\n" + "\n".join(f"Sentence number {i} with some words." for i in range(400))
    chunks = chunk_pages([text], "T", target_words=100)
    assert len(chunks) > 5 and all(c.token_count <= 120 for c in chunks)


async def test_local_embeddings_are_normalised_and_semantic_ish():
    e = Embedder("", "", "", "", 1536)
    a, b, c = await e.embed(["flood damage to car", "car damaged by flood water", "pet vaccination schedule"])
    assert abs(cosine(a, a) - 1) < 1e-6
    assert cosine(a, b) > cosine(a, c)
