extends Area2D

@export var trainer_name: String = "Gamin Léo"
@export var dialogue_text: String = "Hé ! Tu as regardé mes yeux ! Combattons !"
@export var team_pokemon_name: String = "rattata"
@export var pokemon_level: int = 5

var battle_triggered: bool = false

func _on_detection_zone_body_entered(body):
	if battle_triggered:
		return
		
	if body.name == "Player":
		battle_triggered = true
		var player = body
		player.stop_input = true # Immobilise le joueur
		
		# Lancement du dialogue simplifié (Affichage console ou UI)
		print("[%s] : %s" % [trainer_name, dialogue_text])
		
		# Petit délai pour lire le dialogue avant le fondu de combat
		await get_tree().create_timer(2.0).timeout
		
		start_trainer_battle()

func start_trainer_battle():
	var enemy_pkmn = GameData.create_pokemon_instance(team_pokemon_name, pokemon_level)
	Utils.get_scene_manager().transition_to_battle(enemy_pkmn, true)