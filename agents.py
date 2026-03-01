import os
try:
    from datapizza.clients.openai_like import OpenAILikeClient
    from datapizza.agents.agent import Agent
    from datapizza.tools import tool
except ImportError as e:
    raise ImportError(f"Failed to import datapizza modules. Make sure paths are correct. Original error: {e}")

import aiohttp
import re

@tool
async def fetch_web_page(url: str) -> str:
    """Fetch the text content of a web page given its URL."""
    async with aiohttp.ClientSession() as session:
        async with session.get(url) as response:
            if response.status != 200:
                return f"Error: Received status code {response.status}"
            html_content = await response.text()
            # Extremely basic HTML tag removal to get text
            text_content = re.sub(r'<[^>]+>', ' ', html_content)
            # Remove extra whitespace
            text_content = re.sub(r'\s+', ' ', text_content).strip()
            return text_content[:5000] # Return safe chunk


from pydantic import BaseModel, Field
from typing import List
from dotenv import load_dotenv

load_dotenv()

# Modelli per lo Strategy Agent
class BidItem(BaseModel):
    ingredient: str
    price: int
    reasoning: str

class BidPlan(BaseModel):
    bids: List[BidItem]

client = OpenAILikeClient(
    api_key=os.getenv("REGOLO_API_KEY"), 
    base_url="https://api.regolo.ai/v1", 
    model="gpt-oss-120b"
)

# AGENTE 1: INSIDER (Scraping & Trends)
insider_agent = Agent(
    name="INSIDER",
    client=client,
    tools=[fetch_web_page],
    system_prompt="Analizza l'ultimo articolo di https://hackablog.datapizza.tech/ e identifica i trend culinari del turno (es. piatti veloci, ingredienti di lusso)."
)

# AGENTE 2: STATISTICO (SQL Generator)
# Nota: Questo riceve il testo dei trend e genera la query SQL per il DB
statistician_agent = Agent(
    name="STATISTICO",
    client=client,
    system_prompt="Sei un esperto SQL. Ricevi i trend del mercato e scrivi una query SQL per la database SQLite con due tabelle: 'recipes' (id, name, prep_time, prestige) e 'recipe_ingredients' (recipe_id, ingredient_name, quantity). L'obiettivo è trovare le ricette migliori basate sui trend. Restituisci SOLO la query SQL valida, senza markup Markdown o commenti."
)

# AGENTE 3: STRATEGIA (Bid Optimizer)
# Nota: Usa structured_response per garantire il formato del bid
def get_strategy(subset_data):
    prompt = f"Basandoti su questo subset di ricette target estratte dal database: {subset_data}, decidi quanto puntare per al massimo 5 ingredienti. Per ogni ingrediente, specifica il nome, il prezzo massimo che saresti disposto a pagare, e una breve motivazione. Sii aggressivo sui pivot."
    res = client.structured_response(
        input=prompt, 
        output_cls=BidPlan, 
        system_prompt="Sei un broker galattico esperto in aste cieche."
    )
    raw = res.structured_data
    if isinstance(raw, BidPlan):
        return raw
    elif isinstance(raw, dict):
        return BidPlan(**raw)
    else:
        # Fallback if parsing fails
        return BidPlan(bids=[])

class MenuSelection(BaseModel):
    selected_dishes: List[str] = Field(description="Lista dei nomi dei piatti da inserire nel menu.")
    strategy_summary: str = Field(description="Perché abbiamo scelto questi piatti?")

class MenuAgent:
    def __init__(self, client):
        self.agent = Agent(
            name="MAITRE",
            client=client,
            system_prompt=(
                "Sei il Maître del ristorante. Il tuo compito è creare il Menu del turno.\n"
                "REGOLE: 1. Inserisci piatti per cui abbiamo gli ingredienti.\n"
                "2. Bilancia piatti veloci (per turni frenetici) e piatti high-prestige.\n"
                "3. Segui i trend dell'INSIDER."
            )
        )

    async def create_menu(self, won_ingredients, target_recipes):
        prompt = f"Abbiamo vinto questi ingredienti: {won_ingredients}. Le ricette target erano: {target_recipes}. Genera il menu ottimale."
        return await self.agent.client.structured_response(
            input=prompt,
            output_cls=MenuSelection,
            system_prompt=self.agent.system_prompt
        )
