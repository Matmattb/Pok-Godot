extends Node

func _ready():
	pass

func get_player():
	# get_children().back() récupère le dernier enfant. find_child remplace find_node.
	return get_node("/root/SceneManager/CurrentScene").get_children().back().find_child("Player", true, false)

func get_scene_manager():
	return get_node("/root/SceneManager")