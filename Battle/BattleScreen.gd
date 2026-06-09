extends Control

@onready var player_hp_bar = $CanvasLayer/PlayerActiveInfo/ProgressBar
@onready var enemy_hp_bar = $CanvasLayer/EnemyActiveInfo/ProgressBar
@onready var dialogue_label = $CanvasLayer/DialogueBox/Label

var player_pokemon: Dictionary
var enemy_pokemon: Dictionary
var is_trainer_battle: bool = false

enum BattleState { START, PLAYER_TURN, ENEMY_TURN, ACTION_EVALUATION, WIN, LOSE }
var current_state = BattleState.START

func setup_battle(enemy_data: Dictionary, is_trainer: bool):
	enemy_pokemon = enemy_data
	is_trainer_battle = is_trainer
	
	# Récupération temporaire du premier Pokémon de l'équipe du joueur (ou une valeur générée par défaut)
	player_pokemon = GameData.create_pokemon_instance("bulbizarre", 5)

func _ready():
	# Initialisation visuelle des barres de vie
	player_hp_bar.max_value = player_pokemon["max_hp"]
	player_hp_bar.value = player_pokemon["hp"]
	
	enemy_hp_bar.max_value = enemy_pokemon["max_hp"]
	enemy_hp_bar.value = enemy_pokemon["hp"]
	
	dialogue_label.text = "Un %s sauvage apparaît !" % enemy_pokemon["name"] if not is_trainer_battle else "Le dresseur envoie %s !" % enemy_pokemon["name"]
	
	await get_tree().create_timer(2.0).timeout
	start_player_turn()

func start_player_turn():
	current_state = BattleState.PLAYER_TURN
	dialogue_label.text = "Que doit faire %s ?" % player_pokemon["name"]
	# Activer vos boutons d'interface ici

func _on_attack_button_pressed():
	if current_state != BattleState.PLAYER_TURN:
		return
	
	current_state = BattleState.ACTION_EVALUATION
	# Calcul simple des dégâts : Attaque du lanceur - Défense de la cible
	var damage = max(1, player_pokemon["attack"] - enemy_pokemon["defense"] / 2)
	enemy_pokemon["hp"] = max(0, enemy_pokemon["hp"] - damage)
	enemy_hp_bar.value = enemy_pokemon["hp"]
	
	dialogue_label.text = "%s utilise CHARGE ! Éléments de dégâts : %d" % [player_pokemon["name"], damage]
	await get_tree().create_timer(1.5).timeout
	
	if enemy_pokemon["hp"] <= 0:
		end_battle(true)
	else:
		start_enemy_turn()

func start_enemy_turn():
	current_state = BattleState.ENEMY_TURN
	dialogue_label.text = "%s ennemi attaque !" % enemy_pokemon["name"]
	await get_tree().create_timer(1.5).timeout
	
	var damage = max(1, enemy_pokemon["attack"] - player_pokemon["defense"] / 2)
	player_pokemon["hp"] = max(0, player_pokemon["hp"] - damage)
	player_hp_bar.value = player_pokemon["hp"]
	
	dialogue_label.text = "Il utilise CHARGE et inflige %d dégâts !" % damage
	await get_tree().create_timer(1.5).timeout
	
	if player_pokemon["hp"] <= 0:
		end_battle(false)
	else:
		start_player_turn()

func _on_run_button_pressed():
	if is_trainer_battle:
		dialogue_label.text = "Impossible de fuir un combat contre un dresseur !"
		return
	dialogue_label.text = "Vous prenez la fuite !"
	await get_tree().create_timer(1.0).timeout
	Utils.get_scene_manager().exit_battle()

func end_battle(player_won: bool):
	if player_won:
		dialogue_label.text = "%s est K.O. ! Vous avez gagné !" % enemy_pokemon["name"]
	else:
		dialogue_label.text = "Vous êtes K.O... Vous avez perdu."
	
	await get_tree().create_timer(2.0).timeout
	Utils.get_scene_manager().exit_battle()