from pydantic import BaseModel, Field
try:
    from datapizza.agents.agent import Agent
except ImportError as e:
    raise ImportError(f"Failed to import datapizza modules. Make sure paths are correct. Original error: {e}")

class ChefDecision(BaseModel):
    should_cook: bool
    dish_name: str
    estimated_prestige: int
    reasoning: str

class ChefAgent:
    def __init__(self, client):
        self.client = client
        self.agent = Agent(
            name="CHEF",
            client=self.client,
            system_prompt=(
                "Sei lo Chef Executive del ristorante. Il tuo obiettivo è massimizzare il prestigio. "
                "Valuta se cucinare un piatto in base a: 1. Ingredienti disponibili. 2. Tempo di preparazione. "
                "3. Valore del prestigio. 4. Dai priorità ai piatti presenti nel menu per massimizzare i bonus. "
                "Se non hai gli ingredienti, rispondi con should_cook: false."
            )
        )

    async def decide_order(self, client_order, inventory, current_menu=None):
        menu_info = f" Menu Attuale (bonus): {current_menu}." if current_menu else ""
        prompt = f"Ordine Cliente: {client_order}. Inventario Attuale: {inventory}.{menu_info} Cosa facciamo?"
        # Usiamo lo structured output per una decisione rapida
        res = self.client.structured_response(
            input=prompt, 
            output_cls=ChefDecision,
            system_prompt=self.agent.system_prompt
        )
        raw = res.structured_data
        if isinstance(raw, ChefDecision):
            return raw
        elif isinstance(raw, dict):
            return ChefDecision(**raw)
        else:
            return ChefDecision(should_cook=False, dish_name="", estimated_prestige=0, reasoning="Errore di parsing.")
