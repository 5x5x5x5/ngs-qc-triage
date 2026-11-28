"""Grounded SOP retrieval (BM25 + char n-gram hybrid) returning verbatim cited clauses."""

from __future__ import annotations

import math
import re
from collections import Counter
from pathlib import Path

from ngs_qc_triage.models import SOPChunk

_TOKEN_RE = re.compile(r"[a-z0-9§]+(?:[._-][a-z0-9]+)*")


def _tokenize(text: str) -> list[str]:
    return _TOKEN_RE.findall(text.lower())


def _char_ngrams(text: str, n: int = 4) -> Counter[str]:
    cleaned = re.sub(r"\s+", " ", text.lower().strip())
    if len(cleaned) < n:
        return Counter([cleaned]) if cleaned else Counter()
    return Counter(cleaned[i : i + n] for i in range(len(cleaned) - n + 1))


class SOPRetriever:
    """In-memory hybrid retriever over Markdown SOP sections with deterministic clause citations."""

    def __init__(self, chunks: list[SOPChunk]) -> None:
        self.chunks = chunks
        self._doc_tokens: list[list[str]] = []
        self._doc_tfs: list[Counter[str]] = []
        self._doc_ngrams: list[Counter[str]] = []
        self._df: Counter[str] = Counter()

        for c in chunks:
            full_text = f"{c.citation} {c.title}\n{c.content}"
            toks = _tokenize(full_text)
            self._doc_tokens.append(toks)
            tf = Counter(toks)
            self._doc_tfs.append(tf)
            self._doc_ngrams.append(_char_ngrams(full_text))
            for term in tf:
                self._df[term] += 1

        self._avgdl = (
            sum(len(t) for t in self._doc_tokens) / len(self._doc_tokens)
            if self._doc_tokens
            else 1.0
        )

    @classmethod
    def from_markdown_files(cls, paths: list[Path]) -> SOPRetriever:
        chunks: list[SOPChunk] = []
        for path in paths:
            text = path.read_text(encoding="utf-8")
            doc_id_match = re.search(r"Document ID:\*\*\s*`([^`]+)`", text)
            doc_id = doc_id_match.group(1) if doc_id_match else path.stem
            # Split by H2 section headers (e.g. "## §3.2 Base Quality...")
            sections = re.split(r"(?m)^##\s+", text)
            for sec in sections[1:]:
                lines = sec.strip().splitlines()
                if not lines:
                    continue
                header = lines[0].strip()
                body = "\n".join(lines[1:]).strip()
                sec_match = re.match(r"(§\d+(?:\.\d+)*)\s+(.*)", header)
                if sec_match:
                    section_id = sec_match.group(1)
                    title = sec_match.group(2).strip()
                else:
                    section_id = header.split()[0]
                    title = header
                citation = f"{doc_id} {section_id}"
                chunks.append(
                    SOPChunk(
                        doc_id=doc_id,
                        section_id=section_id,
                        citation=citation,
                        title=title,
                        content=body,
                    )
                )
        return cls(chunks)

    @classmethod
    def default(cls) -> SOPRetriever:
        sop_dir = Path(__file__).resolve().parents[2] / "data" / "sops"
        paths = sorted(sop_dir.glob("*.md"))
        return cls.from_markdown_files(paths)

    def get_by_section(self, section_id: str) -> SOPChunk | None:
        target = section_id.strip()
        for c in self.chunks:
            if c.section_id == target or c.citation == target:
                return c
        return None

    def search(self, query: str, top_k: int = 3) -> list[SOPChunk]:
        """Hybrid BM25 + cosine char-ngram search over SOP sections."""
        if not self.chunks or not query.strip():
            return []

        q_toks = _tokenize(query)
        q_ngrams = _char_ngrams(query)
        q_norm = math.sqrt(sum(v * v for v in q_ngrams.values())) or 1.0

        n_docs = len(self.chunks)
        k1 = 1.5
        b = 0.75

        scored: list[tuple[float, SOPChunk]] = []
        for idx, chunk in enumerate(self.chunks):
            tf = self._doc_tfs[idx]
            dl = len(self._doc_tokens[idx]) or 1
            bm25 = 0.0
            for term in q_toks:
                if term not in tf:
                    continue
                df = self._df[term]
                idf = math.log((n_docs - df + 0.5) / (df + 0.5) + 1.0)
                freq = tf[term]
                bm25 += idf * (freq * (k1 + 1.0)) / (freq + k1 * (1.0 - b + b * dl / self._avgdl))

            # Character n-gram cosine similarity (helps with %PF, Q30, §4.2, hyphenations)
            d_ng = self._doc_ngrams[idx]
            dot = sum(v * d_ng[k] for k, v in q_ngrams.items() if k in d_ng)
            d_norm = math.sqrt(sum(v * v for v in d_ng.values())) or 1.0
            char_sim = dot / (q_norm * d_norm)

            # Direct section mention boost
            sec_boost = 5.0 if chunk.section_id in query else 0.0
            total_score = bm25 + 3.0 * char_sim + sec_boost
            scored.append((total_score, chunk.model_copy(update={"score": round(total_score, 4)})))

        scored.sort(key=lambda pair: pair[0], reverse=True)
        return [c for s, c in scored[:top_k] if s > 0]
