"""Preview or apply placement changes to the existing PillarsTest actors.

Run inside UEFN's Python MCP tool, not with the system Python interpreter.
This helper deliberately changes transforms only. It does not create or delete
actors or apply the recipe's gameplay rules.
"""
import asyncio
import json
import math
import re

import toolset_registry
import unreal

LEVEL = "/d6ba386b-3f90-4de4-aa16-e18625d13907/PillarsTest"
PROP_CLASSES = {
    "/Game/Creative/Sets/GrayBox/Blueprints/Props/Graybox_Prop_Large.Graybox_Prop_Large_C",
    "/Game/Creative/Sets/GrayBox/Blueprints/Props/Graybox_Prop_Medium.Graybox_Prop_Medium_C",
    "/Game/Creative/Sets/GrayBox/Blueprints/Props/Graybox_Prop_Small.Graybox_Prop_Small_C",
    "/Game/Creative/Sets/GrayBox/Blueprints/Pillars/GrayBox_Pillar_Center.GrayBox_Pillar_Center_C",
}


def finite(value):
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


def transform(location, yaw=0, scale=None):
    scale = {"x": 1, "y": 1, "z": 1} if scale is None else scale
    if not isinstance(location, dict) or not isinstance(scale, dict):
        raise ValueError("Invalid transform")
    values = [location.get(k) for k in "xyz"] + [yaw] + [scale.get(k) for k in "xyz"]
    if not all(finite(v) for v in values) or not all(scale[k] > 0 for k in "xyz"):
        raise ValueError("Invalid transform")
    return {"location": location, "rotation": {"pitch": 0, "yaw": yaw, "roll": 0}, "scale": scale}


def desired_placements(recipe):
    if recipe.get("format") != "uefn-pillar-recipe" or recipe.get("version") != 1 or recipe.get("target", {}).get("level") != LEVEL:
        raise ValueError("Expected a version 1 PillarsTest recipe")
    pillars = recipe.get("pillars")
    if not isinstance(pillars, list) or not 1 <= len(pillars) <= 8:
        raise ValueError("Expected one to eight pillars")
    results = []
    seen = set()
    for pillar in pillars:
        match = re.fullmatch(r"pillar-(0[1-8])", pillar.get("id", ""))
        if not match or pillar["id"] in seen:
            raise ValueError("Pillar IDs must be unique and between pillar-01 and pillar-08")
        seen.add(pillar["id"])
        suffix = match.group(1)
        p = pillar.get("position", {})
        facing = pillar.get("facing")
        if not all(finite(p.get(axis)) for axis in "xyz") or not finite(facing):
            raise ValueError("Invalid position for " + pillar["id"])
        results.append(("PillarsTest_Deck_" + suffix, transform({"x": p["x"], "y": p["y"] - 256, "z": p["z"] - 16}), None))
        for kind in ("Spawn", "Guard"):
            results.append(("PillarsTest_" + kind + "_" + suffix, transform(dict(p), facing), None))
        stack = pillar.get("stack")
        if not isinstance(stack, list) or len(stack) != 4:
            raise ValueError("The existing arena has four props per pillar")
        for index, prop in enumerate(stack, 1):
            if prop.get("assetClass") not in PROP_CLASSES:
                raise ValueError("Unknown prop class")
            label = "PillarsTest_Stack_" + suffix + "_" + str(index).zfill(2)
            if prop.get("actor") != label:
                raise ValueError("Unexpected prop actor label")
            location = {"x": p["x"], "y": p["y"], "z": prop.get("height")}
            results.append((label, transform(location, prop.get("yaw"), prop.get("scale")), prop["assetClass"]))
    return results


def current_transform(actor):
    location, rotation, scale = actor.get_actor_location(), actor.get_actor_rotation(), actor.get_actor_scale3d()
    return transform({"x": location.x, "y": location.y, "z": location.z}, rotation.yaw,
                     {"x": scale.x, "y": scale.y, "z": scale.z})


def same_transform(a, b):
    if any(abs(a["location"][axis] - b["location"][axis]) > .1 for axis in "xyz"):
        return False
    if any(abs(a["scale"][axis] - b["scale"][axis]) > .001 for axis in "xyz"):
        return False
    return abs((a["rotation"]["yaw"] - b["rotation"]["yaw"] + 180) % 360 - 180) <= .1


async def call(group, name, arguments):
    result = await toolset_registry.execute_tool(group, name, arguments)
    await asyncio.sleep(0)
    return result.get("returnValue")


async def preview_recipe(path):
    """Return a preview of placement changes without changing the level."""
    with open(path, encoding="utf-8") as file:
        recipe = json.load(file)
    if await call("EditorToolset.LevelToolset", "GetCurrentLevel", {}) != LEVEL:
        raise RuntimeError("Open PillarsTest before applying this recipe")
    subsystem = unreal.get_editor_subsystem(unreal.EditorActorSubsystem)
    actors = {}
    for actor in subsystem.get_all_level_actors():
        actors.setdefault(actor.get_actor_label(), []).append(actor)
    changes = []
    for label, desired, expected_class in desired_placements(recipe):
        matches = actors.get(label, [])
        if len(matches) != 1:
            raise RuntimeError("Expected exactly one existing actor named " + label)
        actor = matches[0]
        if expected_class and actor.get_class().get_path_name() != expected_class:
            raise RuntimeError("Prop class does not match " + label)
        current = current_transform(actor)
        if not same_transform(current, desired):
            changes.append({"label": label, "path": actor.get_path_name(), "before": current, "after": desired})
    print(json.dumps({"changes": changes, "rulesApplied": False,
                      "note": "Placement only; gameplay rules and omitted actors are unchanged."}, indent=2))
    return changes


async def apply_placements(changes):
    """Apply a previously previewed list, stopping if the level has changed."""
    if await call("EditorToolset.LevelToolset", "GetCurrentLevel", {}) != LEVEL:
        raise RuntimeError("The open level changed")
    for change in changes:
        actor = unreal.load_object(None, change["path"])
        if not actor or actor.get_actor_label() != change["label"] or not same_transform(current_transform(actor), change["before"]):
            raise RuntimeError("Actor changed after preview: " + change["label"])
    for change in changes:
        await call("EditorToolset.ActorToolset", "SetActorTransform", {"actor": {"refPath": change["path"]}, "xform": change["after"]})
        await call("EditorToolset.LevelToolset", "SaveActor", {"actor": {"refPath": change["path"]}})
        actor = unreal.load_object(None, change["path"])
        if not actor or not same_transform(current_transform(actor), change["after"]):
            raise RuntimeError("Could not verify saved transform: " + change["label"])
    print("Saved", len(changes), "actor transforms. Gameplay rules were not changed.")
