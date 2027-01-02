// Only approved, self-contained, unbranded GLB assets may be configured here.
// No season roster: keys are normalized team names, not drivers.
export const CAR_CONFIG = Object.freeze({
  modelPath: null,
  paintMaterialNames: [],
  modelRotationY: 0,
  teams: Object.freeze({}),
  neutralColour: "#aab5c4",
  // Presentation fallback only; session-provided colour takes precedence.
  colours: Object.freeze({
    "mclaren":"#ff8000","mclaren f1 team":"#ff8000",
    "ferrari":"#e80020","scuderia ferrari":"#e80020",
    "mercedes":"#00d2be","mercedes-amg petronas f1 team":"#00d2be",
    "red bull racing":"#3b50a0","oracle red bull racing":"#3b50a0",
    "williams":"#3e7bfa","williams racing":"#3e7bfa",
    "aston martin":"#229971","alpine":"#0093cc",
    "haas":"#b6bdc7","racing bulls":"#6c98ff",
    "sauber":"#54c825","audi":"#c8c9ce","cadillac":"#c1a267"
  })
});
export const teamKey = name => typeof name==="string" ? name.trim().toLowerCase().replace(/\s+/g," ") : "";
const colour = value => typeof value==="string" && /^#?[0-9a-f]{6}$/i.test(value.trim()) ? "#"+value.trim().replace(/^#/,"").toLowerCase() : null;
export function approvedModelPath(path) {
  return typeof path==="string" && /^\/assets\/models\/[a-zA-Z0-9][a-zA-Z0-9_.-]*\.glb$/.test(path) ? path : null;
}
export function resolveCar(identity={}, config=CAR_CONFIG) {
  const rawKey=teamKey(identity.team), key=["unknown","unknown team","no team","none"].includes(rawKey)?"":rawKey, override=Object.hasOwn(config.teams,key)?config.teams[key]:null;
  const supplied=colour(identity.teamColour), fallback=key && Object.hasOwn(config.colours,key)?colour(config.colours[key]):null;
  return {path:approvedModelPath(override?.modelPath??config.modelPath),
    paintMaterialNames:override?.paintMaterialNames??config.paintMaterialNames,
    rotationY:override?.modelRotationY??config.modelRotationY,
    colour:supplied||fallback||config.neutralColour,
    colourSource:supplied?"session":fallback?"palette":"neutral",
    team:key ? identity.team.trim() : "", driver:identity.driver?.trim?.()||""};
}
