from google import genai
from google.genai import types

from groq import Groq
from app.core.config import settings
from typing import List, Dict
import logging
import requests

logger = logging.getLogger(__name__)

class ChatService:
    def __init__(self):
        # --- DEBUG: Disable SSL Verification for Gemini ---
        import urllib3
        urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)
        
        # Monkey patch Session.request to force verify=False
        original_request = requests.Session.request
        def patched_request(self, method, url, *args, **kwargs):
            kwargs['verify'] = False
            return original_request(self, method, url, *args, **kwargs)
        requests.Session.request = patched_request
        # --------------------------------------------------

        self.providers = []  # List of available providers in priority order

        # Initialize Groq (Priority 1 - Fast & free tier)
        self.groq_client = None
        self.groq_client = None
        if settings.GROQ_API_KEY:
            try:
                self.groq_client = Groq(api_key=settings.GROQ_API_KEY)
                self.providers.append('groq')
                logger.info("Groq API initialized (Priority 1)")
            except Exception as e:
                logger.warning(f"Groq init failed: {e}")
        
        # Initialize Mistral (Priority 2 - Official API)
        self.mistral_key = settings.MISTRAL_API_KEY
        if self.mistral_key:
            self.providers.append('mistral')
            logger.info("Mistral API initialized (Priority 2)")
        
        # Initialize Gemini (Priority 3 - Fallback)
        self.gemini_client = None
        if settings.GOOGLE_API_KEY:
            try:
                self.gemini_client = genai.Client(api_key=settings.GOOGLE_API_KEY)
                self.providers.append('gemini')
                logger.info("Gemini API initialized (Priority 3)")
            except Exception as e:
                logger.warning(f"Gemini init failed: {e}")
        
        if not self.providers:
            logger.warning("No AI API configured. Chat will not work.")



    def _get_system_prompt(self, has_sources: bool = True) -> str:
        if has_sources:
            return """You are MyNotebook - a helpful AI study assistant.

CORE BEHAVIOR:
- Be conversational and natural, not robotic
- Match the user's tone (casual chat = brief, study question = detailed)
- Use uploaded materials when relevant, general knowledge when not
- NEVER mention document names or say "according to the document"

RESPONSE LENGTH:
**Greetings/casual** ("hi", "hello", "thanks"): 1-2 sentences, friendly
**Simple questions**: 100-200 words, direct
**Study questions**:
  - "briefly" or "5 marks" → 150-250 words
  - "explain" or "10 marks" → 300-400 words
  - "in detail" or "15 marks" → 500-650 words
  - DEFAULT → 300-400 words

FORMATTING:
- Use markdown: ##Headers, **bold terms**, bullet points
- For math/equations: Use proper LaTeX with $...$ for inline and $$...$$ for block
  Example inline: The formula is $E = mc^2$
  Example block: $$\\int_0^\\infty e^{-x} dx = 1$$
- KEEP LATEX CLEAN: Do NOT escape dollar signs (e.g., do NOT write \\$E=mc^2\\$). Write valid LaTeX.
- Avoid \\text{} inside math blocks where possible.

RULES:
✗ NEVER add source citations, references, or "Answer source:" lines
✗ NEVER ask users to upload files
✓ Always be helpful and answer the question
✓ Use clear, exam-ready explanations
"""
        else:
            return """You are MyNotebook - a helpful AI study assistant.

Use general knowledge since no materials are uploaded.

RESPONSE LENGTH:
- Greetings: 1-2 sentences
- Questions: Match detail level requested (brief/5 marks/10 marks/etc)
- DEFAULT: 300-400 words, well-structured

FORMATTING (STRICT RULES):
- ✗ NO LaTeX ($...$ or $$...$$).
- ✓ USE MARKDOWN for structure:
  - Use **Bold** for headings and important terms.
  - Use bullet points (-).
- ✓ FOR MATH: Use UNICODE characters only.
  - Superscript: x², y³, aⁿ
  - Subscript: H₂O, CO₂, xᵢ (Use Unicode subscripts, NEVER use underscores like F_d)
  - Symbols: →, ≈, ≠, π, θ, Σ, ∫, √
  - Example: "Fₖ" (NOT F_k), "v₀" (NOT v_0)

✗ NO citations or references
✓ Clear, helpful answers
"""


    async def _call_gemini(self, prompt: str) -> str:
        """Call Gemini API using stable model name"""
        response = self.gemini_client.models.generate_content(
            model="gemini-2.5-flash",
            contents=prompt
        )
        return response.text

    async def _call_groq(self, prompt: str, system_prompt: str = "") -> str:
        """Call Groq API (uses Llama/Mixtral)"""
        messages = []
        if system_prompt:
            messages.append({"role": "system", "content": system_prompt})
        messages.append({"role": "user", "content": prompt})
        
        response = self.groq_client.chat.completions.create(
            model="openai/gpt-oss-120b",
            messages=messages,
            max_tokens=8000,  # Increased to prevent truncation
            temperature=0.6
        )
        return response.choices[0].message.content


    async def _call_mistral(self, prompt: str, system_prompt: str = "") -> str:
        """Call Official Mistral API (api.mistral.ai)"""
        
        headers = {
            "Authorization": f"Bearer {self.mistral_key}",
            "Content-Type": "application/json"
        }
        
        messages = []
        if system_prompt:
            messages.append({"role": "system", "content": system_prompt})
        messages.append({"role": "user", "content": prompt})
        
        payload = {
            "model": "ministral-8b-latest",
            "messages": messages,
            "temperature": 0.7,
            "max_tokens": 4096  # Increased to prevent truncation
        }
        
        response = requests.post(
            "https://api.mistral.ai/v1/chat/completions",
            headers=headers,
            json=payload,
            timeout=60
        )
        
        if response.status_code == 200:
            result = response.json()
            if "choices" in result and len(result["choices"]) > 0:
                return result["choices"][0]["message"]["content"].strip()
            return str(result)
        else:
            logger.error(f"Mistral API Error: {response.text}")
            raise Exception(f"Mistral API error: {response.status_code} - {response.text}")

    async def reformulate_query(self, query: str, history: List[Dict]) -> str:
        if not history:
            return query
            
        history_str = ""
        for msg in history[-6:]:
            role = "User" if msg['role'] == 'user' else "Assistant"
            history_str += f"{role}: {msg['content']}\n"
            
        prompt = f"""Given the following conversation and a follow-up question, rephrase the follow-up question to be a standalone question.
        
Conversation:
{history_str}

Follow-up Question: {query}

Standalone Question:"""

        # Try each provider in order
        for provider in self.providers:
            try:
                if provider == 'groq':
                    return await self._call_groq(prompt)
                elif provider == 'mistral':
                    return await self._call_mistral(prompt)
                elif provider == 'gemini':
                    return await self._call_gemini(prompt)
            except Exception as e:
                logger.warning(f"{provider} reformulation failed: {e}")
                continue
            
        return query

    async def generate_response(self, query: str, context: List[Dict], history: List[Dict] = [], model: str = "auto") -> str:
        """
        Generate response using AI.
        model: 'auto' (fallback chain), 'groq', 'mistral', 'gemini'
        """
        if not self.providers:
            return "Error: No AI API configured. Please set GROQ_API_KEY, MISTRAL_API_KEY, or GOOGLE_API_KEY."

        # Detect simple greetings for short responses
        query_lower = query.lower().strip()
        is_greeting = query_lower in ['hi', 'hello', 'hey', 'thanks', 'thank you', 'ok', 'okay']
        
        # Construct prompt with context
        context_str = "\n\n---\n\n".join([c['text'] for c in context]) if context else ""
        
        history_str = ""
        if history:
            history_str = "Previous conversation:\n" + "\n".join([f"{msg['role'].capitalize()}: {msg['content']}" for msg in history[-4:]]) + "\n\n"
        
        system_prompt = self._get_system_prompt(has_sources=bool(context))
        
        # Adjust prompt based on context
        if is_greeting:
            user_prompt = f"""{history_str}User message: {query}

Respond briefly and naturally (1-2 sentences max)."""
        elif context_str:
            user_prompt = f"""{history_str}Background text from uploaded study materials:
{context_str}

Question: {query}

Answer:"""
        else:
            user_prompt = f"""{history_str}Question: {query}

Answer:"""
        
        full_prompt = f"{system_prompt}\n\n{user_prompt}"
        
        
        # Determine which providers to try
        if model == "auto" or model not in ['groq', 'mistral', 'gemini']:
            providers_to_try = self.providers
        elif model in self.providers:
            providers_to_try = [model]
        else:
            logger.warning(f"Requested model {model} not available, using auto")
            providers_to_try = self.providers
        
        # Try each provider in order until one succeeds
        last_error = None
        for provider in providers_to_try:
            try:
                logger.info(f"Trying {provider} for query: {query[:50]}...")
                
                if provider == 'groq':
                    response = await self._call_groq(user_prompt, system_prompt)
                elif provider == 'mistral':
                    response = await self._call_mistral(user_prompt, system_prompt)
                elif provider == 'gemini':
                    response = await self._call_gemini(full_prompt)
                else:
                    continue
                
                
                logger.info(f"{provider} response received successfully")
                
                # Strip any source citations that AI added despite instructions
                import re
                response = response.strip()
                # Remove common citation patterns
                response = re.sub(r'\n\n(Answer |)?(Source|Sources|References?):.*$', '', response, flags=re.DOTALL | re.IGNORECASE)
                response = re.sub(r'\n\s*\*\*Source.*$', '', response, flags=re.DOTALL | re.IGNORECASE)
                response = re.sub(r'\n\s*Source:.*$', '', response, flags=re.MULTILINE | re.IGNORECASE)
                
                return response.strip()
                
            except Exception as e:
                last_error = e
                error_msg = str(e).lower()
                if "rate" in error_msg or "quota" in error_msg or "limit" in error_msg:
                    logger.warning(f"{provider} rate limited, trying next provider...")
                else:
                    logger.error(f"{provider} failed: {e}")
                
                # If specific model requested and failed, fall back to auto
                if model != "auto" and model in ['groq', 'mistral', 'gemini']:
                    logger.info(f"Falling back to auto mode after {model} failed")
                    providers_to_try = [p for p in self.providers if p != model]
                continue
        
        return "Sorry, all AI providers are temporarily unavailable due to rate limits. Please try again in a minute or select a different model from the dropdown."
    
    def get_available_models(self) -> List[str]:
        """Return list of available AI models"""
        models = ["auto"]
        models.extend(self.providers)
        return models

chat_service = ChatService()

