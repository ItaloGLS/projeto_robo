import os
import sys
import pandas as pd
import asyncio
import logging
import re
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from scraper import FacepeScraper, CnpqScraper, IfpeScraper, EducompScraper, ConnepiScraper
from ai_processor import AIProcessor

# Logging setup
logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(levelname)s - %(message)s')

executor = ThreadPoolExecutor(max_workers=5)

class RoboVarre:
    def __init__(self, api_key=None):
        self.scrapers = [
            FacepeScraper(), 
            CnpqScraper(), 
            IfpeScraper(), 
            EducompScraper(),
            ConnepiScraper()
        ]
        self.ai = AIProcessor(api_key=api_key)
        self.results = []

    async def scrape_todos_portais(self, tema: str = None):
        """Executa todos os scrapers em paralelo e filtra pelo tema."""
        loop = asyncio.get_event_loop()
        
        def run_scraper(scraper):
            try:
                resultados = scraper.scrape()
                if tema and tema.lower() != "geral":
                    # Expansão para filtragem local
                    expansao = self.ai.enriquecer_tema(tema).lower()
                    # Pega tanto a frase expandida quanto palavras individuais do tema original
                    termos = expansao.replace("(", "").replace(")", "").replace("'", "").replace(" or ", "|").split("|")
                    palavras_chave = tema.lower().split()
                    
                    # Limpa e unifica termos
                    todos_termos = set([t.strip() for t in termos if len(t.strip()) > 2])
                    todos_termos.update([p.strip() for p in palavras_chave if len(p.strip()) > 2])
                    
                    if not todos_termos: return resultados

                    filtrados = []
                    # Regex para qualquer um dos termos como palavra inteira
                    padrao = re.compile(r'\b(' + '|'.join(map(re.escape, todos_termos)) + r')\b', re.IGNORECASE)
                    
                    for e in resultados:
                        texto = (e.get("title", "") + " " + e.get("description", "")).lower()
                        # Se o tema for muito específico (mais de 2 palavras), aceita se pelo menos 1 palavra principal bater
                        if len(palavras_chave) >= 2:
                            # Filtra palavras comuns (stop words) para não dar falso positivo
                            palavras_importantes = [p for p in palavras_chave if len(p) > 3]
                            if any(p in texto for p in palavras_importantes):
                                filtrados.append(e)
                                continue
                        
                        if padrao.search(texto):
                            filtrados.append(e)
                    return filtrados
                return resultados
            except Exception as e:
                logging.error(f"Erro no scraper {scraper.name}: {e}")
                return []

        tarefas = [loop.run_in_executor(executor, run_scraper, s) for s in self.scrapers]
        resultados = await asyncio.gather(*tarefas, return_exceptions=True)
        
        eventos = []
        nomes = [s.name for s in self.scrapers]
        for nome, resultado in zip(nomes, resultados):
            if isinstance(resultado, Exception):
                logging.warning(f"Scraper {nome} falhou: {resultado}")
            else:
                logging.info(f"Scraper {nome} retornou {len(resultado)} eventos após filtragem.")
                eventos.extend(resultado)
        return eventos

    def deduplicar_e_filtrar(self, eventos: list[dict], apenas_abertos: bool) -> list[dict]:
        """Deduplica por URL/Título e aplica filtros de integridade científica."""
        logging.info(f"Iniciando deduplicação e filtragem de {len(eventos)} eventos.")
        vistos_url = set()
        vistos_titulo = set()
        unicos = []
        descartados_duplicados = 0
        descartados_nao_academicos = 0
        descartados_nao_abertos = 0

        for evento in eventos:
            # Se o evento vem da IA, confiamos na relevância e pulamos filtros de palavra-chave/ruído
            if evento.get("is_ai"):
                unicos.append(evento)
                vistos_url.add(evento.get("link", "").strip().lower())
                continue

            url = evento.get("link", evento.get("url", "")).strip().lower()
            titulo = evento.get("title", evento.get("nome", "")).strip().lower()[:50]

            if (url and url in vistos_url) or (titulo and titulo in vistos_titulo):
                descartados_duplicados += 1
                continue

            if url: vistos_url.add(url)
            if titulo: vistos_titulo.add(titulo)

            # Filtro acadêmico: descartar ruído
            texto_analise = (evento.get("description", "") + evento.get("title", "")).lower()
            palavras_ruido = ["concurso público", "licitação", "pregão", "processo seletivo rh", "vagas clt"]
            if any(p in texto_analise for p in palavras_ruido):
                logging.info(f"Descartado (não acadêmico): {evento.get('title', '')[:50]}")
                descartados_nao_academicos += 1
                continue

            # Check openness if requested
            if apenas_abertos and not evento.get('esta_aberto', True):
                logging.info(f"Descartado (não aberto): {evento.get('title', '')[:50]}")
                descartados_nao_abertos += 1
                continue

            unicos.append(evento)
        
        logging.info(f"Deduplicação e filtragem concluídas:")
        logging.info(f"  - Duplicados descartados: {descartados_duplicados}")
        logging.info(f"  - Não acadêmicos descartados: {descartados_nao_academicos}")
        logging.info(f"  - Não abertos descartados (se aplicável): {descartados_nao_abertos}")
        logging.info(f"  - Eventos únicos restantes: {len(unicos)}")

        return unicos

    async def run(self, tema: str, apenas_abertos: bool) -> list[dict]:
        """
        Foca EXCLUSIVAMENTE na busca ativa da IA (Gemini).
        Scrapers locais desativados temporariamente a pedido do usuário.
        """
        logging.info(f"Iniciando RoboVarre 2.0 (MODO IA EXCLUSIVA) - Busca: {tema}")
        
        try:
            # Executa apenas a busca da IA
            ia_resultados = await self.ai.busca_ativa_global(tema, apenas_abertos)
            self.results = self.deduplicar_e_filtrar(ia_resultados, apenas_abertos)
        except Exception as e:
            logging.error(f"Erro na busca exclusiva da IA: {e}")
            self.results = []
        
        logging.info(f"Busca finalizada. {len(self.results)} eventos da IA encontrados.")
        return self.results

    def save_to_csv(self, filename="editais_encontrados.csv"):
        if not self.results: return
        pd.DataFrame(self.results).to_csv(filename, index=False, encoding='utf-8-sig')

if __name__ == "__main__":
    # Teste rápido via terminal
    async def test():
        api_key = os.getenv("GOOGLE_API_KEY")
        robo = RoboVarre(api_key=api_key)
        res = await robo.run(query="mulheres", only_open=True)
        for i, e in enumerate(res, 1):
            print(f"{i}. {e.get('title')} - {e.get('link')}")

    asyncio.run(test())
