import os

# Must be set before chromadb import to avoid telemetry errors
os.environ.setdefault("ANONYMIZED_TELEMETRY", "False")
os.environ.setdefault("CHROMA_TELEMETRY", "False")

import chromadb
from chromadb.config import Settings as ChromaSettings

from backend.config import settings
from backend.services.openai_service import get_openai_client

_rag_instance: "RAGSystem | None" = None


class RAGSystem:
    def __init__(self):
        settings.data_dir.mkdir(parents=True, exist_ok=True)
        self.client = chromadb.PersistentClient(
            path=settings.chroma_dir,
            settings=ChromaSettings(anonymized_telemetry=False),
        )
        self.collection = self.client.get_or_create_collection(
            name="ai_gf_memories",
            metadata={"hnsw:space": "cosine"},
        )

    def _embed(self, texts: list[str]) -> list[list[float]]:
        client = get_openai_client()
        response = client.embeddings.create(
            model=settings.openai_embedding_model,
            input=texts,
        )
        return [item.embedding for item in response.data]

    def add_document(self, doc_id: str, text: str, metadata: dict | None = None) -> None:
        embedding = self._embed([text])[0]
        self.collection.upsert(
            ids=[doc_id],
            documents=[text],
            embeddings=[embedding],
            metadatas=[metadata or {}],
        )

    def search(self, query: str, n_results: int = 5) -> list[dict]:
        if self.collection.count() == 0:
            return []

        embedding = self._embed([query])[0]
        results = self.collection.query(
            query_embeddings=[embedding],
            n_results=min(n_results, self.collection.count()),
        )

        items: list[dict] = []
        docs = results.get("documents", [[]])[0]
        metas = results.get("metadatas", [[]])[0]
        distances = results.get("distances", [[]])[0]

        for doc, meta, dist in zip(docs, metas, distances):
            items.append({"content": doc, "metadata": meta, "distance": dist})
        return items

    def format_for_prompt(self, query: str) -> str:
        try:
            hits = self.search(query, n_results=4)
        except Exception:
            return "No relevant retrieved context."
        if not hits:
            return "No relevant retrieved context."
        lines = [f"- {hit['content']}" for hit in hits]
        return "Relevant context from memory:\n" + "\n".join(lines)


def get_rag_system() -> RAGSystem:
    global _rag_instance
    if _rag_instance is None:
        _rag_instance = RAGSystem()
    return _rag_instance
