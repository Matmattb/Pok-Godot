extends Node2D

@onready var anim_player = $AnimationPlayer
const grass_overlay_texture = preload("res://Assets/Grass/stepped_tall_grass.png")
const GrassStepEffect = preload("res://GrassStepEffect.tscn")
var grass_overlay: TextureRect = null

var player_inside: bool = false

func _ready():
	var player = Utils.get_player()
	player.player_moving_signal.connect(player_exiting_grass)
	player.player_stopped_signal.connect(player_in_grass)

func player_exiting_grass():
	player_inside = false
	if is_instance_valid(grass_overlay):
		grass_overlay.queue_free()
	
func player_in_grass():
	if player_inside == true:
		var grass_step_effect = GrassStepEffect.instantiate() # Mis à jour Godot 4
		grass_step_effect.position = position
		get_tree().current_scene.add_child(grass_step_effect)
		
		grass_overlay = TextureRect.new()
		grass_overlay.texture = grass_overlay_texture
		grass_overlay.position = position
		get_tree().current_scene.add_child(grass_overlay)
		
		# NOUVEAU : Calcul de probabilité d'apparition de combat sauvage (ex: 12% de chance)
		if randf() < 0.12:
			trigger_wild_encounter()

func trigger_wild_encounter():
	print("Un Pokémon sauvage apparaît !")
	# Bloquer les entrées du joueur
	var player = Utils.get_player()
	player.stop_input = true
	
	# Choisir un Pokémon aléatoire présent dans votre dictionnaire de données
	var keys = GameData.pokemon_db.keys()
	var random_pokemon = "bulbizarre" # Valeur par défaut de secours
	if keys.size() > 0:
		random_pokemon = keys[randi() % keys.size()]
		
	var wild_pkmn = GameData.create_pokemon_instance(random_pokemon, randi_range(3, 7))
	
	# Lancer la transition via le SceneManager
	Utils.get_scene_manager().transition_to_battle(wild_pkmn, false)

func _on_Area2D_body_entered(body):
	player_inside = true
	anim_player.play("Stepped")