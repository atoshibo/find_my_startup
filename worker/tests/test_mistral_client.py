"""
Unit tests for Mistral LLM client (mocked, no network)
"""
import pytest
import json
from unittest.mock import Mock, patch, MagicMock
from gsr_worker.extract.llm_clients import MistralClient, ChatMessage, BaseLLMClient


class TestMistralClient:
    """Unit tests for MistralClient"""
    
    def test_mistral_client_initialization_with_key(self):
        """Test Mistral client initializes with API key"""
        with patch('gsr_worker.extract.llm_clients.Mistral') as mock_mistral:
            mock_client = MagicMock()
            mock_mistral.return_value = mock_client
            
            client = MistralClient(api_key="test_key", model="mistral-small-latest")
            
            assert client.is_available()
            mock_mistral.assert_called_once_with(api_key="test_key")
    
    def test_mistral_client_not_available_without_key(self):
        """Test Mistral client is not available without API key"""
        client = MistralClient(api_key=None)
        assert not client.is_available()
    
    @pytest.mark.asyncio
    async def test_mistral_chat_with_json_mode(self):
        """Test Mistral chat completion with JSON mode"""
        with patch('gsr_worker.extract.llm_clients.Mistral') as mock_mistral:
            # Setup mock
            mock_response = MagicMock()
            mock_choice = MagicMock()
            mock_choice.message.content = '{"foo": "bar"}'
            mock_response.choices = [mock_choice]
            
            mock_client = MagicMock()
            mock_chat = MagicMock()
            mock_complete = MagicMock(return_value=mock_response)
            mock_chat.complete = mock_complete
            mock_client.chat = mock_chat
            mock_mistral.return_value = mock_client
            
            # Test
            client = MistralClient(api_key="test_key", model="mistral-small-latest")
            messages = [
                ChatMessage(role="user", content="Return JSON with field foo=bar")
            ]
            
            result = await client.chat(
                messages=messages,
                response_format={"type": "json_object"},
                temperature=0.3,
                max_tokens=100
            )
            
            # Assertions
            assert result == '{"foo": "bar"}'
            mock_complete.assert_called_once()
            call_kwargs = mock_complete.call_args[1]
            assert call_kwargs["model"] == "mistral-small-latest"
            assert call_kwargs["response_format"] == {"type": "json_object"}
            assert call_kwargs["temperature"] == 0.3
            assert call_kwargs["max_tokens"] == 100
    
    @pytest.mark.asyncio
    async def test_mistral_chat_raises_on_unavailable(self):
        """Test Mistral chat raises error when client not available"""
        client = MistralClient(api_key=None)
        
        with pytest.raises(ValueError, match="not available"):
            await client.chat(messages=[ChatMessage(role="user", content="test")])
    
    def test_mistral_uses_env_vars(self):
        """Test Mistral client uses environment variables"""
        import os
        with patch.dict(os.environ, {"MISTRAL_API_KEY": "env_key", "MISTRAL_MODEL": "custom-model"}):
            with patch('gsr_worker.extract.llm_clients.Mistral') as mock_mistral:
                mock_client = MagicMock()
                mock_mistral.return_value = mock_client
                
                client = MistralClient()
                
                assert client.api_key == "env_key"
                assert client.model == "custom-model"
    
    @pytest.mark.asyncio
    async def test_mistral_json_parse_success(self):
        """Test that Mistral returns valid JSON that can be parsed"""
        with patch('gsr_worker.extract.llm_clients.Mistral') as mock_mistral:
            mock_response = MagicMock()
            mock_choice = MagicMock()
            mock_choice.message.content = '{"startup_name": "TestCo", "confidence_score": 0.8}'
            mock_response.choices = [mock_choice]
            
            mock_client = MagicMock()
            mock_client.chat.complete.return_value = mock_response
            mock_mistral.return_value = mock_client
            
            client = MistralClient(api_key="test_key")
            messages = [ChatMessage(role="user", content="test")]
            
            result = await client.chat(messages=messages, response_format={"type": "json_object"})
            
            # Should be valid JSON
            parsed = json.loads(result)
            assert parsed["startup_name"] == "TestCo"
            assert parsed["confidence_score"] == 0.8


