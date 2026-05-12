import requests
from bs4 import BeautifulSoup
from abc import ABC, abstractmethod
import logging
import urllib3

# Suppress only the single InsecureRequestWarning from urllib3
urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)

logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(levelname)s - %(message)s')

class BaseScraper(ABC):
    def __init__(self, name, url):
        self.name = name
        self.url = url
        self.blacklist = [
            'resultado preliminar', 'resultado final', 'homologação', 
            'lista de espera', 'convocação', 'concurso público', 
            'servidor', 'cargo', 'vagas', 'vestibular', 'sisu',
            'resultado da seleção', 'lista de aprovados', 'especialização',
            'processo seletivo', 'curso de'
        ]

    def is_valid_title(self, title):
        """Filters out titles that are just results/homologations."""
        title_lower = title.lower()
        return not any(word in title_lower for word in self.blacklist)

    @abstractmethod
    def scrape(self):
        pass

class FacepeScraper(BaseScraper):
    def __init__(self):
        super().__init__("FACEPE", "https://www.facepe.br/editais/todos/")

    def scrape(self):
        logging.info(f"Scraping {self.name}...")
        try:
            response = requests.get(self.url, timeout=30)
            response.raise_for_status()
            soup = BeautifulSoup(response.content, 'html.parser')
            
            editais = []
            for item in soup.find_all(['div', 'p']):
                text = item.get_text(separator=' ', strip=True)
                if any(kw in text.lower() for kw in ['chamada', 'pesquisa', 'tecnologia', 'inovação']) and self.is_valid_title(text):
                    link_tag = item.find('a', href=True) or item.find_next('a', href=True)
                    
                    link = link_tag['href'] if link_tag else self.url
                    
                    title = text.split('\n')[0].strip()
                    if len(title) > 200: title = title[:197] + "..."
                    
                    editais.append({
                        'source': self.name,
                        'title': title,
                        'link': link,
                        'description': text
                    })
            
            unique_editais = {e['title']: e for e in editais}.values()
            return list(unique_editais)
        except Exception as e:
            logging.error(f"Error scraping {self.name}: {e}")
            return []

class CnpqScraper(BaseScraper):
    def __init__(self):
        super().__init__("CNPq", "https://www.gov.br/cnpq/pt-br/chamadas/abertas-para-submissao")

    def scrape(self):
        logging.info(f"Scraping {self.name} from the correct modern portal...")
        try:
            headers = {
                'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/91.0.4472.124 Safari/537.36'
            }
            response = requests.get(self.url, headers=headers, timeout=30)
            response.raise_for_status()
            soup = BeautifulSoup(response.content, 'html.parser')
            
            editais = []
            # On this page, each call is usually in a specific container
            for item in soup.find_all(['div', 'article'], class_=lambda x: x and ('chamada' in x.lower() or 'item' in x.lower())):
                title_tag = item.find(['h2', 'h3'])
                if title_tag:
                    title = title_tag.get_text(strip=True)
                    link_tag = item.find('a', href=True)
                    link = link_tag['href'] if link_tag else self.url
                    if not link.startswith('http'):
                        link = "https://www.gov.br" + link
                    
                    description_tag = item.find('p')
                    description = description_tag.get_text(strip=True) if description_tag else title

                    if ('chamada' in title.lower() or 'pesquisa' in title.lower()) and self.is_valid_title(title):
                        editais.append({
                            'source': self.name,
                            'title': title,
                            'link': link,
                            'description': description
                        })
            
            # Fallback if specific classes are not found
            if not editais:
                for item in soup.find_all('a', href=True):
                    text = item.get_text(strip=True)
                    if ('chamada' in text.lower() or 'submissão' in text.lower()) and self.is_valid_title(text):
                        link = item['href']
                        if not link.startswith('http'):
                            link = "https://www.gov.br" + link
                        editais.append({
                            'source': self.name,
                            'title': text,
                            'link': link,
                            'description': text
                        })

            unique_editais = {e['title']: e for e in editais}.values()
            return list(unique_editais)
        except Exception as e:
            logging.error(f"Error scraping modern CNPq portal: {e}")
            return []


class IfpeScraper(BaseScraper):
    def __init__(self):
        super().__init__("IFPE", "https://portal.ifpe.edu.br/noticias/")
        self.urls = [
            "https://portal.ifpe.edu.br/noticias/",
            "https://portal.ifpe.edu.br/o-ifpe/pesquisa/editais/",
            "https://portal.ifpe.edu.br/o-ifpe/extensao/editais/"
        ]

    def scrape(self):
        logging.info(f"Scraping {self.name}...")
        all_editais = []
        for url in self.urls:
            try:
                response = requests.get(url, timeout=30)
                response.raise_for_status()
                soup = BeautifulSoup(response.content, 'html.parser')
                
                # IFPE news focusing on academic events and calls
                for item in soup.find_all(['h2', 'h3', 'a', 'p']):
                    text = item.get_text(strip=True)
                    if any(kw in text.lower() for kw in ['chamada', 'submissão', 'evento', 'congresso', 'seminário', 'call for papers']) and self.is_valid_title(text):
                        link_tag = item if item.name == 'a' else item.find('a', href=True)
                        if not link_tag and item.parent.name == 'a':
                            link_tag = item.parent
                        
                        link = link_tag['href'] if link_tag and 'href' in link_tag.attrs else url
                        if link and not link.startswith('http'):
                            link = "https://portal.ifpe.edu.br" + link
                            
                        all_editais.append({
                            'source': self.name,
                            'title': text[:200],
                            'link': link,
                            'description': text
                        })
            except Exception as e:
                logging.error(f"Error scraping {self.name} URL {url}: {e}")
        
        unique_editais = {e['title']: e for e in all_editais}.values()
        return list(unique_editais)

class EducompScraper(BaseScraper):
    def __init__(self):
        super().__init__("Educomp", "https://www.educompbrasil.org/simposio/2025/")

    def scrape(self):
        logging.info(f"Scraping {self.name}...")
        try:
            headers = {
                'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/91.0.4472.124 Safari/537.36'
            }
            response = requests.get(self.url, headers=headers, timeout=30)
            response.raise_for_status()
            soup = BeautifulSoup(response.content, 'html.parser')
            
            editais = []
            # Look for relevant sections, like calls for papers or important dates
            for section in soup.find_all(['h2', 'h3', 'p']):
                text = section.get_text(strip=True)
                if 'chamada' in text.lower() or 'submissão' in text.lower() or 'datas importantes' in text.lower():
                    editais.append({
                        'source': self.name,
                        'title': text[:150],
                        'link': self.url,
                        'description': text
                    })
            
            unique_editais = {e['title']: e for e in editais}.values()
            return list(unique_editais)
        except Exception as e:
            logging.error(f"Error scraping {self.name}: {e}")
            return []

class ConnepiScraper(BaseScraper):
    def __init__(self):
        super().__init__("CONNEPI", "https://connepi.edu.br/")

    def scrape(self):
        logging.info(f"Scraping {self.name}...")
        try:
            headers = {
                'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/91.0.4472.124 Safari/537.36'
            }
            from requests.exceptions import ConnectionError, Timeout
            try:
                response = requests.get(self.url, headers=headers, timeout=10)
                response.raise_for_status()
                soup = BeautifulSoup(response.content, 'html.parser')
                
                editais = []
                # Look for submission deadlines or calls
                for section in soup.find_all(['h1', 'h2', 'h3', 'p', 'a']):
                    text = section.get_text(strip=True)
                    if any(kw in text.lower() for kw in ['chamada', 'submissão', 'datas', 'edital', 'cronograma']):
                        if self.is_valid_title(text):
                            link_tag = section if section.name == 'a' else section.find('a', href=True)
                            link = link_tag['href'] if (link_tag and 'href' in link_tag.attrs) else self.url
                            if not link.startswith('http'): link = self.url + link

                            editais.append({
                                'source': self.name,
                                'title': text[:150],
                                'link': link,
                                'description': text
                            })
                
                unique_editais = {e['title']: e for e in editais}.values()
                return list(unique_editais)
            except (ConnectionError, Timeout) as e:
                logging.warning(f"Skipping CONNEPI — site inacessível: {e}")
                return []
            except Exception as e:
                logging.error(f"Erro inesperado ao scraper CONNEPI: {e}")
                return []
        except Exception as e:
            logging.error(f"Error initializing {self.name} scraper: {e}")
            return []

if __name__ == "__main__":
    # Test scrapers
    facepe = FacepeScraper()
    cnpq = CnpqScraper()
    
    # print(facepe.scrape()[:2])
    # print(cnpq.scrape()[:2])
