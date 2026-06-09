#!/usr/bin/env python3
"""
pokeapi_fetcher.py — Version 2.1
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
Télécharge et formate TOUTES les données Pokémon pour Godot 4 :
  • Pokémon (stats, types, learnset, évolutions…)
  • Attaques (puissance, précision, effets…)
  • Objets (potions, balls, clés…)
  • Sprites PNG : front, back, shiny x2, icône — téléchargement direct
  • Noms et descriptions 100 %% en FRANÇAIS
  • Noms de fichiers sécurisés (♀ → -f, ♂ → -m, accents supprimés…)

Dépendances : pip install requests tqdm
Usage :
  python pokeapi_fetcher.py                  # Tout télécharger
  python pokeapi_fetcher.py --limit 151      # Gen 1 uniquement
  python pokeapi_fetcher.py --only pokemon   # Pokémon seulement
  python pokeapi_fetcher.py --only sprites   # Sprites seulement
  python pokeapi_fetcher.py --skip-sprites   # Données sans sprites
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
"""

import json
import time
import re
import os
import sys
import argparse
import logging
import unicodedata
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor, as_completed
from threading import Lock

import requests
from tqdm import tqdm

# ── Configuration ─────────────────────────────────────────────────────────────

BASE_URL        = "https://pokeapi.co/api/v2"
SPRITE_RAW      = "https://raw.githubusercontent.com/PokeAPI/sprites/master/sprites/pokemon"

OUTPUT_DIR      = Path("godot_data")
RATE_DELAY      = 0.06   # secondes entre requêtes JSON (respectueux du serveur)
MAX_RETRIES     = 4
SPRITE_WORKERS  = 6      # téléchargements parallèles

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s — %(message)s",
    datefmt="%H:%M:%S",
)
log = logging.getLogger(__name__)
_write_lock = Lock()

# ── Session HTTP ───────────────────────────────────────────────────────────────

session = requests.Session()
session.headers.update({"User-Agent": "pokemon-godot-fetcher/2.1"})

# ═══════════════════════════════════════════════════════════════════════════════
# SANITISATION DES NOMS DE FICHIERS
# ═══════════════════════════════════════════════════════════════════════════════

def sanitize_filename(name: str) -> str:
    """
    Transforme un nom quelconque en slug de fichier ASCII sûr.

    Règles appliquées dans l'ordre :
      1. Remplacer ♀/♂ (et leurs codepoints) par -f / -m
      2. Remplacer les apostrophes/guillemets par rien (Farfetch'd → farfetchd)
      3. Normalisation NFKD pour décomposer les accents (é → e + combining)
      4. Suppression des caractères non-ASCII
      5. Lowercase
      6. Tout ce qui n'est pas [a-z0-9] devient un tiret
      7. Dédoubler et élaguer les tirets

    Exemples :
      "nidoran♀"   → "nidoran-f"
      "nidoran♂"   → "nidoran-m"
      "Farfetch'd"  → "farfetchd"
      "Flabébé"    → "flabebe"
      "Mr. Mime"   → "mr-mime"
      "Porygon-Z"  → "porygon-z"
      "Ho-Oh"      → "ho-oh"
      "Mime Jr."   → "mime-jr"
    """
    if not name:
        return "unknown"

    # 1. Symboles de genre
    name = (name
            .replace("♀", "-f").replace("\u2640", "-f")
            .replace("♂", "-m").replace("\u2642", "-m"))

    # 2. Apostrophes / guillemets → supprimer
    name = re.sub(r"['''`\"]", "", name)

    # 3. Normalisation Unicode NFKD (décompose les accents)
    name = unicodedata.normalize("NFKD", name)

    # 4. Ne garder que l'ASCII
    name = name.encode("ascii", "ignore").decode("ascii")

    # 5. Minuscules
    name = name.lower()

    # 6. Non-alphanumérique → tiret
    name = re.sub(r"[^a-z0-9]+", "-", name)

    # 7. Tirets multiples / bord
    name = re.sub(r"-+", "-", name).strip("-")

    return name or "unknown"


def sanitize_display_name(name: str) -> str:
    """
    Nettoie un nom d'affichage (conserve les caractères lisibles,
    retire seulement les caractères de contrôle invisibles).
    """
    if not name:
        return "???"
    # Symboles de genre → texte lisible
    name = (name
            .replace("♀", " (F)").replace("\u2640", " (F)")
            .replace("♂", " (M)").replace("\u2642", " (M)"))
    # Supprimer les caractères de contrôle
    name = "".join(
        c for c in name
        if unicodedata.category(c) not in ("Cc", "Cf")
    )
    # Nettoyer les espaces multiples
    name = re.sub(r"\s+", " ", name).strip()
    return name


def clean_flavor_text(text: str) -> str:
    """Nettoie un texte de description (retire les sauts de page, CR, etc.)."""
    text = re.sub(r"[\n\r\f\x0b\x0c]+", " ", text)
    text = re.sub(r"\s+", " ", text)
    return text.strip()


# ═══════════════════════════════════════════════════════════════════════════════
# REQUÊTES HTTP
# ═══════════════════════════════════════════════════════════════════════════════

def fetch_json(url: str, silent: bool = False) -> dict | None:
    """GET JSON avec retry exponentiel."""
    for attempt in range(1, MAX_RETRIES + 1):
        try:
            r = session.get(url, timeout=15)
            r.raise_for_status()
            time.sleep(RATE_DELAY)
            return r.json()
        except requests.HTTPError as e:
            if e.response.status_code == 404:
                if not silent:
                    log.debug("404 : %s", url)
                return None
            log.warning("HTTP %d — tentative %d/%d : %s",
                        e.response.status_code, attempt, MAX_RETRIES, url)
        except requests.RequestException as e:
            log.warning("Réseau — tentative %d/%d : %s", attempt, MAX_RETRIES, e)
        if attempt < MAX_RETRIES:
            time.sleep(2 ** attempt)
    log.error("Échec définitif : %s", url)
    return None


def download_binary(url: str, dest: Path) -> bool:
    """Télécharge un fichier binaire (PNG). Saute si déjà présent."""
    if dest.exists() and dest.stat().st_size > 0:
        return True
    for attempt in range(1, MAX_RETRIES + 1):
        try:
            r = session.get(url, timeout=20)
            r.raise_for_status()
            dest.parent.mkdir(parents=True, exist_ok=True)
            with _write_lock:
                dest.write_bytes(r.content)
            return True
        except requests.HTTPError as e:
            if e.response.status_code == 404:
                return False   # Sprite inexistant → normal
            log.debug("Sprite HTTP %d tentative %d : %s",
                      e.response.status_code, attempt, url)
        except Exception as e:
            log.debug("Sprite erreur tentative %d : %s", attempt, e)
        if attempt < MAX_RETRIES:
            time.sleep(1.5 ** attempt)
    return False


# ═══════════════════════════════════════════════════════════════════════════════
# LOCALISATION (français)
# ═══════════════════════════════════════════════════════════════════════════════

LANGS_PRIORITY = ("fr", "en-us", "en")


def get_fr_name(entries: list, fallback: str = "") -> str:
    """Extrait le nom français depuis une liste {language:{name}, name:str}."""
    by_lang = {}
    for e in entries:
        if not isinstance(e, dict):
            continue
        lang = e.get("language", {}).get("name", "")
        if lang in LANGS_PRIORITY and lang not in by_lang:
            by_lang[lang] = e.get("name", "")
    for lang in LANGS_PRIORITY:
        if lang in by_lang and by_lang[lang]:
            return sanitize_display_name(by_lang[lang])
    return sanitize_display_name(fallback)


def get_fr_text(entries: list, text_key: str = "flavor_text") -> str:
    """Extrait un texte localisé (description, effet…) en français."""
    by_lang = {}
    for e in entries:
        if not isinstance(e, dict):
            continue
        lang = e.get("language", {}).get("name", "")
        if lang in LANGS_PRIORITY and lang not in by_lang:
            raw = e.get(text_key, "")
            if raw:
                by_lang[lang] = clean_flavor_text(raw)
    for lang in LANGS_PRIORITY:
        if lang in by_lang and by_lang[lang]:
            return by_lang[lang]
    return ""


def get_fr_effect(entries: list) -> str:
    return get_fr_text(entries, text_key="short_effect")


# ═══════════════════════════════════════════════════════════════════════════════
# COURBES D'EXPÉRIENCE
# ═══════════════════════════════════════════════════════════════════════════════

EXP_CURVE_MAP = {
    "slow":                "slow",
    "medium":              "medium_fast",
    "fast":                "fast",
    "medium-slow":         "medium_slow",
    "slow-then-very-fast": "erratic",
    "fast-then-very-slow": "fluctuating",
}


# ═══════════════════════════════════════════════════════════════════════════════
# ÉVOLUTIONS
# ═══════════════════════════════════════════════════════════════════════════════

def parse_evo_chain(chain_node: dict, source_id: int) -> list:
    node_id = int(chain_node["species"]["url"].rstrip("/").split("/")[-1])
    if node_id == source_id:
        evolutions = []
        for evo_node in chain_node.get("evolves_to", []):
            evo_id = int(evo_node["species"]["url"].rstrip("/").split("/")[-1])
            details = evo_node.get("evolution_details", [{}])
            for detail in (details or [{}]):
                method, condition = _parse_evo_detail(detail or {})
                evolutions.append({"into": evo_id, "method": method, "condition": condition})
                break  # une seule condition par évolution (simplification)
        return evolutions
    for evo_node in chain_node.get("evolves_to", []):
        result = parse_evo_chain(evo_node, source_id)
        if result is not None:
            return result
    return []


def _parse_evo_detail(d: dict) -> tuple:
    if not d:
        return ("unknown", None)
    if d.get("min_level"):
        return ("level", int(d["min_level"]))
    if d.get("item"):
        return ("item", d["item"]["name"])
    if d.get("min_happiness"):
        return ("happiness", int(d["min_happiness"]))
    if d.get("held_item"):
        return ("held_item", d["held_item"]["name"])
    if d.get("known_move"):
        return ("move", d["known_move"]["name"])
    trigger = (d.get("trigger") or {}).get("name", "")
    if trigger == "trade":
        held = d.get("held_item")
        return ("trade", held["name"] if held else None)
    if d.get("time_of_day"):
        return ("time_of_day", d["time_of_day"])
    if d.get("location"):
        return ("location", d["location"]["name"])
    return ("unknown", None)


# ═══════════════════════════════════════════════════════════════════════════════
# FORMATEUR POKÉMON
# ═══════════════════════════════════════════════════════════════════════════════

def format_pokemon(raw: dict) -> dict | None:
    pid  = raw.get("id", 0)
    slug = raw.get("name", "unknown")   # Slug officiel de l'API (déjà ASCII safe)

    # ── Espèce ────────────────────────────────────────────────────────────────
    species = fetch_json(raw["species"]["url"]) or {}

    name_fr = get_fr_name(species.get("names", []), slug)

    # Genus français ("Pokémon Graine" etc.)
    genus_fr = ""
    for g in species.get("genera", []):
        if g.get("language", {}).get("name") == "fr":
            genus_fr = sanitize_display_name(g.get("genus", ""))
            break

    # Description française (flavor text)
    desc_fr = get_fr_text(species.get("flavor_text_entries", []))

    # ── Stats de base ─────────────────────────────────────────────────────────
    STAT_MAP = {
        "hp": "hp", "attack": "attack", "defense": "defense",
        "special-attack": "sp_attack", "special-defense": "sp_defense", "speed": "speed",
    }
    base_stats = {}
    for s in raw.get("stats", []):
        key = STAT_MAP.get(s["stat"]["name"])
        if key:
            base_stats[key] = s["base_stat"]

    # ── Learnset (level-up, dédupliqué) ───────────────────────────────────────
    learnset = []
    seen: set = set()
    for me in raw.get("moves", []):
        for d in me["version_group_details"]:
            if d["move_learn_method"]["name"] == "level-up":
                mn    = me["move"]["name"]
                level = d["level_learned_at"]
                if (mn, level) not in seen:
                    seen.add((mn, level))
                    learnset.append({"level": level, "move": mn})
    learnset.sort(key=lambda x: x["level"])

    # ── Évolutions ────────────────────────────────────────────────────────────
    evolutions = []
    evo_url = species.get("evolution_chain", {}).get("url")
    if evo_url:
        evo_data = fetch_json(evo_url, silent=True)
        if evo_data:
            evolutions = parse_evo_chain(evo_data["chain"], pid)

    # ── Capacités ─────────────────────────────────────────────────────────────
    abilities      = []
    hidden_ability = None
    for a in raw.get("abilities", []):
        aname = a["ability"]["name"]
        if a["is_hidden"]:
            hidden_ability = aname
        else:
            abilities.append(aname)

    # ── Genre ─────────────────────────────────────────────────────────────────
    gr = species.get("gender_rate", -1)
    gender_ratio = -1.0 if gr < 0 else round((8 - gr) / 8.0, 4)

    # ── Chemins sprites dans Godot (référence, pas les vrais fichiers) ─────────
    def sp(subpath):
        return f"res://assets/sprites/pokemon/{subpath}/{pid:04d}.png"

    return {
        "id":             pid,
        "name":           slug,
        "name_fr":        name_fr,
        "genus_fr":       genus_fr,
        "description_fr": desc_fr,
        "types":          [t["type"]["name"] for t in raw.get("types", [])],
        "base_stats":     base_stats,
        "height":         raw.get("height", 0),
        "weight":         raw.get("weight", 0),
        "exp_yield":      raw.get("base_experience") or 0,
        "exp_curve":      EXP_CURVE_MAP.get(
                              species.get("growth_rate", {}).get("name", "medium"),
                              "medium_fast"
                          ),
        "catch_rate":     species.get("capture_rate", 45),
        "base_happiness": species.get("base_happiness", 70),
        "learnset":       learnset,
        "evolutions":     evolutions,
        "egg_groups":     [eg["name"] for eg in species.get("egg_groups", [])],
        "gender_ratio":   gender_ratio,
        "abilities":      abilities,
        "hidden_ability": hidden_ability,
        "is_legendary":   species.get("is_legendary", False),
        "is_mythical":    species.get("is_mythical", False),
        "generation":     species.get("generation", {}).get("name", "generation-i"),
        "sprites": {
            "front":       sp("front"),
            "back":        sp("back"),
            "icon":        sp("icon"),
            "shiny_front": sp("shiny/front"),
            "shiny_back":  sp("shiny/back"),
        },
    }


# ═══════════════════════════════════════════════════════════════════════════════
# FORMATEUR ATTAQUE
# ═══════════════════════════════════════════════════════════════════════════════

def format_move(raw: dict) -> dict | None:
    slug    = raw.get("name", "unknown")
    name_fr = get_fr_name(raw.get("names", []), slug)

    desc_fr = get_fr_text(raw.get("flavor_text_entries", []))
    if not desc_fr:
        desc_fr = get_fr_effect(raw.get("effect_entries", []))

    return {
        "id":             raw.get("id", 0),
        "name":           slug,
        "name_fr":        name_fr,
        "type":           raw.get("type", {}).get("name", "normal"),
        "category":       raw.get("damage_class", {}).get("name", "status"),
        "power":          raw.get("power") or 0,
        "accuracy":       raw.get("accuracy") or 100,
        "pp":             raw.get("pp", 10),
        "priority":       raw.get("priority", 0),
        "target":         raw.get("target", {}).get("name", "selected-pokemon"),
        "effect":         _parse_move_effect(raw),
        "description_fr": desc_fr,
    }


def _parse_move_effect(raw: dict) -> dict:
    meta         = raw.get("meta") or {}
    ailment      = (meta.get("ailment") or {}).get("name", "none")
    stat_changes = raw.get("stat_changes", [])
    drain        = meta.get("drain", 0)
    flinch       = meta.get("flinch_chance", 0)
    healing      = meta.get("healing", 0)
    min_hits     = meta.get("min_hits") or 1
    max_hits     = meta.get("max_hits") or 1

    if ailment and ailment != "none":
        return {"type": "status",     "status": ailment,
                "chance": meta.get("ailment_chance", 100)}
    if stat_changes:
        return {"type": "stat_change",
                "changes": [{"stat": s["stat"]["name"], "delta": s["change"]}
                             for s in stat_changes],
                "chance": meta.get("stat_chance", 100)}
    if drain < 0:
        return {"type": "recoil",  "percent": abs(drain)}
    if drain > 0:
        return {"type": "drain",   "percent": drain}
    if healing > 0:
        return {"type": "heal_hp", "percent": healing}
    if flinch > 0:
        return {"type": "flinch",  "chance": flinch}
    if max_hits > 1:
        return {"type": "multi_hit", "min": min_hits, "max": max_hits}
    return {"type": "none"}


# ═══════════════════════════════════════════════════════════════════════════════
# FORMATEUR OBJET
# ═══════════════════════════════════════════════════════════════════════════════

def format_item(raw: dict) -> dict | None:
    slug    = raw.get("name", "unknown")
    name_fr = get_fr_name(raw.get("names", []), slug)

    desc_fr = get_fr_text(raw.get("flavor_text_entries", []))
    if not desc_fr:
        desc_fr = get_fr_effect(raw.get("effect_entries", []))

    category  = raw.get("category", {}).get("name", "misc")
    is_battle = any(
        a.get("name") in {"usable-in-battle", "holdable",
                          "holdable-active", "holdable-passive"}
        for a in raw.get("attributes", [])
    )

    safe_slug = sanitize_filename(slug)

    return {
        "id":               raw.get("id", 0),
        "name":             slug,
        "name_fr":          name_fr,
        "category":         category,
        "price":            raw.get("cost", 0),
        "usable_in_battle": is_battle,
        "usable_in_field":  True,
        "target":           "pokemon",
        "effect":           _parse_item_effect(raw),
        "sprite":           f"res://assets/sprites/items/{safe_slug}.png",
        "description_fr":   desc_fr,
    }


def _parse_item_effect(raw: dict) -> dict:
    category = raw.get("category", {}).get("name", "")
    name     = raw.get("name", "")

    if "ball" in category:
        return {"type": "capture", "catch_rate_modifier": _catch_mod(name)}

    # Analyser le texte d'effet ANGLAIS (plus fiable pour la détection)
    en_effect = ""
    for e in raw.get("effect_entries", []):
        if e.get("language", {}).get("name") == "en":
            en_effect = e.get("short_effect", "").lower()
            break

    if "restore" in en_effect and "hp" in en_effect:
        if "fully" in en_effect or "all" in en_effect:
            return {"type": "heal_hp_full"}
        nums = re.findall(r"\d+", en_effect)
        return {"type": "heal_hp", "value": int(nums[0])} if nums else {"type": "heal_hp", "value": 20}

    if "revive" in en_effect or "fainted" in en_effect:
        pct = 100 if "fully" in en_effect else 50
        return {"type": "revive", "percent": pct}

    if "pp" in en_effect and "restore" in en_effect:
        nums = re.findall(r"\d+", en_effect)
        val  = int(nums[0]) if nums else 10
        return {"type": "heal_pp", "move_index": -1, "value": val}

    if ("cure" in en_effect or "heal" in en_effect) and "status" in en_effect:
        return {"type": "cure_status", "status": "all"}

    if "raise" in en_effect and "stat" in en_effect:
        return {"type": "boost_stat", "stat": "attack", "delta": 2}

    if "repel" in en_effect or "repels" in en_effect:
        nums = re.findall(r"\d+", en_effect)
        return {"type": "repel", "steps": int(nums[0]) if nums else 100}

    if "machine" in en_effect or "teach" in en_effect:
        return {"type": "teach_move", "move": ""}

    if "evolve" in en_effect or "evolution" in en_effect:
        return {"type": "item_evolution"}

    return {"type": "unknown"}


def _catch_mod(name: str) -> float:
    TABLE = {
        "poke-ball": 1.0,    "great-ball": 1.5,   "ultra-ball": 2.0,
        "master-ball": 255.0,"safari-ball": 1.5,  "net-ball": 3.0,
        "dive-ball": 3.5,    "nest-ball": 1.0,    "repeat-ball": 3.0,
        "timer-ball": 4.0,   "luxury-ball": 1.0,  "premier-ball": 1.0,
        "dusk-ball": 3.5,    "heal-ball": 1.0,    "quick-ball": 5.0,
        "dream-ball": 4.0,   "beast-ball": 0.1,   "fast-ball": 4.0,
        "level-ball": 8.0,   "lure-ball": 3.0,    "moon-ball": 4.0,
        "friend-ball": 1.0,  "love-ball": 8.0,    "heavy-ball": 1.0,
        "sport-ball": 1.5,   "park-ball": 255.0,  "cherish-ball": 1.0,
    }
    return TABLE.get(name, 1.0)


# ═══════════════════════════════════════════════════════════════════════════════
# SPRITES
# ═══════════════════════════════════════════════════════════════════════════════

def download_sprites_for_pokemon(pid: int) -> None:
    """Télécharge les 5 sprites d'un Pokémon (front, back, shiny×2, icône)."""
    base = OUTPUT_DIR / "assets" / "sprites" / "pokemon"

    jobs = [
        (f"{SPRITE_RAW}/{pid}.png",
         base / "front" / f"{pid:04d}.png"),
        (f"{SPRITE_RAW}/back/{pid}.png",
         base / "back"  / f"{pid:04d}.png"),
        (f"{SPRITE_RAW}/shiny/{pid}.png",
         base / "shiny" / "front" / f"{pid:04d}.png"),
        (f"{SPRITE_RAW}/back/shiny/{pid}.png",
         base / "shiny" / "back"  / f"{pid:04d}.png"),
    ]
    for url, dest in jobs:
        download_binary(url, dest)

    # Icône : essayer Gen VIII puis VII en fallback
    icon_dest = base / "icon" / f"{pid:04d}.png"
    ok = download_binary(
        f"{SPRITE_RAW}/versions/generation-viii/icons/{pid}.png", icon_dest
    )
    if not ok:
        download_binary(
            f"{SPRITE_RAW}/versions/generation-vii/icons/{pid}.png", icon_dest
        )


def download_item_sprites(item_names: list[str]) -> None:
    base = OUTPUT_DIR / "assets" / "sprites" / "items"
    base.mkdir(parents=True, exist_ok=True)
    for slug in tqdm(item_names, desc="Sprites items", unit="item", ncols=80):
        safe = sanitize_filename(slug)
        download_binary(
            f"https://raw.githubusercontent.com/PokeAPI/sprites/master/sprites/items/{slug}.png",
            base / f"{safe}.png"
        )


# ═══════════════════════════════════════════════════════════════════════════════
# ÉCRITURE JSON
# ═══════════════════════════════════════════════════════════════════════════════

def write_json(path: Path, data: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with _write_lock:
        path.write_text(
            json.dumps(data, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )


# ═══════════════════════════════════════════════════════════════════════════════
# PIPELINE PRINCIPAL
# ═══════════════════════════════════════════════════════════════════════════════

def fetch_all_pokemon(limit: int | None, skip_sprites: bool) -> None:
    log.info("══ POKÉMON ══════════════════════════════")
    out_dir = OUTPUT_DIR / "pokemon"
    out_dir.mkdir(parents=True, exist_ok=True)

    listing = fetch_json(f"{BASE_URL}/pokemon?limit={limit or 100000}&offset=0")
    if not listing:
        log.error("Impossible de récupérer la liste des Pokémon.")
        return
    entries = listing["results"]
    log.info("  %d entrées trouvées.", len(entries))

    seen_ids: set = set()
    ok_count = 0
    err_count = 0

    for entry in tqdm(entries, desc="Pokémon", unit="pkmn", ncols=80):
        slug = entry["name"]
        try:
            raw = fetch_json(entry["url"])
            if not raw:
                err_count += 1
                continue

            pid = raw["id"]
            if pid in seen_ids:
                continue
            seen_ids.add(pid)

            data = format_pokemon(raw)
            if not data:
                err_count += 1
                continue

            # Nom de fichier : ID + slug officiel (déjà ASCII-safe depuis l'API)
            out_path = out_dir / f"{pid:04d}_{slug}.json"
            write_json(out_path, data)

            if not skip_sprites:
                download_sprites_for_pokemon(pid)

            ok_count += 1
        except Exception as e:
            log.error("  Pokémon '%s' : %s", slug, e)
            err_count += 1

    log.info("  ✓ %d OK  /  %d erreurs", ok_count, err_count)


def fetch_all_moves() -> None:
    log.info("══ ATTAQUES ═════════════════════════════")
    out_dir = OUTPUT_DIR / "moves"
    out_dir.mkdir(parents=True, exist_ok=True)

    listing = fetch_json(f"{BASE_URL}/move?limit=100000")
    if not listing:
        return

    ok_count = err_count = 0
    for entry in tqdm(listing["results"], desc="Attaques", unit="move", ncols=80):
        slug = entry["name"]
        try:
            raw = fetch_json(entry["url"])
            if not raw:
                err_count += 1
                continue
            data = format_move(raw)
            if not data:
                err_count += 1
                continue
            write_json(out_dir / f"{slug}.json", data)
            ok_count += 1
        except Exception as e:
            log.error("  Attaque '%s' : %s", slug, e)
            err_count += 1

    log.info("  ✓ %d OK  /  %d erreurs", ok_count, err_count)


def fetch_all_items(skip_sprites: bool) -> None:
    log.info("══ OBJETS ═══════════════════════════════")
    out_dir = OUTPUT_DIR / "items"
    out_dir.mkdir(parents=True, exist_ok=True)

    listing = fetch_json(f"{BASE_URL}/item?limit=100000")
    if not listing:
        return

    ok_count = err_count = 0
    item_slugs_for_sprites: list[str] = []

    for entry in tqdm(listing["results"], desc="Objets", unit="item", ncols=80):
        slug = entry["name"]
        safe = sanitize_filename(slug)
        try:
            raw = fetch_json(entry["url"])
            if not raw:
                err_count += 1
                continue
            data = format_item(raw)
            if not data:
                err_count += 1
                continue
            write_json(out_dir / f"{safe}.json", data)
            item_slugs_for_sprites.append(slug)
            ok_count += 1
        except Exception as e:
            log.error("  Objet '%s' : %s", slug, e)
            err_count += 1

    log.info("  ✓ %d OK  /  %d erreurs", ok_count, err_count)

    if not skip_sprites:
        download_item_sprites(item_slugs_for_sprites)


def fetch_sprites_only(limit: int | None) -> None:
    log.info("══ SPRITES SEULEMENT ════════════════════")
    listing = fetch_json(f"{BASE_URL}/pokemon?limit={limit or 100000}&offset=0")
    if not listing:
        return

    seen_ids: set = set()

    def _dl(entry):
        raw = fetch_json(entry["url"], silent=True)
        if not raw:
            return 0
        pid = raw["id"]
        if pid in seen_ids:
            return 0
        seen_ids.add(pid)
        download_sprites_for_pokemon(pid)
        return 1

    with ThreadPoolExecutor(max_workers=SPRITE_WORKERS) as ex:
        futures = [ex.submit(_dl, e) for e in listing["results"]]
        count = 0
        for fut in tqdm(as_completed(futures), total=len(futures),
                        desc="Sprites", unit="pkmn", ncols=80):
            count += fut.result()

    log.info("  ✓ Sprites pour %d Pokémon.", count)


# ═══════════════════════════════════════════════════════════════════════════════
# POINT D'ENTRÉE
# ═══════════════════════════════════════════════════════════════════════════════

if __name__ == "__main__":
    parser = argparse.ArgumentParser(
        description="PokéAPI → JSON + sprites pour Godot 4 (100%% français)"
    )
    parser.add_argument("--limit", type=int, default=None,
                        help="Nb de Pokémon (défaut: tous)")
    parser.add_argument("--only",
                        choices=["pokemon", "moves", "items", "sprites"],
                        help="Ne traiter qu'une catégorie")
    parser.add_argument("--skip-sprites", action="store_true",
                        help="Ne pas télécharger les sprites")
    args = parser.parse_args()

    t0 = time.time()
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

    if args.only == "sprites":
        fetch_sprites_only(args.limit)
    elif args.only == "pokemon":
        fetch_all_pokemon(args.limit, args.skip_sprites)
    elif args.only == "moves":
        fetch_all_moves()
    elif args.only == "items":
        fetch_all_items(args.skip_sprites)
    else:
        fetch_all_pokemon(args.limit, args.skip_sprites)
        fetch_all_moves()
        fetch_all_items(args.skip_sprites)

    elapsed = time.time() - t0
    log.info("✅ Terminé en %.1fs — données dans : %s", elapsed, OUTPUT_DIR.resolve())
    log.info("   Copier godot_data/ → res:// dans votre projet Godot")
