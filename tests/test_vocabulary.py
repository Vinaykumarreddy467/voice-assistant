from dataclasses import replace

import numpy as np
import pytest

from voice_assistant.config import AsrConfig, Config, ConfigError, WhisperConfig, load_config
from voice_assistant.transcriber import CorrectingTranscriber, make_transcriber, vocabulary
from voice_assistant.vocabulary import VocabularyCorrector

TERMS = ["LangGraph", "LangChain", "CrewAI", "MCP", "SurrealDB", "Ollama", "Parakeet"]


@pytest.fixture
def v():
    return VocabularyCorrector(TERMS)


@pytest.mark.parametrize(
    "heard,expected",
    [
        ("I built it with lang graph and crew AI.", "I built it with LangGraph and CrewAI."),
        ("We use the M C P server.", "We use the MCP server."),
        ("Store it in surreal DB, then ask Olama.", "Store it in SurrealDB, then ask Ollama."),
        ("Use langraph today.", "Use LangGraph today."),  # one-word mis-hearing
        ("Lang-Graph rocks", "LangGraph rocks"),
        ("Two parakeets", "Two Parakeets"),  # plural kept
    ],
)
def test_corrects_spelling(v, heard, expected):
    assert v.correct(heard) == expected


@pytest.mark.parametrize(
    "text",
    [
        "I made a map of the city.",  # 'map' is not 'MCP' (short terms need exact match)
        "The cloud is ready.",
        "a long chain of events",  # several real words are never fuzzy-matched
        "Lang, graph.",  # punctuation separates words
        "",
    ],
)
def test_leaves_ordinary_text_alone(v, text):
    assert v.correct(text) == text


def test_threshold_one_means_exact_variants_only():
    strict = VocabularyCorrector(TERMS, threshold=1.0)
    assert strict.correct("ask Olama") == "ask Olama"
    assert strict.correct("lang graph") == "LangGraph"


def test_empty_vocabulary_is_falsy_and_a_no_op():
    v = VocabularyCorrector(["", "  "])
    assert not v
    assert v.correct("lang graph") == "lang graph"


def test_both_config_lists_are_used_without_duplicates():
    config = replace(
        Config(),
        asr=AsrConfig(vocabulary=("LangGraph", "MCP")),
        whisper=WhisperConfig(vocabulary=("MCP", "CrewAI")),
    )
    assert vocabulary(config) == ("LangGraph", "MCP", "CrewAI")


def test_make_transcriber_wraps_only_when_vocabulary_is_set():
    plain = make_transcriber(Config())
    assert not isinstance(plain, CorrectingTranscriber)
    wrapped = make_transcriber(replace(Config(), asr=AsrConfig(vocabulary=("LangGraph",))))
    assert isinstance(wrapped, CorrectingTranscriber)
    assert wrapped.name == "nemo-parakeet-tdt-0.6b-v2"


def test_correcting_transcriber_fixes_engine_output():
    class Engine:
        name = "fake"

        def load(self):
            pass

        def transcribe(self, audio, prompt="", vad_filter=False):
            return "deploy the lang graph agent"

    t = CorrectingTranscriber(Engine(), VocabularyCorrector(["LangGraph"]))
    assert t.transcribe(np.zeros(16000)) == "deploy the LangGraph agent"


def test_threshold_is_validated(tmp_path):
    path = tmp_path / "c.toml"
    path.write_text("[asr]\nvocabulary_threshold = 0.2\n")
    with pytest.raises(ConfigError, match="vocabulary_threshold"):
        load_config(path)


def test_aliases_fix_mis_hearings_that_look_like_ordinary_words():
    v = VocabularyCorrector(["LangGraph: land graph, long graph", "CrewAI: crew a"])
    assert v.correct("the land graph agent with Crew A.") == "the LangGraph agent with CrewAI."
    assert v.correct("Long graph works") == "LangGraph works"
    assert v.correct("a long chain of events") == "a long chain of events"
    assert v.correct("lang graph") == "LangGraph"  # the term itself still matches
