"""
Integration tests for Mistral LLM client (real API, requires MISTRAL_API_KEY)
"""
import pytest
import os
import json
from gsr_worker.extract.llm_clients import MistralClient, ChatMessage, get_llm_client

MISTRAL_API_KEY = os.getenv("MISTRAL_API_KEY")


@pytest.mark.integration
@pytest.mark.skipif(not MISTRAL_API_KEY, reason="MISTRAL_API_KEY not set")
class TestMistralIntegration:
    """Integration tests with real Mistral API"""
    
    @pytest.mark.asyncio
    async def test_mistral_simple_json_request(self):
        """Test simple JSON request to Mistral API"""
        client = MistralClient(api_key=MISTRAL_API_KEY)
        
        assert client.is_available(), "Mistral client should be available with API key"
        
        messages = [
            ChatMessage(role="system", content="You are a helpful assistant. Always return valid JSON."),
            ChatMessage(role="user", content="Return a JSON object with a single field 'foo' set to 'bar'. No other text.")
        ]
        
        result = await client.chat(
            messages=messages,
            response_format={"type": "json_object"},
            temperature=0.1,
            max_tokens=50
        )
        
        # Should be valid JSON
        parsed = json.loads(result)
        assert "foo" in parsed
        assert parsed["foo"] == "bar"
    
    @pytest.mark.asyncio
    async def test_mistral_startup_extraction_format(self):
        """Test Mistral with startup extraction format"""
        client = MistralClient(api_key=MISTRAL_API_KEY)
        
        prompt = """Extract information about a startup from this text:
        "Acme Corp is a SaaS company providing AI tools for retail operations. 
        They have 1000 customers and raised $5M in seed funding."
        
        Return JSON with: startup_name, sector, short_description, confidence_score."""
        
        messages = [
            ChatMessage(role="system", content="You extract startup information. Always return valid JSON."),
            ChatMessage(role="user", content=prompt)
        ]
        
        result = await client.chat(
            messages=messages,
            response_format={"type": "json_object"},
            temperature=0.3,
            max_tokens=200
        )
        
        parsed = json.loads(result)
        
        # Validate structure
        assert "startup_name" in parsed
        assert "sector" in parsed
        assert "short_description" in parsed
        assert "confidence_score" in parsed
        
        # Validate values
        assert parsed["startup_name"] == "Acme Corp" or "Acme" in parsed["startup_name"]
        assert isinstance(parsed["confidence_score"], (int, float))
    
    @pytest.mark.asyncio
    async def test_get_llm_client_factory_mistral(self):
        """Test get_llm_client factory returns Mistral when key is set"""
        with pytest.MonkeyPatch().context() as m:
            m.setenv("MISTRAL_API_KEY", MISTRAL_API_KEY)
            m.setenv("LLM_PROVIDER", "mistral")
            
            client = get_llm_client()
            
            assert isinstance(client, MistralClient)
            assert client.is_available()
    
    @pytest.mark.asyncio
    async def test_mistral_json_retry_scenario(self):
        """Test that Mistral handles JSON parsing errors gracefully"""
        client = MistralClient(api_key=MISTRAL_API_KEY)
        
        # Request that might return invalid JSON (though with json_object mode it should be valid)
        messages = [
            ChatMessage(role="user", content="Return JSON with field test='value'")
        ]
        
        result = await client.chat(
            messages=messages,
            response_format={"type": "json_object"},
            temperature=0.1,
            max_tokens=50
        )
        
        # Should always be parseable with json_object mode
        try:
            parsed = json.loads(result)
            assert isinstance(parsed, dict)
        except json.JSONDecodeError:
            pytest.fail(f"Mistral returned invalid JSON: {result}")


