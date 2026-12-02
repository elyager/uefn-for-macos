export const TILE_CM = 512;
export const MAX_PILLARS = 8;

export const ASSETS = Object.freeze({
  deckClass: '/Game/Creative/Sets/GrayBox/Blueprints/Floors/GrayBox_Floor.GrayBox_Floor_C',
  spawnDevice: '/CRD_PlayerSpawn/ItemDefinitions/PID_CP_Devices_PlayerSpawner.PID_CP_Devices_PlayerSpawner',
  guardDevice: '/CRD_HenchmanSpawner/SetupAssets/PID_Device_GuardSpawner_V2.PID_Device_GuardSpawner_V2',
  itemGranter: '/CreativeCoreDevices/SetupAssets/PID_Device_ItemGranter.PID_Device_ItemGranter',
  damageVolume: '/CRD_VolumetricRegion/SetupAssets/TID/DamageVolume/PID_Device_DamageVolume.PID_Device_DamageVolume',
  endGame: '/CRD_GameEnd/SetupAssets/PID_Device_EndGame_V2.PID_Device_EndGame_V2',
  guardWeapon: '/Game/Athena/Items/Weapons/WID_Assault_Auto_Athena_C_Ore_T02.WID_Assault_Auto_Athena_C_Ore_T02',
  wood: '/Game/Items/ResourcePickups/WoodItemData.WoodItemData',
  pistol: '/Game/Athena/Items/Weapons/WID_Pistol_Auto_Athena_C.WID_Pistol_Auto_Athena_C',
  shield: '/Game/Athena/Items/Consumables/ShieldSmall/Athena_ShieldSmall.Athena_ShieldSmall',
  shockwave: '/Game/Athena/Items/Consumables/ShockwaveGrenade/Athena_ShockGrenade.Athena_ShockGrenade',
});

export const PROP_CLASSES = [
  '/Game/Creative/Sets/GrayBox/Blueprints/Props/Graybox_Prop_Large.Graybox_Prop_Large_C',
  '/Game/Creative/Sets/GrayBox/Blueprints/Props/Graybox_Prop_Medium.Graybox_Prop_Medium_C',
  '/Game/Creative/Sets/GrayBox/Blueprints/Props/Graybox_Prop_Small.Graybox_Prop_Small_C',
  '/Game/Creative/Sets/GrayBox/Blueprints/Pillars/GrayBox_Pillar_Center.GrayBox_Pillar_Center_C',
];

export const COLORS = ['#ff1f40', '#ffad1a', '#0fccb8', '#7840f2', '#ff520f', '#1a73ff', '#ed26a8', '#7adb21'];
const MATERIAL_ROOT = '/d6ba386b-3f90-4de4-aa16-e18625d13907/PillarsMaterials';

export function makePillar(number, position) {
  const id = 'pillar-' + String(number).padStart(2, '0');
  const suffix = String(number).padStart(2, '0');
  return {
    id,
    name: 'Pillar ' + number,
    position: { ...position },
    facing: Math.round(Math.atan2(256 - position.y, -position.x) * 180 / Math.PI),
    color: COLORS[number - 1],
    material: `${MATERIAL_ROOT}/MI_Pillar_${suffix}.MI_Pillar_${suffix}`,
    actors: {
      deck: `PillarsTest_Deck_${suffix}`,
      spawn: `PillarsTest_Spawn_${suffix}`,
      guard: `PillarsTest_Guard_${suffix}`,
    },
    stack: [384, 875, 1365, 1870].map((height, index) => {
      const k = index + 1;
      return {
        id: `${id}-prop-${String(k).padStart(2, '0')}`,
        actor: `PillarsTest_Stack_${suffix}_${String(k).padStart(2, '0')}`,
        assetClass: PROP_CLASSES[(number + k - 2) % PROP_CLASSES.length],
        height: number === 1 && k === 4 ? height + 30 : height,
        yaw: (number * 37 + k * 53) % 360,
        scale: {
          x: [.65, .90, .70, .75][(number + k) % 4],
          y: [.75, .70, .90, .65][(2 * number + k) % 4],
          z: [.9, 1.1, .8, 1.0][(number + 2 * k) % 4],
        },
      };
    }),
  };
}

export function createRecipe() {
  const cells = [
    [-3, -3], [0, -3], [3, -3], [-3, 0],
    [3, 0], [-3, 3], [0, 3], [3, 3],
  ];
  return {
    format: 'uefn-pillar-recipe',
    version: 1,
    target: {
      project: 'PillarsTest',
      level: '/d6ba386b-3f90-4de4-aa16-e18625d13907/PillarsTest',
      coordinates: 'Unreal XYZ centimeters',
      origin: { x: 0, y: 256, z: 0 },
    },
    assets: { ...ASSETS },
    sketch: null,
    devices: {
      startingItems: 'PillarsTest_LootGranter',
      randomLoot: 'PillarsTest_RandomLoot',
      fallZone: 'PillarsTest_FallZone',
      endGame: 'PillarsTest_EndGame',
      controller: 'PillarsTest_Controller',
      controllerSource: '/d6ba386b-3f90-4de4-aa16-e18625d13907/pillars_controller.verse',
      fallZoneTransform: { x: 0, y: 256, z: 600 },
      fallZoneScale: { x: 20, y: 20, z: 1 },
    },
    pillars: cells.map(([x, y], index) => {
      const position = { x: x * TILE_CM, y: y * TILE_CM + 256, z: 2320 };
      return makePillar(index + 1, position);
    }),
    rules: {
      maxPlayers: 8,
      lives: 1,
      building: true,
      startingWood: 50,
      lootIntervalSeconds: 5,
      loot: ['pistol', 'shield', 'shockwave'],
      fallElimination: true,
      winCondition: 'last-survivor',
      aiOpponents: 7,
    },
  };
}

// The first point becomes the recipe origin. The direction to the second
// point is positive Unreal Y; the perpendicular direction is Unreal X.
export function calibrationFromPoints(first, second, distanceCm) {
  const dx = second.x - first.x;
  const dy = second.y - first.y;
  const pixels = Math.hypot(dx, dy);
  if (!Number.isFinite(distanceCm) || distanceCm <= 0 || !Number.isFinite(pixels) || pixels < 2) {
    throw new Error('Choose two distinct points and enter a distance greater than zero.');
  }
  return {
    originPixel: { x: first.x, y: first.y },
    axis: { x: dx / pixels, y: dy / pixels },
    centimetersPerPixel: distanceCm / pixels,
  };
}

export function imageToWorld(point, calibration, origin = { x: 0, y: 0 }) {
  const dx = point.x - calibration.originPixel.x;
  const dy = point.y - calibration.originPixel.y;
  const { x: ux, y: uy } = calibration.axis;
  const scale = calibration.centimetersPerPixel;
  return {
    x: origin.x + (dx * uy - dy * ux) * scale,
    y: origin.y + (dx * ux + dy * uy) * scale,
  };
}

export function worldToImage(point, calibration, origin = { x: 0, y: 0 }) {
  const x = (point.x - origin.x) / calibration.centimetersPerPixel;
  const y = (point.y - origin.y) / calibration.centimetersPerPixel;
  const { x: ux, y: uy } = calibration.axis;
  return {
    x: calibration.originPixel.x + x * uy + y * ux,
    y: calibration.originPixel.y - x * ux + y * uy,
  };
}

export function validateRecipe(recipe) {
  const errors = [];
  if (recipe?.format !== 'uefn-pillar-recipe' || recipe?.version !== 1) {
    return ['This file is not a supported Pillars recipe.'];
  }
  if (recipe.target?.project !== 'PillarsTest' ||
      recipe.target.level !== '/d6ba386b-3f90-4de4-aa16-e18625d13907/PillarsTest' ||
      !['x', 'y', 'z'].every(axis => Number.isFinite(recipe.target.origin?.[axis]))) {
    errors.push('Select the PillarsTest level.');
  }
  if (!Array.isArray(recipe.pillars) || recipe.pillars.length < 1 || recipe.pillars.length > MAX_PILLARS) {
    errors.push('Use between 1 and ' + MAX_PILLARS + ' pillars.');
  } else {
    const ids = new Set();
    for (const pillar of recipe.pillars) {
      if (typeof pillar.id !== 'string' || !/^pillar-\d{2}$/.test(pillar.id) || ids.has(pillar.id)) {
        errors.push('Each pillar needs a unique stable ID.');
      }
      ids.add(pillar.id);
      if (typeof pillar.name !== 'string' || !/^#[0-9a-f]{6}$/i.test(pillar.color || '') ||
          !pillar.actors || !['deck', 'spawn', 'guard'].every(key => typeof pillar.actors[key] === 'string')) {
        errors.push((pillar.id || 'Pillar') + ' needs a name, color, and actor references.');
      }
      if (!['x', 'y', 'z'].every(axis => Number.isFinite(pillar.position?.[axis])) || !Number.isFinite(pillar.facing)) {
        errors.push((pillar.name || pillar.id) + ' needs a valid position and facing.');
      }
      if (!Array.isArray(pillar.stack) || pillar.stack.some(prop =>
        typeof prop.id !== 'string' || typeof prop.actor !== 'string' ||
        !Number.isFinite(prop.height) || !Number.isFinite(prop.yaw) ||
        !PROP_CLASSES.includes(prop.assetClass) ||
        !['x', 'y', 'z'].every(axis => Number.isFinite(prop.scale?.[axis]) && prop.scale[axis] > 0))) {
        errors.push((pillar.name || pillar.id) + ' has an invalid prop stack.');
      }
    }
  }
  const sketch = recipe.sketch;
  if (sketch) {
    const c = sketch.calibration;
    if (typeof sketch.name !== 'string' || !Number.isFinite(sketch.width) || sketch.width <= 0 ||
        !Number.isFinite(sketch.height) || sketch.height <= 0 || (c &&
        (!Number.isFinite(c.originPixel?.x) || !Number.isFinite(c.originPixel?.y) ||
         !Number.isFinite(c.axis?.x) || !Number.isFinite(c.axis?.y) ||
         Math.abs(Math.hypot(c.axis.x, c.axis.y) - 1) > 1e-6 ||
         !Number.isFinite(c.centimetersPerPixel) || c.centimetersPerPixel <= 0))) {
      errors.push('The sketch calibration is invalid.');
    }
  }
  const rules = recipe.rules;
  if (!rules || !Number.isFinite(rules.lootIntervalSeconds) || rules.lootIntervalSeconds <= 0 ||
      !Number.isInteger(rules.startingWood) || rules.startingWood < 0 ||
      !Number.isInteger(rules.aiOpponents) || rules.aiOpponents < 0 || rules.aiOpponents > 7 ||
      !Array.isArray(rules.loot) || !rules.loot.length ||
      rules.loot.some(item => !['pistol', 'shield', 'shockwave'].includes(item))) {
    errors.push('Check the wood, loot interval, loot pool, and AI opponents.');
  }
  return errors;
}
