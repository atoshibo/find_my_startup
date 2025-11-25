"""
Multilingual query generation and expansion
"""
import logging
from typing import List, Set
from langdetect import detect
from deep_translator import GoogleTranslator

logger = logging.getLogger(__name__)

# Language-specific query templates
LANGUAGE_TEMPLATES = {
    "en": [
        "{topic} startup",
        "{topic} company",
        "{topic} SaaS",
        "{topic} platform",
        "{topic} solution",
        "best {topic} tools",
        "{topic} software",
    ],
    "fr": [
        "startup {topic}",
        "entreprise {topic}",
        "plateforme {topic}",
        "solution {topic}",
        "meilleur {topic}",
        "logiciel {topic}",
    ],
    "ru": [
        "стартап {topic}",
        "компания {topic}",
        "платформа {topic}",
        "решение {topic}",
        "лучший {topic}",
        "софт {topic}",
    ],
}

translator_cache = {}


def translate_text(text: str, target_lang: str) -> str:
    """Translate text using deep-translator's GoogleTranslator with caching."""
    try:
        if target_lang not in translator_cache:
            translator_cache[target_lang] = GoogleTranslator(source="auto", target=target_lang)
        return translator_cache[target_lang].translate(text)
    except Exception as exc:
        logger.warning(f"Translation failed for target={target_lang}: {exc}")
        return text


class QueryGenerator:
    """Generates and expands search queries in multiple languages"""
    
    def __init__(self):
        self.seen_queries: Set[str] = set()
        self.detected_languages: Set[str] = set()
    
    def generate_queries(self, seed_topics: List[str], languages: List[str]) -> List[tuple[str, str]]:
        """
        Generate queries for given topics and languages
        Returns list of (query_text, language_code) tuples
        """
        queries = []
        
        # Generate queries for requested languages
        for lang in languages:
            if lang in LANGUAGE_TEMPLATES:
                for topic in seed_topics:
                    for template in LANGUAGE_TEMPLATES[lang]:
                        query = template.format(topic=topic)
                        if query not in self.seen_queries:
                            queries.append((query, lang))
                            self.seen_queries.add(query)
        
        return queries
    
    def expand_to_language(self, query: str, target_lang: str) -> str:
        """Translate a query to target language"""
        try:
            if target_lang in LANGUAGE_TEMPLATES:
                # Use templates for better results
                templates = LANGUAGE_TEMPLATES[target_lang]
                # Simple approach: translate and use first template
                return translate_text(query, target_lang)
            return query
        except Exception as e:
            logger.warning(f"Failed to translate query '{query}' to {target_lang}: {e}")
            return query
    
    def detect_language_from_text(self, text: str) -> str:
        """Detect language from text and add to detected languages"""
        try:
            lang = detect(text)
            if lang not in self.detected_languages:
                self.detected_languages.add(lang)
                logger.info(f"Detected new language: {lang}")
            return lang
        except Exception as e:
            logger.warning(f"Failed to detect language: {e}")
            return "en"
    
    def expand_queries_for_detected_languages(self, queries: List[tuple[str, str]], seed_topics: List[str]) -> List[tuple[str, str]]:
        """Expand queries to newly detected languages"""
        new_queries = []
        
        for detected_lang in self.detected_languages:
            if detected_lang not in LANGUAGE_TEMPLATES:
                # Generate queries for newly detected language
                for topic in seed_topics:
                    # Use translation as fallback
                    for en_template in LANGUAGE_TEMPLATES.get("en", []):
                        query = en_template.format(topic=topic)
                        translated = self.expand_to_language(query, detected_lang)
                        if translated not in self.seen_queries:
                            new_queries.append((translated, detected_lang))
                            self.seen_queries.add(translated)
        
        return new_queries


