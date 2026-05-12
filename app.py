from fastapi import FastAPI, Request, Form
from fastapi.templating import Jinja2Templates
from fastapi.responses import HTMLResponse
from main import RoboVarre
import os
import uvicorn
from dotenv import load_dotenv
import asyncio
import logging

load_dotenv()

app = FastAPI(title="ROBOVARRE - Assistente de Editais")
templates = Jinja2Templates(directory="templates")

# Initialize RoboVarre
def get_robo():
    api_key = os.getenv("GOOGLE_API_KEY")
    return RoboVarre(api_key=api_key)

robo = get_robo()

@app.get("/", response_class=HTMLResponse)
async def read_item(request: Request):
    return templates.TemplateResponse(
        request=request,
        name="index.html", 
        context={"results": None, "query": "", "only_open": True}
    )

@app.post("/search", response_class=HTMLResponse)
async def search(request: Request):
    form = await request.form()
    tema = form.get("query", "geral")
    apenas_abertos = form.get("only_open") == "True" or form.get("only_open") == "on"

    try:
        # Aumentado para 120 segundos para garantir que o Gemini + Google Search finalizem
        eventos = await asyncio.wait_for(
            robo.run(tema, apenas_abertos),
            timeout=120.0
        )
    except asyncio.TimeoutError:
        logging.warning("Timeout total na busca da IA.")
        eventos = []

    return templates.TemplateResponse(
        request=request,
        name="index.html",
        context={
            "results": eventos,
            "query": tema,
            "count": len(eventos),
            "only_open": apenas_abertos
        }
    )

if __name__ == "__main__":
    uvicorn.run(app, host="0.0.0.0", port=8000)
