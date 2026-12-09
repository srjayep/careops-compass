"""Hybrid retrieval and citation-grounded answers for the synthetic evidence library."""

import hashlib
import json
import math
import os
import re
import sqlite3
from collections import Counter
from contextlib import closing
from importlib.resources import files
from urllib.error import URLError
from urllib.request import Request, urlopen

from .assessment_tools import ToolUnavailable

STOP = frozenset("a an and are can do for how i in is it of on or our the to was what which with".split())
ALIASES = {
    "referrals": "referral", "approvals": "approval", "implementation": "integration",
    "feasible": "integration", "prerequisites": "requirements", "requirements": "requirements",
    "capacity": "volume", "throughput": "volume", "minutes": "time", "hours": "time",
    "studies": "study", "savings": "saved", "documents": "document",
}


def tokens(text):
    return re.findall(r"[a-z0-9]+", text.lower())


def concepts(text):
    return [ALIASES.get(word, word) for word in tokens(text) if word not in STOP]


def embed(text):
    """Offline feature-hashed embeddings with a small referral-domain synonym map."""
    vector = [0.0] * 384
    for term, count in Counter(concepts(text)).items():
        digest = hashlib.blake2b(term.encode(), digest_size=4).digest()
        bucket = int.from_bytes(digest, "big") % len(vector)
        vector[bucket] += math.sqrt(count)
    norm = math.sqrt(sum(weight * weight for weight in vector))
    return [weight / norm for weight in vector] if norm else vector


def document_chunks(text):
    title = text.splitlines()[0].removeprefix("# ")
    for section in re.split(r"(?m)^## ", text)[1:]:
        heading, _, body = section.partition("\n")
        words = body.split()
        for offset in range(0, len(words), 108):
            yield title, heading.strip(), " ".join(words[offset:offset + 128])


class NeuralEmbeddings:
    def __init__(self, key, model):
        self.key = key
        self.model = model

    def __call__(self, texts):
        request = Request(
            "https://api.openai.com/v1/embeddings",
            data=json.dumps({"model": self.model, "input": texts}).encode(),
            headers={"Content-Type": "application/json", "Authorization": f"Bearer {self.key}"},
        )
        try:
            with urlopen(request, timeout=12) as response:
                items = sorted(json.load(response)["data"], key=lambda item: item["index"])
            vectors = [item["embedding"] for item in items]
            if (len(vectors) == len(texts) and vectors and vectors[0]
                and all(len(vector) == len(vectors[0]) and all(math.isfinite(x) for x in vector)
                        for vector in vectors)):
                return vectors
        except (URLError, TimeoutError, KeyError, ValueError, TypeError) as error:
            raise ToolUnavailable("Document embeddings could not be retrieved.") from error
        raise ToolUnavailable("The embedding service returned an incomplete result.")


class EvidenceLibrary:
    def __init__(self, path):
        self.path = path
        self.model = os.getenv("CAREOPS_EMBEDDING_MODEL")
        key = os.getenv("OPENAI_API_KEY")
        self.neural = NeuralEmbeddings(key, self.model) if key and self.model else None
        self.index_version = self.model if self.neural else "hash-v1"

    def embed_batch(self, texts):
        return self.neural(texts) if self.neural else [embed(text) for text in texts]

    def ingest(self):
        """Index the bundled synthetic collection. Unchanged collections reuse the index."""
        sources = sorted(files("compass").joinpath("corpus").iterdir(), key=lambda item: item.name)
        documents = [(source.name, source.read_text(encoding="utf-8")) for source in sources
                     if source.name.endswith(".md")]
        version = hashlib.sha256(json.dumps([self.index_version, documents]).encode()).hexdigest()
        with closing(sqlite3.connect(self.path, timeout=10)) as db, db:
            db.execute("BEGIN IMMEDIATE")
            db.execute("CREATE TABLE IF NOT EXISTS corpus_version (version TEXT NOT NULL)")
            db.execute("CREATE VIRTUAL TABLE IF NOT EXISTS evidence_fts USING fts5(title, section, body)")
            db.execute("""CREATE TABLE IF NOT EXISTS vectors (
                id INTEGER PRIMARY KEY, document TEXT NOT NULL, citation TEXT NOT NULL, embedding TEXT NOT NULL
            )""")
            if db.execute("SELECT 1 FROM corpus_version WHERE version=?", (version,)).fetchone():
                return
            db.execute("DELETE FROM evidence_fts")
            db.execute("DELETE FROM vectors")
            chunks = [
                (document, index, title, heading, body)
                for document, text in documents
                for index, (title, heading, body) in enumerate(document_chunks(text), 1)
            ]
            vectors = self.embed_batch([f"{title} {heading} {body}" for _, _, title, heading, body in chunks])
            for (document, index, title, heading, body), vector in zip(chunks, vectors, strict=True):
                row = db.execute("INSERT INTO evidence_fts (title, section, body) VALUES (?, ?, ?)",
                                 (title, heading, body))
                citation = f"{document.removesuffix('.md')}:{index}"
                db.execute("INSERT INTO vectors VALUES (?, ?, ?, ?)",
                           (row.lastrowid, document, citation, json.dumps(vector)))
            db.execute("DELETE FROM corpus_version")
            db.execute("INSERT INTO corpus_version VALUES (?)", (version,))

    def search(self, question, limit=5):
        self.ingest()
        terms = list(dict.fromkeys(word for word in tokens(question) if word not in STOP))[:32]
        query_concepts = set(concepts(question))
        if not terms:
            return []
        query_vector = self.embed_batch([question])[0]
        with closing(sqlite3.connect(self.path)) as db:
            db.row_factory = sqlite3.Row
            lexical = db.execute(
                "SELECT rowid FROM evidence_fts WHERE evidence_fts MATCH ? ORDER BY bm25(evidence_fts) LIMIT 12",
                (" OR ".join(f'"{term}"' for term in terms),),
            ).fetchall()
            rows = db.execute("""SELECT f.rowid AS id, f.title, f.section, f.body, v.*
                                 FROM evidence_fts f JOIN vectors v ON v.id=f.rowid""").fetchall()
        by_id = {row["id"]: row for row in rows}
        similarities = {
            row["id"]: sum(a * b for a, b in zip(query_vector, json.loads(row["embedding"])))
            for row in rows
        }
        semantic = [key for key in sorted(similarities, key=similarities.get, reverse=True)
                    if similarities[key] > 0][:12]
        fused = Counter()
        for ranking in ([row["rowid"] for row in lexical], semantic):
            for rank, key in enumerate(ranking, 1):
                fused[key] += 1 / (20 + rank)
        candidates = []
        for key, hybrid_score in fused.items():
            row = by_id[key]
            overlap = query_concepts.intersection(concepts(f"{row['section']} {row['body']}"))
            if not overlap:
                continue
            sentences = re.split(r"(?<=[.!?])\s+", row["body"])
            ranked = sorted(range(len(sentences)),
                            key=lambda i: (-len(query_concepts.intersection(concepts(sentences[i]))), i))
            selected = sorted(ranked[:2])
            excerpt = " ".join(sentences[i] for i in selected)
            # Rerank fused candidates by passage relevance and vector similarity.
            score = hybrid_score + 0.2 * len(overlap) / len(query_concepts) + 0.12 * similarities[key]
            candidates.append((score, {
                "id": row["citation"], "document": row["document"], "title": row["title"],
                "section": row["section"], "excerpt": excerpt,
            }))
        candidates.sort(key=lambda item: (-item[0], item[1]["id"]))
        return [item for _, item in candidates[:limit]]

    def answer(self, question):
        citations = self.search(question)
        timings = {}
        for citation in citations:
            for match in re.findall(r"\b(\d+(?:\.\d+)?) minutes saved per adopted referral\b",
                                    citation["excerpt"]):
                timings.setdefault(match, []).append(citation["id"])
        conflict = len(timings) > 1
        if not citations:
            message = "I couldn’t find supporting evidence in the synthetic document library."
        elif conflict:
            message = "The retrieved time studies disagree. Verify which estimate applies before using it."
        else:
            message = "Review the cited excerpts before using this evidence in the assessment."
        return {"question": question, "message": message, "citations": citations,
                "conflicting_estimates": timings if conflict else {}}
