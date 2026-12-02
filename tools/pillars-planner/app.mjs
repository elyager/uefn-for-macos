import { TILE_CM, MAX_PILLARS, createRecipe, makePillar, calibrationFromPoints, imageToWorld, worldToImage, validateRecipe } from './model.mjs';

const $ = id => document.getElementById(id);
const canvas = $('map');
const ctx = canvas.getContext('2d');
let recipe = createRecipe();
let selected = recipe.pillars[0].id;
let sketchImage = null;
let calibrationPoints = null;
let dragging = null;
let width = 0;
let height = 0;
let imageRect = null;
let defaultScale = 1;

function message(text, error = false) {
  $('message').textContent = text;
  $('message').classList.toggle('error', error);
}

function currentPillar() { return recipe.pillars.find(p => p.id === selected); }
function round(value) { return Math.round(value * 100) / 100; }

function resize() {
  const rect = canvas.getBoundingClientRect();
  width = rect.width; height = rect.height;
  const dpr = window.devicePixelRatio || 1;
  canvas.width = Math.round(width * dpr); canvas.height = Math.round(height * dpr);
  ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
  defaultScale = Math.min(width, height) / 4600;
  if (sketchImage) {
    const scale = Math.min((width - 32) / sketchImage.naturalWidth, (height - 32) / sketchImage.naturalHeight);
    imageRect = { x: (width - sketchImage.naturalWidth * scale) / 2, y: (height - sketchImage.naturalHeight * scale) / 2, scale };
  } else imageRect = null;
  draw();
}

function worldToScreen(point) {
  if (imageRect && recipe.sketch?.calibration) {
    const p = worldToImage(point, recipe.sketch.calibration, recipe.target.origin);
    return { x: imageRect.x + p.x * imageRect.scale, y: imageRect.y + p.y * imageRect.scale };
  }
  return { x: width / 2 + (point.y - recipe.target.origin.y) * defaultScale,
    y: height / 2 - (point.x - recipe.target.origin.x) * defaultScale };
}

function screenToWorld(point) {
  if (imageRect && recipe.sketch?.calibration) {
    return imageToWorld({ x: (point.x - imageRect.x) / imageRect.scale, y: (point.y - imageRect.y) / imageRect.scale }, recipe.sketch.calibration, recipe.target.origin);
  }
  return { x: recipe.target.origin.x - (point.y - height / 2) / defaultScale,
    y: recipe.target.origin.y + (point.x - width / 2) / defaultScale };
}

function imagePoint(point) {
  if (!imageRect) return null;
  const p = { x: (point.x - imageRect.x) / imageRect.scale, y: (point.y - imageRect.y) / imageRect.scale };
  return p.x >= 0 && p.y >= 0 && p.x <= sketchImage.naturalWidth && p.y <= sketchImage.naturalHeight ? p : null;
}

function draw() {
  if (!width || !height) return;
  ctx.clearRect(0, 0, width, height);
  ctx.fillStyle = '#e8efee'; ctx.fillRect(0, 0, width, height);
  if (imageRect) {
    ctx.save(); ctx.globalAlpha = Number($('opacity').value) / 100;
    ctx.drawImage(sketchImage, imageRect.x, imageRect.y, sketchImage.naturalWidth * imageRect.scale, sketchImage.naturalHeight * imageRect.scale);
    ctx.restore();
  } else {
    ctx.strokeStyle = '#d7e4e1'; ctx.lineWidth = 1;
    const step = TILE_CM * defaultScale;
    for (let x = width / 2 % step; x < width; x += step) { ctx.beginPath(); ctx.moveTo(x, 0); ctx.lineTo(x, height); ctx.stroke(); }
    for (let y = height / 2 % step; y < height; y += step) { ctx.beginPath(); ctx.moveTo(0, y); ctx.lineTo(width, y); ctx.stroke(); }
  }
  for (const pillar of recipe.pillars) {
    const p = pillar.position;
    const corners = [[-256,-256],[-256,256],[256,256],[256,-256]].map(([x,y]) => worldToScreen({ x: p.x+x, y: p.y+y }));
    ctx.beginPath(); corners.forEach((c,i) => i ? ctx.lineTo(c.x,c.y) : ctx.moveTo(c.x,c.y)); ctx.closePath();
    ctx.fillStyle = pillar.color; ctx.globalAlpha = .8; ctx.fill(); ctx.globalAlpha = 1;
    ctx.lineWidth = pillar.id === selected ? 3 : 1.5; ctx.strokeStyle = pillar.id === selected ? '#163f38' : '#ffffff'; ctx.stroke();
    const center = worldToScreen(p);
    const angle = pillar.facing * Math.PI / 180;
    const tip = worldToScreen({ x: p.x + 170 * Math.cos(angle), y: p.y + 170 * Math.sin(angle) });
    ctx.strokeStyle = '#183c37'; ctx.lineWidth = 2; ctx.beginPath(); ctx.moveTo(center.x,center.y); ctx.lineTo(tip.x,tip.y); ctx.stroke();
    ctx.fillStyle = '#fff'; ctx.beginPath(); ctx.arc(center.x,center.y,3.5,0,Math.PI*2); ctx.fill();
    ctx.font = '600 11px system-ui'; ctx.textAlign = 'center'; ctx.fillStyle = '#25443f';
    ctx.fillText(pillar.name, center.x, Math.max(...corners.map(c => c.y)) + 16);
  }
  if (calibrationPoints) for (const point of calibrationPoints) {
    const p = {x:imageRect.x + point.x*imageRect.scale,y:imageRect.y + point.y*imageRect.scale};
    ctx.fillStyle='#173d38';ctx.beginPath();ctx.arc(p.x,p.y,6,0,Math.PI*2);ctx.fill();ctx.strokeStyle='#fff';ctx.lineWidth=2;ctx.stroke();
  }
}

function renderInspector() {
  const p = currentPillar();
  $('inspector').hidden = !p;
  $('selected-title').textContent = p?.name || 'Select a pillar';
  $('selected-subtitle').textContent = p ? 'Deck center and spawn direction' : 'Choose a platform on the map to edit its transform.';
  if (!p) return;
  $('swatch').style.background = p.color; $('selected-id').textContent = p.id;
  $('pos-x').value = round(p.position.x); $('pos-y').value = round(p.position.y); $('pos-z').value = round(p.position.z); $('facing').value = round(p.facing);
  const names = ['Large block','Medium block','Small block','Column'];
  const container = $('stack-fields'); container.replaceChildren();
  p.stack.forEach((prop,index) => {
    const row = document.createElement('div'); row.className = 'prop-row';
    const title = document.createElement('div'); title.className='prop-name'; title.textContent = `${index+1}. ${names[recipePropIndex(prop.assetClass)] || 'Prop'}`; row.append(title);
    for (const [label,value,apply] of [
      ['Height',prop.height,v=>{prop.height=v;}], ['Z scale',prop.scale.z,v=>{if(v>0)prop.scale.z=v;}]
    ]) {
      const field=document.createElement('div'); field.className='field';
      const lab=document.createElement('label'); lab.textContent=label;
      const input=document.createElement('input'); input.type='number'; input.step=label==='Height'?'1':'0.05'; input.value=value;
      input.addEventListener('change',()=>{const v=Number(input.value); if(Number.isFinite(v)) apply(v); renderInspector();});
      field.append(lab,input); row.append(field);
    }
    container.append(row);
  });
}

function recipePropIndex(asset) {
  if (asset.includes('Prop_Large')) return 0;
  if (asset.includes('Prop_Medium')) return 1;
  if (asset.includes('Prop_Small')) return 2;
  return 3;
}

function renderRules() {
  $('wood').value=recipe.rules.startingWood; $('interval').value=recipe.rules.lootIntervalSeconds; $('opponents').value=recipe.rules.aiOpponents;
  document.querySelectorAll('input[name=loot]').forEach(input=>{input.checked=recipe.rules.loot.includes(input.value);});
}

function render() {
  $('pillar-count').textContent = `${recipe.pillars.length} / ${MAX_PILLARS} pillars`;
  $('add-pillar').disabled = recipe.pillars.length >= MAX_PILLARS;
  $('remove-pillar').disabled = recipe.pillars.length <= 1;
  $('sketch-name').textContent = sketchImage ? recipe.sketch.name : recipe.sketch ? `Reattach ${recipe.sketch.name}` : 'Choose sketch';
  $('calibrate').disabled = !sketchImage;
  renderInspector(); renderRules(); draw();
}

function eventPoint(event) { const r=canvas.getBoundingClientRect(); return {x:event.clientX-r.left,y:event.clientY-r.top}; }
canvas.addEventListener('pointerdown',event=>{
  const p=eventPoint(event);
  if (calibrationPoints) {
    const pixel=imagePoint(p);
    if (!pixel) { message('Choose a point inside the sketch.',true); return; }
    calibrationPoints.push(pixel);
    if (calibrationPoints.length === 2) {
      try {
        recipe.sketch.calibration=calibrationFromPoints(calibrationPoints[0],calibrationPoints[1],Number($('distance').value));
        calibrationPoints=null; $('map-instructions').textContent='Select or drag a pillar'; message('Sketch calibrated. Drag the pillars onto your drawing.');
      } catch (error) { calibrationPoints=[]; message(error.message,true); }
    } else { $('map-instructions').textContent='Choose the second point along +Y'; }
    draw(); return;
  }
  const near=[...recipe.pillars].reverse().find(pillar=>{
    const center=worldToScreen(pillar.position);
    const edge=worldToScreen({x:pillar.position.x+256,y:pillar.position.y});
    return Math.hypot(center.x-p.x,center.y-p.y)<=Math.max(16,Math.hypot(edge.x-center.x,edge.y-center.y)*1.4);
  });
  if (near) { selected=near.id; const world=screenToWorld(p); dragging={dx:near.position.x-world.x,dy:near.position.y-world.y}; canvas.setPointerCapture(event.pointerId); render(); }
});
canvas.addEventListener('pointermove',event=>{
  if (!dragging) return;
  const p=currentPillar(), world=screenToWorld(eventPoint(event));
  p.position.x=round(world.x+dragging.dx); p.position.y=round(world.y+dragging.dy); renderInspector(); draw();
});
canvas.addEventListener('pointerup',()=>{dragging=null;});
canvas.addEventListener('pointercancel',()=>{dragging=null;});

$('calibrate').addEventListener('click',()=>{calibrationPoints=[]; $('map-instructions').textContent='Choose the origin on the sketch'; message('Choose the origin and then a point along Unreal +Y.'); draw();});
$('opacity').addEventListener('input',()=>{$('opacity-value').textContent=$('opacity').value+'%';draw();});
$('reset-view').addEventListener('click',resize);
$('sketch-file').addEventListener('change',event=>{
  const file=event.target.files[0]; if(!file)return;
  if (!['image/png','image/jpeg'].includes(file.type)) { message('Choose a PNG or JPEG image.',true); return; }
  const url=URL.createObjectURL(file), image=new Image();
  image.onload=()=>{
    const previous=recipe.sketch;
    const same=previous?.name===file.name && previous.width===image.naturalWidth && previous.height===image.naturalHeight;
    recipe.sketch={name:file.name,width:image.naturalWidth,height:image.naturalHeight,calibration:same ? previous.calibration : null};
    sketchImage=image; calibrationPoints=null; URL.revokeObjectURL(url); resize(); render();
    message(same && previous.calibration ? 'Sketch reattached.' : 'Set two points to calibrate your sketch.');
  };
  image.onerror=()=>{URL.revokeObjectURL(url);message('Could not read that image.',true);}; image.src=url;
});
for (const [id,field] of [['pos-x','x'],['pos-y','y'],['pos-z','z']]) $(id).addEventListener('change',event=>{const value=Number(event.target.value);if(currentPillar()&&Number.isFinite(value)) currentPillar().position[field]=value;render();});
$('facing').addEventListener('change',event=>{const value=Number(event.target.value);if(currentPillar()&&Number.isFinite(value))currentPillar().facing=value;render();});
for (const [id,field] of [['wood','startingWood'],['interval','lootIntervalSeconds'],['opponents','aiOpponents']]) $(id).addEventListener('change',event=>{recipe.rules[field]=Number(event.target.value);});
document.querySelectorAll('input[name=loot]').forEach(input=>input.addEventListener('change',()=>{recipe.rules.loot=[...document.querySelectorAll('input[name=loot]:checked')].map(el=>el.value);}));
$('add-pillar').addEventListener('click',()=>{
  const used=new Set(recipe.pillars.map(p=>p.id)); let n=1; while(used.has('pillar-'+String(n).padStart(2,'0')))n++;
  if(n>MAX_PILLARS)return; const p=makePillar(n,{x:0,y:256,z:2320});recipe.pillars.push(p);selected=p.id;render();
});
$('remove-pillar').addEventListener('click',()=>{if(recipe.pillars.length<=1)return;recipe.pillars=recipe.pillars.filter(p=>p.id!==selected);selected=recipe.pillars[0]?.id;render();message('Removed from the recipe; existing UEFN actors are not deleted automatically.');});
$('export').addEventListener('click',()=>{
  const errors=validateRecipe(recipe); if(errors.length){message(errors[0],true);return;}
  const blob=new Blob([JSON.stringify(recipe,null,2)+'\n'],{type:'application/json'}),url=URL.createObjectURL(blob),a=document.createElement('a');
  a.href=url;a.download='pillarstest-recipe.json';a.click();setTimeout(()=>URL.revokeObjectURL(url),1000);message('Recipe exported. The sketch image stays on your computer.');
});
$('recipe-file').addEventListener('change',async event=>{
  const file=event.target.files[0];if(!file)return;
  try {const data=JSON.parse(await file.text()),errors=validateRecipe(data);if(errors.length)throw new Error(errors[0]);recipe=data;selected=recipe.pillars[0].id;sketchImage=null;calibrationPoints=null;resize();render();message(recipe.sketch?'Recipe loaded. Reattach the sketch to use its calibration.':'Recipe loaded.');}
  catch(error){message('Could not import recipe: '+error.message,true);}event.target.value='';
});
window.addEventListener('resize',resize); resize();render();
