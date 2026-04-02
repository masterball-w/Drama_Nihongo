import json
import requests
from typing import List, Dict, Any, Optional
from dataclasses import asdict
from src.config import LLM_CONFIG, BATCH_SIZE, MAX_RETRIES
from src.stt_processor import SubtitleSegment


class LLMAnalyzer:
    def __init__(self, api_key: Optional[str] = None, api_url: Optional[str] = None,
                 model: Optional[str] = None, timeout: int = 400):
        self.api_key = api_key or LLM_CONFIG["api_key"]
        self.api_url = api_url or LLM_CONFIG["api_url"]
        self.model = model or LLM_CONFIG["model"]
        self.timeout = timeout
        self.custom_system_prompt = None

    def _build_prompt(self, segments: List[SubtitleSegment]) -> str:
        sentences = []
        for seg in segments:
            sentences.append(f"[{seg.id}] {seg.japanese_sentence}")

        sentences_text = "\n".join(sentences)

        if self.custom_system_prompt:
            base_instruction = self.custom_system_prompt
        else:
            base_instruction = """你是一个专业的日语教师。我将提供一组日语视频字幕，请结合上下文，为每一句提供精准的中文翻译、提取核心单词（给出假名和中文意思），并提取1-2个核心语法进行简要讲解。"""

        prompt = f"""{base_instruction}

字幕列表：
{sentences_text}

请严格按照以下JSON数组格式返回结果，不要包含任何其他文字：
[
  {{
    "id": 1,
    "chinese_translation": "中文翻译",
    "vocabulary": [
      {{"word": "单词", "kana": "假名", "meaning": "意思"}}
    ],
    "grammar": [
      {{"pattern": "语法模式", "explanation": "解释"}}
    ]
  }}
]

注意：
1. 必须返回有效的JSON格式
2. 每个句子都要处理
3. 单词和语法要准确且有教学价值
4. 翻译要自然流畅，符合上下文语境"""

        return prompt

    def _call_api(self, prompt: str) -> str:
        headers = {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json"
        }

        payload = {
            "model": self.model,
            "messages": [
                {"role": "user", "content": prompt}
            ],
            "temperature": 0.3,
            "max_tokens": 8000
        }

        print(f"  Sending request to API (timeout: {self.timeout}s)...")
        response = requests.post(
            self.api_url,
            headers=headers,
            json=payload,
            timeout=self.timeout
        )

        response.raise_for_status()
        result = response.json()
        print(f"  API response received successfully")

        return result["choices"][0]["message"]["content"]

    def _parse_response(self, response_text: str) -> List[Dict[str, Any]]:
        try:
            json_start = response_text.find('[')
            json_end = response_text.rfind(']') + 1

            if json_start == -1 or json_end == 0:
                raise ValueError("No valid JSON array found in response")

            json_str = response_text[json_start:json_end]
            return json.loads(json_str)

        except json.JSONDecodeError as e:
            raise ValueError(f"Failed to parse JSON: {e}")

    def analyze_batch(self, segments: List[SubtitleSegment]) -> List[Dict[str, Any]]:
        prompt = self._build_prompt(segments)

        for attempt in range(MAX_RETRIES):
            try:
                print(f"  Attempt {attempt + 1}/{MAX_RETRIES}...")
                response = self._call_api(prompt)
                results = self._parse_response(response)
                print(f"  Parsed {len(results)} results from API")
                return results
            except Exception as e:
                print(f"  Attempt {attempt + 1} failed: {type(e).__name__}: {e}")
                if attempt == MAX_RETRIES - 1:
                    raise RuntimeError(f"Failed after {MAX_RETRIES} attempts: {e}")
                continue

        return []

    def analyze_all(self, segments: List[SubtitleSegment],
                    batch_size: int = 5) -> List[SubtitleSegment]:
        all_results = []
        total_batches = (len(segments) + batch_size - 1) // batch_size

        for i in range(0, len(segments), batch_size):
            batch = segments[i:i + batch_size]
            batch_num = i // batch_size + 1

            print(f"Processing batch {batch_num}/{total_batches} ({len(batch)} segments)...")

            try:
                results = self.analyze_batch(batch)

                result_map = {r["id"]: r for r in results}

                for seg in batch:
                    if seg.id in result_map:
                        result = result_map[seg.id]
                        seg.chinese_translation = result.get("chinese_translation", "")
                        seg.vocabulary = result.get("vocabulary", [])
                        seg.grammar = result.get("grammar", [])

                all_results.extend(batch)

            except Exception as e:
                print(f"Error processing batch {batch_num}: {e}")
                all_results.extend(batch)

        return all_results
