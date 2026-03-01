import sqlite3
import json
import os
from pathlib import Path

def init_db(recipes_path="explorer_data/recipes.json"):
    db_path = "hackapizza.db"
    conn = sqlite3.connect(db_path)
    cursor = conn.cursor()
    cursor.execute("DROP TABLE IF EXISTS recipe_ingredients")
    cursor.execute("DROP TABLE IF EXISTS recipes")
    
    cursor.execute("""
        CREATE TABLE recipes (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT,
            prep_time INTEGER,
            prestige INTEGER
        )
    """)
    cursor.execute("""
        CREATE TABLE recipe_ingredients (
            recipe_id INTEGER,
            ingredient_name TEXT,
            quantity INTEGER,
            FOREIGN KEY(recipe_id) REFERENCES recipes(id)
        )
    """)
    
    # Crea la directory explorer_data se non esiste
    Path(recipes_path).parent.mkdir(parents=True, exist_ok=True)
    
    if os.path.exists(recipes_path):
        with open(recipes_path, "r", encoding="utf-8") as f:
            try:
                recipes = json.load(f)
                for r in recipes:
                    cursor.execute("INSERT INTO recipes (name, prep_time, prestige) VALUES (?, ?, ?)",
                                   (r.get('name', ''), r.get('preparationTimeMs', 0), r.get('prestige', 0)))
                    rid = cursor.lastrowid
                    for ing, qty in r.get('ingredients', {}).items():
                        cursor.execute("INSERT INTO recipe_ingredients VALUES (?, ?, ?)", (rid, ing, qty))
            except json.JSONDecodeError:
                print(f"[DB] Errore: Il file '{recipes_path}' non è un JSON valido.")
    else:
        print(f"[DB] Avviso: File '{recipes_path}' non trovato. Il database sarà inizializzato vuoto.")
        
    conn.commit()
    conn.close()

def query_recipes(sql_query):
    conn = sqlite3.connect("hackapizza.db")
    cursor = conn.cursor()
    cursor.execute(sql_query)
    results = cursor.fetchall()
    conn.close()
    return results
