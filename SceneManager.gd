extends Node2D

var next_scene = null
var player_location = Vector2(0, 0)
var player_direction = Vector2(0, 0)

enum TransitionType { NEW_SCENE, PARTY_SCREEN, MENU_ONLY, BATTLE }
var transition_type = TransitionType.NEW_SCENE

const BattleScreenNode = preload("res://Battle/BattleScreen.tscn")
var saved_world_node: Node = null
var current_enemy_data: Dictionary
var current_is_trainer: bool

func transition_to_battle(enemy_data: Dictionary, is_trainer: bool):
	current_enemy_data = enemy_data
	current_is_trainer = is_trainer
	transition_type = TransitionType.BATTLE
	$ScreenTransition/AnimationPlayer.play("FadeToBlack")

func exit_battle():
	# Retour à la carte du monde
	transition_type = TransitionType.NEW_SCENE
	$ScreenTransition/AnimationPlayer.play("FadeToBlack")

func finished_fading():
	match transition_type:
		TransitionType.NEW_SCENE:
			if saved_world_node != null:
				# On restaure le monde d'exploration préservé
				$Menu.unload_party_screen() # Assurer le nettoyage de l'UI
				var battle_node = get_node_or_null("BattleScreen")
				if battle_node: battle_node.queue_free()
				
				saved_world_node.visible = true
				saved_world_node = null
				
				var player = Utils.get_player()
				player.stop_input = false # Rendre le contrôle au joueur
			else:
				$CurrentScene.get_child(0).queue_free()
				$CurrentScene.add_child(load(next_scene).instantiate())
				var player = Utils.get_player()
				player.set_spawn(player_location, player_direction)
				
		TransitionType.PARTY_SCREEN:
			$Menu.load_party_screen()
		TransitionType.MENU_ONLY:
			$Menu.unload_party_screen()
			
		TransitionType.BATTLE:
			# Masquer le monde actuel au lieu de le détruire pour ne pas perdre la position du joueur
			saved_world_node = $CurrentScene.get_child(0)
			saved_world_node.visible = false
			
			# Instancier l'arène de combat
			var battle_inst = BattleScreenNode.instantiate()
			add_child(battle_inst)
			battle_inst.setup_battle(current_enemy_data, current_is_trainer)
	
	$ScreenTransition/AnimationPlayer.play("FadeToNormal")