extends Node

var pokemon_db: Dictionary = {}
var moves_db: Dictionary = {}

func _ready():
	load_pokemon_data()
	load_moves_data()

func load_pokemon_data():
	if FileAccess.file_exists("res://data/pokemon.json"):
		var file = FileAccess.open("res://data/pokemon.json", FileAccess.READ)
		var json_text = file.get_as_text()
		pokemon_db = JSON.parse_string(json_text)
	else:
		print("Erreur : pokemon.json introuvable dans res://data/")

func load_moves_data():
	if FileAccess.file_exists("res://data/moves.json"):
		var file = FileAccess.open("res://data/moves.json", FileAccess.READ)
		var json_text = file.get_as_text()
		moves_db = JSON.parse_string(json_text)

# Fonction utilitaire pour générer une instance de Pokémon pour le combat
func create_pokemon_instance(pokemon_id_or_name: String, level: int) -> Dictionary:
	var key = pokemon_id_or_name.to_lower()
	if not pokemon_db.has(key):
		# Fallback par défaut si introuvable
		return {"name": "Inconnu", "level": level, "hp": 50, "max_hp": 50, "stats": {}, "moves": []}
	
	var base = pokemon_db[key]
	# Calcul basique des stats selon le niveau
	var max_hp = int((base["stats"]["hp"] * 2 * level) / 100.0) + level + 10
	var atk = int((base["stats"]["attack"] * 2 * level) / 100.0) + 5
	var def = int((base["stats"]["defense"] * 2 * level) / 100.0) + 5
	
	return {
		"name": base["name"],
		"level": level,
		"hp": max_hp,
		"max_hp": max_hp,
		"attack": atk,
		"defense": def,
		"sprite_front": "res://sprites/pokemon/" + str(base["id"]) + ".png",
		"moves": ["charge"] # À lier dynamiquement avec le learnset du JSON à l'avenir
	}