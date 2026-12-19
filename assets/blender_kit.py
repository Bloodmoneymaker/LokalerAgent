# Baukasten für den lokalen Agenten. Läuft INNERHALB von Blender (wird von lokaler_agent/blender.py geschickt).
# Einstieg: RUN(werkzeug, argumente) -> dict. Fehler für das Modell: raise Hinweis("...")
import bpy, bmesh, math, random, difflib, json
from mathutils import Vector as V, Matrix, Euler, noise
from mathutils.kdtree import KDTree
from mathutils.bvhtree import BVHTree

PRE = "Agent_"          # Sammlungen und Materialien des Agenten


class Hinweis(Exception):
    pass


# ------------------------------------------------------------------ Qualität
# n = Ecken runder Formen, ico = Feinheit von Kugeln, kette = Zwischenpunkte je Rohr-Abschnitt, fase = Stufen runder Kanten
STUFEN = {"lowpoly": dict(glatt=False, n=0, ico=2, kette=1, haut=1500, kreatur=2600, vox=85, glaetten=4, fase=0),
          "mittel": dict(glatt=True, n=20, ico=3, kette=3, haut=5000, kreatur=8000, vox=110, glaetten=7, fase=1),
          "hoch": dict(glatt=True, n=36, ico=4, kette=5, haut=12000, kreatur=18000, vox=150, glaetten=12, fase=2)}
Q = dict(STUFEN["hoch"])


def qualitaet(x):
    """Stellt die Stufe ein; Standard ist hoch (glatt, runde Kanten)"""
    n = norm(x or "hoch")
    s = "lowpoly" if "low" in n or "niedrig" in n or "eckig" in n else "mittel" if "mittel" in n or "medium" in n else "hoch"
    Q.clear()
    Q.update(STUFEN[s])
    return s


def rn(n):
    return Q["n"] or n


# ------------------------------------------------------------------ Eingaben tolerant lesen
FARBEN = {
    "weiss": "#f2f2ee", "schwarz": "#141416", "grau": "#808084", "hellgrau": "#b8b8bc", "dunkelgrau": "#3c3c40",
    "rot": "#d02020", "dunkelrot": "#7a1014", "orange": "#f07a18", "gelb": "#f5c81e", "gold": "#e0a828",
    "gruen": "#3f9a3a", "dunkelgruen": "#1f5a2a", "hellgruen": "#8ccf52", "oliv": "#6b7030", "tuerkis": "#1fa39a",
    "petrol": "#1b6070", "blau": "#2560c8", "dunkelblau": "#1a2c66", "hellblau": "#78bdf0", "lila": "#7a3cb4",
    "violett": "#7a3cb4", "pink": "#ee5fa5", "rosa": "#f5a8c0", "braun": "#7a4a26", "dunkelbraun": "#46281a",
    "hellbraun": "#b07c48", "beige": "#d9c49a", "sand": "#d8bd84", "holz": "#95602f", "silber": "#c4c8cc",
    "stein": "#77736e", "gras": "#5a9a3c", "haut": "#e8b48c", "knochen": "#e6d8b8", "creme": "#f3e6c4",
    "white": "#f2f2ee", "black": "#141416", "gray": "#808084", "grey": "#808084", "red": "#d02020",
    "yellow": "#f5c81e", "green": "#3f9a3a", "blue": "#2560c8", "purple": "#7a3cb4", "brown": "#7a4a26",
    "silver": "#c4c8cc", "metall": "#a8acb2", "eisen": "#6c7076", "glas": "#a8d4f0", "feuer": "#ff7a1a", "wasser": "#3f8fd0", "cyan": "#1fa39a", "magenta": "#d030a0", "wood": "#95602f", "stone": "#77736e",
}


def norm(s):
    s = str(s).strip().lower()
    for a, b in (("ä", "ae"), ("ö", "oe"), ("ü", "ue"), ("ß", "ss"), (" ", "_"), ("-", "_")):
        s = s.replace(a, b)
    return s


def farbe(x, ersatz="grau"):
    """Farbname, #hex oder [r,g,b] -> lineares RGB"""
    if x in (None, ""):
        x = ersatz
    if isinstance(x, (list, tuple)) and len(x) >= 3:
        c = [float(v) for v in x[:3]]
        if max(c) > 1:
            c = [v / 255 for v in c]
    else:
        n = norm(x)
        h = FARBEN.get(n) or FARBEN.get(n.replace("_", ""))
        roh = n.lstrip("#")
        if not h and len(roh) in (3, 6) and all(ch in "0123456789abcdef" for ch in roh):
            h = "#" + roh
        if not h:
            for k in sorted(FARBEN, key=len, reverse=True):   # „knallrot“, „dunkles_blau“ …
                if k in n:
                    h = FARBEN[k]
                    break
        if not h:
            raise Hinweis(f"Farbe „{x}“ unbekannt. Nimm #rrggbb oder: " + ", ".join(list(FARBEN)[:35]))
        h = h.lstrip("#")
        if len(h) == 3:
            h = "".join(ch * 2 for ch in h)
        c = [int(h[i:i + 2], 16) / 255 for i in (0, 2, 4)]
    return tuple(v / 12.92 if v <= .04045 else ((v + .055) / 1.055) ** 2.4 for v in c)


def zahl(x, ersatz):
    try:
        return float(str(x).replace(",", "."))
    except (TypeError, ValueError):
        return ersatz


def vek(x, ersatz, was="Wert"):
    if x in (None, "", []):
        return V(ersatz)
    if isinstance(x, (int, float)):
        return V((x, x, x))
    if isinstance(x, dict):
        x = [x.get(k, e) for k, e in zip("xyz", ersatz)]
    if isinstance(x, str):
        x = x.strip("[]() ").replace(";", ",").split(",")
    try:
        x = [float(v) for v in x]
    except (TypeError, ValueError):
        raise Hinweis(f"{was} muss [x, y, z] sein, z.B. [0, 0, 1].")
    if len(x) == 1:
        x = x * 3
    if len(x) == 2:
        x = x + [ersatz[2]]
    return V(x[:3])


def ja(x, ersatz=False):
    if x is None:
        return ersatz
    return norm(x) in ("true", "1", "ja", "yes", "wahr") if isinstance(x, str) else bool(x)


# ------------------------------------------------------------------ Material
OBERFL = {"matt": (.8, 0, 0), "glanz": (.25, 0, 0), "metall": (.3, 1, 0), "leuchtend": (.4, 0, 1.2), "glas": (.05, 0, 0),
          "holz": (.6, 0, 0), "stein": (.9, 0, 0), "panzerstahl": (.42, .75, 0)}


def maserung(m, b, rgb, art):
    """Holzmaserung bzw. gesprenkelter Stein (nur in Blender sichtbar; Exportformate kennen das nicht)"""
    nt = m.node_tree
    ko = nt.nodes.new('ShaderNodeTexCoord')
    ma = nt.nodes.new('ShaderNodeMapping')
    ma.inputs['Scale'].default_value = (1.6, 14, 14) if art == "holz" else (3.2, 3.2, 1.5) if art == "panzerstahl" else (5, 5, 5)
    no = nt.nodes.new('ShaderNodeTexNoise')
    no.inputs['Scale'].default_value = 1.5
    no.inputs['Detail'].default_value = 5
    ra = nt.nodes.new('ShaderNodeValToRGB')
    ra.color_ramp.elements[0].position, ra.color_ramp.elements[1].position = .35, .65
    ra.color_ramp.elements[0].color = (*[c * .5 for c in rgb], 1)
    ra.color_ramp.elements[1].color = (*[min(1, c * 1.2) for c in rgb], 1)
    nt.links.new(ko.outputs['Object'], ma.inputs['Vector'])
    nt.links.new(ma.outputs['Vector'], no.inputs['Vector'])
    nt.links.new(no.outputs[0], ra.inputs[0])
    nt.links.new(ra.outputs[0], b.inputs['Base Color'])
    if art == "panzerstahl":         # Ruß in den Tiefen, Lack, helle Abriebstellen
        no.inputs['Detail'].default_value = 9
        no.inputs['Roughness'].default_value = .68
        ra.color_ramp.elements[0].position, ra.color_ramp.elements[1].position = .34, .74
        ra.color_ramp.elements[0].color = (*[c * .22 for c in rgb], 1)
        ra.color_ramp.elements[1].color = (*[min(1, c * .5 + .33) for c in rgb], 1)
        for pos, f in ((.46, .85), (.63, 1.08)):
            e = ra.color_ramp.elements.new(pos)
            e.color = (*[min(1, c * f) for c in rgb], 1)
        rr = nt.nodes.new('ShaderNodeValToRGB')
        rr.color_ramp.elements[0].color, rr.color_ramp.elements[1].color = (.72, .72, .72, 1), (.26, .26, .26, 1)
        rr.color_ramp.elements[0].position, rr.color_ramp.elements[1].position = .38, .7
        nt.links.new(no.outputs[0], rr.inputs[0])
        nt.links.new(rr.outputs[0], b.inputs['Roughness'])


def hautmaterial(name, grund):
    """Haut mit weichen Farbverläufen aus den Punktfarben „Farbe“"""
    n = PRE + "haut_" + name
    m = bpy.data.materials.get(n) or bpy.data.materials.new(n)
    m.use_nodes = True
    m.diffuse_color = (*grund, 1)
    nt = m.node_tree
    b = next(x for x in nt.nodes if x.type == 'BSDF_PRINCIPLED')
    b.inputs['Roughness'].default_value = .55
    if not any(x.type == 'VERTEX_COLOR' for x in nt.nodes):
        c = nt.nodes.new('ShaderNodeVertexColor')
        c.layer_name = "Farbe"
        nt.links.new(c.outputs['Color'], b.inputs['Base Color'])
        ko = nt.nodes.new('ShaderNodeTexCoord')
        no = nt.nodes.new('ShaderNodeTexNoise')
        no.inputs['Scale'].default_value = 9
        bu = nt.nodes.new('ShaderNodeBump')
        bu.inputs['Strength'].default_value = .18
        bu.inputs['Distance'].default_value = .05
        nt.links.new(ko.outputs['Object'], no.inputs['Vector'])
        nt.links.new(no.outputs[0], bu.inputs['Height'])
        nt.links.new(bu.outputs['Normal'], b.inputs['Normal'])
    return m


def risse(p):
    """0–1: Stärke eines glühenden Risses an dieser Stelle (verzweigte Adern)"""
    q = p * 1.7 + V((noise.noise(p * 3.1), noise.noise(p * 3.1 + V((5, 0, 0))), noise.noise(p * 3.1 + V((0, 5, 0))))) * .35
    ader = (1 - stufe(0, .085, abs(noise.noise(q)))) ** 1.6
    return ader * stufe(-.12, .2, noise.noise(p * .9 + V((2, 7, 1))))


def bemalen(me, name, grund, farbe_an, glut=None):
    """Punktfarben setzen: farbe_an(Punkt, Normale) -> (r, g, b); glut = Farbe glühender Risse"""
    at = me.color_attributes.new("Farbe", 'FLOAT_COLOR', 'POINT')
    gl = me.color_attributes.new("Glut", 'FLOAT_COLOR', 'POINT') if glut else None
    for v in me.vertices:
        f = farbe_an(v.co, v.normal)
        if gl:
            g = risse(v.co)
            gl.data[v.index].color = (*[c * g for c in glut], 1)
            f = misch(f, tuple(c * .25 for c in glut), min(1, g * 1.3))
        at.data[v.index].color = (*f, 1)
    me.materials.clear()
    m = hautmaterial(name, grund)
    if glut and not any(x.type == 'VERTEX_COLOR' and x.layer_name == "Glut" for x in m.node_tree.nodes):
        b = next(x for x in m.node_tree.nodes if x.type == 'BSDF_PRINCIPLED')
        c = m.node_tree.nodes.new('ShaderNodeVertexColor')
        c.layer_name = "Glut"
        m.node_tree.links.new(c.outputs['Color'], b.inputs['Emission Color'])
        b.inputs['Emission Strength'].default_value = 3.2
    me.materials.append(m)
    for p in me.polygons:
        p.use_smooth = True
        p.material_index = 0


def stufe(a, b, x):
    t = max(0, min(1, (x - a) / (b - a)))
    return t * t * (3 - 2 * t)


def misch(a, b, t):
    return tuple(x + (y - x) * t for x, y in zip(a, b))


def material(rgb, art="matt", f=1.0):
    art = norm(art or "matt")
    art = next((k for k in OBERFL if k in art or art in k), "matt")
    rgb = tuple(min(1, max(0, c * f)) for c in rgb)
    name = PRE + art + "_" + "".join("%02x" % round(255 * c ** (1 / 2.2)) for c in rgb)
    m = bpy.data.materials.get(name)
    if m:
        return m
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    m.diffuse_color = (*rgb, 1)
    b = next(n for n in m.node_tree.nodes if n.type == 'BSDF_PRINCIPLED')
    rau, met, leucht = OBERFL[art]
    b.inputs['Base Color'].default_value = (*rgb, 1)
    b.inputs['Roughness'].default_value = rau
    b.inputs['Metallic'].default_value = met
    b.inputs['Emission Color'].default_value = (*rgb, 1)
    b.inputs['Emission Strength'].default_value = leucht
    if art == "glas":
        b.inputs['Alpha'].default_value = .4
    if art in ("holz", "stein", "panzerstahl"):
        maserung(m, b, rgb, art)
    return m


# ------------------------------------------------------------------ Netze
def verfeinern(pts, rad, k):
    """Weiche Kurve durch die Punkte (Catmull-Rom), k Schritte je Abschnitt"""
    if k < 2 or len(pts) < 3:
        return pts, rad
    P, r = [], []
    for i in range(len(pts) - 1):
        a, b = pts[i], pts[i + 1]
        v = pts[i - 1] if i else a * 2 - b
        n = pts[i + 2] if i + 2 < len(pts) else b * 2 - a
        for j in range(k):
            t = j / k
            P.append(((a * 3 - b * 3 + n - v) * t ** 3 + (v * 2 - a * 5 + b * 4 - n) * t ** 2 + (b - v) * t + a * 2) / 2)
            r.append(rad[i] + (rad[i + 1] - rad[i]) * t)
    return P + [pts[-1]], r + [rad[-1]]


def rohr(pts, rad, n=None, kette=None):
    """Schlauch entlang von Punkten mit Radius je Punkt; Radius ~0 am Ende = Spitze"""
    n = n or (20 if Q["n"] else 8)
    pts, rad = verfeinern([V(p) for p in pts], list(rad), Q["kette"] if kette is None else kette)
    v, f, q, alt = [], [], None, None
    for k, p in enumerate(pts):
        d = (pts[min(k + 1, len(pts) - 1)] - pts[max(k - 1, 0)])
        d = d.normalized() if d.length > 1e-6 else V((0, 0, 1))
        q = V((0, 0, 1)).rotation_difference(d) if q is None else alt.rotation_difference(d) @ q     # mitführen statt neu ausrichten: verdreht nicht
        alt = d
        r = max(rad[k], 1e-4)
        v += [p + q @ V((r * math.cos(2 * math.pi * i / n), r * math.sin(2 * math.pi * i / n), 0)) for i in range(n)]
    for j in range(len(pts) - 1):
        for i in range(n):
            f.append((j * n + i, j * n + (i + 1) % n, (j + 1) * n + (i + 1) % n, (j + 1) * n + i))
    f.append(tuple(reversed(range(n))))
    f.append(tuple(range((len(pts) - 1) * n, len(pts) * n)))
    return v, f


def ring_koerper(prof, n):
    v = [V((r * math.cos(2 * math.pi * (i + .5) / n), r * math.sin(2 * math.pi * (i + .5) / n), z)) for r, z in prof for i in range(n)]
    f = [(j * n + i, j * n + (i + 1) % n, (j + 1) * n + (i + 1) % n, (j + 1) * n + i) for j in range(len(prof) - 1) for i in range(n)]
    f += [tuple(reversed(range(n))), tuple(range((len(prof) - 1) * n, len(prof) * n))]
    return v, f


def ico(sub=2, rausch=0, rnd=random):
    bm = bmesh.new()
    bmesh.ops.create_icosphere(bm, subdivisions=sub, radius=.5)
    v = [x.co * (1 + rnd.uniform(-rausch, rausch)) for x in bm.verts]
    bm.verts.index_update()
    f = [tuple(x.index for x in p.verts) for p in bm.faces]
    bm.free()
    return v, f


QUADER = ([V((x, y, z)) for x in (-.5, .5) for y in (-.5, .5) for z in (-.5, .5)],
          [(0, 1, 3, 2), (4, 6, 7, 5), (0, 4, 5, 1), (2, 3, 7, 6), (0, 2, 6, 4), (1, 5, 7, 3)])
FORMEN = {
    "quader": "quader wuerfel box cube kasten wand platte brett block", "abgerundet": "abgerundet quader_rund rounded",
    "halbkugel": "halbkugel kuppel dome hemisphere", "kugel": "kugel sphere ball ellipsoid ei icosphere uv_sphere",
    "zylinder": "zylinder cylinder stab saeule rad scheibe", "kegelstumpf": "kegelstumpf stumpf eimer becher",
    "kegel": "kegel cone spitze horn", "pyramide": "pyramide pyramid dach",
    "keil": "keil rampe wedge satteldach prisma", "torus": "torus ring reifen donut",
    "rohr": "rohr tube schlauch kurve curve arm bein ast linie pipe capsule kapsel", "kristall": "kristall crystal stachel",
    "felsen": "felsen fels stein rock busch",
}


def formname(x):
    n = norm(x or "")
    for k, s in FORMEN.items():
        if n in s.split():
            return k
    for k, s in FORMEN.items():
        if any(w in n for w in s.split() if len(w) > 2):
            return k
    raise Hinweis(f"Form „{x}“ gibt es nicht. Erlaubt: " + ", ".join(FORMEN))


def teil_netz(t, rnd):
    """Teil-Beschreibung -> (Punkte, Flächen) in Modell-Koordinaten"""
    form = formname(t.get("form"))
    if form == "rohr" and not t.get("punkte") and t.get("groesse"):
        form = "zylinder"          # „rohr“ mit Größe statt Verlauf ist als gerader Stab gemeint
    rot = vek(t.get("drehung"), (0, 0, 0), "drehung")
    M = Euler([math.radians(a) for a in rot]).to_matrix().to_4x4()
    ort = vek(t.get("position"), (0, 0, 0), "position")
    if form == "rohr":
        pts = t.get("punkte")
        if not isinstance(pts, (list, tuple)) or len(pts) < 2:
            raise Hinweis("Form „rohr“ braucht punkte, z.B. punkte=[[0,0,0],[0,0,1],[0.3,0,1.5]] und dicke=[0.2,0.15,0.05].")
        pts = [vek(p, (0, 0, 0), "punkte") for p in pts]
        d = t.get("dicke", .1)
        d = [zahl(x, .1) for x in d] if isinstance(d, (list, tuple)) and d else [zahl(d, .1)]
        d = [max(.005, x) / 2 for x in d]
        n = len(pts)
        rad = []
        for i in range(n):     # Dicken auf die Anzahl der Punkte verteilen
            p = i * (len(d) - 1) / (n - 1)
            a = int(p)
            rad.append(d[a] + (d[min(a + 1, len(d) - 1)] - d[a]) * (p - a))
        v, f = rohr(pts, rad)
        return [M @ p + ort for p in v], f
    s = vek(t.get("groesse"), (1, 1, 1), "groesse")
    s = V([max(abs(a), .004) for a in s])
    if form in ("quader", "abgerundet"):
        v, f = QUADER
    elif form == "kugel":
        v, f = ico(Q["ico"])
    elif form == "halbkugel":
        v, f = ring_koerper([(.5 * math.cos(a), math.sin(a) - .5) for a in ((0, .4, .8, 1.2, 1.55) if not Q["n"] else [1.56 * i / 12 for i in range(13)])], rn(12))
    elif form == "zylinder":
        v, f = ring_koerper([(.5, -.5), (.5, .5)], rn(14))
    elif form == "kegel":
        v, f = ring_koerper([(.5, -.5), (.0005, .5)], rn(10))
    elif form == "kegelstumpf":
        o = min(1, max(.02, zahl(t.get("oben"), .6)))
        v, f = ring_koerper([(.5, -.5), (.5 * o, .5)], rn(12))
    elif form == "pyramide":
        v, f = ring_koerper([(.7071, -.5), (.0005, .5)], 4)
    elif form == "keil":     # Satteldach: First entlang X
        v = [V(p) for p in ((-.5, -.5, -.5), (-.5, .5, -.5), (-.5, 0, .5), (.5, -.5, -.5), (.5, .5, -.5), (.5, 0, .5))]
        f = [(0, 1, 2), (3, 5, 4), (0, 3, 4, 1), (0, 2, 5, 3), (1, 4, 5, 2)]
    elif form == "torus":
        n, k = (48, 18) if Q["n"] else (18, 8)
        v = [V(((.36 + .14 * math.cos(b)) * math.cos(a), (.36 + .14 * math.cos(b)) * math.sin(a), .5 * math.sin(b)))
             for a in (2 * math.pi * i / n for i in range(n)) for b in (2 * math.pi * j / k for j in range(k))]
        f = [(i * k + j, ((i + 1) % n) * k + j, ((i + 1) % n) * k + (j + 1) % k, i * k + (j + 1) % k) for i in range(n) for j in range(k)]
    elif form == "kristall":
        v, f = ring_koerper([(.32, -.5), (.5, -.2), (.36, .2), (.0005, .5)], 6)
    else:
        v, f = ico(2, .1, rnd) if Q["n"] else ico(1, .16, rnd)
    M = Matrix.Translation(ort) @ M @ Matrix.Diagonal((*s, 1))
    return [M @ p for p in v], f


def netz(name, v, f, mats, idx=None, rund=0, fase=False):
    me = bpy.data.meshes.new(name)
    me.from_pydata([tuple(p) for p in v], [], f)
    for m in mats:
        me.materials.append(m)
    if idx:
        for p, i in zip(me.polygons, idx):
            p.material_index = i
    bm = bmesh.new()
    bm.from_mesh(me)
    bmesh.ops.remove_doubles(bm, verts=bm.verts, dist=.0012)
    if rund:
        bmesh.ops.bevel(bm, geom=bm.edges[:], offset=rund, segments=5 if Q["glatt"] else 2, affect='EDGES', profile=.5 if Q["glatt"] else .6)
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    if Q["glatt"]:
        if fase and not rund and Q["fase"]:       # harte Kanten leicht abrunden, damit sie Licht fangen
            mass = min(max(p[i] for p in v) - min(p[i] for p in v) for i in range(3))
            kanten = [e for e in bm.edges if e.is_manifold and e.calc_face_angle(0) > .6]
            if kanten and mass > .002:
                bmesh.ops.bevel(bm, geom=kanten, offset=min(mass * .06, .05), segments=Q["fase"], affect='EDGES', profile=.5, clamp_overlap=True)
        for p in bm.faces:
            p.smooth = True
        for e in bm.edges:
            e.smooth = e.calc_face_angle(0) < .72
    bm.to_mesh(me)
    bm.free()
    return me


def verschmelzen(name, netze, detail, cutter=None):
    """Mehrere geschlossene Netze -> eine organische Low-Poly-Haut. cutter = (Punkte, Flächen) wird ausgeschnitten."""
    v, f = [], []
    for a, b in netze:
        o = len(v)
        v += a
        f += [tuple(o + i for i in p) for p in b]
    tmp = bpy.data.objects.new("tmp", netz("tmp", v, f, []))
    sc = bpy.context.scene
    sc.collection.objects.link(tmp)
    cut = None
    try:
        dim = max(max(p[i] for p in v) - min(p[i] for p in v) for i in range(3))
        m = tmp.modifiers.new("r", 'REMESH')
        m.mode = 'VOXEL'
        m.voxel_size = max(dim / Q["vox"], .003)
        m = tmp.modifiers.new("s", 'SMOOTH')
        m.factor = .5
        m.iterations = Q["glaetten"]
        if cutter:
            cut = bpy.data.objects.new("tmpc", netz("tmpc", *cutter, []))
            sc.collection.objects.link(cut)
            m = tmp.modifiers.new("b", 'BOOLEAN')
            m.operation = 'DIFFERENCE'
            m.object = cut
            m.solver = 'EXACT'
        dec = tmp.modifiers.new("d", 'DECIMATE')
        dg = bpy.context.evaluated_depsgraph_get()
        dg.update()
        tris = sum(len(p.vertices) - 2 for p in tmp.evaluated_get(dg).data.polygons)
        dec.ratio = min(1, detail / max(tris, 1))
        dg.update()
        me = bpy.data.meshes.new_from_object(tmp.evaluated_get(dg))
    finally:
        for o in (tmp, cut):
            if o:
                d = o.data
                bpy.data.objects.remove(o)
                bpy.data.meshes.remove(d)
    me.name = name
    me.materials.clear()
    return me


# ------------------------------------------------------------------ Modelle verwalten
def modelle():
    return {c.name[len(PRE):]: c for c in bpy.data.collections if c.name.startswith(PRE)}


def wurzel(col):
    return next((o for o in col.objects if o.type == 'EMPTY' and o.parent is None), None)


def bbox(objs):
    bpy.context.view_layer.update()
    ps = [o.matrix_world @ V(c) for o in objs if o.type == 'MESH' for c in o.bound_box]
    if not ps:
        return V((0, 0, 0)), V((0, 0, 0))
    return V([min(p[i] for p in ps) for i in range(3)]), V([max(p[i] for p in ps) for i in range(3)])


def aktionen(o):
    ad = o.animation_data
    return {x for x in ({ad.action} | {s.action for t in ad.nla_tracks for s in t.strips}) if x} if ad else set()


def bewegung_weg(o):
    """Animation eines Agenten-Objekts samt ihrer Aktionen entfernen"""
    acts = aktionen(o)
    o.animation_data_clear()
    for ac in acts:
        if ac.users - int(ac.use_fake_user) <= 0:
            bpy.data.actions.remove(ac)


def loesche_objekte(objs):
    for o in list(objs):
        art, d = o.type, o.data
        acts = aktionen(o)
        bpy.data.objects.remove(o)
        if d and d.users == 0 and art in ('MESH', 'ARMATURE'):
            (bpy.data.meshes if art == 'MESH' else bpy.data.armatures).remove(d)
        for ac in acts:
            if ac.users - int(ac.use_fake_user) <= 0:
                bpy.data.actions.remove(ac)
    for m in [m for m in bpy.data.materials if m.name.startswith(PRE + "haut_") and m.users == 0]:
        bpy.data.materials.remove(m)


def teilnamen(col):
    return ", ".join(sorted(o.get("teil", o.name) for o in col.objects if o.type == 'MESH')[:40])


LETZTES = {"name": ""}       # zuletzt gebautes Modell: ein bloßer Teilname meint dieses


def schutz(o, a):
    """Objekte des Nutzers nur auf ausdrücklichen Wunsch anfassen"""
    if not any(o.name in c.objects for c in modelle().values()) and not ja(a.get("nutzer_objekt")):
        raise Hinweis(f"„{o.name}“ gehört dem Nutzer und wurde NICHT geändert. Nur wenn er das ausdrücklich verlangt hat: nutzer_objekt=true. "
                      "Teile deines Modells heißen 'Modell/teil'.")


def finde(name):
    """Name -> ('modell', Sammlung) oder ('objekt', Objekt)"""
    n = str(name or "").strip()
    if n.startswith(PRE):
        n = n[len(PRE):]
    ms = modelle()
    for k, c in ms.items():
        if norm(k) == norm(n):
            return "modell", c
    if "/" in n:
        m, t = n.split("/", 1)
        for k, c in ms.items():
            if norm(k) == norm(m):
                for o in c.objects:
                    if norm(o.get("teil", o.name)) == norm(t):
                        return "objekt", o
                raise Hinweis(f"Teil „{t}“ gibt es in „{k}“ nicht. Teile: " + teilnamen(c))
    zuerst = next((c for k, c in ms.items() if norm(k) == norm(LETZTES["name"])), None)
    treffer = []
    for c in ms.values():
        for o in c.objects:
            if norm(o.name) == norm(n) or (o.get("teil") and norm(o["teil"]) == norm(n)):
                if c is zuerst:
                    return "objekt", o
                treffer.append((c, o))
    if treffer:      # ein bloßer Teilname darf nie versehentlich ein anderes Modell treffen
        raise Hinweis(f"„{name}“ ist ein Teil von: " + ", ".join(sorted({c.name[len(PRE):] for c, _o in treffer})) + ". Schreib 'Modell/teil', z.B. "
                      + f"'{treffer[0][0].name[len(PRE):]}/{n}'." + (f" Dein aktuelles Modell „{LETZTES['name']}“ hat die Teile: {teilnamen(zuerst)}" if zuerst else ""))
    if n in bpy.context.scene.objects:
        return "objekt", bpy.context.scene.objects[n]
    alle = list(ms) + [o.name for o in bpy.context.scene.objects if not o.parent and o.name not in ms]
    nah = difflib.get_close_matches(n, alle, 3, .4)
    raise Hinweis(f"„{name}“ gibt es nicht." + (f" Meintest du: {', '.join(nah)}?" if nah else "") + " Vorhanden: " + ", ".join(alle[:30]))


def neues_modell(name, position):
    """Legt Sammlung + Wurzel an. Gleichnamiges Modell wird ersetzt und behält seinen Platz."""
    name = str(name or "Modell").strip()[:40].replace("/", "-") or "Modell"
    alt = next((c for k, c in modelle().items() if norm(k) == norm(name)), None)
    platz, ersetzt = None, False
    if alt:
        ms = [o for o in alt.objects if o.type == 'MESH']
        w = wurzel(alt)
        if w and ms:
            platz = V((w.location.x, w.location.y, bbox(ms)[0].z))
        loesche_objekte(alt.objects)
        bpy.data.collections.remove(alt)
        ersetzt = True
    col = bpy.data.collections.new(PRE + name)
    bpy.context.scene.collection.children.link(col)
    w = bpy.data.objects.new(name, None)
    w.empty_display_size = .3
    col.objects.link(w)
    if position not in (None, "", []):
        platz = vek(position, (0, 0, 0), "position")
    return name, col, w, platz, ersetzt


def platzieren(col, w, platz, auf_boden=True):
    """Ohne Vorgabe rechts neben alles Vorhandene; Unterkante auf die gewünschte Höhe."""
    eigene = [o for o in col.objects if o.type == 'MESH']
    w.location = (0, 0, 0)
    lo, hi = bbox(eigene)
    if platz is None:
        andere = [o for o in bpy.context.scene.objects if o.type == 'MESH' and o not in eigene]
        x = 0
        if andere:
            x = bbox(andere)[1].x + 1 - lo.x
        platz = V((x, 0, 0))
    w.location = (platz.x, platz.y, platz.z - (lo.z if auf_boden else 0))
    bpy.context.view_layer.update()


def objekt(col, w, name, me):
    o = bpy.data.objects.new(f"{w.name}_{name}", me)
    o["teil"] = name
    col.objects.link(o)
    o.parent = w
    if me.vertices:       # Ursprung in die Mitte des Teils (Drehen/Skalieren verhält sich dann natürlich)
        k = [v.co for v in me.vertices]
        c = V([(min(p[i] for p in k) + max(p[i] for p in k)) / 2 for i in range(3)])
        me.transform(Matrix.Translation(-c))
        o.location = c
    return o


def gruppen(objs):
    """Zusammenhängende Teile über echten Kontakt (nicht nur Hüllkästen). Liefert Gruppen, Suchbäume, Spielraum, Boden."""
    bpy.context.view_layer.update()
    ks = []
    for o in objs:
        vs = [o.matrix_world @ v.co for v in o.data.vertices]
        if vs:
            ks.append((o, *bbox([o]), vs, BVHTree.FromPolygons(vs, [tuple(p.vertices) for p in o.data.polygons])))
    lo, hi = bbox(objs)
    e = (hi - lo).length * .008
    nr = list(range(len(ks)))

    def find(i):
        while nr[i] != i:
            i = nr[i]
        return i
    for i in range(len(ks)):
        for j in range(i):
            a, b = ks[i], ks[j]
            if find(i) == find(j) or not all(a[1][q] <= b[2][q] + e and b[1][q] <= a[2][q] + e for q in range(3)):
                continue
            if a[4].overlap(b[4]) or abstand(a, b)[0] <= e or steckt_in(a, b) or steckt_in(b, a):
                nr[find(i)] = find(j)
    gr = {}
    for i, k in enumerate(ks):
        gr.setdefault(find(i), []).append(k)

    def vol(g):
        return sum((b - a).x * (b - a).y * (b - a).z + 1e-9 for _o, a, b, *_ in g)
    return sorted(gr.values(), key=vol, reverse=True), e, lo.z, (hi - lo).length


def steckt_in(a, b):
    """Liegt Teil a ganz im Inneren von b?"""
    p = a[3][0]
    h = b[4].find_nearest(p)
    return h[0] is not None and (p - h[0]).dot(h[1]) < 0 and all(b[1][q] <= p[q] <= b[2][q] for q in range(3))


def abstand(a, b):
    """(Abstand, Vektor von a nach b) über die Ecken beider Teile"""
    best = (1e9, V((0, 0, 0)))
    for p in a[3]:
        h = b[4].find_nearest(p)
        if h[0] is not None and h[3] < best[0]:
            best = (h[3], h[0] - p)
    for p in b[3]:
        h = a[4].find_nearest(p)
        if h[0] is not None and h[3] < best[0]:
            best = (h[3], p - h[0])
    return best


def lose_teile(objs):
    """Teile ohne Kontakt zum Modell. Was selbst auf dem Boden steht (Zaunpfahl, zweiter Baum), gilt nicht als lose."""
    if len(objs) < 2:
        return []
    gr, e, boden, _d = gruppen(objs)
    return [k[0].get("teil", k[0].name) for g in gr[1:] if min(k[1].z for k in g) > boden + e
            and not any(k[0].get("schweben") for k in g) for k in g]


def andocken(objs):
    """Schiebt lose Teile auf kürzestem Weg an das Modell. Sehr weit entfernte bleiben (Warnung im Bericht)."""
    bewegt = []
    for _ in range(40):
        if len(objs) < 2:
            break
        gr, e, boden, diag = gruppen(objs)
        ziel = None
        for g in gr[1:]:
            if min(k[1].z for k in g) <= boden + e or any(k[0].get("schweben") for k in g):
                continue
            d, vek_ = min((abstand(a, b) for a in g for b in gr[0]), key=lambda x: x[0])
            if d <= diag * .35 and (ziel is None or d < ziel[0]):
                ziel = (d, vek_, g)
        if not ziel:
            break
        d, v, g = ziel
        dicke = min(min(k[2] - k[1]) for k in g)
        v = v + v.normalized() * (min(dicke * .25, diag * .03) + e)     # etwas eintauchen, damit es fest sitzt
        for k in g:
            k[0].location = k[0].location + v
            bewegt.append(k[0].get("teil", k[0].name))
    return list(dict.fromkeys(bewegt))


def bericht(name, col, ersetzt=False):
    ms = [o for o in col.objects if o.type == 'MESH']
    lo, hi = bbox(ms)
    w0 = wurzel(col)
    w0 = V((w0.location.x, w0.location.y, 0)) if w0 else V((0, 0, 0))
    lo, hi = lo - w0, hi - w0             # x und y ab der Modellmitte, z ab dem Boden der Szene
    r = {"modell": name, "ersetzt": ersetzt, "teile": [o.get("teil", o.name) for o in ms][:40],
         "groesse": [round(x, 2) for x in hi - lo], "von": [round(x, 2) for x in lo], "bis": [round(x, 2) for x in hi],
         "dreiecke": sum(len(p.vertices) - 2 for o in ms for p in o.data.polygons)}
    if skelett_von(col):
        r["skelett"] = "ja"
    lose = lose_teile(ms)
    if lose:
        r["WARNUNG_schwebt"] = lose[:12]
    return r


def liste(x, was):
    if isinstance(x, dict):
        x = [x]
    if not isinstance(x, list) or not x or not all(isinstance(t, dict) for t in x):
        raise Hinweis(f"{was} muss eine Liste von Teilen sein, z.B. "
                      '[{"form":"quader","name":"platte","position":[0,0,1],"groesse":[2,1,0.1],"farbe":"holz"}]')
    return x


# ------------------------------------------------------------------ Skelett
def teilbasis(n):
    """auge_1 -> auge"""
    a, _, b = n.rpartition("_")
    return a if a and b.isdigit() else n


def rig_lesen(col):
    """Knochenplan des Modells: [(name, eltern, kopf, ende, radius)] mit .L/.R, dazu Teile-Zuordnung und Typ"""
    if "rig" not in col:
        return None
    d = json.loads(col["rig"])
    seitig = {k[0] for k in d["knochen"] if k[5]}
    out = []
    for n, el, p, q, r, seiten in d["knochen"]:
        for s, vz in ((".L", 1), (".R", -1)) if seiten else (("", 1),):
            out.append((n + s, (el + s if el in seitig else el) if el else None, V((p[0] * vz, p[1], p[2])), V((q[0] * vz, q[1], q[2])), r))
    return out, d["teile"], d["typ"], seitig


def rig_merken(col, typ, knochen, teile):
    col["rig"] = json.dumps({"typ": typ, "teile": teile, "knochen": [
        [k[0], k[1], [float(x) for x in k[2]], [float(x) for x in k[3]], float(k[4]), bool(k[5])] for k in knochen]})


def gewichte(co, knochen, hoch=8):
    ws = []
    for n, _e, p, q, r in knochen:
        d = q - p
        t = max(0, min(1, (co - p).dot(d) / max(d.length_squared, 1e-9)))
        ws.append((max((co - p - d * t).length / r, .05) ** -hoch, n))
    ws.sort(reverse=True)
    arm, bein = ("oberarm", "unterarm", "hand"), ("oberschenkel", "unterschenkel", "fuss")
    fremd = bein if ws[0][1].startswith(arm) else arm if ws[0][1].startswith(bein) else None
    ws = [x for x in ws if not (fremd and x[1].startswith(fremd))][:4]       # Hand neben dem Bein: nie beides mischen
    s = sum(w for w, _n in ws)
    return [(n, w / s) for w, n in ws if w / s > .02]


def inseln(me):
    """Zusammenhängende Stücke eines Netzes (jeder Zahn, jede Kralle einzeln)"""
    nr = list(range(len(me.vertices)))

    def find(i):
        while nr[i] != i:
            nr[i] = nr[nr[i]]
            i = nr[i]
        return i
    for e in me.edges:
        a, b = find(e.vertices[0]), find(e.vertices[1])
        if a != b:
            nr[a] = b
    out = {}
    for i in range(len(nr)):
        out.setdefault(find(i), []).append(i)
    return list(out.values())


def skelett_von(col):
    return next((o for o in col.objects if o.type == 'ARMATURE'), None)


def binden(col):
    """Verbindet alle Teile mit dem Skelett: Haut weich, alles andere (Zähne, Augen, Hut …) fest an seiner Stelle."""
    knochen, teile, typ, seitig = rig_lesen(col)
    arm = skelett_von(col)
    nach = {k[0]: k for k in knochen}
    ms = [o for o in col.objects if o.type == 'MESH']
    haut = next((o for o in ms if o.get("teil") == "koerper"), None)
    kd, hautw = None, []
    hautkn = [k for k in knochen if not k[0].startswith("fluegel") and not (typ == "vogel" and k[0].startswith("fuss"))]
    if haut:
        kd = KDTree(len(haut.data.vertices))
        for v in haut.data.vertices:
            co = haut.location + v.co
            hautw.append(gewichte(co, hautkn))
            kd.insert(co, v.index)
        kd.balance()
    def zuordnung(o):
        n = teilbasis(o.get("teil", ""))
        return next((b for k, b in teile.items() if n.startswith(k)), None)
    if not haut:          # Mensch: zuerst die Körperteile, Extras (Schwert, Tasche) folgen dann dem Teil, das sie berühren
        ms.sort(key=lambda o: zuordnung(o) is None)
        punkte = []
    for o in ms:
        if o.parent and o.parent.type == 'EMPTY' and o.parent.parent:
            continue       # hängt an einer eigenen Drehachse
        o.vertex_groups.clear()
        vg = {}

        def setze(i, ws):
            for n, w in ws:
                if n not in vg:
                    vg[n] = o.vertex_groups.new(name=n)
                vg[n].add([i], w, 'REPLACE')
        if o is haut:
            for i, ws in enumerate(hautw):
                setze(i, ws)
        else:
            T = Matrix.Translation(o.location) @ o.matrix_basis.to_3x3().to_4x4()
            cos = [T @ v.co for v in o.data.vertices]
            fest = zuordnung(o)
            if not fest and not haut and kd is None and punkte:
                kd = KDTree(len(punkte))
                for i, (co, ws) in enumerate(punkte):
                    kd.insert(co, i)
                    hautw.append(ws)
                kd.balance()
            for insel in inseln(o.data):
                mitte = sum((cos[i] for i in insel), V((0, 0, 0))) / len(insel)
                if fest:
                    s = ".L" if mitte.x >= 0 else ".R"
                    kn = [nach[b + s if b in seitig else b] for b in fest]
                    for i in insel:
                        ws = gewichte(cos[i], kn) if len(kn) > 1 else [(kn[0][0], 1.0)]
                        setze(i, ws)
                        if not haut:
                            punkte.append((cos[i], ws))
                elif kd:           # die Stelle der Haut, an der das Stück sitzt, bestimmt die Bewegung
                    i0 = min(insel[::max(1, len(insel) // 40)], key=lambda i: kd.find(cos[i])[2])
                    ws = hautw[kd.find(cos[i0])[1]]
                    for i in insel:
                        setze(i, ws)
                else:
                    ws = [(gewichte(mitte, knochen)[0][0], 1.0)]
                    for i in insel:
                        setze(i, ws)
        m = next((m for m in o.modifiers if m.type == 'ARMATURE'), None) or o.modifiers.new("Skelett", 'ARMATURE')
        m.object = arm
        o.parent = arm


def skelett(col, w):
    """Baut das Skelett (falls es noch fehlt) und bindet alle Teile daran."""
    plan = rig_lesen(col)
    if not plan:
        raise Hinweis("Ein Skelett gibt es nur für Modelle aus figur_bauen, kreatur_bauen, kaefer_bauen und mech_bauen. Bei anderen Modellen einzelne Teile "
                      "bewegen, z.B. animieren(name='Windmuehle/fluegel', art='drehen').")
    arm = skelett_von(col)
    if arm:
        binden(col)
        return arm
    vl = bpy.context.view_layer
    aktiv, gewaehlt = vl.objects.active, [o for o in vl.objects if o.select_get()]
    ad = bpy.data.armatures.new(w.name + "_Skelett")
    arm = bpy.data.objects.new(w.name + "_Skelett", ad)
    col.objects.link(arm)
    arm.parent = w
    ad.display_type = 'STICK'
    arm.show_in_front = True
    vl.update()
    vl.objects.active = arm
    bpy.ops.object.mode_set(mode='EDIT')
    try:
        eb = {}
        for n, el, p, q, _r in plan[0]:
            b = ad.edit_bones.new(n)
            b.head, b.tail = p, q
            eb[n] = b
            if el:
                b.parent = eb[el]
    finally:
        bpy.ops.object.mode_set(mode='OBJECT')
    for o in vl.objects:
        if o.select_get():
            o.select_set(False)
    for o in gewaehlt:
        o.select_set(True)
    vl.objects.active = aktiv
    binden(col)
    return arm


def w_skelett_bauen(a):
    art, col = finde(a.get("name"))
    if art != "modell":
        raise Hinweis("Bitte den Namen des ganzen Modells angeben.")
    arm = skelett(col, wurzel(col))
    return {"modell": a.get("name"), "skelett": arm.name, "knochen": [b.name for b in arm.data.bones],
            "animationen": ", ".join(BEWEGUNGEN)}


# ------------------------------------------------------------------ Bewegungen
BEWEGUNGEN = {"atmen": ("idle steh ruh wart breath", 3), "laufen": ("geh walk lauf", 1.2), "rennen": ("run renn sprint galopp", .7),
              "winken": ("wave wink gruess", 1.6), "springen": ("jump spring huepf", 1.4), "angreifen": ("attack angr schlag hau kaempf beiss", 1.4),
              "bruellen": ("roar bruell schrei fauch", 2.4), "tanzen": ("dance tanz", 1.6), "fliegen": ("fly flieg flatter fluegelschlag", .9), "schiessen": ("shoot schiess feuer ball", 1.2)}


def kurve(p, *paare):
    """Weicher Verlauf durch (Zeitpunkt 0–1, Wert)"""
    for (a, x), (b, y) in zip(paare, paare[1:]):
        if p <= b:
            t = (p - a) / max(b - a, 1e-6)
            return x + (y - x) * t * t * (3 - 2 * t)
    return paare[-1][1]


def pose(art, typ, p, bein):
    """Drehungen je Knochen in Grad um die Modellachsen (x: + = nach vorn neigen / Bein nach hinten) und Versatz der Hüfte."""
    w = 2 * math.pi * p
    s, c = math.sin(w), math.cos(w)
    P, D = {}, [0, 0, 0]

    def dazu(n, x=0, y=0, z=0):
        q = P.get(n, (0, 0, 0))
        P[n] = (q[0] + x, q[1] + y, q[2] + z)

    def seiten(n, x=0, y=0, z=0):      # spiegelgleich; y<0 = nach außen/oben
        dazu(n + ".L", x, y, z)
        dazu(n + ".R", x, -y, -z)
    vier, vogel, riese = typ == "vierbeiner", typ == "vogel", typ in ("gorilla", "riese", "mech")
    if art == "schiessen" and (vier or vogel):
        art = "angreifen"
    paare = ([("vorn_oben.L", "vorn_unten.L", None, 0), ("vorn_oben.R", "vorn_unten.R", None, math.pi), ("hinten_oben.R", "hinten_unten.R", None, 0),
              ("hinten_oben.L", "hinten_unten.L", None, math.pi)] if vier else
             [] if vogel else [("oberschenkel.L", "unterschenkel.L", "fuss.L", 0), ("oberschenkel.R", "unterschenkel.R", "fuss.R", math.pi)])

    def hocke(g):                       # beide Beine beugen, Füße bleiben am Boden
        for o, u, f, _ph in paare:
            dazu(o, -g)
            dazu(u, 2 * g)
            if f:
                dazu(f, -g)
        D[2] -= bein * (1 - math.cos(math.radians(g)))
    for n, g in (("schwanz1", 5), ("schwanz2", 8), ("schwanz3", 10)):
        dazu(n, z=g * math.sin(w - int(n[-1]) * .6))
    if art == "atmen":
        dazu("brust", x=1.6 * s)
        dazu("kopf", x=-2.5 * s, z=4 * math.sin(w))
        seiten("oberarm", y=-2.5 - 2.5 * s)
        seiten("fluegel", y=-4 - 4 * s)
        dazu("kiefer", x=2 + 2 * s)
        D[2] += bein * .012 * s
    elif art in ("laufen", "rennen"):
        r = art == "rennen"
        A = (38 if r else 24) * (.8 if riese else 1)
        for o, u, f, ph in paare:
            x1 = -A * math.sin(w + ph)
            x2 = (A * 1.7 if r else A * 1.3) * max(0, math.cos(w + ph)) + (8 if r else 3)
            dazu(o, x1)
            dazu(u, x2)
            if f:
                dazu(f, -(x1 + x2) * .55)
        if vogel:
            dazu("rumpf", y=(11 if r else 8) * s)
            dazu("kopf", y=-(9 if r else 6) * s)
            dazu("fuss.L", x=-30 * max(0, c))
            dazu("fuss.R", x=-30 * max(0, -c))
            seiten("fluegel", y=-(35 if r else 14) - 8 * math.cos(2 * w))
            D[2] += .03 * abs(s)
        else:
            B = A * (.55 if typ == "gorilla" else .9)
            for sd, vz in ((".L", 1), (".R", -1)):
                dazu("oberarm" + sd, x=B * s * vz)
                dazu("unterarm" + sd, x=-(45 if r else 12) - (14 * max(0, -c * vz) if typ == "gorilla" else 6 * s * vz))
            dazu("brust", x=12 if r else 3, z=5 * s)
            dazu("kopf", x=-(8 if r else 2) + 2 * math.cos(2 * w), z=-4 * s)
            dazu("hals", x=3 * math.cos(2 * w))
            seiten("fluegel", y=-6 - 8 * s)
            D[2] += bein * ((.06 if r else .02) * math.cos(2 * w) - (1 - math.cos(math.radians(A * .6))))
    elif art == "winken":
        if vier:
            dazu("vorn_oben.L", x=-75)
            dazu("vorn_unten.L", x=-15 + 25 * math.sin(2 * w))
            dazu("kopf", y=8)
        elif vogel:
            dazu("fluegel.L", y=-115 + 22 * math.sin(2 * w))
            dazu("kopf", y=6 * s)
        else:
            dazu("oberarm.L", y=-(95 if typ == "gorilla" else 120))
            dazu("unterarm.L", y=-25 + 26 * math.sin(2 * w))
            dazu("hand.L", y=12 * math.sin(2 * w - .5))
            dazu("kopf", y=5 * s)
            dazu("brust", y=3)
    elif art == "springen":
        g = kurve(p, (0, 0), (.22, 34), (.36, 0), (.66, 0), (.78, 30), (1, 0))
        hocke(g)
        luft = max(0, min(1, (p - .34) / .36))
        D[2] += bein * .95 * 4 * luft * (1 - luft)
        e = math.sin(math.pi * luft)
        seiten("oberarm", x=g * .9, y=-70 * e)
        seiten("fluegel", y=-95 * e - g * .5)
        for o, u, f, _ph in paare:
            dazu(o, -22 * e)
            dazu(u, 38 * e)
        dazu("brust", x=g * .35)
        dazu("kopf", x=-g * .3)
        if vogel:
            D[2] += .25 * e
    elif art == "angreifen":
        hau = kurve(p, (0, 0), (.4, 1), (.55, -.35), (.75, -.25), (1, 0))      # 1 = ausgeholt, negativ = durchgeschlagen
        if vier:
            vor = kurve(p, (0, 0), (.35, -1), (.52, 1.6), (.7, 1.2), (1, 0))
            D[1] -= .16 * vor
            dazu("hals", x=-12 * max(0, -vor) + 12 * max(0, vor))
            dazu("kopf", x=-16 * max(0, -vor) + 8 * max(0, vor))
            for o, u, _f, _ph in paare:
                dazu(o, x=12 * vor)
        elif vogel:
            dazu("rumpf", x=-12 * hau)
            dazu("kopf", x=-20 * hau)
            seiten("fluegel", y=-70 * abs(hau))
        else:
            dazu("oberarm.R", x=-150 * max(0, hau) - 120 * max(0, -hau), y=14 * hau)
            dazu("unterarm.R", x=-45 * max(0, hau))
            dazu("oberarm.L", x=20 * hau, y=-12 * abs(hau))
            dazu("brust", x=-14 * hau * (1 if hau > 0 else 2.2), z=-16 * hau)
            dazu("kopf", x=8 * hau, z=12 * hau)
            dazu("kiefer", x=22 * abs(hau))
    elif art == "bruellen":
        e = kurve(p, (0, 0), (.25, 1), (.7, 1), (1, 0))
        z = e * math.sin(14 * w)
        dazu("kopf", x=-17 * e + 1.2 * z, z=2 * z)
        dazu("hals", x=-12 * e)
        dazu("kiefer", x=26 * e + z)
        dazu("brust", x=-8 * e)
        dazu("rumpf", x=-7 * e if vogel else 0)
        seiten("oberarm", x=-14 * e, y=-32 * e)
        seiten("unterarm", x=-22 * e)
        seiten("fluegel", y=-60 * e)
    elif art == "schiessen":       # breiter Stand, abwechselnde Rückstöße links und rechts
        hocke(13)
        dazu("brust", x=6)
        for sd, vz, ph in ((".L", 1, 0), (".R", -1, .5)):
            st = 0
            for k in (0, 1):
                z = (p * 2 + ph - k) % 1
                st = max(st, math.exp(-z * 7) * min(1, z * 18))
            dazu("oberarm" + sd, x=(0 if typ == "mech" else -62) + 13 * st)
            dazu("unterarm" + sd, x=(-4 if typ == "mech" else -14) - 15 * st)
            dazu("brust", x=-3.5 * st, z=-vz * 5 * st)
            D[1] += .035 * bein * st
        dazu("kopf", x=-4)
    elif art == "tanzen":
        hocke(9 + 9 * math.cos(2 * w))
        dazu("huefte", y=7 * s)
        dazu("brust", y=-11 * s, z=9 * s)
        dazu("rumpf", y=9 * s, z=12 * s if vogel else 4 * s)
        dazu("kopf", y=9 * s)
        for sd, vz in ((".L", 1), (".R", -1)):
            dazu("oberarm" + sd, y=-vz * (62 + 45 * s * vz))
            dazu("unterarm" + sd, y=-vz * (35 + 20 * s * vz))
            dazu("fluegel" + sd, y=-vz * (45 + 40 * s * vz))
        if vogel:
            D[2] += .05 * abs(s)
    else:      # fliegen
        seiten("fluegel", y=(-72 if vogel else -12) - 38 * s)
        D[2] += bein * .25 + bein * .1 * math.cos(w)
        for o, u, _f, _ph in paare:
            dazu(o, 22)
            dazu(u, 18)
        if not vogel:
            dazu("brust", x=14)
            dazu("kopf", x=-10)
            seiten("oberarm", x=20, y=-14)
        else:
            dazu("rumpf", x=22)
            dazu("kopf", x=-16)
    return P, D


def zum_nullpunkt(objs, dx, dy):
    """Verschiebt die obersten Objekte samt Ortskurven waagerecht (Dateien sollen im Ursprung stehen, nicht am Platz in der Szene)"""
    for o in objs:
        if o.parent in objs:
            continue
        o.location.x += dx
        o.location.y += dy
        ac = o.animation_data and o.animation_data.action
        if not ac:
            continue
        fcs = ac.fcurves if hasattr(ac, "fcurves") else [f for la in ac.layers for st in la.strips for cb in st.channelbags for f in cb.fcurves]
        for f in fcs:
            if f.data_path == "location" and f.array_index < 2:
                d = (dx, dy)[f.array_index]
                for k in f.keyframe_points:
                    k.co.y += d
                    k.handle_left.y += d
                    k.handle_right.y += d
                f.update()
    bpy.context.view_layer.update()


def kurven_zyklisch(ob):
    """Bewegung läuft endlos weiter, auch wenn die Szene länger ist. Klappt das nicht, spielt sie einfach einmal je Szene."""
    ac = ob.animation_data.action
    try:
        fcs = list(ac.fcurves)
    except AttributeError:
        fcs = [f for la in ac.layers for st in la.strips for cb in st.channelbags for f in cb.fcurves]
    for f in fcs:
        if not f.modifiers:
            f.modifiers.new('CYCLES')


def rig_animieren(col, name, art, sekunden):
    w = wurzel(col)
    arm = skelett(col, w)
    plan, _t, typ, _s = rig_lesen(col)
    sc = bpy.context.scene
    bilder = max(8, int(round((sekunden or BEWEGUNGEN[art][1]) * sc.render.fps / 2)) * 2)
    aname = f"{name}_{art}"
    ad = arm.animation_data or arm.animation_data_create()
    alt = ad.action
    ad.action = None
    for t in [t for t in ad.nla_tracks if t.name == aname]:
        ad.nla_tracks.remove(t)
    if alt and alt.name != aname:          # frühere Bewegung behalten (wird mit exportiert)
        if not any(t.name == alt.name for t in ad.nla_tracks):
            t = ad.nla_tracks.new()
            t.name = alt.name
            t.strips.new(alt.name, 1, alt)
            t.mute = True
    weg = bpy.data.actions.get(aname)
    if weg:
        bpy.data.actions.remove(weg)
    ad.action = bpy.data.actions.new(aname)
    beine = [k for k in plan if k[0].startswith(("oberschenkel", "vorn_oben"))]
    bein = beine[0][2].z if beine else .5
    haupt = plan[0][0]
    ruhe = {b.name: b.matrix_local.to_3x3() for b in arm.data.bones}
    letzte = {}
    for i in range(0, bilder + 1, 2):
        P, D = pose_kaefer(art, i / bilder) if typ == "kaefer" else pose(art, typ, i / bilder, bein)
        for pb in arm.pose.bones:
            M = ruhe[pb.name]
            R = Euler([math.radians(x) for x in P.get(pb.name, (0, 0, 0))]).to_matrix()
            q = (M.inverted() @ R @ M).to_quaternion()
            if pb.name in letzte and letzte[pb.name].dot(q) < 0:
                q.negate()
            letzte[pb.name] = q
            pb.rotation_mode = 'QUATERNION'
            pb.rotation_quaternion = q
            pb.keyframe_insert("rotation_quaternion", frame=1 + i)
            if pb.name == haupt:
                pb.location = M.inverted() @ V(D)
                pb.keyframe_insert("location", frame=1 + i)
    kurven_zyklisch(arm)
    sc.frame_start, sc.frame_end = 1, bilder
    sc.frame_set(1)
    return {"animation": art, "bilder": bilder, "knochen": len(plan), "vorhandene_animationen": [aname] + [t.name for t in ad.nla_tracks],
            "abspielen": "Leertaste in Blender", "_phasen": [1 + round(bilder * (k + .5) / 4) for k in range(4)]}


def drehgruppe(name):
    """„Windmuehle/fluegel“ -> alle Teile fluegel_1 … an einer gemeinsamen Achse in ihrer Mitte"""
    n = str(name)[len(PRE):] if str(name).startswith(PRE) else str(name)
    if "/" not in n:
        return None
    m, t = n.split("/", 1)
    col = next((c for k, c in modelle().items() if norm(k) == norm(m)), None)
    if not col:
        return None
    teile = [o for o in col.objects if o.type == 'MESH' and norm(t) in (norm(o.get("teil", "")), norm(teilbasis(o.get("teil", ""))))]
    if not teile:
        return None
    p = teile[0].parent
    if p and p.type == 'EMPTY' and p.parent:
        return p, teile
    w = wurzel(col)
    ps = [o.matrix_basis @ v.co for o in teile for v in o.data.vertices]
    lo, hi = hk(ps)
    p = bpy.data.objects.new(f"{w.name}_achse_{teilbasis(teile[0]['teil'])}", None)
    p.empty_display_size = .15
    col.objects.link(p)
    p.parent = w
    p.location = (lo + hi) / 2
    e0, e1 = hk([teile[0].matrix_basis @ v.co for v in teile[0].data.vertices])
    maasse = e1 - e0          # ein einzelnes Teil messen: zwei Räder zusammen wären breiter als hoch
    p["achse"] = min(range(3), key=lambda i: maasse[i])      # Räder und Mühlenflügel: dünnste Richtung = Drehachse
    for o in teile:
        o.parent = p
        o.location = o.location - p.location
    return p, teile


# ------------------------------------------------------------------ Werkzeuge
def w_szene(a):
    ms = modelle()
    drin = {o for c in ms.values() for o in c.objects}
    if a.get("name"):
        art, c = finde(a["name"])
        if art == "modell":
            teile = {}
            for o in [o for o in c.objects if o.type == 'MESH'][:40]:
                lo, hi = bbox([o])
                w0 = wurzel(c).location
                teile[o.get("teil", o.name)] = {"mitte": [round(v, 2) for v in ((lo + hi) / 2 - V((w0.x, w0.y, 0)))], "groesse": [round(v, 2) for v in hi - lo]}
            return {"modell": a["name"], "teile": teile}
    andere = [{"name": o.name, "typ": o.type, "position": [round(x, 2) for x in o.matrix_world.translation]}
              for o in bpy.context.scene.objects if o not in drin and not o.parent]
    kurz = []
    for k, c in ms.items():
        lo, hi = bbox([o for o in c.objects if o.type == 'MESH'])
        kurz.append({"modell": k, "platz": [round(v, 1) for v in wurzel(c).location] if wurzel(c) else None, "groesse": [round(v, 2) for v in hi - lo],
                     "teile": sum(o.type == 'MESH' for o in c.objects), "skelett": bool(skelett_von(c))})
    return {"modelle": kurz, "hinweis": "Teile eines Modells zeigt szene(name=…)", "andere_objekte": andere[:15],
            "datei": bpy.data.filepath or "(nicht gespeichert)"}


def w_modell_bauen(a):
    teile = ohne_doppelte(liste(a.get("teile"), "teile"))
    rnd = random.Random(3)
    fertig, haut, namen, kasten = [], [], set(), {}
    guete = qualitaet(a.get("qualitaet"))
    if ja(a.get("ergaenzen")):         # „an“ darf sich auch auf schon gebaute Teile beziehen
        art, c0 = finde(a.get("name"))
        if art == "modell" and not a.get("qualitaet"):
            guete = qualitaet(c0.get("qualitaet"))
        if art == "modell" and wurzel(c0):
            um = wurzel(c0).matrix_world.inverted()
            bpy.context.view_layer.update()
            for o in c0.objects:
                if o.type == 'MESH':
                    ps = [um @ o.matrix_world @ V(q) for q in o.bound_box]
                    kasten[norm(o.get("teil", o.name))] = hk(ps)
    for i, t in enumerate(teile):      # erst alles prüfen und rechnen, dann die Szene ändern
        try:
            v, f = teil_netz(t, rnd)
            if t.get("an"):
                v = anlegen(v, t, kasten)
            rgb = farbe(t.get("farbe"))
            form = formname(t.get("form"))
        except Hinweis as e:
            raise Hinweis(f"Teil {i + 1} ({t.get('name') or t.get('form')}): {e}")
        base = str(t.get("name") or form).replace("/", "-")
        kopien = [(base, v)]
        kasten[norm(base)] = hk(v)
        k = int(zahl(t.get("kreis"), 0))
        achse = norm(t.get("kreis_achse") or "z")[:1].upper()
        achse = achse if achse in "XYZ" else "Z"
        um = Matrix.Translation(vek(t.get("kreis_mitte"), (0, 0, 0), "kreis_mitte"))
        sp = t.get("spiegeln")
        if 1 < k <= 64:
            kopien = [(f"{base}_{j + 1}", [um @ Matrix.Rotation(2 * math.pi * j / k, 4, achse) @ um.inverted() @ p for p in v]) for j in range(k)]
        elif sp and norm(sp) not in ("false", "nein", "no", "0", "keine"):
            ax = 1 if norm(sp) == "y" else 0
            sv = [V((p.x * (-1 if ax == 0 else 1), p.y * (-1 if ax == 1 else 1), p.z)) for p in v]
            kopien = [(base + "_1", v), (base + "_2", sv)]
        for n, vv in kopien:
            g, z = n, 2
            while g in namen:
                g = f"{n}_{z}"
                z += 1
            namen.add(g)
            if ja(t.get("koerper")):
                haut.append((vv, f, rgb))
            else:
                rund = 0
                if form == "abgerundet":
                    rund = min(abs(x) for x in vek(t.get("groesse"), (1, 1, 1))) * .22
                ob = t.get("oberflaeche")
                if not ob and Q["glatt"]:         # Farbe „holz“ oder „stein“ bekommt von selbst die passende Maserung
                    fn = norm(t.get("farbe") or "")
                    ob = "holz" if "holz" in fn else "stein" if "stein" in fn else None
                fertig.append((g, vv, f, rgb, ob, rund, ja(t.get("schweben"))))
    ergaenzen = ja(a.get("ergaenzen"))
    if ergaenzen:
        art, col = finde(a.get("name"))
        if art != "modell":
            raise Hinweis("ergaenzen geht nur bei einem vorhandenen Modell.")
        name, w, platz, ersetzt = col.name[len(PRE):], wurzel(col), None, False
        neu = {g for g, *_ in fertig} | ({"koerper"} if haut else set())
        loesche_objekte([o for o in col.objects if o.get("teil") in neu])    # gleichnamige Teile ersetzen
    else:
        name, col, w, platz, ersetzt = neues_modell(a.get("name"), a.get("position"))
    if haut:
        me = verschmelzen("koerper", [(v, f) for v, f, _c in haut], Q["haut"] if Q["glatt"] else max(200, min(8000, zahl(a.get("detail"), 1500))))
        baeume = [BVHTree.FromPolygons(v, f) for v, f, _c in haut]
        mats = []
        if Q["glatt"]:          # weiche Übergänge zwischen den Farben der verschmolzenen Teile
            weich = max((max(p[i] for v, _f, _c in haut for p in v) - min(p[i] for v, _f, _c in haut for p in v)) for i in range(3)) * .006

            def misch_farbe(co, _n):
                ds = [b.find_nearest(co)[3] for b in baeume]
                d0 = min(ds)
                ws = [math.exp(-(d - d0) / weich) for d in ds]
                s = sum(ws) / (1 + .22 * noise.noise(co * 7))
                return tuple(min(1, sum(w * h[2][i] for w, h in zip(ws, haut)) / s) for i in range(3))
            bemalen(me, name, haut[0][2], misch_farbe)
        for p in me.polygons if not Q["glatt"] else ():
            p.use_smooth = False
            i = min(range(len(haut)), key=lambda q: baeume[q].find_nearest(p.center)[3])
            m = material(haut[i][2], "matt", rnd.choice((.8, 1, 1, 1.2)))
            if m not in mats:
                mats.append(m)
                me.materials.append(m)
            p.material_index = mats.index(m)
        objekt(col, w, "koerper", me)
    for n, v, f, rgb, ob, rund, schwebt in fertig:
        o = objekt(col, w, n, netz(n, v, f, [material(rgb, ob)], rund=rund, fase=True))
        if schwebt:
            o["schweben"] = True
    fest = andocken([o for o in col.objects if o.type == 'MESH'])
    if not ergaenzen:
        platzieren(col, w, platz, ja(a.get("auf_boden"), True))
    col["qualitaet"] = guete
    if skelett_von(col):
        binden(col)               # neue Teile bewegen sich mit
    r = bericht(name, col, ersetzt)
    r["qualitaet"] = guete
    if fest:
        r["automatisch_angedockt"] = fest[:12]
    if len(r["teile"]) < 9 and not ergaenzen:
        r["TIPP"] = "Nur %d Teile wirken schlicht. Ergänze mit ergaenzen=true passende Details (Rahmen, Griffe, Leisten, Lampen, Scheiben, Radkappen …)." % len(r["teile"])
    return r


def hk(ps):
    return V([min(p[i] for p in ps) for i in range(3)]), V([max(p[i] for p in ps) for i in range(3)])


def anlegen(v, t, kasten):
    """an='turm', seite='oben': setzt das Teil bündig (leicht überlappend) an ein früheres Teil. Nur eine Achse wird
    bestimmt; die übrigen kommen aus position, ohne position mittig."""
    ziel = kasten.get(norm(t["an"])) or kasten.get(norm(t["an"]) + "_1")
    if not ziel:
        raise Hinweis(f"an=„{t['an']}“: Dieses Teil gibt es (noch) nicht. Es muss in der Liste VORHER stehen. Bisher: " + (", ".join(kasten) or "keines"))
    nn = norm(t.get("name") or "")
    vorn = any(x in nn for x in ("auge", "mund", "maul", "nase", "schnabel", "tuer", "fenster", "knopf", "anzeige", "bildschirm", "display", "lampe", "scheinwerfer", "griff"))
    seite = norm(t.get("seite") or ("vorne" if vorn else "oben"))
    ax, vz = next(((i, s) for k, (i, s) in {"oben": (2, 1), "unten": (2, -1), "vorn": (1, -1), "hinten": (1, 1), "links": (0, -1), "rechts": (0, 1)}.items() if k in seite), (2, 1))
    lo, hi = hk(v)
    tief = min((hi - lo)[ax], (ziel[1] - ziel[0])[ax]) * .04
    d = V((0, 0, 0))
    d[ax] = (ziel[1][ax] - tief - lo[ax]) if vz > 0 else (ziel[0][ax] + tief - hi[ax])
    if t.get("position") in (None, "", []):
        for i in range(3):
            if i != ax:
                d[i] = (ziel[0][i] + ziel[1][i] - lo[i] - hi[i]) / 2
    return [p + d for p in v]


def gespiegelt(a, b):
    """Ist Teil b schon das Spiegelbild (links/rechts) von Teil a?"""
    if formname(a.get("form")) != formname(b.get("form")):
        return False
    pa, pb = a.get("punkte"), b.get("punkte")
    if pa and pb:
        if len(pa) != len(pb):
            return False
        paare = [(vek(p, (0, 0, 0)), vek(q, (0, 0, 0))) for p, q in zip(pa, pb)]
    else:
        paare = [(vek(a.get("position"), (0, 0, 0)), vek(b.get("position"), (0, 0, 0)))]
    return all(abs(p.x + q.x) < .03 and abs(p.y - q.y) < .03 and abs(p.z - q.z) < .03 for p, q in paare) and any(abs(p.x) > .02 for p, _q in paare)


def ohne_doppelte(teile):
    """Kleine Modelle schreiben oft links UND rechts und setzen dazu spiegeln – dann entfällt das Spiegeln."""
    out = []
    for i, t in enumerate(teile):
        t = dict(t)
        if t.get("spiegeln"):
            try:
                doppelt = any(gespiegelt(t, u) for k, u in enumerate(teile) if k != i)
                mittig = not t.get("punkte") and norm(t["spiegeln"]) == "x" and abs(vek(t.get("position"), (0, 0, 0)).x) < .01
            except Hinweis:
                doppelt = mittig = False      # der Fehler wird gleich beim Bauen verständlich gemeldet
            if doppelt or mittig:
                t.pop("spiegeln")
        out.append(t)
    return out


def w_figur_bauen(a):
    """Fertige Vorlagen für Tiere, Vögel und Menschen: erzeugt Teile und baut sie mit modell_bauen."""
    art = norm(a.get("art") or "vierbeiner")
    niedlich = ja(a.get("niedlich"), False)
    K = 1.2 if niedlich else 1.0          # Kopfgröße
    A = 1.3 if niedlich else 1.0          # Augengröße
    vogel = any(x in art for x in ("vogel", "pinguin", "eule", "ente", "huhn", "kueken"))
    mensch = any(x in art for x in ("mensch", "figur", "person", "zwerg", "ritter", "kind"))
    haupt = a.get("farbe") or ("schwarz" if "pinguin" in art else "blau" if mensch else "braun")
    bauch = a.get("bauchfarbe") or ("dunkelblau" if mensch else "weiss")
    akz = a.get("akzentfarbe") or ("orange" if vogel else "dunkelbraun")
    farbe(haupt), farbe(bauch), farbe(akz)
    T = []

    def t(form, name, pos, gr, f, dreh=None, sp=False, haut=False, ob=None):
        T.append({"form": form, "name": name, "position": list(pos), "groesse": list(gr), "farbe": f, "drehung": dreh,
                  "spiegeln": "x" if sp else None, "koerper": haut, "oberflaeche": ob})

    def r(name, pts, dicke, f, sp=False, haut=True, ob=None):
        T.append({"form": "rohr", "name": name, "punkte": [list(p) for p in pts], "dicke": dicke, "farbe": f,
                  "spiegeln": "x" if sp else None, "koerper": haut, "oberflaeche": ob})

    def auf(c, gr, d, tiefe=1.0):
        """Punkt auf der Oberfläche eines Ellipsoids in Richtung d"""
        d = V(d).normalized()
        n = math.sqrt(sum((d[i] / (gr[i] / 2)) ** 2 for i in range(3)))
        return V(c) + d / n * tiefe

    def augen(c, gr, d, s):
        t("kugel", "auge", auf(c, gr, d), (s, s * .7, s * 1.15), a.get("augenfarbe") or "#18181c", sp=True, ob="glanz")
        p = auf(c, gr, d) + V((-s * .12, -s * .3, s * .28))
        t("kugel", "augenglanz", p, (s * .32, s * .25, s * .32), "weiss", sp=True, ob="glanz")
    ohren, schwanz = norm(a.get("ohren") or ""), norm(a.get("schwanz") or "")
    if mensch:
        kopf, kg = V((0, 0, 1.36)), V((.36, .36, .4)) * (1.15 if niedlich else .9)
        hautf = a.get("hautfarbe") or "haut"
        rf = a.get("ruestung")
        if not rf and "ritter" in art:
            rf = a.get("farbe") or "silber"
        if rf:
            farbe(rf)
        pm = "metall" if rf else None
        r("bein", [(.11, 0, .62), (.12, 0, .1)], [.19, .15], rf or bauch, True, False, pm)
        t("abgerundet", "schuh", (.12, -.05, .06), (.17, .3, .12), rf or akz, sp=True, ob=pm)
        t("abgerundet", "rumpf", (0, 0, .86), (.46, .28, .56), rf or haupt, ob=pm)
        t("quader", "guertel", (0, 0, .63), (.47, .29, .07), akz)
        r("arm", [(.2, 0, 1.06), (.34, 0, .86), (.37, -.06, .66)], [.16, .14, .12], rf or haupt, True, False, pm)
        t("kugel", "hand", (.375, -.07, .6), (.14, .14, .15), rf or hautf, sp=True, ob=pm)
        t("zylinder", "hals", (0, 0, 1.15), (.14, .14, .14), hautf)
        t("kugel", "kopf", kopf, kg, hautf)
        t("kugel", "nase", auf(kopf, kg, (0, -1, -.1)), (.06, .07, .06), hautf)
        augen(kopf, kg, (.38, -1, .12), .06 * A)
        helm = a.get("helm") or rf
        if helm and norm(helm) not in ("keine", "kein", "nein"):
            hz = kopf + V((0, .01, kg.z * .24))
            t("halbkugel", "helm", hz, (kg.x * 1.16, kg.y * 1.16, kg.z * .78), helm, ob="metall")
            t("torus", "helmrand", hz - V((0, 0, kg.z * .37)), (kg.x * 1.26, kg.y * 1.26, .06), helm, ob="metall")
            t("abgerundet", "helm_nasenschutz", kopf + V((0, -kg.y * .56, kg.z * .02)), (.045, .04, kg.z * .4), helm, ob="metall")
            r("helmbusch", [hz + V((0, -kg.y * .2, kg.z * .38)), hz + V((0, .03, kg.z * .62)), hz + V((0, kg.y * .5, kg.z * .42)), hz + V((0, kg.y * .78, 0))],
              [.03, .1, .09, .02], a.get("akzentfarbe") or "rot", False, False)
        elif norm(a.get("haarfarbe") or "braun") not in ("keine", "glatze"):
            t("halbkugel", "haare", kopf + V((0, .035, kg.z * .3)), (kg.x * 1.1, kg.y * 1.08, kg.z * .62), a.get("haarfarbe") or "braun", dreh=[-14, 0, 0])
        if rf:
            t("abgerundet", "brustplatte", (0, -.055, .95), (.42, .24, .34), rf, ob="metall")
            t("quader", "brustnaht", (0, -.178, .95), (.025, .02, .3), a.get("akzentfarbe") or "gold", ob="metall")
            t("kugel", "schulterpanzer", (.265, 0, 1.06), (.23, .26, .19), rf, sp=True, ob="metall")
            t("kugel", "knieschutz", (.115, -.07, .37), (.15, .11, .15), rf, sp=True, ob="metall")
        waffe = norm(a.get("waffe") or "")
        if waffe and "kein" not in waffe:
            hd = V((-.375, -.07, .6))
            wi = 58                              # Waffe zeigt schräg nach vorn oben
            ri = V((0, -math.sin(math.radians(wi)), math.cos(math.radians(wi))))

            def w_(form, n, s_, gr, f, ob="metall"):
                t(form, "waffe_" + n, hd + ri * s_, gr, f, dreh=[wi, 0, 0], ob=ob)
            if "stab" in waffe or "zauber" in waffe:
                r("waffe_stab", [(-.4, -.1, .03), (-.4, -.1, .8), (-.4, -.1, 1.62)], [.05, .05, .06], "holz", False, False)
                t("kugel", "waffe_kristall", (-.4, -.1, 1.7), (.17, .17, .17), a.get("waffenfarbe") or "hellblau", ob="leuchtend")
            elif "axt" in waffe or "beil" in waffe or "hammer" in waffe:
                w_("zylinder", "stiel", .2, (.045, .045, .86), "holz", None)
                if "hammer" in waffe:
                    w_("abgerundet", "kopf", .58, (.16, .34, .18), a.get("waffenfarbe") or "dunkelgrau")
                else:
                    t("zylinder", "waffe_blatt", hd + ri * .52, (.34, .34, .035), a.get("waffenfarbe") or "silber", dreh=[0, 90, 0], ob="metall")
                    t("zylinder", "waffe_ring", hd + ri * .52, (.1, .1, .07), "dunkelgrau", dreh=[0, 90, 0], ob="metall")
            elif "keule" in waffe:
                r("waffe_keule", [hd - ri * .12, hd + ri * .25, hd + ri * .6, hd + ri * .7], [.055, .08, .2, .1], "holz", False, False)
            else:
                w_("kugel", "knauf", -.13, (.06, .06, .06), "gold")
                w_("zylinder", "griff", 0, (.04, .04, .24), "dunkelbraun", None)
                w_("abgerundet", "parier", .12, (.22, .05, .045), "gold")
                w_("quader", "klinge", .46, (.075, .022, .68), a.get("waffenfarbe") or "silber")
                w_("pyramide", "spitze", .85, (.075, .022, .12), a.get("waffenfarbe") or "silber")
        if a.get("schild") and "kein" not in norm(a["schild"]):
            sm = V((.385, -.165, .7))
            t("zylinder", "schild", sm, (.54, .54, .05), a["schild"], dreh=[90, 0, 0])
            t("torus", "schildrand", sm, (.6, .6, .07), "silber", dreh=[90, 0, 0], ob="metall")
            t("kugel", "schildbuckel", sm - V((0, .03, 0)), (.17, .1, .17), "gold", ob="metall")
        if a.get("bart"):
            t("kugel", "bart", kopf + V((0, -kg.y * .4, -kg.z * .42)), (kg.x * .72, kg.y * .42, kg.z * .66), a["bart"])
        if a.get("umhang"):
            t("abgerundet", "umhang", (0, .2, .72), (.5, .05, .84), a["umhang"], dreh=[9, 0, 0])
        hals, hgr, hdreh = V((0, 0, 1.15)), .4, None
        typ, ORT = "mensch", {"bein": ["oberschenkel", "unterschenkel"], "schuh": ["fuss"], "rumpf": ["huefte", "brust"], "guertel": ["huefte"], "arm": ["oberarm", "unterarm"],
                              "hand": ["hand"], "hals": ["brust"], "schal": ["brust"], "kopf": ["kopf"], "nase": ["kopf"], "auge": ["kopf"], "haare": ["kopf"], "hut": ["kopf"],
                              "horn": ["kopf"], "fluegel": ["fluegel"], "helm": ["kopf"], "bart": ["kopf"], "brust": ["brust"], "schulter": ["brust"], "umhang": ["brust"],
                              "knie": ["unterschenkel"], "waffe": ["hand"], "schild": ["unterarm"]}
        KN = [("huefte", None, (0, 0, .62), (0, 0, .82), .25, 0), ("brust", "huefte", (0, 0, .82), (0, 0, 1.12), .25, 0), ("kopf", "brust", (0, 0, 1.17), (0, 0, 1.55), .22, 0),
              ("oberarm", "brust", (.21, 0, 1.06), (.34, 0, .86), .08, 1), ("unterarm", "oberarm", (.34, 0, .86), (.37, -.06, .66), .07, 1), ("hand", "unterarm", (.37, -.06, .66), (.38, -.08, .54), .08, 1),
              ("oberschenkel", "huefte", (.11, 0, .62), (.115, -.01, .36), .1, 1), ("unterschenkel", "oberschenkel", (.115, -.01, .36), (.12, 0, .1), .09, 1), ("fuss", "unterschenkel", (.12, 0, .1), (.12, -.2, .05), .1, 1)]
    elif vogel:
        kopf, kg = V((0, -.02, 1.02)), V((.5, .48, .46)) * (1.1 if niedlich else .9)
        t("kugel", "rumpf", (0, 0, .5), (.64, .58, .96), haupt, haut=True)
        t("kugel", "bauch", (0, -.075, .45), (.5, .5, .78), bauch, haut=True)
        t("kugel", "kopf", kopf, kg, haupt, haut=True)
        t("kugel", "gesicht", kopf + V((.1, -.115, -.02)), (kg.x * .46, kg.y * .62, kg.z * .62), bauch, sp=True, haut=True)
        t("kugel", "fluegel", (.35, .01, .56), (.1, .3, .62), haupt, dreh=[0, -16, 0], sp=True)
        t("kugel", "fuss", (.15, -.15, .04), (.2, .32, .09), akz, sp=True)
        t("kegel", "schnabel", auf(kopf, kg, (0, -1, -.15)) + V((0, -.05, 0)), (.15, .11, .2), akz, dreh=[90, 0, 0])
        augen(kopf, kg, (.42, -1, .2), .075 * A)
        t("kegel", "schwanz", (0, .3, .17), (.2, .1, .26), haupt, dreh=[-115, 0, 0])
        if ohren and "kein" not in ohren or "eule" in art:
            t("kegel", "ohr", kopf + V((kg.x * .3, 0, kg.z * .48)), (.12, .1, .2), haupt, dreh=[0, 18, 0], sp=True)
        hals, hgr, hdreh = V((0, -.01, .83)), .62, None
        typ, ORT = "vogel", {"fluegel": ["fluegel"], "fuss": ["fuss"], "schwanz": ["rumpf"], "schal": ["rumpf"]}
        KN = [("rumpf", None, (0, 0, .12), (0, 0, .78), .33, 0), ("kopf", "rumpf", (0, -.01, .84), (0, -.02, 1.2), .26, 0),
              ("fluegel", "rumpf", (.27, .01, .82), (.43, .01, .28), .1, 1), ("fuss", "rumpf", (.15, .02, .08), (.15, -.3, .04), .1, 1)]
    else:
        ohren = ohren or ("lang" if "hase" in art or "kaninchen" in art else "rund" if "baer" in art or "maus" in art else "spitz")
        schwanz = schwanz or ("kurz" if "hase" in art or "baer" in art else "duenn" if "katze" in art or "loewe" in art or "maus" in art or "drache" in art else "buschig")
        kopf, kg = V((0, -.6, .95)), V((.46, .44, .42)) * K
        t("kugel", "rumpf", (0, .1, .56), (.5, 1.02, .5), haupt, haut=True)
        t("kugel", "bauch", (0, .04, .47), (.4, .84, .4), bauch, haut=True)
        r("hals", [(0, -.22, .62), (0, -.52, .86)], [.36, .3], haupt)
        t("kugel", "kopf", kopf, kg, haupt, haut=True)
        for n, y in (("vorderbein", -.2), ("hinterbein", .4)):
            r(n, [(.15, y, .46), (.17, y - .01, .24), (.17, y - .02, .06)], [.23, .16, .15], haupt, True)
            t("kugel", "pfote_" + n, (.17, y - .06, .05), (.17, .22, .1), akz, sp=True)
        vorn = auf(kopf, kg, (0, -1, -.28))
        lang = "lang" in norm(a.get("schnauze") or "") or any(x in art for x in ("fuchs", "wolf", "drache", "pferd"))
        if lang:
            t("kegelstumpf", "schnauze", vorn + V((0, -.08, 0)), (.24, .19, .3), bauch, dreh=[90, 0, 0], haut=True)
            spitze = vorn + V((0, -.23, .04))
        else:
            t("kugel", "schnauze", vorn, (.25, .22, .18), bauch, haut=True)
            spitze = vorn + V((0, -.1, .04))
        t("kugel", "nase", spitze, (.08, .06, .06), "#201818", ob="glanz")
        augen(kopf, kg, (.45, -1, .22), .075 * A)
        if "kein" not in ohren:
            oben = auf(kopf, kg, (.6, .05, 1))
            if "lang" in ohren:
                r("ohr", [oben - V((0, 0, .05)), oben + V((.03, .02, .2)), oben + V((.06, .06, .42))], [.1, .14, .05], haupt, True, False)
            elif "rund" in ohren:
                t("kugel", "ohr", oben, (.18, .09, .18), haupt, sp=True)
            elif "haeng" in ohren or "schlapp" in ohren:
                t("kugel", "ohr", auf(kopf, kg, (1, .1, .3)), (.09, .18, .32), akz, dreh=[0, -12, 0], sp=True)
            else:
                t("pyramide", "ohr", oben + V((0, 0, .06)), (.17, .09, .24), haupt, dreh=[0, 14, 0], sp=True)
        if "busch" in schwanz:
            r("schwanz", [(0, .52, .62), (0, .88, .7), (0, 1.12, .92)], [.13, .28, .16], haupt)
            r("schwanzspitze", [(0, 1.1, .9), (0, 1.26, 1.08)], [.17, .03], bauch)
        elif "kurz" in schwanz:
            t("kugel", "schwanz", (0, .62, .64), (.18, .18, .18), bauch)
        elif "kein" not in schwanz:
            r("schwanz", [(0, .52, .62), (0, .85, .62), (0, 1.1, .82), (.06, 1.16, 1.08)], [.13, .1, .08, .05], haupt)
        hals, hgr, hdreh = V((0, -.4, .75)), .56, [50, 0, 0]
        typ, ORT = "vierbeiner", {"pfote_vorderbein": ["vorn_unten"], "pfote_hinterbein": ["hinten_unten"], "fluegel": ["fluegel"], "schal": ["hals"]}
        KN = [("rumpf", None, (0, .5, .58), (0, -.12, .58), .27, 0), ("hals", "rumpf", (0, -.16, .62), (0, -.5, .84), .18, 0), ("kopf", "hals", kopf + V((0, .12, -.08)), kopf + V((0, -.3, -.04)), .22 * K, 0)]
        for n, y in (("vorn", -.2), ("hinten", .4)):
            KN += [(n + "_oben", "rumpf", (.15, y, .48), (.17, y - .01, .25), .125, 1), (n + "_unten", n + "_oben", (.17, y - .01, .25), (.17, y - .03, .04), .1, 1)]
        if "kurz" in schwanz:
            KN.append(("schwanz1", "rumpf", (0, .54, .62), (0, .7, .66), .1, 0))
        elif "kein" not in schwanz:
            m1, e1 = ((0, .88, .7), (0, 1.26, 1.08)) if "busch" in schwanz else ((0, .85, .62), (.06, 1.16, 1.08))
            KN += [("schwanz1", "rumpf", (0, .56, .62), m1, .12, 0), ("schwanz2", "schwanz1", m1, e1, .12, 0)]
    if ja(a.get("fluegel")) and not vogel:
        y, z = (.16, .95) if mensch else (.05, .85)
        for n, dz, l in (("fluegel_oben", .16, .8), ("fluegel_unten", -.02, .58)):
            t("kugel", n, (.14 + l * .42, y, z + dz), (l, .34 if not mensch else .07, .07 if not mensch else .34), akz, dreh=[0, -28 if dz > .1 else -8, 0], sp=True)
        KN.append(("fluegel", "brust" if mensch else "rumpf", (.1, y, z + .02), (.9, y, z + .3), .25, 1))
    if a.get("hoerner") and "kein" not in norm(a["hoerner"]):
        p = auf(kopf, kg, (.38, 0, 1))
        r("horn", [p - V((0, 0, .04)), p + V((.05, .04, .14)), p + V((.05, -.02, .28))], [.09, .07, .01], "knochen", True, False)
    if a.get("schal"):
        t("torus", "schal", hals, (hgr, hgr, .17), a["schal"], dreh=hdreh)
        t("abgerundet", "schalende", hals + V((.1, -hgr * .42, -.14)), (.12, .06, .3), a["schal"], dreh=[-8, 0, 0])
    if a.get("hut"):
        p = auf(kopf, kg, (0, .05, 1))
        t("zylinder", "hutkrempe", p - V((0, 0, .02)), (kg.x * .92, kg.x * .92, .04), a["hut"])
        t("zylinder", "hut", p + V((0, 0, .12)), (kg.x * .58, kg.x * .58, .28), a["hut"])
    r_ = w_modell_bauen({"name": a.get("name") or "Figur", "teile": T, "position": a.get("position"), "detail": a.get("detail") or 1600,
                         "qualitaet": a.get("qualitaet") or "hoch"})
    r_.pop("TIPP", None)
    rig_merken(finde(r_["modell"])[1], typ, KN, ORT)
    hoch = zahl(a.get("hoehe"), 0)
    if hoch > 0:
        _art, col = finde(r_["modell"])
        w = wurzel(col)
        boden = r_["von"][2]
        w.scale = (hoch / max(r_["groesse"][2], .01),) * 3
        lo, _hi = bbox([o for o in col.objects if o.type == 'MESH'])
        w.location.z += boden - lo.z
        r_ = {**bericht(r_["modell"], col, r_["ersetzt"])}
    return r_


class Sammler:
    """Sammelt viele kleine Formen in einem Netz (Zähne, Krallen, Stacheln …)"""
    def __init__(s):
        s.v, s.f, s.i = [], [], []

    def dazu(s, v, f, i):
        o = len(s.v)
        s.v += v
        s.f += [tuple(o + k for k in p) for p in f]
        s.i += i if isinstance(i, list) else [i] * len(f)

    def zapfen(s, pts, rad, i, n=6, kante=False):
        """Horn/Zahn: Rohr mit Spitze; i = Material je Abschnitt; kante = bleibt eckig (Kristall)"""
        k = 1 if kante or len(pts) < 3 else Q["kette"]
        n = n if kante or not Q["n"] else 14
        v, f = rohr(pts, rad + [.001], n, k)
        ix = [i[min(j, len(i) - 1)] for j in range(len(pts) - 1) for _ in range(k * n)] + [i[0], i[-1]]
        s.dazu(v, f, ix)

    def ei(s, c, r, i, sub=2):
        v, f = ico(sub + 1 if Q["glatt"] else sub)
        s.dazu([V((c.x + 2 * p.x * r[0], c.y + 2 * p.y * r[1], c.z + 2 * p.z * r[2])) for p in v], f, i)

    def fertig(s, col, w, n, mats):
        if s.v:
            objekt(col, w, n, netz(n, s.v, s.f, mats, s.i))


def w_kreatur_bauen(a):
    rnd = random.Random(int(zahl(a.get("variante"), 7)))
    guete = qualitaet(a.get("qualitaet"))

    def faktor(k):
        return max(.6, min(1.6, zahl(a.get(k), 1)))
    KH, AD, BD = faktor("kopf"), faktor("arme"), faktor("bauch")
    haltung = norm(a.get("haltung") or "")
    zwei = "zwei" in haltung or "aufrecht" in haltung
    dz = .45 if zwei else 0
    augen = int(max(1, min(6, zahl(a.get("augen"), 4))))
    hoerner = norm(a.get("hoerner") or "gebogen")
    ruecken = norm(a.get("ruecken") or "kristalle")
    haut = farbe(a.get("farbe"), "petrol")
    bauch = farbe(a.get("bauchfarbe"), "beige")
    hornf, krist, augf = farbe(a.get("hornfarbe"), "knochen"), farbe(a.get("stachelfarbe"), "orange"), farbe(a.get("augenfarbe"), "gelb")
    HP = V((0, -.6, 2.9))
    up = V((0, 0, dz))

    def H(p):              # Kopf-Koordinaten mit Kopfgröße und Haltung verrechnen
        return HP + (V(p) - HP) * KH + up
    netze = []
    kugel = {s: ico(s) for s in (2, 3)}

    def ell(c, r, sub=3):
        v, f = kugel[sub]
        c = V(c)
        netze.append(([V((c.x + 2 * p.x * r[0], c.y + 2 * p.y * r[1], c.z + 2 * p.z * r[2])) for p in v], f))

    def glied(pts):
        for (p, ra), (q, rb) in zip(pts, pts[1:]):
            p, q = V(p), V(q)
            n = max(2, int((q - p).length / (.35 * min(ra, rb))) + 1)
            for i in range(n + 1):
                r = ra + (rb - ra) * i / n
                ell(p.lerp(q, i / n), (r, r, r), 2)
    ell((0, .25, 1.25 + dz), (.75, .65, .6))
    ell((0, .02, 1.75 + dz), (.95 * BD, .85 * BD, .8))
    ell((0, -.05, 2.45 + dz), (1.15, .85, .8))
    ell((0, .35, 2.9 + dz), (1, .75, .62))
    for c, r in (((0, -.95, 3.05), (.78, .75, .68)), ((0, -1.35, 2.95), (.66, .6, .38)), ((0, -1.28, 2.42), (.7, .7, .32))):
        ell(H(c), [x * KH for x in r])
    FING = [(-.3, 0), (0, -.08), (.28, .02)]
    ZEH = [(-.25, .03), (0, -.05), (.25, .05)]
    aus = .55 * max(0, AD - 1)          # dicke Arme weiter vom Bein weg, sonst verklebt die Haut
    hx, hy, hz = (1.85 + aus, -.45, 1.05 + dz) if zwei else (1.78, -.75, .68)
    for s in (1, -1):
        if augen % 2 == 0:
            glied([(H((s * .08, -1.52, 3.42)), .13 * KH), (H((s * .6, -1.15, 3.56)), .14 * KH)])
        if zwei:
            glied([((s * 1.1, .05, 2.8 + dz), .5 * AD), ((s * (1.68 + aus * .6), .15, 2.0 + dz), .33 * AD), ((s * (1.82 + aus), -.25, 1.4 + dz), .36 * AD), ((s * hx, hy, hz), .36 * AD)])
        else:
            glied([((s * 1.1, .05, 2.8), .56 * AD), ((s * 1.75, .2, 1.8), .36 * AD), ((s * 1.8, -.5, 1.05), .44 * AD), ((s * hx, hy, hz), .42 * AD)])
        for dx, dy in FING:
            glied([((s * (hx + dx), hy - .1 + dy, hz - .06), .2), ((s * (hx + dx * 1.15), hy - .45 + dy, hz - .28), .165), ((s * (hx + dx * 1.2), hy - .63 + dy, hz - .51), .14)])
        glied([((s * .55, .3, 1.2 + dz), .52), ((s * .85, -.15, .75 + dz * .6), .4), ((s * .78, .25, .3), .28), ((s * .8, -.3, .2), .25)])
        for dx, dy in ZEH:
            glied([((s * .8 + dx, -.3, .2), .2), ((s * .8 + dx * 1.2, -.68 + dy, .14), .14)])
    schwanz = ja(a.get("schwanz"), True)
    if schwanz:
        glied([((0, .6, 1.15 + dz), .46), ((.1, 1.35, .7 + dz * .6), .32), ((.5, 2, .42), .22), ((1.1, 2.4, .4), .15), ((1.6, 2.4, .62), .09)])
    C, CR = H((0, -1.8, 2.68)), V((.58, .85, .23)) * KH
    cv, cf = ico(3)
    cutter = ([V((C.x + 2 * p.x * CR.x, C.y + 2 * p.y * CR.y, C.z + 2 * p.z * CR.z)) for p in cv], cf)
    me = verschmelzen("koerper", netze, Q["kreatur"] * (2.6 if a.get("glut") and Q["glatt"] else 1), cutter)
    name, col, w, platz, ersetzt = neues_modell(a.get("name") or "Monster", a.get("position"))
    for m in (material(haut, "matt", .5), material(haut), material(haut, "matt", 1.6), material(bauch), material(bauch, "matt", .72),
              material((.16, .008, .015), "glanz")):
        me.materials.append(m)
    maul_hinten = H((0, -2, 0)).y
    if Q["glatt"]:
        dunkel, hell = tuple(c * .42 for c in haut), tuple(min(1, c * 1.5) for c in haut)

        def hautfarbe(c, n):
            q = V([(c[i] - C[i]) / CR[i] for i in range(3)]).length
            fleck = noise.noise(c * 2.6) * .16 + noise.noise(c * 7) * .07
            h = c.z / (3.6 + dz) + n.z * .22 + fleck
            f = misch(hell, haut, stufe(.1, .5, h))
            f = misch(f, dunkel, stufe(.62, 1.02, h))
            bz = c.z - dz
            breit = (.66 - .12 * abs(bz - 1.7)) * BD
            m = stufe(.1, .4, -n.y) * (1 - stufe(breit - .16, breit + .04, abs(c.x))) * stufe(.8, 1.05, bz) * (1 - stufe(2.15, 2.4, bz)) * stufe(.2, .35, -c.y)
            rippe = .82 + .18 * stufe(-.5, .3, math.sin(bz * 24))         # Bauchschuppen
            f = misch(f, tuple(x * rippe for x in bauch), m)
            return misch(f, (.16, .008, .015), (1 - stufe(1.04, 1.1, q)) if c.y > maul_hinten else 0)
        bemalen(me, name, haut, hautfarbe, farbe(a["glut"]) if a.get("glut") and "kein" not in norm(a["glut"]) else None)
    for p in me.polygons if not Q["glatt"] else ():
        c, n = p.center, p.normal
        p.use_smooth = False
        q = V([(c[i] - C[i]) / CR[i] for i in range(3)]).length
        h = c.z / (3.6 + dz) + n.z * .25 + rnd.uniform(-.17, .17)
        i = 2 if h < .28 else 1 if h < .8 else 0
        bz = c.z - dz
        if n.y < -.25 and abs(c.x) < (.62 - .12 * abs(bz - 1.7)) * BD and .85 < bz < 2.35 and -1.1 * BD < c.y < -.3:
            i = 3 if rnd.random() < .7 else 4
        if q < 1.06 and c.y > maul_hinten:
            i = 5
        p.material_index = i
    bvh = BVHTree.FromPolygons([v.co.copy() for v in me.vertices], [tuple(p.vertices) for p in me.polygons])

    def strahl(o, d):
        h = bvh.ray_cast(V(o), V(d).normalized())
        return (h[0], h[1]) if h[0] else (None, None)
    horn, spitze = material(hornf, "glanz"), material(hornf, "glanz", .16)
    # ---- Kopf
    if not hoerner.startswith(("kein", "ohne", "nein", "false")):
        S = Sammler()
        for s in (1, -1):
            if "kurz" in hoerner:
                S.zapfen([H((s * .42, -.9, 3.48)), H((s * .55, -.95, 3.8)), H((s * .58, -1.08, 4.1))], [.2 * KH, .15 * KH], [0, 1])
            elif "widder" in hoerner:
                S.zapfen([H(p) for p in ((s * .5, -.7, 3.45), (s * .95, -.4, 3.6), (s * 1.2, -.2, 3.3), (s * 1.25, -.5, 2.95), (s * 1.25, -.95, 2.95), (s * 1.3, -1.2, 3.2))],
                         [x * KH for x in (.25, .24, .21, .17, .11)], [0, 0, 0, 1], 7)
            else:
                S.zapfen([H(p) for p in ((s * .5, -.85, 3.4), (s * .9, -.78, 3.62), (s * 1.25, -.85, 3.95), (s * 1.4, -1.1, 4.35), (s * 1.3, -1.42, 4.65))],
                         [x * KH for x in (.24, .21, .16, .1)], [0, 0, 1], 7)
                S.zapfen([H(p) for p in ((s * .62, -1, 2.95), (s * .95, -.95, 2.95), (s * 1.15, -1.15, 3.05))], [.12 * KH, .08 * KH], [0], 5)
        h, _n = strahl(H((0, -6, 3.12)), (0, 1, 0))
        if h and augen % 2 == 0 and "kurz" not in hoerner:
            S.zapfen([h + V((0, .12, -.02)), h + V((0, -.12, .12)), h + V((0, -.2, .42))], [.13, .09], [0])
        S.fertig(col, w, "hoerner", [horn, spitze])
    S = Sammler()
    lage = {1: [(0, 3.28, .25)], 2: [(.33, 3.25, .16)], 3: [(.36, 3.23, .14), (0, 3.36, .13)], 4: [(.33, 3.25, .15), (.58, 3.16, .085)],
            5: [(.36, 3.23, .14), (0, 3.36, .12), (.6, 3.15, .08)], 6: [(.33, 3.25, .14), (.58, 3.16, .085), (.2, 3.55, .08)]}[augen]
    for x, z, r in lage:
        for s in ((1, -1) if x else (1,)):
            h, _n = strahl(H((s * x, -6, z)), (0, 1, 0))
            if h:
                r2 = r * KH
                S.ei(h + V((0, .03, 0)), (r2, r2, r2), 0)
                S.ei(h + V((0, .03 - r2 * .9, 0)), (r2 * .2, r2 * .22, r2 * .68), 1, 1)
    S.fertig(col, w, "augen", [material(augf, "leuchtend", .95), material((.004, .003, .003), "glanz")])
    if augen % 2 == 0 and not ja(a.get("freundlich")):
        S = Sammler()
        for s in (1, -1):
            S.zapfen([H(p) for p in ((s * .07, -1.72, 3.29), (s * .33, -1.7, 3.41), (s * .62, -1.42, 3.56), (s * .86, -1.1, 3.74))], [.1 * KH, .125 * KH, .1 * KH], [0])
        S.fertig(col, w, "brauen", [material(haut, "matt", .5)])
    if ja(a.get("zaehne"), True):
        S = Sammler()
        for k in range(9):
            b = math.radians(-72 + 18 * k)
            for oben in (0, 1):
                o = H((.5 * math.sin(b), -1.3 - (.52 if oben else .58) * math.cos(b), 2.68))
                h, _n = strahl(o, (0, 0, 1 if oben else -1))
                if not h or abs(h.z - o.z) > .35 * KH:
                    continue
                gross = k in ((2, 6) if oben else (1, 7))
                L = ((.34 if gross else .17) + rnd.uniform(-.02, .03)) * KH
                d = -1 if oben else 1
                S.zapfen([h - V((0, 0, .05 * d)), h + V((0, -.03, L * d))], [(.085 if gross else .06) * KH], [0], 5)
        S.fertig(col, w, "zaehne", [material(farbe("creme"), "glanz")])
    h, _n = strahl(H((0, -1.45, 2.68)), (0, 0, -1))
    if h:
        S = Sammler()
        S.ei(h + V((0, -.02, .03)), (.25 * KH, .42 * KH, .07), 0)
        S.fertig(col, w, "zunge", [material((.5, .05, .09), "glanz")])
    # ---- Krallen
    S = Sammler()
    for s in (1, -1):
        for dx, dy in FING:
            x, y = s * (hx + dx * 1.2), hy + dy
            S.zapfen([V((x, y - .67, hz - .48)), V((x, y - .85, hz - .52)), V((x, y - 1.05, hz - .66))], [.1, .075], [0], 5)
        for dx, dy in ZEH:
            x = s * .8 + dx * 1.2
            S.zapfen([V((x, -.74 + dy, .15)), V((x, -.88 + dy, .13)), V((x, -1.04 + dy, .02))], [.085, .06], [0], 5)
    S.fertig(col, w, "krallen", [spitze])
    # ---- Rücken
    if not ruecken.startswith(("kein", "ohne", "nein", "glatt", "false")):
        S = Sammler()
        stachel = "stachel" in ruecken or "dorn" in ruecken

        def zacke(p, n, L, r, lehne=V((0, .25, .35))):
            d = (n + lehne + V([rnd.uniform(-.15, .15) for _ in range(3)])).normalized()
            if stachel:
                S.zapfen([p - d * .14, p + d * L * .4, p + d * L], [r, r * .6], [1, 0])
            else:
                S.zapfen([p - d * .14, p + d * L * .25, p + d * L * .68, p + d * L], [r * .75, r, r * .72], [1, 0], kante=True)
        m = V((0, .1, 2.3 + dz))
        for x, g in ((0, 1), (.42, .68), (-.42, .68), (.8, .45), (-.8, .45)):
            for k, b in enumerate((74, 50, 26, 0)):
                if abs(x) > .7 and k in (0, 3):
                    continue
                d = V((0, math.cos(math.radians(b)), math.sin(math.radians(b))))
                p, n = strahl(m + V((x, 0, 0)) + d * 6, -d)
                if p:
                    zacke(p, n, g * (1.05 - .14 * abs(k - 1)) * rnd.uniform(.88, 1.1), .19 * g ** .6)
        for s in (1, -1):
            for x, y, L in ((1.25, .05, .5), (1.5, .15, .34)):
                p, n = strahl((s * x, y, 8), (0, 0, -1))
                if p and p.z > 2 + dz:
                    zacke(p, n, L, .12, V((s * .5, .1, .2)))
        if schwanz:
            for x, y, L in ((.05, 1.15, .42), (.25, 1.6, .34), (.6, 2.08, .27), (1, 2.33, .2)):
                p, n = strahl((x, y, 6), (0, 0, -1))
                if p:
                    zacke(p, n, L, .1)
        art = "matt" if stachel else "leuchtend"
        S.fertig(col, w, "ruecken", [material(krist, art), material(krist, art, .35)])
    objekt(col, w, "koerper", me)
    rf = a.get("ruestung")
    if rf and "kein" not in norm(rf):
        stahl, kante = material(farbe(rf), "panzerstahl"), material(farbe("#9a9ea4"), "metall")
        EL = V((1.68 + aus * .6, .15, 2 + dz)) if zwei else V((1.75, .2, 1.8))
        HG = V((1.84 + aus, -.3, 1.3 + dz)) if zwei else V((1.8, -.5, 1.05))
        for s in (1, -1):
            sd = "l" if s > 0 else "r"
            S = Sammler()
            for stufe_, (gr, hz) in enumerate((((.8, .84, .62), 2.86), ((.72, .76, .5), 2.62))):      # zwei überlappende Schulterplatten
                v, f = schale((s * (1.16 + .16 * stufe_), .04, hz + dz), gr, lambda d: 84 + 5 * math.sin(math.radians(d) * 5), lambda p: noise.noise(p * 3) * .025, .07)
                S.dazu(v, f, 0)
            for y, L in ((-.36, .42), (.04, .62), (.42, .42)):
                p0 = V((s * 1.42, y, 3.3 + dz))
                S.zapfen([p0 - V((s * .06, 0, .16)), p0 + V((s * .16, 0, L * .5)), p0 + V((s * .22, 0, L))], [.14, .09], [1], 8)
            S.fertig(col, w, "schulterpanzer_" + sd, [stahl, kante])
            S = Sammler()
            e, h_ = V((EL.x * s, EL.y, EL.z)), V((HG.x * s, HG.y, HG.z))
            v, f = rohr([e.lerp(h_, .22), e.lerp(h_, .6), e.lerp(h_, .98)], [.47 * AD, .5 * AD, .52 * AD], 24 if Q["n"] else 10)
            S.dazu(v, f, 0)
            for u in (.24, .96):
                v, f = rohr([e.lerp(h_, u - .05), e.lerp(h_, u + .05)], [.54 * AD, .54 * AD], 24 if Q["n"] else 10)
                S.dazu(v, f, 1)
            for u in (.4, .62, .82):
                p0 = e.lerp(h_, u) + V((s * .44 * AD, .08, 0))
                S.zapfen([p0, p0 + V((s * .34, .06, .06))], [.1], [1], 8)
            S.fertig(col, w, "armschiene_" + sd, [stahl, kante])
        S = Sammler()
        v, f = rohr([V((0, .1, 1.2 + dz)), V((0, .1, 1.46 + dz))], [1, 1], 40 if Q["n"] else 14)
        S.dazu([V((p.x * 1.02 * max(1, BD), .1 + (p.y - .1) * .88 * max(1, BD), p.z)) for p in v], f, 0)
        for k in range(12):
            b = 2 * math.pi * k / 12
            p0 = V((1.02 * max(1, BD) * math.cos(b), .1 + .88 * max(1, BD) * math.sin(b), 1.33 + dz))
            S.ei(p0, (.075, .075, .075), 1, 1)
        S.fertig(col, w, "guertel", [material(farbe("#3a2416"), "matt"), kante])
        S = Sammler()                                       # Totenschädel als Schnalle
        y0 = .1 - .88 * max(1, BD) - .06
        S.ei(V((0, y0, 1.4 + dz)), (.2, .13, .19), 0)
        S.ei(V((0, y0 - .02, 1.22 + dz)), (.12, .1, .1), 0)
        for s in (1, -1):
            S.ei(V((s * .08, y0 - .1, 1.39 + dz)), (.052, .05, .06), 1, 1)
        S.fertig(col, w, "guertelschaedel", [material(farbe("knochen"), "glanz"), material((.004, .003, .003), "glanz")])
    col["qualitaet"] = guete
    kn = [("huefte", None, (0, .25, 1.2 + dz), (0, .05, 1.9 + dz), .85, 0), ("brust", "huefte", (0, .05, 1.9 + dz), (0, .05, 2.95 + dz), 1.0, 0),
          ("kopf", "brust", H((0, -.5, 3.0)), H((0, -1.6, 3.12)), .72 * KH, 0), ("kiefer", "kopf", H((0, -.8, 2.5)), H((0, -1.85, 2.4)), .4 * KH, 0)]
    if zwei:
        kn += [("oberarm", "brust", (1.1, .05, 2.8 + dz), (1.68 + aus * .6, .15, 2 + dz), .46 * AD, 1), ("unterarm", "oberarm", (1.68 + aus * .6, .15, 2 + dz), (1.84 + aus, -.3, 1.3 + dz), .38 * AD, 1),
               ("hand", "unterarm", (1.84 + aus, -.3, 1.3 + dz), (hx, hy - .5, hz - .35), .42, 1)]
    else:
        kn += [("oberarm", "brust", (1.1, .05, 2.8), (1.75, .2, 1.8), .5 * AD, 1), ("unterarm", "oberarm", (1.75, .2, 1.8), (1.8, -.5, 1.05), .42 * AD, 1),
               ("hand", "unterarm", (1.8, -.5, 1.05), (1.78, -1.25, .3), .44, 1)]
    kn += [("oberschenkel", "huefte", (.55, .3, 1.2 + dz), (.85, -.15, .75 + dz * .6), .5, 1), ("unterschenkel", "oberschenkel", (.85, -.15, .75 + dz * .6), (.78, .25, .3), .38, 1),
           ("fuss", "unterschenkel", (.78, .25, .3), (.8, -.75, .14), .3, 1)]
    if schwanz:
        kn += [("schwanz1", "huefte", (0, .75, 1.1 + dz), (.1, 1.35, .7 + dz * .6), .42, 0), ("schwanz2", "schwanz1", (.1, 1.35, .7 + dz * .6), (.5, 2, .42), .3, 0),
               ("schwanz3", "schwanz2", (.5, 2, .42), (1.6, 2.4, .62), .22, 0)]
    rig_merken(col, "riese" if zwei else "gorilla", kn, {"zunge": ["kiefer"], "augen": ["kopf"], "brauen": ["kopf"], "hoerner": ["kopf"],
               "armschiene": ["unterarm"], "schulterpanzer": ["brust"], "guertel": ["huefte"]})
    if ja(a.get("sockel")):
        S = Sammler()
        N = 18

        def ring(r, z, j):
            return [V((math.cos(2 * math.pi * i / N) * r * rnd.uniform(1 - j, 1 + j), .45 + math.sin(2 * math.pi * i / N) * r * rnd.uniform(1 - j, 1 + j), z)) for i in range(N)]
        rs = [ring(2.2, -.85, .1), ring(3.1, -.5, .08), ring(3.25, -.16, .04), ring(2.95, 0, .02)]
        f = [(j * N + i, j * N + (i + 1) % N, (j + 1) * N + (i + 1) % N, (j + 1) * N + i) for j in range(3) for i in range(N)]
        f += [tuple(reversed(range(N))), tuple(range(3 * N, 4 * N))]
        S.dazu([p for r in rs for p in r], f, [0] * N * 2 + [1] * N + [0, 1])
        S.fertig(col, w, "sockel", [material(farbe("stein"), "matt", .6), material(farbe("gras"), "matt", .6)])
    lo, hi = bbox([o for o in col.objects if o.type == 'MESH'])
    w.scale = (max(.05, zahl(a.get("hoehe"), 4)) / (hi.z - lo.z),) * 3
    platzieren(col, w, platz)
    return {**bericht(name, col, ersetzt), "qualitaet": guete}


def schale(mitte, r, rand, hoehe=None, dicke=.1, schub=0):
    """Gewölbte Panzerplatte als Kuppel mit Innenseite. rand(u) = Öffnungswinkel in Grad je Richtung (u=-90 ist vorne),
    hoehe(p) = zusätzliche Erhebung an der Stelle p."""
    N, M = (144, 52) if Q["n"] else (26, 8)
    v, f = [], []
    for lage in (0, 1):
        for j in range(M + 1):
            for i in range(N):
                u = 2 * math.pi * i / N
                a = math.radians(rand(math.degrees(u))) * max(j / M, .004)
                n = V((math.sin(a) * math.cos(u), math.sin(a) * math.sin(u), math.cos(a)))
                p = V((mitte[0] + r[0] * n.x, mitte[1] + r[1] * n.y + schub * max(0, n.z), mitte[2] + r[2] * n.z))
                if lage == 0:
                    v.append(p + n * (hoehe(p) if hoehe else 0))
                else:
                    v.append(p - n * dicke * (1 - .55 * (j / M) ** 4))
    K = N * (M + 1)
    for j in range(M):
        for i in range(N):
            a, b, c, d = j * N + i, j * N + (i + 1) % N, (j + 1) * N + (i + 1) % N, (j + 1) * N + i
            f.append((a, d, c, b))
            f.append((K + a, K + b, K + c, K + d))
    for i in range(N):
        a, b = M * N + i, M * N + (i + 1) % N
        f.append((a, K + a, K + b, b))
    f.append(tuple(range(N)))
    f.append(tuple(K + i for i in reversed(range(N))))
    return v, f


def scheibe_weg(netze, f):
    """TRELLIS erfindet manchmal eine große Bodenscheibe. Sie kommt weg, wenn das Motiv ohne sie besser zu den Maßen im Bild passt."""
    import bmesh
    import numpy as np
    if len(netze) != 1 or not f.get("seiten"):
        return False
    me = netze[0].data
    co = np.empty(len(me.vertices) * 3, 'f')
    me.vertices.foreach_get("co", co)
    co = co.reshape(-1, 3)
    lo, gr = co.min(0), np.maximum(np.ptp(co, 0), 1e-6)
    h = (co[:, 2] - lo[2]) / gr[2]
    for s in range(1, 16):
        rest = np.ptp(co[h > s / 100], 0)
        if rest[0] * rest[1] < .45 * gr[0] * gr[1]:
            break
    else:
        return False
    fehler = lambda g: abs(math.log(max(g[0], g[1]) / g[2] / f["seiten"]))
    if fehler(rest) > fehler(gr) - .25:
        return False
    bm = bmesh.new()
    bm.from_mesh(me)
    r = bmesh.ops.bisect_plane(bm, geom=bm.verts[:] + bm.edges[:] + bm.faces[:], plane_co=(0, 0, lo[2] + gr[2] * (s + .4) / 100), plane_no=(0, 0, 1), clear_inner=True)
    bmesh.ops.holes_fill(bm, edges=[e for e in r["geom_cut"] if isinstance(e, bmesh.types.BMEdge) and e.is_boundary], sides=0)
    bm.to_mesh(me)
    bm.free()
    me.update()
    return True


def blickrichtung(netze, f):
    """Aus welcher Richtung zeigt das Bild das Modell? Vergleicht Umriss und Farben rundherum. Ergebnis: Drehung in 90°-Schritten, damit es nach vorne schaut."""
    import numpy as np
    if not f.get("umriss") or not f.get("bild"):
        return 0, {}
    o = max(netze, key=lambda x: len(x.data.polygons))
    me = o.data
    n = len(me.polygons)
    p, start = np.empty(n * 3, 'f'), np.empty(n, 'i')
    me.polygons.foreach_get("center", p)
    me.polygons.foreach_get("loop_start", start)
    p = p.reshape(-1, 3)
    p = p - (p.min(0) + p.max(0)) / 2
    tex = next((k.image for m in me.materials if m and m.node_tree for k in m.node_tree.nodes if k.type == 'BSDF_PRINCIPLED'
                for l in k.inputs['Base Color'].links for k in [l.from_node] if k.type == 'TEX_IMAGE' and k.image), None)
    if tex is None or not me.uv_layers:
        return 0, {}

    def pixel(im):
        b, h = im.size
        a = np.empty(b * h * 4, 'f')
        im.pixels.foreach_get(a)
        return a.reshape(h, b, 4)[..., :3]
    uv = np.empty(len(me.loops) * 2, 'f')
    me.uv_layers[0].data.foreach_get("uv", uv)
    uv = uv.reshape(-1, 2)[start]
    px = pixel(tex)
    farbe_ = px[(uv[:, 1] * px.shape[0]).astype(int).clip(0, px.shape[0] - 1), (uv[:, 0] * px.shape[1]).astype(int).clip(0, px.shape[1] - 1)]
    im = bpy.data.images.load(f["bild"])
    a = pixel(im)
    bpy.data.images.remove(im)
    K = 48
    a = a[:, :a.shape[1] // 2][::-1]                # links das Motiv; Zeile 0 = oben
    s = a.shape[0] // 64
    bild = a[:s * 64, :s * 64].reshape(64, s, 64, s, 3).mean((1, 3))
    ix = (np.arange(K) + .5) * 64 / K
    ix = ix.astype(int)
    bild = bild[ix][:, ix]
    ref = np.array([c == "1" for c in f["umriss"]]).reshape(64, 64)[ix][:, ix]
    if ref.any():
        f["_bunt"] = float(np.ptp(bild[ref], axis=1).mean())
    werte = {}
    for grad in range(0, 360, 15):
        w = math.radians(grad)
        x, y = p[:, 0] * math.cos(w) - p[:, 1] * math.sin(w), p[:, 0] * math.sin(w) + p[:, 1] * math.cos(w)
        for neig in (0, 15, 30):
            t = math.radians(neig)
            z, tief = p[:, 2] * math.cos(t) + y * math.sin(t), y * math.cos(t) - p[:, 2] * math.sin(t)
            bx, bz = max(np.ptp(x), 1e-6), max(np.ptp(z), 1e-6)
            i = ((z.max() - z) / bz * (K - .01)).astype(int) * K + ((x - x.min()) / bx * (K - .01)).astype(int)
            reihe = np.argsort(-tief)               # hinten zuerst, vorne überschreibt
            vorn = np.full(K * K, -1)
            vorn[i[reihe]] = reihe
            vorn = vorn.reshape(K, K)
            g = vorn >= 0
            beide = g & ref
            if beide.sum() < 50:
                continue
            deck = beide.sum() / (g | ref).sum()
            c1, c2 = farbe_[vorn[beide]], bild[beide]
            c1, c2 = c1 - c1.mean(0), c2 - c2.mean(0)
            gleich = float((c1 * c2).sum() / max(1e-6, math.sqrt((c1 ** 2).sum() * (c2 ** 2).sum())))
            form = min(1, abs(math.log(bx / bz / max(f["seiten"], .01))))
            werte[grad] = max(werte.get(grad, -9), deck + .6 * gleich - .5 * form)
    if not werte:
        return 0, {}
    sektor = {k: max(werte.get((k + d) % 360, -9) for d in (-45, -30, -15, 0, 15, 30, 45)) for k in (0, 90, 180, 270)}
    bester = max(werte, key=werte.get)
    k = min((0, 90, 180, 270), key=lambda q: (abs((bester - q + 180) % 360 - 180), q))
    return (k if werte[bester] > sektor[0] + .05 else 0), {"bester": bester, **{str(q): round(float(v), 2) for q, v in sektor.items()}}


def farben_richten(netze, f):
    """TRELLIS malt manche Motive viel zu dunkel. Passt der Umriss von vorne zum Bild, kommen die Farben direkt aus dem Bild, sonst nur die Helligkeit."""
    import numpy as np
    o = max(netze, key=lambda x: len(x.data.polygons))
    me = o.data
    mat = me.materials[0] if me.materials else None
    bs = next((n for n in mat.node_tree.nodes if n.type == 'BSDF_PRINCIPLED'), None) if mat and mat.node_tree else None
    ein = bs.inputs['Base Color'] if bs else None
    tex = ein.links[0].from_node if ein and ein.links else None
    if tex is None or tex.type != 'TEX_IMAGE' or not tex.image or not me.uv_layers or not f.get("mittel"):
        return None
    n = len(me.polygons)
    mitte, normale, flaeche, start = np.empty(n * 3, 'f'), np.empty(n * 3, 'f'), np.empty(n, 'f'), np.empty(n, 'i')
    me.polygons.foreach_get("center", mitte)
    me.polygons.foreach_get("normal", normale)
    me.polygons.foreach_get("area", flaeche)
    me.polygons.foreach_get("loop_start", start)
    mitte, normale = mitte.reshape(-1, 3), normale.reshape(-1, 3)
    uv = np.empty(len(me.loops) * 2, 'f')
    me.uv_layers[0].data.foreach_get("uv", uv)
    uv = uv.reshape(-1, 2)
    im = tex.image
    B, H = im.size
    px = np.empty(B * H * 4, 'f')
    im.pixels.foreach_get(px)
    px = px.reshape(H, B, 4)
    w = uv[start]
    probe = px[(w[:, 1] * H).astype(int).clip(0, H - 1), (w[:, 0] * B).astype(int).clip(0, B - 1), :3]
    ist = float((probe.mean(1) * flaeche).sum() / max(flaeche.sum(), 1e-9))
    soll = sum(f["mittel"]) / 3
    hell = ist / max(soll, .01)
    co = np.empty(len(me.vertices) * 3, 'f')
    me.vertices.foreach_get("co", co)
    co = co.reshape(-1, 3)
    lo, hi = co.min(0), co.max(0)
    gr = np.maximum(hi - lo, 1e-6)
    u = lambda p: np.stack([(p[:, 0] - lo[0]) / gr[0], (p[:, 2] - lo[2]) / gr[2]], 1)
    g = np.zeros((64, 64), bool)
    for p in (u(co), u(mitte)):
        g[(63 - (p[:, 1] * 63.99).astype(int)).clip(0, 63), (p[:, 0] * 63.99).astype(int).clip(0, 63)] = True
    ref = np.array([c == "1" for c in f["umriss"]]).reshape(64, 64)
    deckung = float((g & ref).sum() / max(1, (g | ref).sum()))
    form = float(gr[0] / gr[2] / max(f["seiten"], .01))
    info = {"helligkeit": round(hell, 2), "umriss": round(deckung, 2)}
    nt = mat.node_tree
    if hell < .5 and deckung > .78 and .8 < form < 1.25:
        alt = me.uv_layers[0].name
        for k in nt.nodes:                       # Normalmap bleibt auf der alten Abwicklung
            if k.type == 'NORMAL_MAP':
                k.uv_map = alt
        schicht = me.uv_layers.new(name="Bildfarbe")
        v = np.empty(len(me.loops), 'i')
        me.loops.foreach_get("vertex_index", v)
        anzahl = np.empty(n, 'i')
        me.polygons.foreach_get("loop_total", anzahl)
        q = u(co)[v].clip(.002, .998)
        hinten = np.repeat(normale[:, 1] > -.35, anzahl)
        q[:, 0] = q[:, 0] * .5 + np.where(hinten, .5, 0)
        schicht.data.foreach_set("uv", q.astype('f').ravel())
        for k in [k for k in nt.nodes if k.type == 'TEX_IMAGE' and k != tex and not k.inputs['Vector'].links]:
            um = nt.nodes.new('ShaderNodeUVMap')
            um.uv_map = alt
            nt.links.new(um.outputs[0], k.inputs['Vector'])
        neu = bpy.data.images.load(f["bild"])
        neu.pack()
        tex.image = neu
        um = nt.nodes.new('ShaderNodeUVMap')
        um.uv_map = "Bildfarbe"
        nt.links.new(um.outputs[0], tex.inputs['Vector'])
        for name, wert in (("Metallic", 0), ("Roughness", .5)):
            for l in list(bs.inputs[name].links):
                nt.links.remove(l)
            bs.inputs[name].default_value = wert
        info["farben"] = "aus dem Bild übernommen"
        return info
    tun = []
    if hell < .85:
        g_ = min(1 / max(hell, .01), 2.6)
        c = px[..., :3]
        px[..., :3] = c * g_ / (1 + c * (g_ - 1))
        probe = probe * g_ / (1 + probe * (g_ - 1))
        tun.append("aufgehellt")
    bunt = f.get("_bunt", 0) / max(float((np.ptp(probe, axis=1) * flaeche).sum() / max(flaeche.sum(), 1e-9)), .02)
    if bunt > 1.15:                               # blasser als das Bild: Farbkraft angleichen
        grau = px[..., :3].mean(2, keepdims=True)
        px[..., :3] = (grau + (px[..., :3] - grau) * min(bunt, 1.9)).clip(0, 1)
        info["buntheit"] = round(bunt, 2)
        tun.append("kräftiger")
    if tun:
        im.pixels.foreach_set(px.ravel())
        im.update()
        im.pack()
        info["farben"] = " und ".join(tun)
    return info


def w_glb_laden(a):
    """GLB (aus Bild → 3D) als Agenten-Modell in die Szene holen, auf Höhe skalieren und auf den Boden stellen"""
    vl = bpy.context.view_layer
    aktiv, gewaehlt = vl.objects.active and vl.objects.active.name, {o.name for o in vl.objects if o.select_get()}
    vorher = set(bpy.data.objects)
    bpy.ops.import_scene.gltf(filepath=a["_datei"])
    neu = [o for o in bpy.data.objects if o not in vorher]
    netze = [o for o in neu if o.type == 'MESH']
    if not netze:
        for o in neu:
            bpy.data.objects.remove(o)
        raise Hinweis("Die Datei enthält kein 3D-Netz.")
    vl.update()
    name, col, w, platz, ersetzt = neues_modell(a.get("name") or "Modell", a.get("position"))
    for i, o in enumerate(netze):
        m = o.matrix_world.copy()
        o.parent = None
        o.data.transform(m)                    # Achsen- und Größenumrechnung fest ins Netz übernehmen
        o.matrix_world = Matrix()
        for c in list(o.users_collection):
            c.objects.unlink(o)
        col.objects.link(o)
        o.parent = w
        o["teil"] = "modell" if i == 0 else f"modell_{i + 1}"
        o.name = f"{w.name}_{o['teil']}"
    for o in neu:
        if o not in netze:
            bpy.data.objects.remove(o)
    vl.update()                                # sonst stehen gelöschte Objekte noch als None in der Liste
    for o in [o for o in vl.objects if o]:
        o.select_set(o.name in gewaehlt)
    vl.objects.active = vl.objects.get(aktiv) if aktiv else None
    vorlage = a.get("_farben") or {}
    extra = {}
    if scheibe_weg(netze, vorlage):
        extra["bodenscheibe"] = "entfernt"
    grad, werte = blickrichtung(netze, vorlage)
    if grad:
        for o in netze:
            o.data.transform(Matrix.Rotation(math.radians(grad), 4, 'Z'))
        extra["gedreht"] = grad
    if a.get("_pruefen"):
        extra["blick"] = werte
    lo, hi = bbox(netze)
    mitte = (lo + hi) / 2
    for o in netze:
        o.data.transform(Matrix.Translation((-mitte.x, -mitte.y, -lo.z)))
    for o in netze:
        o.data.update()
    info = farben_richten(netze, a["_farben"]) if a.get("_farben") else None
    w.scale = (max(.05, zahl(a.get("hoehe"), 2)) / max((hi - lo).z, .001),) * 3
    vl.update()
    platzieren(col, w, platz)
    vl.update()
    if not a.get("position"):                  # am Platz eines ersetzten Modells: trotzdem auf den Boden
        w.location.z -= bbox(netze)[0].z
        vl.update()
    col["qualitaet"] = "hoch"
    col["herkunft"] = "bild3d"
    return {**bericht(name, col, ersetzt), **({"farbkorrektur": info} if info else {}), **extra}


def w_mech_bauen(a):
    """Schwerer Kampfmech: Panzerplatten über dunkler Mechanik, Reaktor, Visier, Waffenarme, Schulterwaffen."""
    F, A = a.get("farbe") or "#4a5238", a.get("akzentfarbe") or "#8a1c14"
    L = a.get("leuchtfarbe") or "#ff5a14"
    D, M = "#24262a", "#8d9298"                # dunkle Mechanik, blanker Stahl
    farbe(F), farbe(A), farbe(L)
    B = {"leicht": .84, "schwer": 1.16}.get(norm(a.get("bauart") or ""), 1.0)          # Breite
    T = []

    def t(form, name, pos, gr, f, ob="panzerstahl", dreh=None, sp=True, **k):
        T.append({"form": form, "name": name, "position": [pos[0] * B, pos[1], pos[2]], "groesse": [gr[0] * (B if abs(pos[0]) < .01 else (1 + B) / 2), gr[1], gr[2]],
                  "farbe": f, "oberflaeche": ob, "drehung": dreh, "spiegeln": "x" if sp else None, **k})

    def r(name, pts, dicke, f, ob="metall", sp=True):
        T.append({"form": "rohr", "name": name, "punkte": [[x * B, y, z] for x, y, z in pts], "dicke": dicke, "farbe": f, "oberflaeche": ob, "spiegeln": "x" if sp else None})
    LE = "leuchtend"
    # ---- Beine
    t("abgerundet", "fuss_sohle", (.46, -.12, .1), (.44, .82, .2), D)
    t("abgerundet", "fuss_kappe", (.46, -.28, .24), (.36, .42, .18), F, dreh=[14, 0, 0])
    for x in (.34, .46, .58):
        t("pyramide", f"fuss_kralle{int(x * 100)}", (x, -.6, .09), (.11, .12, .24), M, "metall", [90, 0, 0])
    t("abgerundet", "fuss_ferse", (.46, .3, .16), (.22, .16, .26), M, "metall")
    t("zylinder", "fuss_gelenk", (.46, 0, .32), (.24, .24, .36), D, "metall", [0, 90, 0])
    t("abgerundet", "bein_unten_kern", (.46, 0, .64), (.3, .34, .64), D)
    t("abgerundet", "bein_unten_schiene", (.46, -.18, .64), (.36, .16, .62), F, dreh=[-7, 0, 0])
    t("quader", "bein_unten_streifen", (.46, -.272, .6), (.06, .02, .4), A, dreh=[-7, 0, 0])
    t("abgerundet", "bein_unten_seite", (.65, .02, .66), (.07, .32, .5), F)
    r("bein_unten_kolben", [(.38, .24, .36), (.38, .26, .9)], [.07, .05], M)
    r("bein_unten_kolben_b", [(.54, .24, .36), (.54, .26, .9)], [.07, .05], M)
    t("zylinder", "bein_unten_knie", (.45, -.03, 1.0), (.3, .3, .42), D, "metall", [0, 90, 0])
    t("abgerundet", "bein_unten_kniekappe", (.46, -.22, 1.03), (.3, .14, .3), F, dreh=[10, 0, 0])
    t("kegel", "bein_unten_dorn", (.46, -.38, 1.1), (.11, .11, .32), M, "metall", [68, 0, 0])
    t("abgerundet", "bein_oben_kern", (.42, 0, 1.3), (.32, .36, .52), D)
    t("abgerundet", "bein_oben_platte", (.44, -.18, 1.32), (.34, .12, .42), F, dreh=[5, 0, 0])
    t("abgerundet", "bein_oben_seite", (.62, 0, 1.34), (.1, .4, .46), F, dreh=[0, -7, 0])
    # ---- Hüfte und Rumpf
    t("abgerundet", "huefte_kern", (0, 0, 1.56), (.72, .48, .3), D, sp=False)
    t("abgerundet", "huefte_schurz", (0, -.28, 1.45), (.26, .1, .44), F, dreh=[8, 0, 0], sp=False)
    t("abgerundet", "huefte_klappe", (.26, -.26, 1.5), (.2, .08, .32), A, dreh=[8, -6, 0])
    t("zylinder", "huefte_taille", (0, 0, 1.78), (.42, .4, .3), D, "metall", sp=False)
    for i in range(3):
        t("torus", f"huefte_balg{i + 1}", (0, 0, 1.7 + i * .075), (.5, .48, .07), M, "metall", sp=False)
    t("abgerundet", "rumpf_kern", (0, .02, 2.16), (1.04, .66, .66), D, sp=False)
    t("abgerundet", "rumpf_brust", (.27, -.29, 2.27), (.5, .26, .42), F, dreh=[-9, 0, 10])
    t("abgerundet", "rumpf_flanke", (.46, -.02, 2.05), (.2, .56, .44), F, dreh=[0, 9, 0])
    t("abgerundet", "rumpf_bauch", (0, -.31, 1.97), (.42, .16, .26), A, sp=False)
    for i in range(4):
        t("quader", f"rumpf_lueftung{i + 1}", (.32, -.36, 1.92 + i * .055), (.2, .05, .022), "#0c0c0e", None, [0, 0, 10])
    t("torus", "rumpf_reaktorring", (0, -.42, 2.24), (.36, .36, .12), M, "metall", [90, 0, 0], False)
    t("zylinder", "rumpf_reaktor", (0, -.43, 2.24), (.2, .2, .08), L, LE, [90, 0, 0], False)
    t("abgerundet", "rumpf_kragen", (0, 0, 2.54), (.62, .5, .14), F, sp=False)
    t("abgerundet", "rumpf_tank", (0, .42, 2.22), (.74, .3, .6), D, sp=False)
    t("quader", "rumpf_tankstreifen", (0, .575, 2.22), (.5, .02, .08), A, sp=False)
    t("kegelstumpf", "rumpf_duese", (.22, .5, 1.84), (.26, .26, .28), M, "metall", oben=.6)
    t("zylinder", "rumpf_duesenglut", (.22, .5, 1.71), (.18, .18, .04), L, LE)
    r("rumpf_auspuff", [(.3, .46, 2.4), (.33, .5, 2.74), (.36, .6, 2.98)], [.12, .11, .13], M)
    # ---- Kopf
    t("abgerundet", "kopf_schale", (0, -.04, 2.74), (.36, .44, .32), F, sp=False)
    t("abgerundet", "kopf_stirn", (0, -.23, 2.84), (.34, .14, .1), F, dreh=[-18, 0, 0], sp=False)
    t("quader", "kopf_visier", (0, -.262, 2.755), (.28, .04, .055), L, LE, sp=False)
    t("abgerundet", "kopf_kiefer", (0, -.22, 2.62), (.2, .18, .14), M, "metall", sp=False)
    for i in (-1, 0, 1):
        t("quader", f"kopf_grill{i + 2}", (i * .05, -.315, 2.62), (.02, .02, .09), "#0c0c0e", None, sp=False)
    t("abgerundet", "kopf_wange", (.185, -.12, 2.68), (.06, .3, .2), A, dreh=[0, 0, 6])
    t("quader", "kopf_kamm", (0, -.02, 2.95), (.045, .4, .14), A, dreh=[-8, 0, 0], sp=False)
    r("kopf_horn", [(.16, -.06, 2.84), (.3, -.02, 2.98), (.34, -.12, 3.24)], [.09, .07, .01], M)
    # ---- Schultern und Arme
    t("kugel", "schulter_gelenk", (.64, 0, 2.3), (.36, .36, .36), D, "metall")
    t("abgerundet", "schulter_platte", (.86, 0, 2.5), (.58, .74, .36), F, dreh=[0, 15, 0])
    t("abgerundet", "schulter_kante", (.91, 0, 2.31), (.54, .78, .09), A, dreh=[0, 15, 0])
    for i, y in enumerate((-.24, 0, .24)):
        t("kegel", f"schulter_dorn{i + 1}", (.95, y, 2.76), (.13, .13, .34), M, "metall", [0, 22, 0])
    t("abgerundet", "arm_oben_kern", (.88, 0, 2.0), (.26, .28, .52), D)
    t("abgerundet", "arm_oben_platte", (1.02, 0, 2.02), (.08, .3, .36), F)
    t("zylinder", "arm_unten_gelenk", (.9, 0, 1.72), (.28, .28, .36), D, "metall", [0, 90, 0])
    t("abgerundet", "arm_unten_kern", (.92, -.34, 1.68), (.3, .6, .3), D)
    t("abgerundet", "arm_unten_platte", (.92, -.34, 1.8), (.4, .62, .14), F)
    t("abgerundet", "arm_unten_seite", (1.11, -.34, 1.67), (.07, .5, .28), A)
    r("arm_unten_kolben", [(.8, .02, 1.6), (.82, -.5, 1.54)], [.06, .05], M)
    for sd, schluessel, ersatz in ((1, "waffe_links", "kanone"), (-1, "waffe_rechts", "klinge")):
        w_, x = norm(a.get(schluessel) or ersatz), .92 * sd
        q = "arm_unten_waffe_" + ("l" if sd > 0 else "r") + "_"
        if "mini" in w_ or "gatling" in w_ or "maschinen" in w_:
            for i in range(6):
                b = math.pi * i / 3
                t("zylinder", q + f"lauf{i + 1}", (x + .085 * math.cos(b) / B, -1.12, 1.66 + .085 * math.sin(b)), (.06, .06, .86), M, "metall", [90, 0, 0], False)
            for i, y in enumerate((-.78, -1.1, -1.46)):
                t("zylinder", q + f"ring{i + 1}", (x, y, 1.66), (.3, .3, .07), D, "metall", [90, 0, 0], False)
            t("zylinder", q + "trommel", (x, -.5, 1.42), (.4, .4, .28), A, "panzerstahl", [0, 90, 0], False)
        elif "faust" in w_ or "klaue" in w_ or "hand" in w_:
            t("abgerundet", q + "faust", (x, -.78, 1.66), (.36, .34, .36), D, sp=False)
            for i in range(3):
                t("kegel", q + f"klaue{i + 1}", (x + (i - 1) * .12, -1.08, 1.72), (.1, .1, .42), M, "metall", [98, 0, 0], False)
            t("kegel", q + "daumen", (x - sd * .2, -.95, 1.54), (.1, .1, .32), M, "metall", [80, 0, 0], False)
        elif "kling" in w_ or "schwert" in w_ or "saeg" in w_:
            t("abgerundet", q + "halter", (x, -.72, 1.68), (.26, .24, .34), M, "metall", sp=False)
            t("quader", q + "klinge", (x, -1.34, 1.68), (.05, 1.1, .26), M, "metall", sp=False)
            t("pyramide", q + "spitze", (x, -2.06, 1.68), (.05, .26, .36), M, "metall", [90, 0, 0], False)
            t("quader", q + "glutkante", (x, -1.34, 1.545), (.062, 1.04, .03), L, LE, sp=False)
        else:
            t("zylinder", q + "kammer", (x, -.82, 1.67), (.4, .4, .4), F, "panzerstahl", [90, 0, 0], False)
            t("zylinder", q + "lauf", (x, -1.2, 1.67), (.26, .26, .56), M, "metall", [90, 0, 0], False)
            t("torus", q + "muendung", (x, -1.48, 1.67), (.36, .36, .14), D, "metall", [90, 0, 0], False)
            t("zylinder", q + "glut", (x, -1.49, 1.67), (.17, .17, .04), L, LE, [90, 0, 0], False)
            for i in range(3):
                t("torus", q + f"spule{i + 1}", (x, -1.04 - i * .13, 1.67), (.32, .32, .05), L, LE, [90, 0, 0], False)
    sw = norm(a.get("schulterwaffe") or "raketen")
    if "kanon" in sw or "geschuetz" in sw:
        t("abgerundet", "rumpf_geschuetz", (.42, .34, 2.86), (.26, .5, .26), D)
        t("zylinder", "rumpf_geschuetzrohr", (.42, -.24, 2.88), (.13, .13, .9), M, "metall", [90, 0, 0])
        t("torus", "rumpf_geschuetzmuendung", (.42, -.7, 2.88), (.2, .2, .1), D, "metall", [90, 0, 0])
        t("abgerundet", "rumpf_geschuetzhalter", (.42, .42, 2.62), (.14, .16, .36), M, "metall")
    elif "kein" not in sw:
        t("abgerundet", "rumpf_halter", (.46, .4, 2.62), (.14, .16, .4), M, "metall")
        t("abgerundet", "rumpf_werfer", (.5, .3, 2.96), (.46, .56, .36), F)
        t("quader", "rumpf_werferrand", (.5, .02, 2.96), (.42, .03, .32), D)
        for i in range(3):
            for j in range(2):
                t("kegel", f"rumpf_rakete{i * 2 + j + 1}", (.5 + (i - 1) * .13 / B, -.02, 2.89 + j * .14), (.1, .1, .16), A, "glanz", [90, 0, 0])
    res = w_modell_bauen({"name": a.get("name") or "Mech", "teile": T, "position": a.get("position"), "qualitaet": a.get("qualitaet") or "hoch"})
    res.pop("TIPP", None)
    col = finde(res["modell"])[1]
    X = lambda p: (p[0] * B, p[1], p[2])
    rig_merken(col, "mech", [
        ("huefte", None, (0, 0, 1.56), (0, 0, 1.9), .4, 0), ("brust", "huefte", (0, 0, 1.9), (0, 0, 2.5), .5, 0), ("kopf", "brust", (0, 0, 2.56), (0, 0, 2.95), .25, 0),
        ("oberarm", "brust", X((.72, 0, 2.3)), X((.9, 0, 1.72)), .2, 1), ("unterarm", "oberarm", X((.9, 0, 1.72)), X((.92, -.7, 1.68)), .2, 1),
        ("oberschenkel", "huefte", X((.42, 0, 1.5)), X((.45, -.03, 1.0)), .2, 1), ("unterschenkel", "oberschenkel", X((.45, -.03, 1.0)), X((.46, 0, .32)), .2, 1),
        ("fuss", "unterschenkel", X((.46, 0, .32)), X((.46, -.5, .1)), .2, 1)],
        {"fuss": ["fuss"], "bein_unten": ["unterschenkel"], "bein_oben": ["oberschenkel"], "huefte": ["huefte"], "rumpf": ["brust"], "kopf": ["kopf"],
         "schulter": ["brust"], "arm_oben": ["oberarm"], "arm_unten": ["unterarm"]})
    lo, hi = bbox([o for o in col.objects if o.type == 'MESH'])
    w, boden = wurzel(col), lo.z
    w.scale = (max(.1, zahl(a.get("hoehe"), 4)) / (hi.z - lo.z),) * 3
    lo, _hi = bbox([o for o in col.objects if o.type == 'MESH'])
    w.location.z += boden - lo.z
    return {**bericht(res["modell"], col, res["ersetzt"]), "qualitaet": col.get("qualitaet", "hoch")}


def w_kaefer_bauen(a):
    """Gepanzerte Käfer-/Alien-Kreatur: Kuppelpanzer, Visier über dem Maul, Krallenbeine, Sichelarme."""
    rnd = random.Random(int(zahl(a.get("variante"), 5)))
    guete = qualitaet(a.get("qualitaet"))
    weich = farbe(a.get("farbe"), "lila")
    platte = farbe(a.get("panzerfarbe"), "#a98450")
    knochen = farbe(a.get("krallenfarbe"), "knochen")
    augf = farbe(a.get("augenfarbe"), "gelb")
    paare = int(max(2, min(4, round(zahl(a.get("beine"), 6) / 2))))
    panzer = norm(a.get("panzer") or "kuppel")
    arme = norm(a.get("arme") or "sicheln")
    dornen = norm(a.get("stacheln") or "viele")
    hat_panzer, hat_arme = "kein" not in panzer, "kein" not in arme
    glied_panzer = "segment" in panzer
    skorpion = "skorpion" in norm(a.get("schwanz") or "")
    netze = []
    kugel = {s: ico(s) for s in (2, 3)}

    def ell(c, r, sub=3):
        v, f = kugel[sub]
        netze.append(([V((c[0] + 2 * p.x * r[0], c[1] + 2 * p.y * r[1], c[2] + 2 * p.z * r[2])) for p in v], f))

    def glied(pts):
        for (p, ra), (q, rb) in zip(pts, pts[1:]):
            p, q = V(p), V(q)
            n = max(2, int((q - p).length / (.35 * min(ra, rb))) + 1)
            for i in range(n + 1):
                r = ra + (rb - ra) * i / n
                ell(p.lerp(q, i / n), (r, r, r), 2)
    # ---- weicher Körper
    ell((0, .35, 1.0), (1.1, 1.75, .62))
    ell((0, -1.2, .92), (.82, .75, .5))
    ell((0, -1.55, 1.12), (.72, .72, .35))
    ell((0, -1.72, .5), (.78, .7, .24))
    ell((0, 1.5, 1.12), (.9, .72, .58))
    if not hat_panzer:
        ell((0, .7, 1.45), (1.25, 1.6, .85))
    for s in (1, -1):
        for k in range(7):                                   # Muskelwülste an der Flanke
            ell((s * 1.0, -1.0 + k * .42, .8 + .1 * math.sin(k * 2.1)), (.3, .25, .36), 2)
    beine = []
    for i in range(paare):
        t = i / (paare - 1)
        phi = math.radians(-52 + 104 * t)
        lang = 1.16 if i == 0 else 1.0
        ri = V((math.cos(phi), math.sin(phi), 0))
        h = V((.85, -.95 + 2.35 * t, .95))
        knie = h + ri * .98 * lang + V((0, 0, .3))
        fess = h + ri * 1.52 * lang + V((0, 0, -.48))
        spitze = h + ri * 1.78 * lang + V((0, 0, -.95))
        beine.append((h, knie, fess, spitze, ri))
        for s in (1, -1):
            sp = lambda p, s=s: (p.x * s, p.y, p.z)
            glied([(sp(h), .36), (sp(h.lerp(knie, .55)), .2), (sp(knie), .23)])
    SCHULTER, ELLE = V((.95, -.55, 1.55)), V((1.75, -.85, 2.7))
    if hat_arme:
        for s in (1, -1):
            glied([((s * SCHULTER.x, SCHULTER.y, SCHULTER.z), .3), ((s * 1.5, -.55, 2.15), .17), ((s * ELLE.x, ELLE.y, ELLE.z), .25)])
    STICH = [(0, 2.1, 1.5), (0, 2.9, 2.0), (0, 3.15, 2.9), (0, 2.6, 3.6)]
    if skorpion:
        glied([(STICH[0], .5), (STICH[1], .36), (STICH[2], .3), (STICH[3], .3)])
    C, CR = V((0, -2.0, .76)), V((.6, .85, .21))
    cv, cf = ico(3)
    cutter = ([V((C.x + 2 * p.x * CR.x, C.y + 2 * p.y * CR.y, C.z + 2 * p.z * CR.z)) for p in cv], cf)
    me = verschmelzen("koerper", netze, Q["kreatur"] * (2.6 if a.get("glut") and Q["glatt"] else 1), cutter)
    name, col, w, platz, ersetzt = neues_modell(a.get("name") or "Kaefer", a.get("position"))
    dunkel, hell = tuple(c * .28 for c in weich), tuple(min(1, c * 1.5 + .02) for c in weich)

    def hautfarbe(c, n):
        fl = noise.noise(c * 3) * .5 + noise.noise(c * 9) * .3
        f = misch(dunkel, weich, stufe(-.45, .55, n.z * .7 + fl))
        f = misch(f, hell, stufe(.3, .85, n.z * .5 + fl) * .85)
        f = tuple(x * (.55 + .45 * stufe(-.75, .1, math.sin(c.y * 15 + c.z * 11 + c.x * 5 + fl * 4))) for x in f)      # Sehnen
        q = V([(c[i] - C[i]) / CR[i] for i in range(3)]).length
        return misch(f, (.12, .006, .016), 1 - stufe(1.03, 1.12, q) if c.y > -2.45 else 0)

    def plattenfarbe(c, n):
        grob, fein = noise.noise(c * 1.9), noise.noise(c * 6.5 + V((3, 1, 4)))
        ader = 1 - stufe(0, .1, abs(noise.noise(c * 2.7 + V((5, 2, 8)))))                # dunkle Risse
        f = misch(tuple(x * .3 for x in platte), platte, stufe(-.42, .2, grob * .7 + fein * .45 + n.z * .2))
        f = misch(f, tuple(min(1, x * 1.6) for x in platte), stufe(.12, .5, grob * .5 + fein * .6) * .75)
        f = misch(f, misch(weich, hell, .15), stufe(.0, .62, (c.z - 1.75) * .55 + (c.y + .1) * .24 + grob * .55 + fein * .2) * .82)     # Rücken läuft ins Weichfarbene
        return misch(f, tuple(x * .12 for x in platte), ader * .62)

    def fertig(n, v, f, fn, mat):
        m_ = netz(n, v, f, [])
        bemalen(m_, mat, weich if fn is hautfarbe else platte, fn, glut if fn is plattenfarbe else None)
        if not Q["glatt"]:
            for p in m_.polygons:
                p.use_smooth = False
        return objekt(col, w, n, m_)
    glut = farbe(a["glut"]) if a.get("glut") and "kein" not in norm(a["glut"]) else None
    bemalen(me, name, weich, hautfarbe, glut)
    if not Q["glatt"]:
        for p in me.polygons:
            p.use_smooth = False
    bvh = BVHTree.FromPolygons([v.co.copy() for v in me.vertices], [tuple(p.vertices) for p in me.polygons])

    def strahl(baum, o, d):
        h = baum.ray_cast(V(o), V(d).normalized())
        return (h[0], h[1]) if h[0] else (None, None)
    pmat = name + "_panzer"
    bein_, wurzelf = material(knochen, "glanz"), material(tuple(x * g for x, g in zip(knochen, (.62, .54, .46))), "glanz")

    # ---- Panzer und Visier
    def winkel(d):
        return abs((d + 90 + 180) % 360 - 180)                # Abstand zur Vorderseite in Grad

    def rand(d):
        x = winkel(d)
        g = 60 + 44 * stufe(14, 46, x) - 12 * stufe(62, 100, x) + 5 * stufe(110, 135, x) - 8 * stufe(150, 180, x)
        return g + 3.2 * math.sin(math.radians(d) * 11) + 2.2 * math.sin(math.radians(d) * 23)

    def buckel(p):
        h = noise.noise(p * 1.25) * .13 + noise.noise(p * 3.2) * .08 + noise.noise(p * 7) * .025 + .02 * abs(math.sin(p.y * 5 + p.x * p.x))
        loch = noise.noise(p * 2.4 + V((7, 3, 1)))
        if loch > .42:
            h -= (loch - .42) * .9
        riss = abs(noise.noise(p * 2.7 + V((5, 2, 8))))
        h -= .035 * (1 - stufe(0, .1, riss))
        if glied_panzer:
            h += .13 * (((p.y + 4) / .72) % 1)
        return h
    pbvh = None
    if hat_panzer:
        v, f = schale((0, .42, .98), (1.62, 2.05, 1.5), rand, buckel, .13, .28)
        o = fertig("panzer", v, f, plattenfarbe, pmat)
        pbvh = BVHTree.FromPolygons([o.location + x.co for x in o.data.vertices], [tuple(p.vertices) for p in o.data.polygons])
    v, f = schale((0, -1.42, .98), (.92, 1.02, .58), lambda d: 68 + 24 * stufe(20, 60, winkel(d)) + 2.5 * math.sin(math.radians(d) * 9),
                  lambda p: noise.noise(p * 3) * .05 + .05 * math.exp(-(p.x / .16) ** 2), .08)
    fertig("visier", v, f, plattenfarbe, pmat)

    # ---- Gesicht
    S = Sammler()
    for x, z, r in ((.17, 1.03, .075), (.4, 1.0, .055), (.3, 1.1, .045)):
        for s in (1, -1):
            h, _n = strahl(bvh, (s * x, -6, z), (0, 1, 0))
            if h:
                S.ei(h + V((0, .015, 0)), (r, r, r * .85), 0)
                S.ei(h + V((0, .015 - r * .88, 0)), (r * .22, r * .24, r * .6), 1, 1)
    S.fertig(col, w, "augen", [material(augf, "leuchtend", .95), material((.004, .003, .003), "glanz")])
    S = Sammler()
    for k in range(11):
        b = math.radians(-75 + 15 * k)
        for oben in (0, 1):
            if oben and k in (4, 6):
                continue          # Blick auf die Augen frei lassen
            o = V((.56 * math.sin(b), -1.62 - (.62 if oben else .72) * math.cos(b), C.z))
            h, _n = strahl(bvh, o, (0, 0, 1 if oben else -1))
            if not h or abs(h.z - o.z) > .34:
                continue
            gross = k in ((3, 7) if oben else (1, 4, 6, 9))
            L, d = (.3 if gross else .15) + rnd.uniform(-.02, .04), -1 if oben else 1
            S.zapfen([h - V((0, 0, .05 * d)), h + V((0, -.03, L * .5 * d)), h + V((0, -.02, L * d))], [.07 if gross else .045, .045 if gross else .03], [0], 5)
    S.fertig(col, w, "zaehne", [bein_])
    h, _n = strahl(bvh, (0, -1.8, C.z), (0, 0, -1))
    if h:
        S = Sammler()
        S.ei(h + V((0, .05, .03)), (.26, .5, .06), 0)
        S.fertig(col, w, "zunge", [material((.42, .04, .1), "glanz")])
    S = Sammler()
    for k in range(9):                                       # Dornenkranz am Kinn
        b = math.radians(-80 + 20 * k)
        d = V((math.sin(b), -math.cos(b), 0))
        h, n = strahl(bvh, V((0, -1.5, .47)) + d * 4, -d)
        if h:
            L = .42 if k == 4 else rnd.uniform(.2, .32)
            z = (d + V((0, 0, -.35 if k % 2 else .25))).normalized()
            S.zapfen([h - d * .08, h + z * L * .5, h + z * L + V((0, 0, .08))], [.09, .055], [0, 1])
    S.fertig(col, w, "kinndornen", [wurzelf, bein_])

    # ---- Beine: Panzerschiene, Kralle, Kniedorn
    for i, (h, knie, fess, spitze, ri) in enumerate(beine, 1):
        pv, pf, K = [], [], Sammler()
        for s in (1, -1):
            m = lambda p, s=s: V((p.x * s, p.y, p.z))
            n = len(pv)
            pts = [knie + ri * -.04 + V((0, 0, .16)), knie.lerp(fess, .3) + ri * .1, knie.lerp(fess, .72) + ri * .07, fess]
            v, f = rohr([m(p) for p in pts], [.17, .33, .3, .2], 16 if Q["n"] else 8)
            pv += [p + V((noise.noise(p * 3), noise.noise(p * 3 + V((9, 0, 0))), noise.noise(p * 3 + V((0, 9, 0))))) * .12 for p in v]
            pf += [tuple(n + q for q in p) for p in f]
            mitte = fess.lerp(spitze, .5) + ri * .07
            K.zapfen([m(fess + V((0, 0, .1))), m(mitte), m(spitze)], [.21, .14], [0, 1], 7)
            K.zapfen([m(knie + V((0, 0, .1)) + ri * .06), m(knie + ri * .12 + V((0, 0, .34))), m(knie + ri * -.02 + V((0, 0, .62)))], [.13, .08], [0, 1])
        fertig(f"beinpanzer{i}", pv, pf, plattenfarbe, pmat)
        K.fertig(col, w, f"beinkralle{i}", [wurzelf, bein_])

    # ---- Sichelarme
    if hat_arme:
        S, D = Sammler(), Sammler()

        def sichelfarbe(c, n):
            schneide = stufe(0, .35, (2.75 - c.z) * .8 + (-1.55 - c.y) * .5 + noise.noise(c * 5) * .12)
            kno = misch(tuple(x * .6 for x in knochen), knochen, stufe(1.5, 2.3, 3.2 - c.z + noise.noise(c * 8) * .3))
            return misch(hautfarbe(c, n), kno, schneide)
        for s in (1, -1):
            pts = [ELLE + V((-.02, .12, -.08)), V((1.8, -1.2, 3.02)), V((1.8, -1.75, 2.9)), V((1.74, -2.12, 2.3)), V((1.66, -2.2, 1.45))]
            v, f = rohr(pts, [.2, .4, .42, .2, .004], 18 if Q["n"] else 8)
            k = (len(v) // (18 if Q["n"] else 8) - 1)
            n = 18 if Q["n"] else 8
            v = [V(((1.78 + (p.x - 1.78) * .42) * s, p.y, p.z)) for p in v]       # seitlich flach wie eine Klinge
            S.dazu(v, f, [0 if j < k * .6 else 1 for j in range(k) for _ in range(n)] + [0, 1])
            for p, q in ((V((1.8, -1.0, 3.3)), V((.0, .15, .3))), (V((1.8, -1.4, 3.4)), V((0, -.02, .32))), (V((1.8, -1.85, 3.2)), V((0, -.2, .25)))):
                D.zapfen([V((p.x * s, p.y, p.z - .12)), V(((p.x + q.x) * s, p.y + q.y, p.z + q.z))], [.09], [1])
        fertig("sichel", S.v, S.f, sichelfarbe, name)
        D.fertig(col, w, "sicheldorn", [wurzelf, bein_])
    if skorpion:
        S = Sammler()
        S.zapfen([V((0, 2.62, 3.5)), V((0, 2.0, 3.75)), V((0, 1.45, 3.35)), V((0, 1.3, 2.75))], [.3, .24, .12], [0, 1, 1], 8)
        S.fertig(col, w, "stachelspitze", [wurzelf, bein_])

    # ---- Dornen auf dem Panzer
    if "kein" not in dornen:
        S = Sammler()
        wo = [(0, -.25, .62, .16), (0, .75, .95, .22), (0, 1.75, .6, .16), (.62, .1, .7, .17), (.75, 1.15, .55, .15), (1.15, -.35, .42, .12), (1.2, .85, .38, .12)]
        if "wenig" not in dornen:
            wo += [(rnd.uniform(.15, 1.4), rnd.uniform(-1.1, 2.1), rnd.uniform(.1, .24), rnd.uniform(.04, .075)) for _ in range(22)]
        baum = pbvh or bvh
        for x, y, L, r in wo:
            for s in ((1, -1) if x else (1,)):
                p, n = strahl(baum, (x * s + (rnd.uniform(-.08, .08) if x else 0), y, 8), (0, 0, -1))
                if not p or p.z < 1.1:
                    continue
                d = (n + V((0, .28, .25))).normalized()
                S.zapfen([p - n * .08, p + d * L * .45, p + d * L + V((0, .1 * L, .06 * L))], [r, r * .62], [0, 1], 7)
        S.fertig(col, w, "stacheln", [wurzelf, bein_])
    objekt(col, w, "koerper", me)
    col["qualitaet"] = guete
    # ---- Knochenplan
    kn = [("rumpf", None, (0, 1.2, 1.0), (0, -.8, 1.0), 1.15, 0), ("kopf", "rumpf", (0, -.95, 1.08), (0, -2.2, 1.1), .5, 0), ("kiefer", "kopf", (0, -1.1, .6), (0, -2.35, .48), .34, 0)]
    ort = {"panzer": ["rumpf"], "visier": ["kopf"], "stacheln": ["rumpf"], "augen": ["kopf"], "zunge": ["kiefer"], "kinndornen": ["kiefer"], "sichel": ["arm_unten"], "stachelspitze": ["schwanz2"]}
    for i, (h, knie, fess, spitze, _ri) in enumerate(beine, 1):
        kn += [(f"bein{i}_oben", "rumpf", h, knie, .24, 1), (f"bein{i}_unten", f"bein{i}_oben", knie, spitze, .2, 1)]
        ort[f"beinpanzer{i}"] = ort[f"beinkralle{i}"] = [f"bein{i}_unten"]
    if hat_arme:
        kn += [("arm_oben", "rumpf", SCHULTER, ELLE, .24, 1), ("arm_unten", "arm_oben", ELLE, (1.7, -2.15, 1.8), .25, 1)]
    if skorpion:
        kn += [("schwanz1", "rumpf", STICH[0], STICH[1], .45, 0), ("schwanz2", "schwanz1", STICH[1], STICH[3], .4, 0)]
    rig_merken(col, "kaefer", kn, ort)
    lo, hi = bbox([o for o in col.objects if o.type == 'MESH'])
    w.scale = (max(.05, zahl(a.get("hoehe"), 3)) / (hi.z - lo.z),) * 3
    platzieren(col, w, platz)
    return {**bericht(name, col, ersetzt), "qualitaet": guete}


def pose_kaefer(art, p):
    """Bewegungen für vielbeinige Kreaturen (Dreifußgang: immer die Hälfte der Beine steht)"""
    w = 2 * math.pi * p
    s, c = math.sin(w), math.cos(w)
    P, D = {}, [0, 0, 0]

    def dazu(n, x=0, y=0, z=0):
        q = P.get(n, (0, 0, 0))
        P[n] = (q[0] + x, q[1] + y, q[2] + z)

    def beide(n, x=0, y=0, z=0):
        dazu(n + ".L", x, y, z)
        dazu(n + ".R", x, -y, -z)

    def alle_beine(y, knie):
        for i in range(1, 5):
            beide(f"bein{i}_oben", y=y)
            beide(f"bein{i}_unten", y=knie)
    dazu("schwanz1", x=3 * s, z=5 * s)
    dazu("schwanz2", x=4 * math.sin(w - .6), z=7 * math.sin(w - .6))
    if art in ("laufen", "rennen"):
        A, H = (26, 30) if art == "rennen" else (17, 20)
        for i in range(1, 5):
            for sd, vz, k in ((".L", 1, 0), (".R", -1, 1)):
                ph = w + math.pi * ((i + k) % 2)
                hub = H * max(0, math.sin(ph))
                dazu(f"bein{i}_oben" + sd, y=-vz * hub, z=vz * A * math.cos(ph))
                dazu(f"bein{i}_unten" + sd, y=vz * hub * .45)
        D[2] += .04 * abs(s)
        dazu("rumpf", y=1.8 * s, x=1.2 * c)
        dazu("kopf", z=4 * s)
        beide("arm_oben", x=4 * math.sin(2 * w))
        beide("arm_unten", x=6 * math.sin(2 * w - .7))
        dazu("kiefer", x=4 + 3 * s)
    elif art == "angreifen":
        hau = kurve(p, (0, 0), (.38, 1), (.52, -1), (.68, -.8), (1, 0))
        beide("arm_oben", x=-26 * max(0, hau) + 34 * max(0, -hau), y=-8 * max(0, hau))
        beide("arm_unten", x=-22 * max(0, hau) + 26 * max(0, -hau))
        dazu("rumpf", x=-7 * hau)
        D[1] += .22 * hau
        dazu("kopf", x=-6 * hau)
        dazu("kiefer", x=20 * abs(hau))
        dazu("schwanz1", x=14 * -hau)
        dazu("schwanz2", x=26 * max(0, -hau))
    elif art == "bruellen":
        e = kurve(p, (0, 0), (.25, 1), (.7, 1), (1, 0))
        z = e * math.sin(14 * w)
        dazu("rumpf", x=-7 * e)
        dazu("kopf", x=-9 * e + z, z=1.5 * z)
        dazu("kiefer", x=24 * e + z)
        beide("arm_oben", x=-12 * e, y=-16 * e)
        beide("arm_unten", x=-24 * e + 2 * z)
    elif art == "springen":
        g = kurve(p, (0, 0), (.22, 1), (.36, 0), (.66, 0), (.78, .8), (1, 0))
        luft = max(0, min(1, (p - .34) / .36))
        e = math.sin(math.pi * luft)
        D[2] += -.28 * g + 1.5 * 4 * luft * (1 - luft)
        alle_beine(-18 * g + 24 * e, 8 * g + 12 * e)
        beide("arm_oben", x=-18 * e)
        dazu("rumpf", x=-6 * e)
    elif art == "winken":
        dazu("arm_oben.L", y=-14, x=-10)
        dazu("arm_unten.L", x=-18 + 20 * math.sin(2 * w), y=10 * math.sin(2 * w))
        dazu("kopf", y=5 * s)
    elif art == "tanzen":
        D[2] += -.1 + .1 * math.cos(2 * w)
        alle_beine(-6 + 6 * math.cos(2 * w), 3)
        dazu("rumpf", y=6 * s, z=7 * s)
        dazu("kopf", y=-8 * s)
        for sd, vz in ((".L", 1), (".R", -1)):
            dazu("arm_oben" + sd, x=-18 * max(0, s * vz))
            dazu("arm_unten" + sd, x=-26 * max(0, s * vz))
    else:      # atmen, fliegen
        D[2] += .025 * s + (.8 if art == "fliegen" else 0)
        dazu("rumpf", x=.8 * s)
        dazu("kopf", x=-2 * s, z=3 * s)
        dazu("kiefer", x=4 + 4 * s)
        beide("arm_oben", x=3 * s, y=-2 * s)
        beide("arm_unten", x=5 * math.sin(w - .8))
        if art == "fliegen":
            alle_beine(16, 14)
    return P, D


def w_fahrzeug_bauen(a):
    """Fertige Fahrzeuge: auto, traktor, lkw. Vorne ist -y."""
    art = norm(a.get("art") or "auto")
    typ = "traktor" if "trak" in art or "trek" in art else "lkw" if any(x in art for x in ("lkw", "last", "truck", "transport")) else "auto"
    F, A = a.get("farbe") or "rot", a.get("akzentfarbe") or ("weiss" if typ == "lkw" else "gelb" if typ == "traktor" else "dunkelgrau")
    S = a.get("scheibenfarbe") or "#24333f"
    farbe(F), farbe(A), farbe(S)
    T = []

    def t(form, name, pos, gr, f, ob=None, dreh=None, sp=False):
        T.append({"form": form, "name": name, "position": pos, "groesse": gr, "farbe": f, "oberflaeche": ob, "drehung": dreh, "spiegeln": "x" if sp else None})

    def rad(name, x, y, d, b, felge="silber"):
        t("torus", "reifen_" + name, [x, y, d / 2], [d, d, b], "schwarz", dreh=[0, 90, 0], sp=True)
        t("zylinder", "felge_" + name, [x, y, d / 2], [d * .56, d * .56, b * .62], felge, "metall", [0, 90, 0], True)
        t("zylinder", "nabe_" + name, [x + b * .3, y, d / 2], [d * .2, d * .2, b * .2], "dunkelgrau", "metall", [0, 90, 0], True)

    def lampe(name, x, y, z, g, f, vorn=True):
        t("kugel", name, [x, y, z], [g, g * .45, g], f, "leuchtend" if vorn else "glanz", sp=True)
    if typ == "traktor":
        t("quader", "rahmen", [0, -.1, .66], [.5, 2.7, .28], "dunkelgrau", "metall")
        t("abgerundet", "motorhaube", [0, -.82, 1.04], [.76, 1.6, .64], F, "glanz")
        t("quader", "streifen", [.378, -.82, 1.12], [.02, 1.2, .09], A, sp=True)
        for i in range(3):
            t("quader", f"luefter{i + 1}", [.378, -1.2 + i * .22, .94], [.02, .12, .14], "schwarz", sp=True)
        t("quader", "grill", [0, -1.62, 1.02], [.56, .05, .42], "schwarz", "metall")
        lampe("scheinwerfer", .2, -1.65, 1.16, .16, "creme")
        t("abgerundet", "kabinenboden", [0, .62, 1.08], [1.2, 1.25, .26], F, "glanz")
        t("abgerundet", "kabine", [0, .62, 1.68], [1.04, 1.08, 1.04], S, "glanz")
        for n, y in (("vorn", .08), ("hinten", 1.16)):
            t("quader", "saeule_" + n, [.5, y, 1.68], [.08, .08, 1.06], F, "glanz", sp=True)
        t("abgerundet", "dach", [0, .62, 2.26], [1.32, 1.4, .15], F, "glanz")
        t("kugel", "rundumleuchte", [.4, .95, 2.38], [.14, .14, .18], "orange", "leuchtend")
        t("rohr", "auspuff", [0, 0, 0], [1, 1, 1], "dunkelgrau", "metall")
        T[-1].update(punkte=[[.24, -.75, 1.25], [.24, -.75, 1.9], [.24, -.68, 2.08]], dicke=[.09, .09, .08], position=None)
        t("abgerundet", "kotfluegel", [.82, .72, 1.6], [.5, 1.25, .1], F, "glanz", sp=True)
        t("abgerundet", "kotfluegel_v", [.82, .1, 1.38], [.5, .1, .46], F, "glanz", [-18, 0, 0], True)
        t("quader", "stufe", [.62, -.02, .72], [.26, .3, .05], "dunkelgrau", "metall", sp=True)
        t("zylinder", "achse_v", [0, -1.2, .42], [.12, .12, 1.2], "dunkelgrau", "metall", [0, 90, 0])
        t("zylinder", "achse_h", [0, .72, .78], [.2, .2, 1.6], "dunkelgrau", "metall", [0, 90, 0])
        rad("hinten", .84, .72, 1.56, .46, A)
        rad("vorn", .62, -1.2, .84, .32, A)
    elif typ == "lkw":
        t("quader", "rahmen", [0, .1, .62], [1.1, 4.7, .22], "dunkelgrau", "metall")
        t("abgerundet", "fahrerhaus", [0, -1.62, 1.42], [1.9, 1.3, 1.6], F, "glanz")
        t("abgerundet", "windschutzscheibe", [0, -2.24, 1.74], [1.6, .12, .62], S, "glanz")
        t("abgerundet", "seitenscheibe", [.93, -1.66, 1.76], [.08, .74, .54], S, "glanz", sp=True)
        t("quader", "grill", [0, -2.27, 1.1], [1.1, .06, .34], "schwarz", "metall")
        t("abgerundet", "stossstange", [0, -2.28, .72], [1.9, .2, .26], "silber", "metall")
        lampe("scheinwerfer", .72, -2.28, 1.08, .24, "creme")
        t("abgerundet", "spiegel", [1.08, -2.0, 1.66], [.12, .1, .34], "schwarz", sp=True)
        t("quader", "spiegelarm", [1.0, -2.0, 1.66], [.16, .04, .04], "schwarz", sp=True)
        t("quader", "griff", [.96, -1.28, 1.3], [.03, .2, .05], "silber", "metall", sp=True)
        t("quader", "laderaum", [0, .8, 1.82], [2.0, 3.3, 2.16], A)
        for i in range(4):
            t("quader", f"rippe{i + 1}", [1.0, -.5 + i * .86, 1.82], [.05, .08, 2.1], "hellgrau", sp=True)
        t("quader", "zierstreifen", [0, .8, 1.2], [2.04, 3.32, .2], F, "glanz")
        t("quader", "tuerspalt", [0, 2.46, 1.82], [.03, .03, 2.0], "dunkelgrau")
        lampe("ruecklicht", .8, 2.44, .86, .18, "rot", False)
        t("zylinder", "tank", [.72, -.45, .58], [.36, .36, .7], "silber", "metall", [90, 0, 0], True)
        for n, y in (("vorn", -1.6), ("mitte", 1.05), ("hinten", 1.95)):
            t("zylinder", "achse_" + n, [0, y, .44], [.12, .12, 1.6], "dunkelgrau", "metall", [0, 90, 0])
            rad(n, .84, y, .88, .32)
    else:
        t("abgerundet", "karosserie", [0, 0, .62], [1.72, 4.0, .56], F, "glanz")
        t("abgerundet", "scheiben", [0, .3, 1.1], [1.42, 2.0, .6], S, "glanz")
        t("abgerundet", "dach", [0, .34, 1.41], [1.36, 1.5, .12], F, "glanz")
        for n, y, w in (("vorn", -.58, 24), ("hinten", 1.2, -24)):
            t("quader", "saeule_" + n, [.67, y, 1.12], [.09, .09, .64], F, "glanz", [-w, 0, 0], True)
        t("quader", "saeule_mitte", [.69, .35, 1.12], [.07, .09, .6], F, "glanz", sp=True)
        t("quader", "grill", [0, -1.99, .64], [.8, .06, .18], "schwarz", "metall")
        t("abgerundet", "stossstange_vorn", [0, -1.98, .4], [1.66, .18, .16], A, "metall")
        t("abgerundet", "stossstange_hinten", [0, 1.98, .4], [1.66, .18, .16], A, "metall")
        lampe("scheinwerfer", .62, -1.97, .68, .26, "creme")
        lampe("ruecklicht", .64, 1.97, .7, .24, "rot", False)
        t("quader", "kennzeichen_vorn", [0, -2.08, .42], [.46, .02, .11], "weiss")
        t("quader", "kennzeichen_hinten", [0, 2.01, .62], [.46, .02, .11], "weiss")
        t("abgerundet", "spiegel", [.9, -.5, .98], [.2, .1, .13], F, "glanz", sp=True)
        t("quader", "tuergriff", [.862, .12, .76], [.03, .18, .04], "silber", "metall", sp=True)
        t("quader", "tuergriff_h", [.862, .95, .76], [.03, .18, .04], "silber", "metall", sp=True)
        t("zylinder", "auspuff", [.5, 2.0, .3], [.1, .1, .24], "silber", "metall", [90, 0, 0])
        for n, y in (("vorn", -1.22), ("hinten", 1.24)):
            t("zylinder", "radkasten_" + n, [.83, y, .42], [.86, .86, .08], "schwarz", None, [0, 90, 0], True)
            rad(n, .82, y, .74, .28)
    r_ = w_modell_bauen({"name": a.get("name") or "Fahrzeug", "teile": T, "position": a.get("position"), "qualitaet": a.get("qualitaet") or "hoch"})
    r_.pop("TIPP", None)
    r_["raeder_drehen"] = "animieren(name='%s/reifen_vorn', art='drehen')" % r_["modell"]
    return r_


def w_aendern(a):
    art, x = finde(a.get("name"))
    o = wurzel(x) if art == "modell" else x
    if o is None:
        raise Hinweis("Dieses Modell hat keine Wurzel mehr. Bitte neu bauen.")
    if art == "objekt":
        schutz(o, a)
    heim = next((c for c in modelle().values() if o.name in c.objects), None) if art == "objekt" else None
    getan = []
    if a.get("farbe"):
        if art == "modell":
            raise Hinweis("farbe gilt für ein Teil: name='Modell/Teil'. Teile: " + teilnamen(x))
        if o.type != 'MESH':
            raise Hinweis("Dieses Objekt hat keine Farbe.")
        rgb, ob = farbe(a["farbe"]), a.get("oberflaeche")
        n = len(o.data.materials)
        if n == 0:
            o.data.materials.append(material(rgb, ob))
        for i in range(n):
            o.data.materials[i] = material(rgb, ob, 1 if n == 1 else (.8, 1, 1.25)[i % 3])
        getan.append("Farbe")
    if a.get("position") not in (None, "", []):
        ziel = vek(a["position"], (0, 0, 0), "position")
        if heim and wurzel(heim):      # Teil: Position zählt ab der Modellmitte; versehentliche Weltkoordinaten umrechnen
            w0 = wurzel(heim).location
            lo, hi = bbox([p for p in heim.objects if p.type == 'MESH' and p is not o] or [o])
            drin = lambda p: all(lo[i] - 1 <= p[i] <= hi[i] + 1 for i in range(3))
            if not drin(ziel + w0) and drin(ziel):
                ziel = ziel - w0
        o.location = ziel
        getan.append("Position")
    if a.get("verschieben") not in (None, "", []):
        o.location = o.location + vek(a["verschieben"], (0, 0, 0), "verschieben")
        getan.append("verschoben")
    if a.get("drehung") not in (None, "", []):
        o.rotation_mode = 'XYZ'
        o.rotation_euler = [math.radians(v) for v in vek(a["drehung"], (0, 0, 0), "drehung")]
        getan.append("Drehung")
    if a.get("skalierung") not in (None, "", []):
        f = vek(a["skalierung"], (1, 1, 1), "skalierung")
        if min(f) <= 0:
            raise Hinweis("skalierung muss größer als 0 sein (2 = doppelt so groß).")
        o.scale = [p * q for p, q in zip(o.scale, f)]
        getan.append("Größe")
    if not getan:
        raise Hinweis("Nichts angegeben. Möglich: farbe, position, verschieben, drehung, skalierung.")
    if heim and o.type == 'MESH' and not skelett_von(heim) and any(g in getan for g in ("Position", "verschoben", "Größe")):
        if andocken([p for p in heim.objects if p.type == 'MESH']):
            getan.append("ans Modell herangerückt")
    objs = [p for p in x.objects if p.type == 'MESH'] if art == "modell" else [o]
    lo, hi = bbox(objs)
    if heim and wurzel(heim):
        w0 = V((wurzel(heim).location.x, wurzel(heim).location.y, 0))
        lo, hi = lo - w0, hi - w0
    r = {"geaendert": a.get("name"), "was": getan, "von": [round(v, 2) for v in lo], "bis": [round(v, 2) for v in hi]}
    if art == "objekt":
        c = next((c for c in modelle().values() if o.name in c.objects), None)
        lose = lose_teile([p for p in c.objects if p.type == 'MESH']) if c else []
        if lose:
            r["WARNUNG_schwebt"] = lose[:12]
    return r


def w_auf_boden(a):
    """Unterkante des ganzen Modells auf Höhe z setzen (nach dem Skalieren)"""
    art, col = finde(a.get("name"))
    lo, _hi = bbox([o for o in col.objects if o.type == 'MESH'])
    wurzel(col).location.z += zahl(a.get("z"), 0) - lo.z
    return bericht(col.name[len(PRE):], col)


def w_loeschen(a):
    art, x = finde(a.get("name"))
    if art == "modell":
        n = len(x.objects)
        loesche_objekte(x.objects)
        bpy.data.collections.remove(x)
        return {"geloescht": a.get("name"), "objekte": n}
    schutz(x, a)
    if x.type in ('CAMERA', 'LIGHT'):
        raise Hinweis("Kamera und Licht des Nutzers werden nicht gelöscht.")
    loesche_objekte([x])
    return {"geloescht": a.get("name"), "objekte": 1}


RICHTUNG = {"schraeg": (.62, -1, .42), "vorne": (0, -1, .12), "hinten": (-.5, 1, .42), "links": (-1, 0, .12), "rechts": (1, 0, .12), "oben": (0, -.02, 1)}


def w_ansicht(a):
    """Rendert in einer eigenen, temporären Szene – die Szene des Nutzers bleibt unberührt."""
    name = a.get("name")
    rest = []
    if name:
        art, x = finde(name)
        objs = [o for o in (x.objects if art == "modell" else [x]) if o.type == 'MESH']
        rest = [o for o in x.objects if o.type != 'MESH'] if art == "modell" else []
        if not objs:
            raise Hinweis("Das ist kein 3D-Körper.")
    else:
        objs = [o for c in modelle().values() for o in c.objects if o.type == 'MESH'] or [o for o in bpy.context.scene.objects if o.type == 'MESH']
    if not objs:
        raise Hinweis("Es gibt noch nichts zu sehen. Baue zuerst ein Modell.")
    von = norm(a.get("von") or "schraeg")
    d = V(next((v for k, v in RICHTUNG.items() if k in von), RICHTUNG["schraeg"])).normalized()
    lo, hi = bbox(objs)
    mitte, r = (lo + hi) / 2, max((hi - lo).length / 2, .01)
    haupt = bpy.context.scene
    bild_vorher = haupt.frame_current
    sc = bpy.data.scenes.new("tmp_agent")
    tmp, welt = [], bpy.data.worlds.new("tmp_agent")
    try:
        for o in objs + rest:
            sc.collection.objects.link(o)
        sc.render.fps = bpy.context.scene.render.fps
        if a.get("_frame"):        # das Rendern übernimmt die Pose der geöffneten Szene -> dort kurz den Moment einstellen
            haupt.frame_set(int(a["_frame"]))
        sc.frame_set(haupt.frame_current)
        welt.use_nodes = True
        bg = next((n for n in welt.node_tree.nodes if n.type == 'BACKGROUND'), None)
        if bg:
            bg.inputs[0].default_value = (.32, .36, .42, 1)
            bg.inputs[1].default_value = .55
        sc.world = welt

        def neu(daten, ort):
            o = bpy.data.objects.new("tmp_agent", daten)
            sc.collection.objects.link(o)
            o.location = ort
            o.rotation_euler = (mitte - ort).to_track_quat('-Z', 'Y').to_euler()
            tmp.append(o)
            return o
        quer = d.cross(V((0, 0, 1)))
        quer = quer.normalized() if quer.length > .05 else V((1, 0, 0))
        for seite, hoch, vor, staerke, rgb in ((-1, 1.3, 1.2, 2.6, (1, .95, .87)), (1.4, .4, .8, .9, (.75, .85, 1)), (.4, 1.2, -1.4, 1.8, (.7, .82, 1))):
            l = bpy.data.lights.new("tmp_agent", 'SUN')
            l.energy = staerke
            l.color = rgb
            l.angle = .15
            neu(l, mitte + quer * seite * r * 2 + V((0, 0, hoch * r * 2)) + d * vor * r * 2)
        k = bpy.data.cameras.new("tmp_agent")
        k.angle = math.radians(35)
        ab = r / math.sin(math.radians(17.5)) * (1.05 if a.get("_frame") else .93)
        k.clip_start, k.clip_end = ab / 100, ab * 10
        sc.camera = neu(k, mitte + d * ab)
        sc.render.engine = 'BLENDER_EEVEE'
        px = int(max(256, min(2048, zahl(a.get("pixel"), 640))))
        sc.render.resolution_x = sc.render.resolution_y = px
        sc.render.resolution_percentage = 100
        sc.view_settings.view_transform = 'Standard'
        sc.render.image_settings.file_format = 'PNG'
        sc.render.filepath = a["_bild"]
        sc.render.use_file_extension = False
        bpy.ops.render.render(write_still=True, scene=sc.name)
    finally:
        ds = [o.data for o in tmp]
        for o in tmp:
            bpy.data.objects.remove(o)
        for q in ds:
            (bpy.data.cameras if isinstance(q, bpy.types.Camera) else bpy.data.lights).remove(q)
        bpy.data.scenes.remove(sc)
        bpy.data.worlds.remove(welt)
        if haupt.frame_current != bild_vorher:
            haupt.frame_set(bild_vorher)
    return {"bild_von": von, "zeigt": name or "alle Modelle"}


def w_animieren(a):
    gruppe = drehgruppe(a.get("name"))
    art, x = ("objekt", gruppe[0]) if gruppe else finde(a.get("name"))
    o = wurzel(x) if art == "modell" else x
    was = norm(a.get("art") or "schweben")
    if art == "objekt":
        schutz(o, a)
    if art == "modell":
        knoch = next((k for k, (syn, _s) in BEWEGUNGEN.items() if was.startswith(k[:5]) or any(s in was for s in syn.split())), None)
        if was.startswith("huepf") and "rig" not in x:
            knoch = None
        if knoch:
            r = rig_animieren(x, a.get("name"), knoch, zahl(a.get("sekunden"), 0))
            bpy.context.view_layer.update()
            return r
        if was.startswith("stopp") and skelett_von(x):
            arm = skelett_von(x)
            bewegung_weg(arm)
            for pb in arm.pose.bones:
                pb.rotation_quaternion, pb.location = (1, 0, 0, 0), (0, 0, 0)
    was = next((k for k in ("drehen", "schweben", "huepfen", "wippen", "pulsieren", "stopp") if k[:4] in was), None)
    if not was:
        raise Hinweis("art muss eines davon sein: drehen, schweben, huepfen, wippen, pulsieren, stopp; für Figuren und Kreaturen auch " + ", ".join(BEWEGUNGEN))
    objs = list(x.objects) if art == "modell" else gruppe[1] if gruppe else [o]
    achse = {"x": 0, "y": 1, "z": 2}.get(norm(a.get("achse") or "")[:1], int(o["achse"]) if gruppe and "achse" in o else 2)
    o.rotation_mode = 'XYZ'
    basis = o.get("agent_ruhe")
    basis = [float(v) for v in basis] if basis is not None else [*o.location, *o.rotation_euler, *o.scale]
    bewegung_weg(o)
    o.location, o.rotation_euler, o.scale = basis[:3], basis[3:6], basis[6:]
    if was == "stopp":
        if "agent_ruhe" in o:
            del o["agent_ruhe"]
        return {"animation": "entfernt"}
    o["agent_ruhe"] = basis
    sc = bpy.context.scene
    bilder = max(8, int(zahl(a.get("sekunden"), 3) * sc.render.fps))
    lo, hi = bbox(objs)
    hoehe = max(.05, (hi - lo).z)
    for i in range(0, bilder + 1, 2):
        w = 2 * math.pi * i / bilder
        o.location, o.rotation_euler, o.scale = basis[:3], basis[3:6], basis[6:]
        if was == "drehen":
            o.rotation_euler[achse] = basis[3 + achse] + w
        elif was == "schweben":
            o.location.z = basis[2] + hoehe * .06 * (1 + math.sin(w))
        elif was == "huepfen":
            o.location.z = basis[2] + hoehe * .4 * abs(math.sin(w))
        elif was == "wippen":
            o.rotation_euler.y = basis[4] + math.radians(9) * math.sin(w)
        else:
            o.scale = [s * (1 + .06 * math.sin(w)) for s in basis[6:]]
        for p in ("location", "rotation_euler", "scale"):
            o.keyframe_insert(p, frame=1 + i)
    kurven_zyklisch(o)
    sc.frame_start, sc.frame_end = 1, bilder
    return {"animation": was, "bilder": bilder, "abspielen": "Leertaste in Blender"}


def w_speichern(a):
    p, fmt = a["_datei"], a["_format"]
    if fmt == "blend":
        bpy.ops.wm.save_as_mainfile(filepath=p, copy=True)
        return {"gespeichert": p}
    name = a.get("name")
    if name:
        art, x = finde(name)
        objs = list(x.objects) if art == "modell" else [x]
    else:
        objs = [o for c in modelle().values() for o in c.objects]
    if not objs:
        raise Hinweis("Nichts zu exportieren.")
    vl = bpy.context.view_layer
    alt, aktiv = [o for o in vl.objects if o.select_get()], vl.objects.active
    w = wurzel(x) if name and art == "modell" else None
    weg = (w.location.x, w.location.y) if w else (0, 0)
    try:
        if w:
            zum_nullpunkt(objs, -weg[0], -weg[1])
        for o in alt:
            o.select_set(False)
        for o in objs:
            o.select_set(True)
        if fmt == "glb":
            zurueck = []
            for o in objs:
                ad = o.animation_data
                if ad and ad.action and o.type == 'ARMATURE':
                    stumm = [(t, t.mute) for t in ad.nla_tracks]
                    akt = ad.action
                    ad.action = None
                    neu = ad.nla_tracks.new()
                    neu.name = akt.name
                    neu.strips.new(akt.name, 1, akt)
                    for t, _m in stumm:
                        t.mute = False
                    zurueck.append((ad, akt, neu, stumm))
            try:
                bpy.ops.export_scene.gltf(filepath=p, export_format='GLB', use_selection=True,
                                          export_animation_mode='NLA_TRACKS' if zurueck else 'ACTIONS')
            finally:
                for ad, akt, neu, stumm in zurueck:
                    ad.nla_tracks.remove(neu)
                    for t, m in stumm:
                        t.mute = m
                    ad.action = akt
        elif fmt == "fbx":
            bpy.ops.export_scene.fbx(filepath=p, use_selection=True)
        else:
            bpy.ops.wm.stl_export(filepath=p, export_selected_objects=True)
    finally:
        if w:
            zum_nullpunkt(objs, *weg)
        for o in objs:
            o.select_set(False)
        for o in alt:
            o.select_set(True)
        vl.objects.active = aktiv
    return {"gespeichert": p}


AENDERT = {"glb_laden", "mech_bauen", "kaefer_bauen", "modell_bauen", "fahrzeug_bauen", "kreatur_bauen", "figur_bauen", "skelett_bauen", "aendern", "loeschen", "animieren"}


BAUT = {"mech_bauen", "kaefer_bauen", "modell_bauen", "fahrzeug_bauen", "kreatur_bauen", "figur_bauen"}


def plan_merken(werkzeug, a, r):
    """Jeder Bauschritt wird am Modell notiert – daraus entsteht auf Wunsch eine eigene Vorlage."""
    if werkzeug in BAUT:
        col = modelle().get(r.get("modell"))
        if not col:
            return
        plan = json.loads(col.get("bauplan", "[]")) if ja(a.get("ergaenzen")) else []
        plan.append([werkzeug, {k: v for k, v in a.items() if k not in ("name", "position")}])
    elif werkzeug == "aendern" and a.get("drehung") and "/" not in str(a.get("name")) and finde(a["name"])[0] == "modell":
        col = finde(a["name"])[1]
        if "bauplan" not in col:
            return
        plan = json.loads(col["bauplan"])
        plan.append(["aendern", {"name": "*", "drehung": a["drehung"]}])
    elif werkzeug in ("aendern", "loeschen") and "/" in str(a.get("name")):
        m, teil = str(a["name"]).split("/", 1)
        col = next((c for k, c in modelle().items() if norm(k) == norm(m)), None)
        if not col or "bauplan" not in col:
            return
        plan = json.loads(col["bauplan"])
        plan.append([werkzeug, {**a, "name": "*/" + teil}])
    else:
        return
    col["bauplan"] = json.dumps(plan)


def w_bauplan(a):
    art, col = finde(a.get("name"))
    if art != "modell" or "bauplan" not in col:
        raise Hinweis("Von diesem Modell gibt es keinen Bauplan. Das geht nur bei ganzen Modellen, die mit blender__…_bauen gebaut wurden.")
    return {"modell": col.name[len(PRE):], "plan": json.loads(col["bauplan"])}


def RUN(werkzeug, a):
    LETZTES["name"] = a.pop("_letztes", "") or ""
    try:
        if bpy.context.mode != 'OBJECT':
            raise Hinweis("Blender ist gerade nicht im Objektmodus. Der Nutzer soll in Blender Tab drücken (Bearbeitungsmodus verlassen).")
        r = globals()["w_" + werkzeug](a)
        plan_merken(werkzeug, a, r)
        if werkzeug in AENDERT:
            try:
                bpy.ops.ed.undo_push(message="Agent: " + werkzeug)
            except Exception:
                pass
        return {"ok": True, **r}
    except Hinweis as e:
        return {"ok": False, "fehler": str(e)}
