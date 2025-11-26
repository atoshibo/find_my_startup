#!/usr/bin/env python3
"""
End-to-end test harness for Free Mode.
Tests the entire pipeline in FREE_MODE=true configuration.
"""
import os
import sys
import time
import json
import httpx
from pathlib import Path
from datetime import datetime
from typing import Dict, Any, Optional

# Add parent directory to path for imports
sys.path.insert(0, str(Path(__file__).parent.parent))

API_BASE_URL = os.getenv("API_BASE_URL", "http://localhost:8000")
API_TIMEOUT = 300.0  # 5 minutes for API calls
POLL_INTERVAL = 5  # seconds
MAX_WAIT_TIME = 3600  # 1 hour max wait


class TestHarness:
    def __init__(self, api_url: str = API_BASE_URL):
        self.api_url = api_url
        self.client = httpx.Client(timeout=API_TIMEOUT)
        self.run_id: Optional[int] = None
        self.report_data: Dict[str, Any] = {
            "test_started_at": datetime.now().isoformat(),
            "status": "RUNNING",
            "errors": [],
            "warnings": [],
        }
    
    def log(self, message: str, level: str = "INFO"):
        """Log a message"""
        timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        print(f"[{timestamp}] [{level}] {message}")
        if level == "ERROR":
            self.report_data["errors"].append(f"{timestamp}: {message}")
        elif level == "WARNING":
            self.report_data["warnings"].append(f"{timestamp}: {message}")
    
    def check_api_health(self) -> bool:
        """Check if API is accessible"""
        try:
            response = self.client.get(f"{self.api_url}/")
            if response.status_code == 200:
                self.log("API is accessible")
                return True
            else:
                self.log(f"API returned status {response.status_code}", "ERROR")
                return False
        except Exception as e:
            self.log(f"Failed to connect to API: {e}", "ERROR")
            return False
    
    def create_run(self, seed_topics: list, free_mode: bool = True) -> Optional[int]:
        """Create a new run"""
        self.log(f"Creating run with seed_topics={seed_topics}, free_mode={free_mode}")
        
        payload = {
            "seed_topics": seed_topics,
            "max_pages_per_query": 3 if free_mode else 10,
            "languages_core": ["en"],
            "languages_explore": [],
            "strict_robots": True,
            "continuous_auto": False,
        }
        
        try:
            response = self.client.post(
                f"{self.api_url}/api/v1/runs",
                json=payload
            )
            response.raise_for_status()
            run_data = response.json()
            self.run_id = run_data["id"]
            self.log(f"Created run ID: {self.run_id}")
            self.report_data["run_id"] = self.run_id
            self.report_data["seed_topics"] = seed_topics
            self.report_data["free_mode"] = free_mode
            return self.run_id
        except Exception as e:
            self.log(f"Failed to create run: {e}", "ERROR")
            return None
    
    def poll_run_status(self) -> Dict[str, Any]:
        """Poll run status until completion"""
        if not self.run_id:
            raise ValueError("No run ID available")
        
        start_time = time.time()
        last_status = None
        
        while True:
            elapsed = time.time() - start_time
            if elapsed > MAX_WAIT_TIME:
                self.log(f"Timeout after {MAX_WAIT_TIME}s", "ERROR")
                break
            
            try:
                response = self.client.get(f"{self.api_url}/api/v1/runs/{self.run_id}")
                response.raise_for_status()
                run_data = response.json()
                
                status = run_data["status"]
                stage = run_data.get("current_stage", "unknown")
                progress = run_data.get("progress_percent", 0)
                
                # Log status changes
                if status != last_status:
                    self.log(f"Run status: {status} (stage: {stage}, progress: {progress}%)")
                    last_status = status
                
                # Check if completed
                if status == "completed":
                    self.log("Run completed successfully!")
                    self.report_data["run_data"] = run_data
                    return run_data
                elif status == "failed":
                    self.log("Run failed", "ERROR")
                    self.report_data["run_data"] = run_data
                    return run_data
                
                # Wait before next poll
                time.sleep(POLL_INTERVAL)
                
            except Exception as e:
                self.log(f"Error polling run status: {e}", "ERROR")
                time.sleep(POLL_INTERVAL)
        
        return {}
    
    def fetch_metrics(self) -> Dict[str, Any]:
        """Fetch final run metrics"""
        if not self.run_id:
            return {}
        
        try:
            response = self.client.get(f"{self.api_url}/api/v1/runs/{self.run_id}")
            response.raise_for_status()
            run_data = response.json()
            
            metrics = {
                "queries_generated": run_data.get("queries_generated", 0),
                "pages_fetched": run_data.get("pages_fetched", 0),
                "pages_blocked": run_data.get("pages_blocked", 0),
                "pages_parsed": run_data.get("pages_parsed", 0),
                "startups_extracted": run_data.get("startups_extracted", 0),
                "clusters_formed": run_data.get("clusters_formed", 0),
                "progress_percent": run_data.get("progress_percent", 0),
                "current_stage": run_data.get("current_stage", "unknown"),
            }
            
            self.report_data["metrics"] = metrics
            return metrics
        except Exception as e:
            self.log(f"Failed to fetch metrics: {e}", "ERROR")
            return {}
    
    def fetch_startups(self) -> list:
        """Fetch extracted startups"""
        if not self.run_id:
            return []
        
        try:
            response = self.client.get(f"{self.api_url}/api/v1/runs/{self.run_id}/startups")
            response.raise_for_status()
            startups = response.json()
            self.log(f"Fetched {len(startups)} startups")
            self.report_data["startups_sample"] = startups[:10]  # First 10
            return startups
        except Exception as e:
            self.log(f"Failed to fetch startups: {e}", "ERROR")
            return []
    
    def fetch_concepts(self) -> list:
        """Fetch concept clusters"""
        if not self.run_id:
            return []
        
        try:
            response = self.client.get(f"{self.api_url}/api/v1/runs/{self.run_id}/concepts")
            response.raise_for_status()
            concepts = response.json()
            self.log(f"Fetched {len(concepts)} concept clusters")
            self.report_data["concepts_sample"] = concepts[:5]  # First 5
            return concepts
        except Exception as e:
            self.log(f"Failed to fetch concepts: {e}", "ERROR")
            return []
    
    def export_csv(self, export_type: str = "startups") -> Optional[str]:
        """Export data as CSV"""
        if not self.run_id:
            return None
        
        endpoint_map = {
            "startups": f"/api/v1/runs/{self.run_id}/export/csv",
            "clusters": f"/api/v1/runs/{self.run_id}/export/clusters/csv",
        }
        
        endpoint = endpoint_map.get(export_type)
        if not endpoint:
            self.log(f"Unknown export type: {export_type}", "ERROR")
            return None
        
        try:
            response = self.client.get(f"{self.api_url}{endpoint}")
            response.raise_for_status()
            
            # Save to file
            output_dir = Path("backend/data/exports") / str(self.run_id)
            output_dir.mkdir(parents=True, exist_ok=True)
            output_file = output_dir / f"{export_type}.csv"
            
            with open(output_file, "wb") as f:
                f.write(response.content)
            
            self.log(f"Exported {export_type} CSV to {output_file}")
            self.report_data.setdefault("exports", []).append(str(output_file))
            return str(output_file)
        except Exception as e:
            self.log(f"Failed to export {export_type} CSV: {e}", "ERROR")
            return None
    
    def export_json(self, export_type: str = "startups") -> Optional[str]:
        """Export data as JSON"""
        if not self.run_id:
            return None
        
        endpoint_map = {
            "startups": f"/api/v1/runs/{self.run_id}/export/startups.json",
            "clusters": f"/api/v1/runs/{self.run_id}/export/concepts.json",
        }
        
        endpoint = endpoint_map.get(export_type)
        if not endpoint:
            self.log(f"Unknown export type: {export_type}", "ERROR")
            return None
        
        try:
            response = self.client.get(f"{self.api_url}{endpoint}")
            response.raise_for_status()
            data = response.json()
            
            # Save to file
            output_dir = Path("backend/data/exports") / str(self.run_id)
            output_dir.mkdir(parents=True, exist_ok=True)
            output_file = output_dir / f"{export_type}.json"
            
            with open(output_file, "w", encoding="utf-8") as f:
                json.dump(data, f, indent=2, ensure_ascii=False)
            
            self.log(f"Exported {export_type} JSON to {output_file}")
            self.report_data.setdefault("exports", []).append(str(output_file))
            return str(output_file)
        except Exception as e:
            self.log(f"Failed to export {export_type} JSON: {e}", "ERROR")
            return None
    
    def generate_report(self) -> str:
        """Generate markdown test report"""
        self.report_data["test_completed_at"] = datetime.now().isoformat()
        
        metrics = self.report_data.get("metrics", {})
        
        # Determine overall status
        if self.report_data["errors"]:
            status = "FAIL"
        elif metrics.get("startups_extracted", 0) == 0:
            status = "PARTIAL"
        else:
            status = "PASS"
        
        self.report_data["status"] = status
        
        # Generate markdown
        report_lines = [
            "# Free Mode End-to-End Test Report",
            "",
            f"**Test Date:** {self.report_data['test_started_at']}",
            f"**Status:** {status}",
            "",
            "## Summary",
            "",
        ]
        
        if status == "PASS":
            report_lines.append("✅ **Test PASSED** - System completed successfully in Free Mode")
        elif status == "PARTIAL":
            report_lines.append("⚠️ **Test PARTIAL** - System completed but with limited results")
        else:
            report_lines.append("❌ **Test FAILED** - System encountered errors")
        
        report_lines.extend([
            "",
            "## Test Configuration",
            "",
            f"- **Run ID:** {self.report_data.get('run_id', 'N/A')}",
            f"- **Free Mode:** {self.report_data.get('free_mode', False)}",
            f"- **Seed Topics:** {', '.join(self.report_data.get('seed_topics', []))}",
            "",
            "## Run Metrics",
            "",
            f"- **Queries Generated:** {metrics.get('queries_generated', 0)}",
            f"- **Pages Fetched:** {metrics.get('pages_fetched', 0)}",
            f"- **Pages Blocked:** {metrics.get('pages_blocked', 0)}",
            f"- **Pages Parsed:** {metrics.get('pages_parsed', 0)}",
            f"- **Startups Extracted:** {metrics.get('startups_extracted', 0)}",
            f"- **Clusters Formed:** {metrics.get('clusters_formed', 0)}",
            f"- **Progress:** {metrics.get('progress_percent', 0)}%",
            f"- **Current Stage:** {metrics.get('current_stage', 'unknown')}",
            "",
        ])
        
        # Warnings
        if self.report_data["warnings"]:
            report_lines.extend([
                "## Warnings",
                "",
            ])
            for warning in self.report_data["warnings"]:
                report_lines.append(f"- ⚠️ {warning}")
            report_lines.append("")
        
        # Errors
        if self.report_data["errors"]:
            report_lines.extend([
                "## Errors",
                "",
            ])
            for error in self.report_data["errors"]:
                report_lines.append(f"- ❌ {error}")
            report_lines.append("")
        
        # Sample startups
        startups_sample = self.report_data.get("startups_sample", [])
        if startups_sample:
            report_lines.extend([
                "## Sample Extracted Startups",
                "",
            ])
            for startup in startups_sample[:5]:
                report_lines.extend([
                    f"### {startup.get('startup_name', 'Unknown')}",
                    f"- **Sector:** {startup.get('sector', 'N/A')}",
                    f"- **Description:** {startup.get('short_description', 'N/A')[:100]}...",
                    f"- **Confidence:** {startup.get('confidence_score', 0):.2f}",
                    "",
                ])
        
        # Sample concepts
        concepts_sample = self.report_data.get("concepts_sample", [])
        if concepts_sample:
            report_lines.extend([
                "## Sample Concept Clusters",
                "",
            ])
            for concept in concepts_sample[:3]:
                report_lines.extend([
                    f"### {concept.get('concept_name', 'Unknown')}",
                    f"- **Domain:** {concept.get('domain', 'N/A')}",
                    f"- **Startup Count:** {concept.get('startup_count', 0)}",
                    f"- **Momentum Score:** {concept.get('momentum_score', 0):.2f}",
                    f"- **Replicability Score:** {concept.get('replicability_score', 0):.2f}",
                    "",
                ])
        
        # Exports
        exports = self.report_data.get("exports", [])
        if exports:
            report_lines.extend([
                "## Generated Exports",
                "",
            ])
            for export_path in exports:
                report_lines.append(f"- `{export_path}`")
            report_lines.append("")
        
        report_lines.extend([
            "## Recommendations",
            "",
        ])
        
        if metrics.get("startups_extracted", 0) == 0:
            report_lines.append("- ⚠️ No startups were extracted. Check:")
            report_lines.append("  - Search providers are working (HN Algolia, GitHub)")
            report_lines.append("  - Pages are being fetched successfully")
            report_lines.append("  - LLM extraction is working")
        
        if metrics.get("clusters_formed", 0) == 0:
            report_lines.append("- ⚠️ No clusters were formed. This may be normal if:")
            report_lines.append("  - Embeddings are unavailable (check local model installation)")
            report_lines.append("  - Less than 2 startups were extracted")
            report_lines.append("  - Startups are too diverse to cluster")
        
        if metrics.get("pages_fetched", 0) == 0:
            report_lines.append("- ❌ No pages were fetched. Check:")
            report_lines.append("  - Search providers are returning results")
            report_lines.append("  - Network connectivity")
            report_lines.append("  - robots.txt restrictions (if strict_robots=true)")
        
        report_lines.append("")
        report_lines.append("---")
        report_lines.append(f"*Report generated at {datetime.now().isoformat()}*")
        
        return "\n".join(report_lines)
    
    def save_report(self, output_path: str = "TEST_REPORT_FREE_MODE.md"):
        """Save test report to file"""
        report_content = self.generate_report()
        output_file = Path(output_path)
        output_file.write_text(report_content, encoding="utf-8")
        self.log(f"Test report saved to {output_file}")
        return str(output_file)
    
    def run_full_test(self, seed_topics: list, free_mode: bool = True) -> bool:
        """Run the complete test suite"""
        self.log("=" * 60)
        self.log("Starting Free Mode End-to-End Test")
        self.log("=" * 60)
        
        # Step 1: Check API health
        if not self.check_api_health():
            self.log("API health check failed", "ERROR")
            return False
        
        # Step 2: Create run
        run_id = self.create_run(seed_topics, free_mode)
        if not run_id:
            self.log("Failed to create run", "ERROR")
            return False
        
        # Step 3: Poll until completion
        self.log("Polling run status until completion...")
        run_data = self.poll_run_status()
        
        if run_data.get("status") != "completed":
            self.log(f"Run did not complete successfully. Status: {run_data.get('status')}", "ERROR")
        
        # Step 4: Fetch metrics
        metrics = self.fetch_metrics()
        self.log(f"Final metrics: {metrics}")
        
        # Step 5: Fetch results
        startups = self.fetch_startups()
        concepts = self.fetch_concepts()
        
        # Step 6: Export data
        self.export_csv("startups")
        self.export_csv("clusters")
        self.export_json("startups")
        self.export_json("clusters")
        
        # Step 7: Generate report
        report_file = self.save_report()
        self.log(f"Test completed. Report: {report_file}")
        
        # Determine success
        success = (
            run_data.get("status") == "completed" and
            metrics.get("startups_extracted", 0) > 0
        )
        
        return success


def main():
    """Main entry point"""
    import argparse
    
    parser = argparse.ArgumentParser(description="Free Mode End-to-End Test")
    parser.add_argument(
        "--seed-topics",
        nargs="+",
        default=["retail tech", "AI compliance micro-saas"],
        help="Seed topics for the test run"
    )
    parser.add_argument(
        "--free-mode",
        action="store_true",
        default=True,
        help="Run in free mode (default: True)"
    )
    parser.add_argument(
        "--api-url",
        default=API_BASE_URL,
        help=f"API base URL (default: {API_BASE_URL})"
    )
    
    args = parser.parse_args()
    
    harness = TestHarness(api_url=args.api_url)
    success = harness.run_full_test(
        seed_topics=args.seed_topics,
        free_mode=args.free_mode
    )
    
    sys.exit(0 if success else 1)


if __name__ == "__main__":
    main()

