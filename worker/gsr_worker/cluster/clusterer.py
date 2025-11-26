"""
Concept clustering and ranking
"""
import logging
import json
from typing import List, Dict
from sqlmodel import Session, select
from gsr_worker.db.database import get_session
from gsr_worker.db import models
import numpy as np
from sklearn.cluster import DBSCAN
from gsr_worker.cluster.embedding_clients import get_embedding_client, BaseEmbeddingClient

try:  # pragma: no cover
    import umap
except ImportError:  # pragma: no cover
    umap = None

try:  # pragma: no cover
    import hdbscan
except ImportError:  # pragma: no cover
    hdbscan = None

try:  # pragma: no cover
    import huggingface_hub
    if not hasattr(huggingface_hub, "cached_download"):
        from huggingface_hub import hf_hub_download

        def _compat_cached_download(*args, **kwargs):
            return hf_hub_download(*args, **kwargs)

        huggingface_hub.cached_download = _compat_cached_download

        try:
            from huggingface_hub import file_download

            file_download.cached_download = _compat_cached_download
        except Exception:
            pass
except ImportError:  # pragma: no cover
    huggingface_hub = None

logger = logging.getLogger(__name__)


class ConceptClusterer:
    """Clusters startups into concepts and ranks them"""
    
    def __init__(self):
        try:
            self.embedding_client: BaseEmbeddingClient = get_embedding_client()
            logger.info("Embedding client initialized: %s", self.embedding_client.__class__.__name__)
        except ValueError as exc:
            logger.warning("Embedding client unavailable: %s. Clustering will be skipped.", exc)
            self.embedding_client = None
    
    def cluster_startups(self, startups: List[models.StartupExtracted]) -> Dict[int, List[int]]:
        """Cluster startups by concept using embeddings with optional UMAP/HDBSCAN."""
        if len(startups) < 2:
            return {}

        texts = []
        for startup in startups:
            text = f"{startup.startup_name} {startup.short_description}"
            if startup.concept_label:
                text += f" {startup.concept_label}"
            if startup.sector:
                text += f" sector:{startup.sector}"
            if startup.price_or_business_model:
                text += f" business_model:{startup.price_or_business_model}"
            texts.append(text)

        embeddings = self._embed_texts(texts)
        if embeddings.size == 0:
            logger.warning("Embedding generation failed; skipping clustering")
            return {}

        if umap and hdbscan and len(startups) >= 5:
            reducer = umap.UMAP(n_neighbors=6, min_dist=0.2, metric="cosine")
            reduced = reducer.fit_transform(embeddings)
            clusterer = hdbscan.HDBSCAN(min_cluster_size=3, metric="euclidean")
            cluster_labels = clusterer.fit_predict(reduced)
        else:
            clustering = DBSCAN(eps=0.5, min_samples=2, metric="cosine")
            cluster_labels = clustering.fit_predict(embeddings)

        clusters: Dict[int, List[int]] = {}
        for idx, label in enumerate(cluster_labels):
            if label == -1:
                continue
            clusters.setdefault(label, []).append(startups[idx].id)
        return clusters
    
    def calculate_replicability_score(self, startup: models.StartupExtracted) -> float:
        """
        Calculate how easy it is to replicate this startup under €100k
        Returns 0-1, higher = easier to replicate
        """
        score = 0.5  # Base score
        
        # Factors that make replication easier:
        # - Simple business model
        # - Low-tech solution
        # - No mention of large funding (suggests lower barriers)
        # - Clear pricing model
        
        traction = json.loads(startup.traction_signals or "{}")
        funding = json.loads(startup.funding_signals or "{}")
        
        # If no large funding mentioned, easier to replicate
        if not funding.get("amount") or "million" not in str(funding.get("amount", "")).lower():
            score += 0.2
        
        # If pricing is clear and reasonable, easier
        if startup.price_or_business_model:
            if any(word in startup.price_or_business_model.lower() for word in ["saas", "subscription", "monthly"]):
                score += 0.1
        
        # If description is simple/clear, easier
        if len(startup.short_description) < 200:
            score += 0.1
        
        # If no complex tech mentioned, easier
        complex_tech = ["AI", "machine learning", "blockchain", "quantum"]
        if not any(tech in startup.short_description.upper() for tech in complex_tech):
            score += 0.1
        
        return min(1.0, score)
    
    def calculate_traction_confidence(self, startup: models.StartupExtracted) -> float:
        """Calculate confidence in traction signals"""
        traction = json.loads(startup.traction_signals or "{}")
        
        confidence = 0.0
        
        # More signals = higher confidence
        signal_count = sum(1 for v in traction.values() if v and str(v).strip())
        confidence += min(0.5, signal_count * 0.1)
        
        # Specific strong signals
        if traction.get("customers") or traction.get("users"):
            confidence += 0.3
        if traction.get("revenue"):
            confidence += 0.2
        
        return min(1.0, confidence)
    
    def rank_concepts(
        self,
        clusters: Dict[int, List[int]],
        startups: List[models.StartupExtracted],
        momentum_map: Dict[int, float],
        replicability_map: Dict[int, float],
    ) -> List[Dict]:
        """Rank concepts by various factors"""
        startup_dict = {s.id: s for s in startups}
        
        concept_scores = []
        
        for cluster_id, startup_ids in clusters.items():
            cluster_startups = [startup_dict[sid] for sid in startup_ids if sid in startup_dict]
            
            if not cluster_startups:
                continue
            
            # Calculate aggregate scores
            if cluster_startups:
                replicability_scores = [
                    replicability_map.get(s.canonical_id, self.calculate_replicability_score(s))
                    for s in cluster_startups
                ]
            else:
                replicability_scores = []
            avg_replicability = np.mean(replicability_scores) if replicability_scores else 0.0
            avg_traction = np.mean([self.calculate_traction_confidence(s) for s in cluster_startups])
            avg_confidence = np.mean([s.confidence_score for s in cluster_startups])
            momentum_scores = [
                momentum_map.get(s.canonical_id, 0.0)
                for s in cluster_startups
                if s.canonical_id
            ]
            avg_momentum = np.mean(momentum_scores) if momentum_scores else 0.0
            
            # Determine concept name (use most common concept_label or generate from descriptions)
            concept_labels = [s.concept_label for s in cluster_startups if s.concept_label]
            if concept_labels:
                concept_name = max(set(concept_labels), key=concept_labels.count)
            else:
                # Generate from first startup's description
                concept_name = cluster_startups[0].startup_name
            
            # Determine domain/sector
            sectors = [s.sector for s in cluster_startups if s.sector]
            domain = max(set(sectors), key=sectors.count) if sectors else None
            
            # Create description from startups
            descriptions = [s.short_description for s in cluster_startups[:3]]
            description = " | ".join(desc[:100] for desc in descriptions)
            
            # Competitor examples
            competitor_examples = [s.startup_name for s in cluster_startups[:5]]
            business_models = [s.price_or_business_model for s in cluster_startups if s.price_or_business_model]
            business_model = max(set(business_models), key=business_models.count) if business_models else None
            
            # Market size proxy (number of startups in cluster)
            market_size_proxy = len(cluster_startups)
            
            # Competition difficulty (inverse of replicability)
            competition_difficulty = "Low" if avg_replicability > 0.7 else "Medium" if avg_replicability > 0.4 else "High"
            
            concept_scores.append({
                "cluster_id": cluster_id,
                "concept_name": concept_name,
                "domain": domain,
                "business_model": business_model,
                "description": description,
                "market_size_proxy": market_size_proxy,
                "competition_difficulty": competition_difficulty,
                "competitor_examples": competitor_examples,
                "traction_confidence": avg_traction,
                "replicability_score": avg_replicability,
                "momentum_score": avg_momentum,
                "startup_ids": startup_ids
            })
        
        concept_scores.sort(
            key=lambda x: (x["momentum_score"] * 0.6) + (x["replicability_score"] * 0.4),
            reverse=True
        )
        
        return concept_scores
    
    async def process_run(self, run_id: int):
        """Process clustering for a run"""
        with next(get_session()) as session:
            # Get all extracted startups for this run
            statement = select(models.StartupExtracted).where(
                models.StartupExtracted.run_id == run_id
            )
            startups = session.exec(statement).all()
            
            if len(startups) < 2:
                logger.warning(f"Not enough startups ({len(startups)}) to cluster for run {run_id}. Skipping clustering.")
                return
            
            if not self.embedding_client:
                logger.warning(
                    f"No embedding provider available for run {run_id}. "
                    "Clustering skipped. Startups will still be extracted and available."
                )
                return
            
            logger.info(f"Clustering {len(startups)} startups for run {run_id}")
            
            # Cluster startups
            clusters = self.cluster_startups(startups)
            
            if not clusters:
                logger.warning(f"No clusters formed for run {run_id} (startups may be too diverse)")
                return
            
            # Rank concepts
            momentum_records = {
                record.canonical_id: record.total_score
                for record in session.exec(
                    select(models.MomentumScore).where(models.MomentumScore.run_id == run_id)
                ).all()
            }
            replicability_records = {
                record.canonical_id: record.score
                for record in session.exec(
                    select(models.ReplicabilityScore).where(models.ReplicabilityScore.run_id == run_id)
                ).all()
            }

            ranked_concepts = self.rank_concepts(clusters, startups, momentum_records, replicability_records)
            
            # Store concepts
            for concept_data in ranked_concepts:
                concept = models.ConceptCluster(
                    run_id=run_id,
                    concept_name=concept_data["concept_name"],
                    domain=concept_data["domain"],
                    business_model=concept_data.get("business_model"),
                    description=concept_data["description"],
                    market_size_proxy=float(concept_data["market_size_proxy"]),
                    competition_difficulty=concept_data["competition_difficulty"],
                    competitor_examples=json.dumps(concept_data["competitor_examples"]),
                    traction_confidence=concept_data["traction_confidence"],
                    replicability_score=concept_data["replicability_score"],
                    momentum_score=concept_data["momentum_score"],
                    startup_ids=json.dumps(concept_data["startup_ids"])
                )
                session.add(concept)
            
            session.commit()
            logger.info(f"Created {len(ranked_concepts)} concept clusters for run {run_id}")

    def _embed_texts(self, texts: List[str]) -> np.ndarray:
        if not self.embedding_client:
            logger.error("No embedding provider available")
            return np.zeros((0, 0))
        try:
            vectors = self.embedding_client.embed_texts(texts)
            return np.array(vectors)
        except Exception as exc:
            logger.error("Failed to generate embeddings: %s", exc)
            return np.zeros((0, 0))

