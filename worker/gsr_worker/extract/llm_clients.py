"""
LLM provider abstraction for entity extraction
Supports Mistral (default), OpenAI (optional), and local models
"""
import logging
import json
import os
from abc import ABC, abstractmethod
from typing import Dict, List, Optional, Any
from dataclasses import dataclass

logger = logging.getLogger(__name__)

LLM_PROVIDER = os.getenv("LLM_PROVIDER", "mistral" if os.getenv("MISTRAL_API_KEY") else "openai")
LLM_TEMPERATURE = float(os.getenv("LLM_TEMPERATURE", "0.3"))
MISTRAL_API_KEY = os.getenv("MISTRAL_API_KEY")
OPENAI_API_KEY = os.getenv("OPENAI_API_KEY")

try:  # pragma: no cover - handled via tests
    from mistralai import Mistral as Mistral
except ImportError:  # pragma: no cover - dependency optional
    Mistral = None


@dataclass
class ChatMessage:
    """Chat message structure"""
    role: str  # "system", "user", "assistant"
    content: str


class BaseLLMClient(ABC):
    """Base class for LLM clients"""
    
    @abstractmethod
    async def chat(
        self,
        messages: List[ChatMessage],
        response_format: Optional[Dict[str, str]] = None,
        temperature: float = 0.3,
        max_tokens: int = 2000
    ) -> str:
        """
        Send chat completion request
        Returns the content of the response message
        """
        pass
    
    @abstractmethod
    def is_available(self) -> bool:
        """Check if client is available (has API key, etc.)"""
        pass


class MistralClient(BaseLLMClient):
    """Mistral AI client using official SDK"""
    
    def __init__(self, api_key: Optional[str] = None, model: Optional[str] = None):
        self.api_key = api_key or os.getenv("MISTRAL_API_KEY")
        self.model = model or os.getenv("MISTRAL_MODEL", "mistral-small-latest")
        self._client = None
        
        if self.api_key:
            try:
                if Mistral is None:
                    raise ImportError("mistralai package not available")
                self._client = Mistral(api_key=self.api_key)
                logger.info(f"Mistral client initialized with model {self.model}")
            except ImportError:
                logger.error("mistralai package not installed. Install with: pip install mistralai")
            except Exception as e:
                logger.error(f"Failed to initialize Mistral client: {e}")
    
    def is_available(self) -> bool:
        return self._client is not None and self.api_key is not None
    
    async def chat(
        self,
        messages: List[ChatMessage],
        response_format: Optional[Dict[str, str]] = None,
        temperature: float = 0.3,
        max_tokens: int = 2000
    ) -> str:
        """Send chat completion using Mistral API"""
        if not self.is_available():
            raise ValueError("Mistral client not available")
        
        # Convert messages to Mistral format
        mistral_messages = [
            {"role": msg.role, "content": msg.content}
            for msg in messages
        ]
        
        try:
            # Mistral API call
            response = self._client.chat.complete(
                model=self.model,
                messages=mistral_messages,
                temperature=temperature,
                max_tokens=max_tokens,
                response_format=response_format  # {"type": "json_object"} for JSON mode
            )
            
            return response.choices[0].message.content
        except Exception as e:
            logger.error(f"Mistral API error: {e}")
            raise


class OpenAIClient(BaseLLMClient):
    """OpenAI client (optional fallback)"""
    
    def __init__(self, api_key: Optional[str] = None, model: Optional[str] = None):
        self.api_key = api_key or os.getenv("OPENAI_API_KEY")
        self.model = model or os.getenv("LLM_MODEL", "gpt-4o-mini")
        self._client = None
        
        if self.api_key:
            try:
                from openai import OpenAI
                self._client = OpenAI(api_key=self.api_key)
                logger.info(f"OpenAI client initialized with model {self.model}")
            except ImportError:
                logger.error("openai package not installed. Install with: pip install openai")
            except Exception as e:
                logger.error(f"Failed to initialize OpenAI client: {e}")
    
    def is_available(self) -> bool:
        return self._client is not None and self.api_key is not None
    
    async def chat(
        self,
        messages: List[ChatMessage],
        response_format: Optional[Dict[str, str]] = None,
        temperature: float = 0.3,
        max_tokens: int = 2000
    ) -> str:
        """Send chat completion using OpenAI API"""
        if not self.is_available():
            raise ValueError("OpenAI client not available")
        
        # Convert messages to OpenAI format
        openai_messages = [
            {"role": msg.role, "content": msg.content}
            for msg in messages
        ]
        
        try:
            response = self._client.chat.completions.create(
                model=self.model,
                messages=openai_messages,
                temperature=temperature,
                max_tokens=max_tokens,
                response_format=response_format  # {"type": "json_object"} for JSON mode
            )
            
            return response.choices[0].message.content
        except Exception as e:
            logger.error(f"OpenAI API error: {e}")
            raise


def get_llm_client() -> BaseLLMClient:
    """
    Factory function to get the appropriate LLM client based on configuration
    Priority: LLM_PROVIDER env var, then Mistral if key exists, then OpenAI
    """
    provider = LLM_PROVIDER.lower()
    
    if provider == "mistral" or (provider != "openai" and MISTRAL_API_KEY):
        client = MistralClient()
        if client.is_available():
            return client
        logger.warning("Mistral not available, falling back to OpenAI")
    
    if provider == "openai" or OPENAI_API_KEY:
        client = OpenAIClient()
        if client.is_available():
            return client
    
    raise ValueError(
        "No LLM provider available. Set MISTRAL_API_KEY or OPENAI_API_KEY, "
        "or install a local model provider."
    )


