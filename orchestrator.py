# /// script
# requires-python = ">=3.11"
# dependencies = [
#     "aiohttp",
#     "datapizza-ai",
#     "datapizza-ai-clients-openai-like",
#     "python-dotenv"
# ]
# ///

import asyncio
import json
from datetime import datetime
from typing import Any, Awaitable, Callable
import aiohttp
import os
from dotenv import load_dotenv

from database import init_db, query_recipes
from agents import insider_agent, statistician_agent, get_strategy, client as llm_client, MenuAgent
from chef_agent import ChefAgent
from market_agent import MarketAgent

load_dotenv()

api_key = os.getenv("API_KEY")

TEAM_ID = 24  # your team id
TEAM_API_KEY = api_key

BASE_URL = "https://hackapizza.datapizza.tech"

if not TEAM_API_KEY or not TEAM_ID:
    raise SystemExit("Set TEAM_API_KEY and TEAM_ID")

# Inizializza il DB all'avvio
init_db()

# Inizializziamo la brigata
chef = ChefAgent(llm_client)
market = MarketAgent(llm_client)
menu_agent = MenuAgent(llm_client)

LAST_TARGET_SUBSET = []
CURRENT_MENU = []

# Funzione mockata per recuperare l'inventario dal server
async def get_current_inventory() -> dict:
    url = f"{BASE_URL}/restaurant/{TEAM_ID}"
    headers = {"x-api-key": TEAM_API_KEY}
    async with aiohttp.ClientSession() as session:
        try:
            async with session.get(url, headers=headers) as resp:
                if resp.status == 200:
                    data = await resp.json()
                    return data.get("inventory", {})
        except Exception as e:
            pass
    return {}

async def send_prepare_command(dish_name: str):
    url = f"{BASE_URL}/restaurant/{TEAM_ID}/prepare"
    headers = {"x-api-key": TEAM_API_KEY}
    log("ACTION", f"Sto inviando prepare per {dish_name}")
    async with aiohttp.ClientSession() as session:
        try:
            async with session.post(url, json={"dish": dish_name}, headers=headers) as resp:
                if resp.status == 200:
                    log("ACTION", f"✅ Preparazione avviata per {dish_name}")
                else:
                    log("ERROR", f"Preparazione fallita: {await resp.text()}")
        except Exception as e:
            log("ERROR", f"Errore di rete invio prepare: {e}")

def log(tag: str, message: str) -> None:
    print(f"[{tag}] {datetime.now()}: {message}")


async def game_started(data: dict[str, Any]) -> None:
    turn_id = data.get("turn_id", 0)
    log("EVENT", "game started, turn id: " + str(turn_id))


async def speaking_phase_started() -> None:
    log("EVENT", "speaking phase started")


async def closed_bid_phase_started() -> None:
    global LAST_TARGET_SUBSET
    log("SYSTEM", "🚀 Avvio Workflow Multi-Agente per l'Asta")
    
    # 1. INSIDER: Trova i trend
    try:
        trends = await insider_agent.a_run("Qual è l'ultimo trend su hackablog?")
        log("INSIDER", f"Trend rilevati: {trends.text}")
        trends_text = trends.text
    except Exception as e:
        log("ERROR", f"Insider fallito: {e}")
        trends_text = "Nessun trend rilevato."
    
    # 2. STATISTICO: Genera Query & Filtra DB
    try:
        sql_res = await statistician_agent.a_run(f"Genera SQL per questi trend: {trends_text}")
        sql_query = sql_res.text.strip().replace("```sql", "").replace("```", "")
        log("STATISTICO", f"Esecuzione Query: {sql_query}")
        LAST_TARGET_SUBSET = query_recipes(sql_query)
        subset = LAST_TARGET_SUBSET
        log("STATISTICO", f"Trovate {len(subset)} ricette ideali nel DB: {subset}")
    except Exception as e:
        log("ERROR", f"Statistico SQL fallito: {e}")
        LAST_TARGET_SUBSET = query_recipes("SELECT * FROM recipes LIMIT 5") # Fallback
        subset = LAST_TARGET_SUBSET
        log("STATISTICO", f"Fallback: prese 5 ricette: {subset}")

    # 3. STRATEGIA: Calcola i Bid
    try:
        bid_plan = get_strategy(subset)
        log("STRATEGY", f"Piano generato: {len(bid_plan.bids)} offerte pronte.")
    except Exception as e:
        log("ERROR", f"Strategy fallito: {e}")
        # Creiamo un plan vuoto di fallback per non far crashare la fase successiva
        from agents import BidPlan
        bid_plan = BidPlan(bids=[])

    # 4. BID AGENT: Esegue l'azione sul server
    await submit_bids_to_server(bid_plan)

async def submit_bids_to_server(plan) -> None:
    url = f"{BASE_URL}/restaurant/{TEAM_ID}/closed_bid"
    headers = {"x-api-key": TEAM_API_KEY}
    
    if not plan or not hasattr(plan, 'bids') or not plan.bids:
        log("ACTION", "Nessuna offerta nel bid_plan, salto l'invio.")
        return
        
    payload = {
        "bids": [{"ingredient": b.ingredient, "quantity": 1, "price": b.price} for b in plan.bids]
    }
    log("ACTION", f"Invio payload: {payload}")
    async with aiohttp.ClientSession() as session:
        try:
            async with session.post(url, json=payload, headers=headers) as resp:
                if resp.status == 200:
                    log("ACTION", "✅ Bids inviati con successo!")
                else:
                    log("ERROR", f"Asta fallita: {await resp.text()}")
        except Exception as e:
            log("ERROR", f"Errore di rete durante invio bid: {e}")

async def send_menu_to_server(dishes: list[str]) -> None:
    url = f"{BASE_URL}/restaurant/{TEAM_ID}/menu"
    headers = {"x-api-key": TEAM_API_KEY}
    payload = {"dishes": dishes}
    async with aiohttp.ClientSession() as session:
        try:
            async with session.post(url, json=payload, headers=headers) as resp:
                if resp.status == 200:
                    log("ACTION", f"📜 Menu caricato: {dishes}")
                else:
                    log("ERROR", f"Errore caricamento menu: {await resp.text()}")
        except Exception as e:
            log("ERROR", f"Errore di rete invio menu: {e}")

async def waiting_phase_started() -> None:
    log("EVENT", "⏳ Fase Waiting - Generazione Menu in corso...")
    global CURRENT_MENU
    
    # 1. Recuperiamo gli ingredienti vinti (il server li manda a fine asta)
    won_ingredients = await get_current_inventory()
    
    # 2. Il Maître crea il menu
    try:
        menu_plan = await menu_agent.create_menu(won_ingredients, LAST_TARGET_SUBSET)
        CURRENT_MENU = menu_plan.selected_dishes
        # 3. Invio Menu al Server
        await send_menu_to_server(CURRENT_MENU)
    except Exception as e:
        log("ERROR", f"Creazione menu fallita: {e}")


async def serving_phase_started() -> None:
    log("EVENT", "serving phase started")


async def end_turn() -> None:
    log("EVENT", "turn ended")


async def client_spawned(data: dict[str, Any]) -> None:
    client_name = data.get("clientName", "unknown")
    order_text = str(data.get("orderText", "unknown"))
    
    log("EVENT", f"👨‍🍳 Lo Chef valuta l'ordine di {client_name} ({order_text})")
    
    # 1. Recuperiamo l'inventario
    current_inventory = await get_current_inventory() 
    
    # 2. Lo Chef decide
    try:
        decision = await chef.decide_order(order_text, current_inventory, current_menu=CURRENT_MENU)
        
        if decision.should_cook:
            log("ACTION", f"🔥 Cucinando {decision.dish_name}: {decision.reasoning}")
            await send_prepare_command(decision.dish_name)
        else:
            log("ACTION", f"🚫 Ordine rifiutato: {decision.reasoning}")
    except Exception as e:
        log("ERROR", f"Chef fallito: {e}")


async def preparation_complete(data: dict[str, Any]) -> None:
    dish_name = data.get("dish", "unknown")
    log("EVENT", f"dish ready: {dish_name}")


async def message(data: dict[str, Any]) -> None:
    sender = data.get("sender", "unknown")
    text = data.get("payload", "")
    log("EVENT", f"message from {sender}: {text}")


async def game_phase_changed(data: dict[str, Any]) -> None:
    phase = data.get("phase", "unknown")
    handlers: dict[str, Callable[[], Awaitable[None]]] = {
        "speaking": speaking_phase_started,
        "market": market_phase_started,
        "closed_bid": closed_bid_phase_started,
        "waiting": waiting_phase_started,
        "serving": serving_phase_started,
        "stopped": end_turn,
    }
    handler = handlers.get(phase)
    if handler:
        await handler()
    else:
        log("EVENT", f"unknown phase: {phase}")


async def market_phase_started() -> None:
    log("EVENT", "💰 Fase Mercato Aperta")
    # Facciamo una chiamata di base al market_agent
    try:
        current_inventory = await get_current_inventory()
        # Mocking i prezzi e le target recipes per ora
        market_prices = "{}"
        target_recipes = "[]"
        res = await market.trade_logic(current_inventory, market_prices, target_recipes)
        log("MERCANTE", f"Suggerimento: {res.text}")
    except Exception as e:
        log("ERROR", f"Market agent fallito: {e}")


async def game_reset(data: dict[str, Any]) -> None:
    if data:
        log("EVENT", f"game reset: {data}")
    else:
        log("EVENT", "game reset")


EVENT_HANDLERS: dict[str, Callable[[dict[str, Any]], Awaitable[None]]] = {
    "game_started": game_started,
    "game_phase_changed": game_phase_changed,
    "game_reset": game_reset,
    "client_spawned": client_spawned,
    "preparation_complete": preparation_complete,
    "message": message,
}

##########################################################################################
#                                    DANGER ZONE                                         #
##########################################################################################
# DO NOT EDIT THE CODE BELOW until you are sure what you are doing.


# It is the central event dispatcher used by all handlers.
async def dispatch_event(event_type: str, event_data: dict[str, Any]) -> None:
    handler = EVENT_HANDLERS.get(event_type)
    if not handler:
        return
    try:
        await handler(event_data)
    except Exception as exc:
        log("ERROR", f"handler failed for {event_type}: {exc}")


# DO NOT EDIT THE CODE BELOW until you are sure what you are doing.
# It parses SSE lines and translates them into internal events.
async def handle_line(raw_line: bytes) -> None:
    if not raw_line:
        return

    line = raw_line.decode("utf-8", errors="ignore").strip()
    if not line:
        return

    # Standard SSE data format: data: ...
    if line.startswith("data:"):
        payload = line[5:].strip()
        if payload == "connected":
            log("SSE", "connected")
            return
        line = payload

    try:
        event_json = json.loads(line)
    except json.JSONDecodeError:
        log("SSE", f"raw: {line}")
        return

    event_type = event_json.get("type", "unknown")
    event_data = event_json.get("data", {})
    if isinstance(event_data, dict):
        await dispatch_event(event_type, event_data)
    else:
        await dispatch_event(event_type, {"value": event_data})


# DO NOT EDIT THE CODE BELOW until you are sure what you are doing.
# It owns the SSE HTTP connection lifecycle.
async def listen_once(session: aiohttp.ClientSession) -> None:
    url = f"{BASE_URL}/events/{TEAM_ID}"
    headers = {"Accept": "text/event-stream", "x-api-key": TEAM_API_KEY}

    async with session.get(url, headers=headers) as response:
        response.raise_for_status()
        log("SSE", "connection open")
        async for line in response.content:
            await handle_line(line)


# DO NOT EDIT THE CODE BELOW until you are sure what you are doing.
# It controls script exit behavior when the SSE connection drops.
async def listen_once_and_exit_on_drop() -> None:
    timeout = aiohttp.ClientTimeout(total=None, sock_connect=15, sock_read=None)

    async with aiohttp.ClientSession(timeout=timeout) as session:
        await listen_once(session)
        log("SSE", "connection closed, exiting")


# DO NOT EDIT THE CODE BELOW until you are sure what you are doing.
# Keep this minimal to avoid changing startup behavior.
async def main() -> None:
    log("INIT", f"team={TEAM_ID} base_url={BASE_URL}")
    await listen_once_and_exit_on_drop()


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        log("INIT", "client stopped")
