"""Unit tests for LLM client with mocked Ollama."""
from __future__ import annotations

import pytest
from unittest.mock import MagicMock, patch

from app.llm.client import OllamaClient
from app.llm.orchestrator import ask_question, AskResponse


class TestOllamaClient:
    """Test Ollama client with mocked HTTP responses."""

    def test_is_available_when_model_present(self):
        client = OllamaClient(base_url="http://localhost:11434", model="qwen2.5-coder:7b")
        with patch("httpx.Client") as mock_client_cls:
            mock_client = MagicMock()
            mock_client_cls.return_value.__enter__ = MagicMock(return_value=mock_client)
            mock_client_cls.return_value.__exit__ = MagicMock(return_value=False)
            mock_client.get.return_value.json.return_value = {
                "models": [{"name": "qwen2.5-coder:7b"}]
            }
            mock_client.get.return_value.raise_for_status = MagicMock()
            assert client.is_available() is True

    def test_is_available_returns_false_when_model_missing(self):
        client = OllamaClient(base_url="http://localhost:11434", model="missing-model")
        with patch("httpx.Client") as mock_client_cls:
            mock_client = MagicMock()
            mock_client_cls.return_value.__enter__ = MagicMock(return_value=mock_client)
            mock_client_cls.return_value.__exit__ = MagicMock(return_value=False)
            mock_client.get.return_value.json.return_value = {
                "models": [{"name": "qwen2.5-coder:7b"}]
            }
            mock_client.get.return_value.raise_for_status = MagicMock()
            assert client.is_available() is False

    def test_is_available_false_on_connection_error(self):
        client = OllamaClient(base_url="http://localhost:11434", model="qwen2.5-coder:7b")
        with patch("httpx.Client") as mock_client_cls:
            import httpx
            mock_client_cls.return_value.__enter__ = MagicMock(side_effect=httpx.ConnectError(""))
            mock_client_cls.return_value.__exit__ = MagicMock(return_value=False)
            assert client.is_available() is False

    def test_generate_returns_response_text(self):
        client = OllamaClient()
        with patch("httpx.Client") as mock_client_cls:
            mock_client = MagicMock()
            mock_client_cls.return_value.__enter__ = MagicMock(return_value=mock_client)
            mock_client_cls.return_value.__exit__ = MagicMock(return_value=False)
            mock_client.post.return_value.json.return_value = {"response": "  Hello, world!  "}
            mock_client.post.return_value.raise_for_status = MagicMock()
            result = client.generate("What is 2+2?")
            assert result == "Hello, world!"

    def test_generate_raises_on_connection_error(self):
        client = OllamaClient()
        with patch("httpx.Client") as mock_client_cls:
            import httpx
            mock_client = MagicMock()
            mock_client_cls.return_value.__enter__ = MagicMock(return_value=mock_client)
            mock_client_cls.return_value.__exit__ = MagicMock(return_value=False)
            mock_client.post.side_effect = httpx.ConnectError("refused")
            with pytest.raises(RuntimeError, match="ollama serve"):
                client.generate("test")

    def test_generate_raises_on_timeout(self):
        client = OllamaClient()
        with patch("httpx.Client") as mock_client_cls:
            import httpx
            mock_client = MagicMock()
            mock_client_cls.return_value.__enter__ = MagicMock(return_value=mock_client)
            mock_client_cls.return_value.__exit__ = MagicMock(return_value=False)
            mock_client.post.side_effect = httpx.TimeoutException("timeout")
            with pytest.raises(RuntimeError, match="timed out"):
                client.generate("test")

    def test_openai_compatible_byok_generation(self):
        client = OllamaClient(
            provider="openai_compatible",
            base_url="https://api.example.com/v1",
            model="custom-coder-model",
            api_key="test-key-placeholder",
        )
        with patch("httpx.Client") as mock_client_cls:
            mock_client = MagicMock()
            mock_client_cls.return_value.__enter__ = MagicMock(return_value=mock_client)
            mock_client_cls.return_value.__exit__ = MagicMock(return_value=False)
            mock_client.post.return_value.json.return_value = {
                "choices": [{"message": {"content": "Grounded answer from custom AI."}}]
            }
            mock_client.post.return_value.raise_for_status = MagicMock()
            result = client.generate("Explain auth.py", system_prompt="Use evidence only.")
            assert result == "Grounded answer from custom AI."
            _, kwargs = mock_client.post.call_args
            assert kwargs["headers"]["Authorization"] == "Bearer test-key-placeholder"
            assert kwargs["json"]["model"] == "custom-coder-model"


class TestGraphRAGOrchestrator:
    """Test GraphRAG with mocked DB and Ollama."""

    def test_ask_question_returns_answer(self):
        """Full orchestrator test with mocked dependencies."""
        mock_db = MagicMock()
        mock_ollama = MagicMock()
        mock_ollama.generate.return_value = "The authentication is implemented in auth.py"

        with patch("app.llm.orchestrator.hybrid_search") as mock_search, \
             patch("app.llm.orchestrator.build_graph_from_db") as mock_graph:

            # Simulate search returning one result
            mock_result = MagicMock()
            mock_result.symbol_id = "sym-1"
            mock_result.file_path = "auth.py"
            mock_result.start_line = 10
            mock_result.end_line = 20
            mock_result.source_text = "def authenticate(user): ..."
            mock_result.score = 0.9
            mock_result.chunk_id = "chunk-1"
            mock_search.return_value = [mock_result]

            # Simulate graph
            mock_G = MagicMock()
            mock_G.nodes.__getitem__ = MagicMock(return_value={})
            mock_graph.return_value = mock_G

            response = ask_question(
                question="Where is authentication implemented?",
                repo_id="test-repo",
                db=mock_db,
                ollama_client=mock_ollama,
            )

            assert isinstance(response, AskResponse)
            assert "authentication" in response.answer.lower() or len(response.answer) > 0
            assert len(response.evidence) > 0

    def test_ask_question_handles_llm_failure(self):
        """Orchestrator should not raise when Ollama fails; returns error message."""
        mock_db = MagicMock()
        mock_ollama = MagicMock()
        mock_ollama.generate.side_effect = RuntimeError("Ollama unavailable")

        with patch("app.llm.orchestrator.hybrid_search") as mock_search, \
             patch("app.llm.orchestrator.build_graph_from_db") as mock_graph:

            mock_search.return_value = []
            mock_graph.return_value = MagicMock()

            response = ask_question(
                question="test question",
                repo_id="test-repo",
                db=mock_db,
                ollama_client=mock_ollama,
            )
            assert "unavailable" in response.answer.lower() or "llm" in response.answer.lower()
