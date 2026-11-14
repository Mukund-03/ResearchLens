"""BM25 arithmetic and technical-token boundaries, with no external dependencies."""
from __future__ import annotations

import math
import unittest
from src.bm25 import BM25Index, TOKENIZER_VERSION, tokenize


class TestBM25(unittest.TestCase):
    def test_term_frequency_and_positive_smoothed_idf(self) -> None:
        index = BM25Index(["aes aes", "rsa"], b=0)
        self.assertEqual(index.postings["aes"], {0: 2})
        self.assertEqual(index.document_frequency("aes"), 1)
        idf = math.log(1 + (2 - 1 + .5) / (1 + .5))
        self.assertAlmostEqual(index.idf("aes"), idf)
        self.assertAlmostEqual(index.scores("aes")[0], idf * 2 * 2.2 / (2 + 1.2))
        self.assertGreater(BM25Index(["aes", "aes"]).idf("aes"), 0)

    def test_lengths_are_actual_lexical_lengths(self) -> None:
        index = BM25Index(["aes", "aes rsa rsa rsa"])
        self.assertEqual(index.lengths, [1, 4])
        self.assertEqual(index.avgdl, 2.5)
        scores = index.scores("aes")
        self.assertGreater(scores[0], scores[1])
        self.assertAlmostEqual(scores[1], index.idf("aes") * 2.2 / (1 + 1.2 * (.25 + .75 * 4 / 2.5)))

    def test_empty_corpus_empty_query_and_punctuation(self) -> None:
        self.assertEqual(BM25Index([]).search("aes"), [])
        self.assertEqual(BM25Index(["aes"]).search(""), [])
        self.assertEqual(BM25Index(["??? --- ++"]).avgdl, 0)
        self.assertEqual(BM25Index(["aes"]).search("?!"), [])
        self.assertEqual(BM25Index(["aes"]).search("missing"), [])

    def test_repeated_query_terms_are_not_extra_votes(self) -> None:
        index = BM25Index(["aes rsa", "aes"])
        self.assertEqual(index.scores("aes aes aes rsa"), index.scores("aes rsa"))

    def test_technical_tokens_hyphens_and_alphanumeric_identifiers(self) -> None:
        self.assertEqual(tokenize("C++ C# SHA-256 AES-256 DS18B20 NLP model_v2 1024"),
                         ["c++", "c#", "sha-256", "aes-256", "ds18b20", "nlp", "model_v2", "1024"])
        self.assertEqual(tokenize("AES‑256 SHA–256"), ["aes-256", "sha-256"])
        self.assertEqual(tokenize("+++ --- ___ ?"), [])
        self.assertEqual(tokenize("AES-256"), tokenize("ＡＥＳ－２５６"))
        self.assertTrue(TOKENIZER_VERSION.endswith("v1"))

    def test_unicode_greek_and_combining_characters(self) -> None:
        self.assertEqual(tokenize("Α α Β β γ Δ δ"), ["α", "α", "β", "β", "γ", "δ", "δ"])
        self.assertEqual(tokenize("café"), tokenize("cafe\u0301"))
        self.assertEqual(tokenize("β2 DS18B20"), ["β2", "ds18b20"])

    def test_no_aggressive_stemming_or_stopword_removal(self) -> None:
        self.assertEqual(tokenize("transformer transformers the"), ["transformer", "transformers", "the"])

    def test_deterministic_ties_and_candidate_limit(self) -> None:
        index = BM25Index(["aes"] * 50)
        self.assertEqual([h.position for h in index.search("aes", 40)], list(range(40)))
        self.assertEqual(index.search("aes"), index.search("aes"))

    def test_invalid_parameters_and_deadline_propagate(self) -> None:
        for kwargs in ({"k1": 0}, {"k1": float("nan")}, {"b": -1}, {"b": 1.01}):
            with self.assertRaises(ValueError):
                BM25Index(["aes"], **kwargs)
        with self.assertRaises(TimeoutError):
            BM25Index(["aes"], check_deadline=lambda: (_ for _ in ()).throw(TimeoutError()))


if __name__ == "__main__":
    unittest.main()
