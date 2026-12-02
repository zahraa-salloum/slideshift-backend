"""Source-grounded Cartesian diagrams for the illustrated video renderer."""
from __future__ import annotations

from bisect import bisect_right
import re
import unicodedata

from .checks.narration import spoken

TITLES = {
    "planes": "Intersecting coordinate planes",
    "point": "Locate the point",
    "position": "Position vector",
    "components": "Vector components",
    "differential length": "Differential length",
    "differential area": "Differential areas",
    "differential volume": "Differential volume",
}
_MAGNITUDE = r"\d{1,5}(?:\.\d{1,4})?"
_NUMBER = rf"[+-]?{_MAGNITUDE}"
_POINT = re.compile(rf"\bP\s*\(\s*({_NUMBER})\s*,\s*({_NUMBER})\s*,\s*({_NUMBER})\s*\)", re.I)
_DIGITS = ("zero", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten")
_COEFFICIENT = rf"(?P<sign>[+\-]\s*|(?:minus|negative|plus)\s+)?(?P<value>{_MAGNITUDE}|{'|'.join(_DIGITS)})"
_COMPONENT = re.compile(
    rf"(?<![\w.]){_COEFFICIENT}\s*(?:times\s+)?"
    r"(?:a\s*(?:_|sub\s+)?\s*|units?\s+(?:along|in)\s+(?:the\s+)?)(?P<axis>[xyz])\b",
    re.I,
)
_BASIS = re.compile(r"\ba\s*(?:_|sub\s+)?\s*([xyz])\b", re.I)
_UNIT_VECTORS = re.compile(r"\bunit vectors?\b", re.I)
_RESULTANT = re.compile(r"\b(?:resultant|position vector|(?:connect|join|draw)\b[^.!?]{0,30}\borigin)\b", re.I)
_PLANE = re.compile(r"planes? intersection|(?:mutually )?perpendicular (?:planes|surfaces)|intersecting planes", re.I)


def _text(text: str) -> str:
    return unicodedata.normalize("NFKC", spoken(text)).replace("−", "-").replace("→", " ")


def _numbers(values) -> list[float]:
    return [float(value) for value in values]


def infer(narration: str, source: str) -> dict:
    """Reserve native diagrams for a described concept with matching source evidence."""
    say, evidence = map(_text, (narration, source))
    if re.search(r"\b(?:spherical|cylindrical)\b", say, re.I):
        return {}
    low, book = say.lower(), evidence.lower()
    for concept, term in (("differential volume", "volume"), ("differential area", "area"),
                          ("differential length", "length")):
        if concept in low and concept in book:
            axes = [axis for axis in "xyz" if ("d" + axis) in book]
            if term in {"area", "volume"} and len(axes) != 3:
                return {}
            return {"kind": "math", "scene": concept, "axes": axes}
    if _PLANE.search(say) and _PLANE.search(evidence):
        return {"kind": "math", "scene": "planes"}
    if re.search(r"\b(?:unit vectors?|components?|position vector)\b", low) and ("vector" in book or "a_x" in book):
        terms = list(_COMPONENT.finditer(say))
        printed = [_numbers(match) for match in _POINT.findall(evidence)]
        for window in zip(terms, terms[1:], terms[2:]):
            components = {term["axis"].lower(): _coefficient(term) for term in window}
            if len(components) == 3:
                point = [components[axis] for axis in "xyz"]
                if point in printed:
                    return {"kind": "math", "scene": "components", "point": point}
    point = _POINT.search(say)
    if point and ("point" in book or "vector" in book) and re.search(r"\b(?:point|vector|coordinates?)\b", low):
        coords = _numbers(point.groups())
        if coords in [_numbers(group) for group in _POINT.findall(evidence)]:
            direction = "position" if "vector" in low or "origin" in low else "point"
            return {"kind": "math", "scene": direction, "point": coords}
    return {}


def _coefficient(term: re.Match) -> float:
    value = term["value"].lower()
    number = float(_DIGITS.index(value)) if value in _DIGITS else float(value)
    return -number if (term["sign"] or "").strip().lower() in {"-", "minus", "negative"} else number


def component_cues(scene: dict, media: dict) -> dict:
    """Locate signed terms on the audio clock, without interpolating word starts from captions."""
    duration = float(media["voice"])
    captions = [(cue["text"], cue["at"], cue["end"]) for cue in media.get("cues", []) if not cue.get("ai")]
    word_source = "estimated word timings" if media.get("estimated_timing") else "word timings"
    for source, chunks in ((word_source, media.get("words", [])), ("caption timing", captions)):
        text = ""
        offsets = []
        for chunk, _, _ in chunks:
            offsets.append(len(text))
            text += _text(chunk) + " "
        phases = []
        first_term = 0
        after = 0
        for axis, value in zip("xyz", scene["point"]):
            term = next((match for match in _COMPONENT.finditer(text, after)
                         if match["axis"].lower() == axis and _coefficient(match) == value), None)
            if term is None:
                break
            if not phases:
                first_term = term.start()
            word = bisect_right(offsets, term.start("value")) - 1
            phases.append(min(duration, float(chunks[word][1])))
            after = term.end()
        if len(phases) == 3:
            last = bisect_right(offsets, after - 1) - 1
            resultant = _RESULTANT.search(text, after)
            if resultant:
                last = bisect_right(offsets, resultant.start()) - 1
                finish = chunks[last][1]
            else:
                finish = chunks[last][2]
            result = {"source": source, "components": phases,
                      "resultant": max(phases[-1], min(duration, float(finish)))}
            intro = _UNIT_VECTORS.search(text, 0, first_term)
            if intro:
                basis = {}
                for name in _BASIS.finditer(text, intro.end(), first_term):
                    at = chunks[bisect_right(offsets, name.start()) - 1][1]
                    basis.setdefault(name[1].lower(), min(duration, float(at)))
                if basis:
                    result["basis"] = basis
            return result
    return {"source": "end of speech", "components": [duration] * 3, "resultant": duration}


def spoken_geometry_steps(scene: dict, media: dict) -> list[float]:
    """Find exact word starts for the construction's named parts, in display order."""
    if media.get("estimated_timing"):
        return []
    words = []
    for word, at, _ in media.get("words", []):
        words.extend((token, float(at)) for token in re.findall(r"[a-z]+", _text(word).lower()))
    if scene["scene"] == "planes":
        names = ("xy", "xz", "yz")
    elif scene["scene"].startswith("differential"):
        names = ("dx", "dy", "dz")
    else:
        names = ("x", "y", "z")
    starts = []
    cursor = 0
    for name in names:
        while cursor < len(words):
            word, at = words[cursor]
            cursor += 1
            joined = word + words[cursor][0] if cursor < len(words) else word
            if word != name and joined != name:
                continue
            if word != name:
                cursor += 1
            if starts and at <= starts[-1]:
                return []
            starts.append(at)
            break
    length = float(media.get("voice") or media.get("length") or 1)
    return starts if len(starts) == 3 and 0 <= starts[0] <= starts[-1] <= length else []


def timing(scene: dict, media: dict) -> list[float]:
    """Use spoken axis names when present, with ordered reveals inside the actual clip duration."""
    length = float(media.get("voice") or media.get("length") or 1)
    differential = scene["scene"].startswith("differential")
    minimum_gap = min(.8, length * .1)
    if spoken := spoken_geometry_steps(scene, media):
        return [*spoken, min(length, max(length * .85, spoken[-1] + minimum_gap))]
    words = [(re.sub(r"[^a-z]", "", word.lower()), float(at))
             for word, at, _ in media.get("words", [])]
    starts = []
    for index, axis in enumerate("xyz"):
        target = ("d" if differential else "") + axis
        floor = starts[-1] + minimum_gap if starts else .10 * length
        ceiling = length * (.45 + index * .14)
        fallback = length * (.16 + index * .19)
        cue = next((at for word, at in words if word == target and floor <= at <= ceiling), fallback)
        starts.append(min(ceiling, max(floor, cue)))
    return [*starts, max(length * .85, starts[-1] + minimum_gap)]


JS = r"""
function SS_GEOMETRY(p, scene, D, box) {
  const [bx, by, bw, bh] = box, g = G(p);
  const phases = scene.phases || [D * .16, D * .35, D * .54, D * .85];
  const build = scene.scene === 'components';
  const colors = [COL.task, COL.whole, build ? COL.dim : COL.chalk];
  const withinSpeech = (at, seconds) => scene.component_cues ? Math.min(seconds, Math.max(0, D-at)) : seconds;
  const base = [bx + bw * .51, by + bh * .52];
  const extent = Math.max(1, ...(scene.point || []).map(Math.abs));
  const u = Math.min(bw * .268, bh * .25) / extent;
  // Give the source vector a clearer projection if the regular camera looks almost along it.
  const headOn = scene.point && Math.hypot(.97*scene.point[0] - .8*scene.point[1],
    .39*scene.point[0] + .46*scene.point[1] - 1.18*scene.point[2]) < extent * .48;
  const horizontal = headOn && build ? [1.4, -.65] : [.97, headOn ? -.56 : -.8];
  const vertical = headOn ? [.32, .36, -1.5] : [.39, .46, -1.18];
  const xScale = u * 1.32;
  const project = ([x,y,z]) => [base[0] + xScale * (horizontal[0]*x + horizontal[1]*y),
                               base[1] + u * (vertical[0]*x + vertical[1]*y + vertical[2]*z)];
  const line = (a, b, stroke, width, at) => {
    const edge = path(g, `M${a.join(',')}L${b.join(',')}`,
                      {fill:'none', stroke, 'stroke-width':width, 'stroke-linecap':'round'}, {d:0});
    draw(edge, at, withinSpeech(at, Math.min(.52, D * .10)));
    return edge;
  };
  const arrow = (a, b, stroke, at, width = 5) => {
    if (Math.hypot(b[0]-a[0],b[1]-a[1]) < 4) return;
    line(a,b,stroke,width,at);
    const angle = Math.atan2(b[1]-a[1],b[0]-a[0]), size = 17;
    const wing = (sign) => [b[0]-size*Math.cos(angle+sign*.46), b[1]-size*Math.sin(angle+sign*.46)];
    const tip = path(g,`M${wing(-1).join(',')}L${b.join(',')}L${wing(1).join(',')}`,
                     {fill:'none',stroke,'stroke-width':width,'stroke-linejoin':'round','stroke-linecap':'round'},{o:0});
    const tipAt = at + withinSpeech(at, Math.min(.36, D*.07));
    show(tip, tipAt, withinSpeech(tipAt, .18));
  };
  const label = (words, x, y, at, size = 34, fill = COL.chalk, parent = g) => {
    const t = T(parent, words, {x,y,size,fill,weight:700,anchor:'middle',o:0});
    const basis = words.match(/^(.*a)_([xyz])$/);
    if (basis) {
      t.textContent = basis[1];
      mk('tspan', {'baseline-shift':'sub', 'font-size':size * .7}, t).textContent = basis[2];
    }
    show(t, at, withinSpeech(at, .23));
  };
  const point = (a, at) => {
    const spot = G(g,{o:0});
    mk('circle',{cx:a[0],cy:a[1],r:8,fill:COL.task},spot);
    show(spot, at, withinSpeech(at, .22));
  };
  const face = (points, color, at) => {
    const patch = G(g,{o:0});
    mk('polygon',{points:points.map(v=>v.join(',')).join(' '),fill:color,'fill-opacity':.22,
                  stroke:color,'stroke-width':3,'stroke-linejoin':'round'},patch);
    show(patch,at,.45);
  };

  if (scene.point || scene.scene === 'planes') {
    const origin = project([0,0,0]);
    const ends = [[extent*1.17,0,0],[0,extent*1.17,0],[0,0,extent*1.17]].map(project);
    if (scene.point) scene.point.forEach((value, index) => {
      if (value < 0) line(origin, ends[index].map((coord,k)=>2*origin[k]-coord),COL.faint,3,.16);
    });
    const offsets = [[28,16],[-26,20],[0,-20]];
    ['x','y','z'].forEach((axis,index)=>{
      arrow(origin,ends[index],COL.dim,.12 + index*.11,3.5);
      label(axis,ends[index][0]+offsets[index][0],ends[index][1]+offsets[index][1],.5);
    });
    if (scene.scene === 'planes') {
      const distant = (a,b) => ends[a].map((value,i)=> value + ends[b][i] - origin[i]);
      [[0,1],[0,2],[1,2]].forEach(([a,b],i)=>{
        // Shrink the displayed planes to leave space around their axis labels.
        const inset = (xy) => xy.map((v,k)=>origin[k] + .72*(v-origin[k]));
        const corner = inset(distant(a,b));
        face([origin,ends[a],distant(a,b),ends[b]].map(inset),colors[i],phases[i]);
        const [lx,ly] = [[0,29],[34,-12],[-34,-12]][i];
        label('xyz'[a] + 'xyz'[b], corner[0]+lx, corner[1]+ly, phases[i]+.12, 29, colors[i]);
      });
      point(origin,phases[3]);
      return;
    }
    const steps = scene.component_cues ? [...scene.component_cues.components, scene.component_cues.resultant] : phases;
    const equation = build ? G(g) : null;
    const basis = scene.component_cues?.basis || {};
    if (build && Object.keys(basis).length) {
      const intro = bx + bw*.8;
      label('Unit vectors',intro,by+bh*.16,Math.min(...Object.values(basis)),31);
      for (const [index, axis] of [...'xyz'].entries()) {
        if (basis[axis] != null) label('a_' + axis,intro+(index-1)*66,by+bh*.23,basis[axis],30,colors[index]);
      }
    }
    const termSize = Math.min(37, 220 / Math.max(...scene.point.map(n => String(n).length + 4)));
    if (equation) {
      equation.setAttribute('data-lines', '');
      label('r =',bx+bw*.25,by+bh*.93,steps[3],termSize,COL.chalk,equation);
    }
    let prev = origin;
    const coord = [0,0,0];
    scene.point.forEach((value, index)=>{
      coord[index] = value;
      const next = project(coord);
      arrow(prev,next,colors[index],steps[index],5);
      const basis = 'a_' + 'xyz'[index];
      if (build) {
        const prefix = index === 0 ? (value < 0 ? '−' : '') : (value < 0 ? '− ' : '+ ');
        const offsets = [[22,-38],[14,44],[120,12]];
        const [ox,oy] = offsets[index];
        if (value !== 0) {
          const [x,y] = [(prev[0]+next[0])/2, (prev[1]+next[1])/2];
          if (index === 2) line([x+9,y],[x+82,y],colors[index],2,steps[index]);
          label(`${value < 0 ? '−' : ''}${Math.abs(value)} ${basis}`,
                x+ox,y+oy,steps[index],Math.min(30,termSize),colors[index]);
        }
        label(`${prefix}${Math.abs(value)} ${basis}`,bx+bw*(.37+index*.17),by+bh*.93,
              steps[index],termSize,colors[index],equation);
      } else {
        label(`${'xyz'[index]} = ${value}`,bx+bw*(.24+index*.26),by+bh*.87,steps[index],32,colors[index]);
      }
      prev = next;
    });
    if (scene.scene !== 'point') arrow(origin,prev,build ? COL.chalk : COL.task,steps[3],build ? 8 : 7);
    point(prev,steps[3]);
    if (build) label('P',prev[0]+33,prev[1]-16,steps[3],29,COL.task);
    label(`P(${scene.point.join(', ')})`,bx+bw*.51,by+bh*(build ? 1.05 : .98),steps[3],34,COL.task);
    return;
  }

  if (scene.scene === 'differential length') {
    if (scene.axes?.length === 3) {
      // Show the signed-coordinate increments as three perpendicular steps, on the same projection.
      const points = [[-.9,.75,-.3],[.8,.75,-.3],[.8,-.9,-.3],[.8,-.9,.85]].map(project);
      point(points[0],0);
      label('P',points[0][0]-31,points[0][1]+10,0);
      ['dx','dy','dz'].forEach((name, i) => {
        const from = points[i], to = points[i+1];
        const [ox,oy] = [[-8,38],[10,38],[39,6]][i];
        arrow(from,to,colors[i],phases[i]);
        label(name,(from[0]+to[0])/2+ox,(from[1]+to[1])/2+oy,phases[i],31,colors[i]);
      });
      arrow(points[0],points[3],COL.task,phases[3],7);
      point(points[3],phases[3]);
      label('P*',points[3][0]+34,points[3][1]-17,phases[3]);
    } else {
      const start = [bx+bw*.22,by+bh*.69], end = [bx+bw*.77,by+bh*.34];
      point(start,phases[0]); label('P',start[0]-17,start[1]+52,phases[0],38);
      arrow(start,end,COL.task,phases[1],7);
      point(end,phases[2]); label('P*',end[0]+21,end[1]-22,phases[2],38);
    }
    return;
  }

  const origin = project([-.7,-.55,-.22]);
  const X = project([.96,-.55,-.22]), Y = project([-.7,.99,-.22]), Z = project([-.7,-.55,.98]);
  const add = (...v) => [0,1].map(k=>v.reduce((total,a)=>total+a[k],0)-(v.length-1)*origin[k]);
  const XY=add(X,Y), XZ=add(X,Z), YZ=add(Y,Z), XYZ=add(X,Y,Z);
  const sides = [[origin,X,XY,Y], [origin,X,XZ,Z], [origin,Y,YZ,Z]];
  if (scene.scene === 'differential area') {
    const normals = [Z,Y,X];
    sides.forEach((side,index)=>{
      face(side,colors[index],phases[index]);
      const center = [0,1].map(k=>side.reduce((sum,v)=>sum+v[k],0)/side.length);
      const tip = center.map((v,k)=>v+(normals[index][k]-origin[k])*.41);
      arrow(center,tip,colors[index],phases[index]+.18,4);
      const [ox,oy] = [[0,-60],[-88,17],[88,17]][index];
      label('zyx'[index],tip[0]+ox,tip[1]+oy,phases[index]+.3,25,colors[index]);
    });
    ['dx dy','dx dz','dy dz'].forEach((tag,index)=>label(tag,bx+bw*(.22+index*.28),by+bh*.91,phases[index],31,colors[index]));
    return;
  }
  [X,Y,Z].forEach((end,index)=>arrow(origin,end,colors[index],phases[index],5.5));
  ['dx','dy','dz'].forEach((tag,index)=>label(tag,bx+bw*(.23+index*.27),by+bh*.87,phases[index],34,colors[index]));
  [[Z,XZ,XYZ,YZ],[X,XY,XYZ,XZ],[Y,XY,XYZ,YZ]].forEach((side,index)=>{
    face(side,colors[index],Math.max(phases[2] + .12,phases[3] - .35));
  });
  label('dV = dx dy dz',bx+bw*.51,by+bh*.99,phases[3],37,COL.task);
}
"""