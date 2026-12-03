// Read-only Plugin API collector. figma_audit.py supplies selection.
const pages = figma.root.children;
function choose(id, prefix) {
  const page = pages.find(p => id ? p.id === id : p.name.startsWith(prefix));
  if (id && !page) throw new Error("Страница не найдена: " + id);
  return page;
}
const screens = selection.screens ? selection.screens.map(id => choose(id)) : pages.filter(p => p.name.startsWith("✅ Экраны"));
const components = choose(selection.components, "🧩");
const tokens = choose(selection.tokens, "🎨 Tokens");
const data = {
  fileKey: figma.fileKey || selection.fileKey, pages: {screens: screens.map(p => p.name), components: components?.name || null, tokens: tokens?.name || null},
  variables: {collections: [], roles: [], floats: [], rawSemantic: 0, visiblePrimitives: 0},
  styles: {text: [], effects: []}, sets: [], screen: {issues: {}, examples: {}, affected: {}},
  componentNotes: [], screenFrames: 0, diagnostics: {errors: {}, notes: {}}, contrast: []
};
function count(group, key, example) {
  group.issues[key] = (group.issues[key] || 0) + 1;
  if (group.affected) {
    const screen = example.match(/\bS-\d+\b/)?.[0];
    const ids = group.affected[key] ||= [];
    if (screen && !ids.includes(screen)) ids.push(screen);
  }
  const list = group.examples[key] ||= [];
  if (list.length < 5 && !list.includes(example)) list.push(example);
}
function finding(severity, text, place) {
  const group = data.diagnostics[severity];
  const item = group[text] ||= {count: 0, examples: []};
  item.count++;
  if (item.examples.length < 4) item.examples.push(place);
}
const collections = await figma.variables.getLocalVariableCollectionsAsync();
const vars = await figma.variables.getLocalVariablesAsync();
const byId = new Map(vars.map(v => [v.id, v]));
const primitive = collections.find(c => c.name === "Primitives");
const semantic = collections.find(c => c.name === "Semantic");
const localColors = vars.filter(v => v.resolvedType === "COLOR");
data.variables.collections = collections.map(c => c.name);
for (const v of vars) {
  if (primitive && v.variableCollectionId === primitive.id) {
    if (v.resolvedType === "FLOAT") data.variables.floats.push(v.name);
    if (v.resolvedType === "COLOR" && v.scopes.length) data.variables.visiblePrimitives++;
  }
}
if (primitive) {
  const hues = new Map();
  for (const v of localColors.filter(v => v.variableCollectionId === primitive.id)) {
    const match = /^([^/]+)\/(50|[1-9]00|950)$/.exec(v.name);
    if (match) {
      if (!hues.has(match[1])) hues.set(match[1], new Set());
      hues.get(match[1]).add(+match[2]);
    }
  }
  const steps = [50,100,200,300,400,500,600,700,800,900,950];
  for (const hue of new Set(["neutral","red","green","amber","blue",...hues.keys()])) {
    if (steps.some(step => !hues.get(hue)?.has(step))) finding("notes","Неполная цветовая шкала",hue);
  }
  if (!localColors.some(v => v.variableCollectionId === primitive.id && v.name.startsWith("alpha/")))
    finding("notes","Отсутствуют прозрачные примитивы","alpha/*");
}
const roleMap = new Map();
for (const role of localColors.filter(v => semantic && v.variableCollectionId === semantic.id)) {
  data.variables.roles.push(role.name);
  roleMap.set(role.name, role);
  if (semantic.modes.some(m => {
    const alias = role.valuesByMode[m.modeId];
    return alias?.type !== "VARIABLE_ALIAS" || !primitive || byId.get(alias.id)?.variableCollectionId !== primitive.id;
  })) data.variables.rawSemantic++;
  if (role.codeSyntax?.WEB !== "var(--" + role.name.replaceAll("/", "-") + ")")
    finding("notes", "Проверьте Web code syntax", role.name);
  if (!role.scopes.length) finding("notes", "У роли нет области применения", role.name);
}
function rgb(name, mode) {
  const alias = roleMap.get(name)?.valuesByMode[mode];
  return alias && byId.get(alias.id)?.valuesByMode[primitive?.defaultModeId];
}
function luminance(color) {
  const linear = [color.r, color.g, color.b].map(v => v <= .04045 ? v / 12.92 : ((v + .055) / 1.055) ** 2.4);
  return .2126 * linear[0] + .7152 * linear[1] + .0722 * linear[2];
}
function contrast(fg, bg, target, mode) {
  const a = rgb(fg, mode.modeId), b = rgb(bg, mode.modeId);
  if (!a || !b) return;
  if ((b.a ?? 1) < 1) {
    finding("notes", "Рассчитайте контраст на фактической подложке", fg + " / " + bg);
    return;
  }
  const alpha = a.a ?? 1;
  const effective = Object.fromEntries(["r","g","b"].map(k => [k, alpha*a[k] + (1-alpha)*b[k]]));
  const light = luminance(effective), dark = luminance(b);
  const ratio = (Math.max(light,dark)+.05) / (Math.min(light,dark)+.05);
  if (ratio < target) {
    const color = v => [v.r, v.g, v.b, v.a ?? 1];
    data.contrast.push({mode:mode.name, fg, bg, colors:[color(a),color(b)], ratio, target});
  }
}
for (const mode of semantic?.modes || []) {
  for (const name of roleMap.keys()) {
    if (name.endsWith("-foreground")) {
      const surface = name.slice(0, -11);
      for (const state of ["","-hover","-active"]) contrast(name, surface + state, 4.5, mode);
    }
  }
  for (const bg of ["background","card","muted"]) {
    for (const fg of ["foreground","muted-foreground"]) contrast(fg,bg,4.5,mode);
    for (const fg of ["input","border-strong","ring"]) contrast(fg,bg,3,mode);
  }
  for (const status of ["success","warning","info","destructive"]) {
    contrast(status,"card",4.5,mode);
    contrast(status,status+"-muted",4.5,mode);
  }
}
const textStyles = await figma.getLocalTextStylesAsync();
data.styles.text = textStyles.map(s => s.name);
for (const style of textStyles.filter(s => s.name.startsWith("text-"))) {
  if (style.lineHeight?.unit !== "PIXELS" || !style.description?.includes("Tailwind"))
    finding("notes", "Проверьте интерлиньяж и описание текстового стиля", style.name);
}
const effects = await figma.getLocalEffectStylesAsync();
data.styles.effects = effects.map(s => s.name);
const focus = effects.find(s => s.name === "focus/ring");
if (focus) {
  const layers = focus.effects.filter(e => e.type === "DROP_SHADOW" && e.visible !== false);
  for (const [spread, name] of [[2,"card"],[4,"ring"]]) {
    if (!layers.some(e => e.radius === 0 && e.spread === spread && e.offset.x === 0 && e.offset.y === 0 &&
        byId.get(e.boundVariables?.color?.id)?.name === name))
      finding("errors","Кольцо фокуса не соответствует стилю 2 + 2 px", name);
  }
}

const shapes = new Set(["VECTOR","ELLIPSE","RECTANGLE","LINE","POLYGON","STAR","BOOLEAN_OPERATION"]);
const unnamed = /^(Frame|Group|Rectangle|Ellipse|Vector|Text|Line|Component|Instance|Polygon|Star)(?: \d+)?$/;
function visit(node, group, path, canvas = false, icon = false, instance = false) {
  const children = node.children || [];
  const glyph = children.length > 0 && children.every(c => shapes.has(c.type));
  canvas ||= /^(?:холст|canvas)\s*:/i.test(node.name);
  icon ||= /^(Icon|Palette glyph)\//.test(node.name);
  const place = path + " › " + node.name;
  const mark = key => count(group, key, place.slice(0, 190));
  if (unnamed.test(node.name) && !icon && !(shapes.has(node.type) && glyph)) mark("defaultNames");
  if (node.visible === false && !instance) mark("hidden");
  if (node.type !== "SECTION" && node.type !== "COMPONENT_SET") {
    for (const [key, suffix] of [["fills","Fill"],["strokes","Stroke"]]) {
      if (!Array.isArray(node[key])) continue;
      for (const p of node[key]) {
        if (p.type !== "SOLID" || p.visible === false) continue;
        const id = p.boundVariables?.color?.id;
        if (!id) mark("hex"+suffix);
        else if (!byId.has(id)) mark("external"+suffix);
        else if (byId.get(id).variableCollectionId !== semantic?.id) mark("primitive"+suffix);
      }
    }
  }
  if (node.type === "TEXT") {
    const missing = node.textStyleId === figma.mixed ?
      node.getStyledTextSegments(["textStyleId"]).some(s => !s.textStyleId) : !node.textStyleId;
    if (missing) mark(canvas ? "unstyledCanvasText" : "unstyledText");
  }
  if (node.effects?.length && !node.effectStyleId) mark("effectNoStyle");
  if (["FRAME","COMPONENT"].includes(node.type)) {
    const divider = !children.length && (node.width <= 2 || node.height <= 2 || /divider|разделитель/i.test(node.name));
    if (node.layoutMode === "NONE" && !divider && !canvas && !glyph) mark("nonAL");
    if (node.layoutMode !== "NONE" && ["paddingLeft","paddingRight","paddingTop","paddingBottom","itemSpacing"]
        .some(key => node[key] > 0 && !node.boundVariables?.[key])) mark("unboundSpace");
  }
  if (typeof node.cornerRadius === "number" && node.cornerRadius > 0 && !node.boundVariables?.topLeftRadius && !icon)
    mark("unboundRadius");
  if (node.type === "COMPONENT_SET") {
    const axes = {}, properties = {};
    for (const [name, def] of Object.entries(node.componentPropertyDefinitions)) {
      const prop = name.split("#")[0];
      properties[prop] = def.type;
      if (def.type === "VARIANT") axes[prop] = def.variantOptions;
    }
    data.sets.push({name: node.name, axes, described: !!node.description?.trim()});
    if (node.name === "Button") {
      const combos = new Set(children.map(c => {
        const v = c.variantProperties || {};
        return [v.variant,v.size,v.state].join("/");
      }));
      const looks = ["default","secondary","outline","ghost","destructive","destructive-outline","link"];
      const sizes = ["sm","md","lg","icon"], states = ["default","hover","pressed","focus","disabled","loading"];
      if (children.length !== 168 || looks.some(v => sizes.some(s => states.some(t => !combos.has([v,s,t].join("/"))))))
        finding("errors","Неполная матрица Button 7 × 4 × 6",place);
    }
    if ((node.name === "Field" && properties.control !== "INSTANCE_SWAP") ||
        (node.name === "Dialog" && properties.content !== "INSTANCE_SWAP"))
      finding("errors","У компонента отсутствует сменная часть", place);
  }
  if (node.type === "COMPONENT" && !node.description?.trim() && !icon && !node.variantProperties)
    finding("notes", "У компонента нет описания", place);
  for (const child of children) visit(child, group, place, canvas, icon || glyph, instance || node.type === "INSTANCE");
}
const otherOwned = selection.screens ? [] : pages.filter(p => /^(📄 Обложка|🎨 Направления|🗄 Архив)/.test(p.name));
for (const page of [...new Set([...screens, components, tokens, ...otherOwned].filter(Boolean))]) {
  await page.loadAsync();
  for (const top of page.children) {
    if (top.type !== "SECTION") finding("notes", "Слой вне раздела", page.name + " › " + top.name);
    if (page === tokens || otherOwned.includes(page)) continue;
    for (const item of top.type === "SECTION" ? top.children : [top]) {
      if (screens.includes(page)) {
        if (["FRAME","INSTANCE","COMPONENT"].includes(item.type)) data.screenFrames++;
        visit(item, data.screen, page.name);
      } else {
        const group = {issues:{}, examples:{}};
        visit(item, group, page.name);
        if (Object.keys(group.issues).length) data.componentNotes.push({name:item.name, issues:group.issues});
      }
    }
  }
}
const serialized = JSON.stringify(data);
// Leave room for UTF-8, escaping, and the tool response envelope.
if (serialized.length <= 11000 && selection.part === 1) return serialized;
const parts = serialized.match(/[\s\S]{1,5500}/gu);
const total = parts.length;
if (selection.part > total) throw new Error("У результата только " + total + " частей");
let fingerprint = 2166136261;
for (let i = 0; i < serialized.length; i++) fingerprint = Math.imul(fingerprint ^ serialized.charCodeAt(i), 16777619);
return JSON.stringify({part:selection.part, total, fingerprint:fingerprint >>> 0,
                       payload:parts[selection.part - 1]});
