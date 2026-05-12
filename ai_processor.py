import os
import google.genai as genai
from google.genai import types
from dotenv import load_dotenv
import logging
import json
import time
import re
from datetime import datetime

load_dotenv()

# Set up logging
logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(levelname)s - %(message)s')

EXPANSOES = {
    "mulheres": "mulheres OR WIE OR 'Women in Engineering' OR 'Women in Computing' OR WIT OR gênero OR diversidade OR STEM",
    "agro":     "agroecologia OR agronomia OR CONNEPI OR ciências agrárias OR agropecuária",
    "ia":       "inteligência artificial OR machine learning OR deep learning OR BRACIS OR ENIAC OR KDMILE",
    "educação": "educação OR EduComp OR SBIE OR WIE OR CBIE OR ensino",
    "saude":    "saúde OR telemedicina OR SBCAS OR bioinformática OR saúde digital",
}

class AIProcessor:
    def __init__(self, api_key=None):
        self.api_key = api_key or os.getenv("GOOGLE_API_KEY")
        self.client = None
        if self.api_key:
            try:
                self.client = genai.Client(api_key=self.api_key)
                logging.info("AI Model (google-genai) initialized successfully.")
            except Exception as e:
                logging.error(f"Failed to initialize AI Client: {e}")
        else:
            logging.warning("No GOOGLE_API_KEY found. AI features will be disabled.")

    def enriquecer_tema(self, tema: str) -> str:
        """Expands the theme for better search coverage."""
        tema_lower = tema.lower()
        
        # Busca por substrings nas chaves para ver se o tema já é uma das categorias conhecidas
        for chave, expansao in EXPANSOES.items():
            if chave in tema_lower:
                # Se o tema já for uma expansão (contém termos técnicos), não adiciona mais
                termos_expansao = expansao.lower().replace("'", "").split(" or ")
                if any(t.strip() in tema_lower for t in termos_expansao):
                    return tema
                return f"{tema} ({expansao})"
        
        return tema

    def busca_ativa_global_sync(self, tema: str, only_open: bool = True) -> list[dict]:
        """Versão síncrona para ser executada em thread."""
        if not self.client:
            return []

        prompt = f"""
        Você é um agente de pesquisa acadêmica internacional. Sua tarefa é encontrar eventos (conferências, simpósios, workshops) com submissões ABERTAS para 2026.
        
        TEMA DE PESQUISA: {tema}
        
        INSTRUÇÕES DE BUSCA:
        1. Use o Google Search para encontrar o site oficial dos eventos relacionados ao tema acima.
        2. Foque em conferências de renome (IEEE, ACM, SBC, Springer) e eventos acadêmicos legítimos.
        3. Procure especificamente por "Call for Papers" ou "Submissions" para 2026.
        
        TERMOS SUGERIDOS:
        - "call for papers {tema} 2026"
        - "submission deadline {tema} conference 2026"
        - "{tema} symposium 2026 open"
        
        Retorne um JSON seguindo este formato rigorosamente:
        {{
          "eventos": [
            {{
              "nome": "Nome completo do evento",
              "sigla": "SIGLA",
              "area": "Área de pesquisa",
              "deadline_submissao": "DD/MM/AAAA",
              "data_evento": "Mês/Ano ou período",
              "local": "Cidade, País ou Online",
              "url": "URL oficial do evento",
              "organizador": "Ex: IEEE, ACM, SBC",
              "qualis": "A1/A2/B1 ou null",
              "descricao": "Resumo de 1 frase sobre o foco do evento"
            }}
          ]
        }}
        
        REGRAS:
        - Retorne apenas eventos com submissão aberta em 2026.
        - Mínimo 5, máximo 20 resultados.
        - Se não encontrar nada para 2026, procure por chamadas permanentes relacionadas ao tema.
        - Retorne APENAS o JSON.
        """
        for tentativa in range(2):
            try:
                response = self.client.models.generate_content(
                    model="gemini-2.0-flash",
                    contents=prompt,
                    config=types.GenerateContentConfig(
                        tools=[types.Tool(google_search=types.GoogleSearch())],
                        temperature=0.1,
                    )
                )
                texto = re.sub(r"```json|```", "", response.text).strip()
                eventos_raw = json.loads(texto).get("eventos", [])
                
                eventos_normalizados = []
                for e in eventos_raw:
                    evento = {
                        "title": e.get("nome", e.get("sigla", "Evento sem nome")),
                        "link": e.get("url", "#"),
                        "prazo": e.get("deadline_submissao", "Ver site"),
                        "local": e.get("local", "Brasil / Online"),
                        "resumo": e.get("descricao", ""),
                        "status_detalhado": "Aberto",
                        "esta_aberto": True,
                        "source": "Web Intelligence",
                        "relevancia": "Alta",
                        "categoria": e.get("area", "Acadêmico"),
                        "publico": e.get("organizador", "Pesquisadores"),
                        "is_ai": True
                    }
                    eventos_normalizados.append(evento)
                
                logging.info(f"Busca global retornou {len(eventos_normalizados)} eventos para '{tema}'")
                return eventos_normalizados

            except Exception as e:
                if "429" in str(e) or "503" in str(e):
                    match = re.search(r'seconds:\s*(\d+)', str(e))
                    espera = min(int(match.group(1)) if match else 15, 30)
                    logging.warning(f"Erro temporário (Rate Limit/Busy) — aguardando {espera}s...")
                    time.sleep(espera)
                else:
                    logging.error(f"Erro Gemini: {e}")
                    break
        return []

    async def busca_ativa_global(self, tema: str, only_open: bool = True) -> list[dict]:
        """Wrapper assíncrono que roda a busca síncrona em uma thread."""
        return await asyncio.to_thread(self.busca_ativa_global_sync, tema, only_open)  # retorna lista vazia, o sistema continua com scrapers
