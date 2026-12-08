// Seul le SVG statique du projet, jamais un fichier d'agent, est accepté.
// Reconstruction dans le namespace SVG : aucun HTML, script, style inline ou URL externe.
const NS='http://www.w3.org/2000/svg';
const tags=new Set('svg defs g circle ellipse rect line path polygon polyline linearGradient radialGradient stop filter feGaussianBlur feMerge feMergeNode text title'.split(' '));
const attrs=new Set('viewBox width height x y x1 y1 x2 y2 cx cy r rx ry fx fy fr d points transform fill fill-opacity fill-rule stroke stroke-width stroke-opacity stroke-linecap stroke-linejoin stroke-dasharray stroke-dashoffset stroke-miterlimit opacity filter id class offset stop-color stop-opacity gradientUnits gradientTransform spreadMethod filterUnits primitiveUnits stdDeviation in in2 result font-family font-size font-weight font-style text-anchor dominant-baseline letter-spacing alignment-baseline data-pole data-variant data-i data-agent'.split(' '));
export function safeAttribute(name:string,value:string){
  if(!attrs.has(name)||/[\x00-\x08\x0b-\x1f]/.test(value))return false;
  if(/url\s*\(/i.test(value))return ['fill','stroke','filter'].includes(name)&&/^url\(#[A-Za-z0-9_-]+\)$/.test(value);
  return !/javascript:|data:|https?:|@import/i.test(value);
}
export function buildArtwork(source:string):SVGSVGElement{
  const doc=new DOMParser().parseFromString(source,'image/svg+xml'),root=doc.documentElement;
  if(doc.doctype||root.localName!=='svg'||root.namespaceURI!==NS||doc.querySelector('parsererror')||root.getAttribute('viewBox')!=='0 0 1000 620')throw Error('Illustration SVG invalide.');
  if(root.querySelectorAll('*').length>100000)throw Error('Illustration trop complexe.');
  function copy(el:Element):Element{
    if(el.namespaceURI!==NS||!tags.has(el.localName))throw Error('Élément SVG interdit.');
    const n=document.createElementNS(NS,el.localName);
    for(const a of Array.from(el.attributes))if(!a.namespaceURI&&safeAttribute(a.name,a.value))n.setAttribute(a.name,a.value);
    for(const child of Array.from(el.childNodes)){if(child.nodeType===1)n.append(copy(child as Element));else if(child.nodeType===3)n.append(document.createTextNode(child.textContent??''));}
    return n;
  }
  const svg=copy(root) as SVGSVGElement;svg.setAttribute('aria-hidden','true');svg.classList.add('hq-city-artwork');return svg;
}
