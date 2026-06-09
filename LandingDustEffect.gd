extends AnimatedSprite2D

func _ready():
	frame = 0
	play()

func _on_LandingDustEffect_animation_finished():
	queue_free()