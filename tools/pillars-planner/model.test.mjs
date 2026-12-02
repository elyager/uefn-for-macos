import test from 'node:test';
import assert from 'node:assert/strict';
import { createRecipe, calibrationFromPoints, imageToWorld, worldToImage, validateRecipe, TILE_CM } from './model.mjs';

test('default recipe describes the saved eight-pillar layout', () => {
  const recipe = createRecipe();
  assert.deepEqual(validateRecipe(recipe), []);
  assert.equal(recipe.pillars.length, 8);
  assert.deepEqual(recipe.pillars[0].position, { x: -1536, y: -1280, z: 2320 });
  assert.deepEqual(recipe.pillars[7].position, { x: 1536, y: 1792, z: 2320 });
  assert.equal(recipe.pillars[1].position.x - recipe.pillars[0].position.x, 3 * TILE_CM);
  assert.equal(recipe.pillars[0].stack.length, 4);
  assert.equal(recipe.pillars[0].stack[0].actor, 'PillarsTest_Stack_01_01');
  assert.equal(recipe.pillars[0].stack[3].height, 1900);
  assert.equal(recipe.rules.lootIntervalSeconds, 5);
  assert.equal(recipe.rules.aiOpponents, 7);
});

test('calibration maps its origin and measured direction and round trips rotated sketches', () => {
  const calibration = calibrationFromPoints({ x: 50, y: 80 }, { x: 140, y: 200 }, 1500);
  const origin = { x: 0, y: 256 };
  assert.deepEqual(imageToWorld({ x: 50, y: 80 }, calibration, origin), origin);
  assert.deepEqual(imageToWorld({ x: 140, y: 200 }, calibration, origin), { x: 0, y: 1756 });
  const original = { x: 131.25, y: 350.75 };
  const roundTrip = worldToImage(imageToWorld(original, calibration, origin), calibration, origin);
  assert.ok(Math.abs(roundTrip.x - original.x) < 1e-9);
  assert.ok(Math.abs(roundTrip.y - original.y) < 1e-9);
  assert.throws(() => calibrationFromPoints({ x: 1, y: 1 }, { x: 1, y: 1 }, 100));
  assert.throws(() => calibrationFromPoints({ x: NaN, y: 1 }, { x: 4, y: 1 }, 100));
});

test('recipe rejects duplicate IDs and invalid gameplay or transforms', () => {
  const recipe = createRecipe();
  recipe.pillars[1].id = recipe.pillars[0].id;
  recipe.pillars[2].position.z = Number.NaN;
  recipe.rules.loot = [];
  const errors = validateRecipe(recipe).join(' ');
  assert.match(errors, /unique stable ID/);
  assert.match(errors, /position and facing/);
  assert.match(errors, /loot/);
});
