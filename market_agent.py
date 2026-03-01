try:
    from datapizza.agents.agent import Agent
except ImportError as e:
    raise ImportError(f"Failed to import datapizza modules. Make sure paths are correct. Original error: {e}")

class MarketAgent:
    def __init__(self, client):
        self.agent = Agent(
            name="MERCANTE",
            client=client,
            system_prompt="Sei un mercante viscido ma efficace. Decidi se comprare/vendere ingredienti per ottimizzare il budget."
        )

    async def trade_logic(self, inventory, market_prices, target_recipes):
        # Logica per decidere se completare un subset di ricette comprando i pezzi mancanti
        prompt = f"Ho {inventory}. I prezzi sono {market_prices}. Voglio fare {target_recipes}. Suggerimenti?"
        return await self.agent.a_run(prompt)
