# Pillars Planner

Run locally from this directory:

```sh
python3 -m http.server 18765 --bind 127.0.0.1
```

Open `http://127.0.0.1:18765/` in Chrome. Nothing is uploaded by the planner. Upload an overhead PNG or JPEG, enter a known distance in centimeters, and choose two points: the first is the recipe origin and the second is in Unreal's positive Y direction. A Fortnite tile is 512 cm. Drag pillars, edit their transforms and rules, then export the JSON recipe. Reattach the same image after importing a recipe to restore its calibration.

The default recipe describes the existing `PillarsTest` arena. Positions use Unreal XYZ centimeters: each pillar position is its spawn and deck center at the top surface; the floor actor is 256 cm lower in Y and 16 cm lower in Z. Stack heights are world Z. Stable labels, asset paths, device labels, and rule values are included for an MCP agent.

`apply_recipe.py` is an optional UEFN Python MCP helper for the existing arena. Load it in the editor and call `await preview_recipe(path)` with a Windows-accessible path to the exported JSON. Inspect the returned changes, then call `await apply_placements(changes)`. It checks the level, actor names, prop classes, and whether transforms changed since the preview. It changes transforms only; it does not create or delete actors or apply gameplay rules. A model using MCP must implement and validate rule changes separately.

Run the model checks with `node --test model.test.mjs`.
