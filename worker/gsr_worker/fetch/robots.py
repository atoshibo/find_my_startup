"""
Robots.txt checker
"""
import logging
from urllib.parse import urlparse, urljoin
from urllib.robotparser import RobotFileParser
from urllib.request import urlopen
import httpx

logger = logging.getLogger(__name__)


class RobotsChecker:
    """Checks robots.txt compliance"""
    
    def __init__(self):
        self.robots_cache = {}
        self.user_agent = "GlobalStartupRadar/1.0"
    
    def get_robots_url(self, url: str) -> str:
        """Get robots.txt URL for a given URL"""
        parsed = urlparse(url)
        return f"{parsed.scheme}://{parsed.netloc}/robots.txt"
    
    async def can_fetch(self, url: str, strict: bool = True) -> bool:
        """
        Check if URL can be fetched according to robots.txt
        Returns True if allowed, False if disallowed
        """
        if not strict:
            return True
        
        try:
            parsed = urlparse(url)
            base_url = f"{parsed.scheme}://{parsed.netloc}"
            
            # Check cache
            if base_url in self.robots_cache:
                rp = self.robots_cache[base_url]
            else:
                # Fetch robots.txt
                robots_url = self.get_robots_url(url)
                try:
                    async with httpx.AsyncClient() as client:
                        response = await client.get(robots_url, timeout=5.0, follow_redirects=True)
                        if response.status_code == 200:
                            rp = RobotFileParser()
                            rp.set_url(robots_url)
                            rp.read()
                            self.robots_cache[base_url] = rp
                        else:
                            # No robots.txt or error - allow by default
                            return True
                except Exception as e:
                    logger.debug(f"Could not fetch robots.txt for {base_url}: {e}")
                    # Allow by default if robots.txt is not accessible
                    return True
            
            # Check if allowed
            return rp.can_fetch(self.user_agent, url)
        except Exception as e:
            logger.warning(f"Error checking robots.txt for {url}: {e}")
            # On error, allow if not strict
            return not strict


