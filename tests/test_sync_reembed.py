from scripts.kemenag.sync import vector_source_changed

CONFIGURED = ("jina", "jina-embeddings-v5-text-small")


def chunk(provider: str | None, model: str | None) -> dict[str, object]:
    return {"embedding_provider": provider, "embedding_model": model}


def test_same_provider_and_model_keeps_existing_vectors():
    assert not vector_source_changed([chunk(*CONFIGURED)], CONFIGURED)


def test_switching_embedding_model_forces_reembed():
    assert vector_source_changed([chunk("ollama", "embeddinggemma")], CONFIGURED)


def test_mixed_or_unlabelled_vectors_force_reembed():
    assert vector_source_changed(
        [chunk(*CONFIGURED), chunk("ollama", "embeddinggemma")], CONFIGURED
    )
    assert vector_source_changed([chunk(None, None)], CONFIGURED)


def test_empty_corpus_has_nothing_to_reembed():
    assert not vector_source_changed([], CONFIGURED)
