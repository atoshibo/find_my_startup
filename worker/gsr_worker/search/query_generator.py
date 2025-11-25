"""
Multilingual query generation and expansion
"""
import logging
from typing import List, Set
from langdetect import detect
from deep_translator import GoogleTranslator

logger = logging.getLogger(__name__)

# Language-specific query templates - tuned for startup discovery, not generic articles
LANGUAGE_TEMPLATES = {
    "en": [
        "{topic} SaaS startup",
        "{topic} B2B startup",
        "{topic} software company",
        "startup {topic} funding",
        "{topic} startup company",
        "{topic} platform startup",
        "{topic} solution startup",
        "best {topic} startup",
        "{topic} tech startup",
        "{topic} software startup",
    ],
    "fr": [
        "startup {topic} SaaS",
        "startup {topic} B2B",
        "entreprise {topic} logiciel",
        "startup {topic} financement",
        "startup {topic} plateforme",
        "meilleure startup {topic}",
        "startup tech {topic}",
    ],
    "ru": [
        "стартап {topic} SaaS",
        "стартап {topic} B2B",
        "компания {topic} софт",
        "стартап {topic} финансирование",
        "стартап {topic} платформа",
        "лучший стартап {topic}",
        "технологический стартап {topic}",
    ],
    "pt": [
        "startup {topic} SaaS",
        "startup {topic} B2B",
        "empresa {topic} software",
        "startup {topic} financiamento",
        "startup {topic} plataforma",
        "melhor startup {topic}",
        "startup tech {topic}",
        "startup {topic} crescimento",
    ],
    "es": [
        "startup {topic} SaaS",
        "startup {topic} B2B",
        "empresa {topic} software",
        "startup {topic} financiación",
        "startup {topic} plataforma",
        "mejor startup {topic}",
        "startup tech {topic}",
        "startup {topic} crecimiento",
    ],
    "zh": [
        "{topic} SaaS 初创公司",
        "{topic} B2B 创业公司",
        "{topic} 软件公司",
        "{topic} 初创公司 融资",
        "{topic} 平台 创业公司",
        "最佳 {topic} 初创公司",
        "{topic} 科技 创业公司",
        "高增长 {topic} 初创公司",
    ],
    "de": [
        "{topic} SaaS Startup",
        "{topic} B2B Startup",
        "{topic} Software Unternehmen",
        "{topic} Startup Finanzierung",
        "{topic} Plattform Startup",
        "beste {topic} Startup",
        "{topic} Tech Startup",
    ],
    "it": [
        "{topic} SaaS startup",
        "{topic} B2B startup",
        "{topic} azienda software",
        "{topic} startup finanziamento",
        "{topic} piattaforma startup",
        "migliore startup {topic}",
        "{topic} tech startup",
    ],
    "uk": [
        "{topic} SaaS стартап",
        "{topic} B2B стартап",
        "{topic} компанія софт",
        "{topic} стартап фінансування",
        "{topic} платформа стартап",
        "найкращий стартап {topic}",
        "{topic} технологічний стартап",
    ],
    "pl": [
        "{topic} SaaS startup",
        "{topic} B2B startup",
        "{topic} firma oprogramowanie",
        "{topic} startup finansowanie",
        "{topic} platforma startup",
        "najlepszy startup {topic}",
        "{topic} tech startup",
    ],
}

translator_cache = {}

RETAIL_PATTERNS = [
    "inventory optimization",
    "demand forecasting software",
    "loss prevention ai",
    "planogram compliance tool",
    "checkout automation platform",
    "store analytics dashboard",
    "retail replenishment saas",
    "shelf monitoring computer vision",
]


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
    
    def generate_queries(
        self,
        seed_topics: List[str],
        core_languages: List[str],
        explore_languages: List[str],
    ) -> List[tuple[str, str]]:
        """
        Generate queries for given topics and languages
        Returns list of (query_text, language_code) tuples
        """
        queries = []
        
        # Generate queries for requested languages
        requested_languages = []
        for lang in core_languages + [lang for lang in explore_languages if lang not in core_languages]:
            if lang not in requested_languages:
                requested_languages.append(lang)

        for lang in requested_languages:
            if lang in LANGUAGE_TEMPLATES:
                for topic in seed_topics:
                    variants = self._topic_variants(topic)
                    for template in LANGUAGE_TEMPLATES[lang]:
                        for variant in variants:
                            query = template.format(topic=variant)
                            if query not in self.seen_queries:
                                queries.append((query, lang))
                                self.seen_queries.add(query)
        
        return queries
    
    def _topic_variants(self, topic: str) -> List[str]:
        variants = [topic]
        if "retail" in topic.lower():
            for suffix in RETAIL_PATTERNS:
                variants.append(f"{topic} {suffix}")
        return variants
    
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


