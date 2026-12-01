import httpx
import datetime
from typing import Optional

from .framing_analyzer import FramingAnalyzer
from headline_analyst.utils.requests import httpx_request_with_retries
from headline_analyst.data import *


class GeminiFramingAnalyzer(FramingAnalyzer):
    """Gemini cloud LLM for headline framing analysis"""

    def __init__(self, api_key: str, model: str, url: str, max_concurrency: int = 5):
        super().__init__(AnalysisResponse, max_concurrency=max_concurrency)
        self.api_key = api_key
        self.model = model
        self.client = None
        self.cache_id: Optional[str] = None
        self.cache_expiry: Optional[datetime.datetime] = None
        self.url = url

    async def __aenter__(self):
        self.client = httpx.AsyncClient()
        return self

    async def __aexit__(self, exc_type, exc, tb):
        await self.client.aclose()
        self.client = None

    async def _generate_structured(self, prompt: str, schema: dict) -> str:
        if self.client is None:
            raise RuntimeError("Client not initialized. Use async with.")

        json_req = {
            "contents": [{"parts": [{"text": prompt}]}],
            "generationConfig": {
                "temperature": 0.0,
                "response_mime_type": "application/json",
                "response_schema": schema,
            },
        }

        response = await httpx_request_with_retries(
            method="POST",
            url=self.url,
            client=self.client,
            json=json_req,
            timeout=60.0,
            max_retries=3,
        )

        return response.json()["candidates"][0]["content"]["parts"][0]["text"]
