"""
Convert Gazebo Classic world and model SDF files so they load properly in Gazebo Harmonic.

What changes (and why):
  - <material><script> (Ogre 1 material scripts) are not rendered by Harmonic's ogre2 engine.
    Built-in "Gazebo/<Colour>" names become plain ambient/diffuse/specular colours; custom scripts
    are read from their .material file and become a PBR albedo map (the texture) plus colours.
  - file://media/... URIs (relative to a Classic install or repo) become model://<media_as>/...,
    resolved through GZ_SIM_RESOURCE_PATH.
  - <include> of model://sun / model://ground_plane (Classic's local model database) becomes an
    inline light / ground plane.
  - The saved <state> is applied, then removed: Classic loads each model at its <state> pose (where
    it was when the world was saved), which can differ a lot from the model's own <pose>; Harmonic
    ignores <state>. Models whose saved pose is far below the floor (they had fallen out of the
    world in Classic) are removed.
  - Classic plugins (libgazebo_*.so), the Classic <gui> block (it would hide Harmonic's default
    GUI layout) and the saved <state> are removed.
  - Models with names SDF 1.7+ reserves ("world", "__model__", ...) are renamed; Classic accepted
    them, Harmonic refuses to load the world.
  - Optionally the Harmonic systems the robot needs (physics, sensors, IMU, ...) are added.
  - Optionally all dynamic props become static. Harmonic's default physics (DART) can be very
    slow with resting mesh-mesh contacts and small articulated props (factory.world ran at a
    real-time factor of 0.002 until its tubes, cans and hinged cases were made static); for a
    navigation world the props don't need to move. The robot is spawned separately, so it is
    not affected.

The SDF version is kept: Gazebo converts older versions when it loads them.
"""

import glob
import math
import os
import re
import xml.etree.ElementTree as ET

# Approximate colours of Classic's built-in gazebo.material (textured ones get a plain colour)
GAZEBO_COLOURS = {
    'Gazebo/Grey': ((0.3, 0.3, 0.3, 1), (0.7, 0.7, 0.7, 1)),
    'Gazebo/DarkGrey': ((0.175, 0.175, 0.175, 1), (0.175, 0.175, 0.175, 1)),
    'Gazebo/LightGrey': ((0.5, 0.5, 0.5, 1), (0.85, 0.85, 0.85, 1)),
    'Gazebo/White': ((1, 1, 1, 1), (1, 1, 1, 1)),
    'Gazebo/FlatBlack': ((0.1, 0.1, 0.1, 1), (0.1, 0.1, 0.1, 1)),
    'Gazebo/Black': ((0, 0, 0, 1), (0, 0, 0, 1)),
    'Gazebo/Red': ((1, 0, 0, 1), (1, 0, 0, 1)),
    'Gazebo/RedBright': ((0.87, 0.26, 0.07, 1), (0.87, 0.26, 0.07, 1)),
    'Gazebo/Green': ((0, 1, 0, 1), (0, 1, 0, 1)),
    'Gazebo/Blue': ((0, 0, 1, 1), (0, 0, 1, 1)),
    'Gazebo/SkyBlue': ((0.53, 0.81, 0.92, 1), (0.53, 0.81, 0.92, 1)),
    'Gazebo/Yellow': ((1, 1, 0, 1), (1, 1, 0, 1)),
    'Gazebo/Orange': ((1, 0.51, 0.05, 1), (1, 0.51, 0.05, 1)),
    'Gazebo/Purple': ((1, 0, 1, 1), (1, 0, 1, 1)),
    'Gazebo/Turquoise': ((0, 1, 1, 1), (0, 1, 1, 1)),
    'Gazebo/Gold': ((0.4, 0.25, 0.05, 1), (0.8, 0.6, 0.2, 1)),
    'Gazebo/Indigo': ((0.33, 0, 0.5, 1), (0.33, 0, 0.5, 1)),
    'Gazebo/Wood': ((0.35, 0.25, 0.15, 1), (0.6, 0.45, 0.3, 1)),
    'Gazebo/WoodFloor': ((0.35, 0.25, 0.15, 1), (0.6, 0.45, 0.3, 1)),
    'Gazebo/WoodPallet': ((0.4, 0.3, 0.2, 1), (0.65, 0.5, 0.35, 1)),
    'Gazebo/Bricks': ((0.35, 0.18, 0.12, 1), (0.6, 0.3, 0.2, 1)),
    'Gazebo/CeilingTiled': ((0.5, 0.5, 0.5, 1), (0.85, 0.85, 0.85, 1)),
    'Gazebo/Road': ((0.15, 0.15, 0.15, 1), (0.25, 0.25, 0.25, 1)),
    'Gazebo/Residential': ((0.3, 0.3, 0.3, 1), (0.5, 0.5, 0.5, 1)),
    'Gazebo/Grass': ((0.1, 0.3, 0.1, 1), (0.2, 0.55, 0.2, 1)),
    'Gazebo/GreyTransparent': ((0.5, 0.5, 0.5, 0.5), (0.5, 0.5, 0.5, 0.5)),
    'Gazebo/RedTransparent': ((1, 0, 0, 0.5), (1, 0, 0, 0.5)),
    'Gazebo/GreenTransparent': ((0, 1, 0, 0.5), (0, 1, 0, 0.5)),
    'Gazebo/BlueTransparent': ((0, 0, 1, 0.5), (0, 0, 1, 0.5)),
}
FALLBACK_COLOUR = ((0.3, 0.3, 0.3, 1), (0.7, 0.7, 0.7, 1))
SPECULAR = (0.1, 0.1, 0.1, 1)

HARMONIC_SYSTEMS = [
    ('gz-sim-physics-system', 'gz::sim::systems::Physics', None),
    ('gz-sim-user-commands-system', 'gz::sim::systems::UserCommands', None),
    ('gz-sim-scene-broadcaster-system', 'gz::sim::systems::SceneBroadcaster', None),
    ('gz-sim-sensors-system', 'gz::sim::systems::Sensors', ('render_engine', 'ogre2')),
    ('gz-sim-imu-system', 'gz::sim::systems::Imu', None),
    ('gz-sim-contact-system', 'gz::sim::systems::Contact', None),
]

SUN_XML = """<light name="sun" type="directional">
  <cast_shadows>true</cast_shadows>
  <pose>0 0 10 0 0 0</pose>
  <diffuse>0.8 0.8 0.8 1</diffuse>
  <specular>0.2 0.2 0.2 1</specular>
  <direction>-0.5 0.1 -0.9</direction>
</light>"""

GROUND_PLANE_XML = """<model name="ground_plane">
  <static>true</static>
  <link name="link">
    <collision name="collision">
      <geometry><plane><normal>0 0 1</normal><size>100 100</size></plane></geometry>
      <surface><friction><ode><mu>100</mu><mu2>50</mu2></ode></friction></surface>
    </collision>
    <visual name="visual">
      <cast_shadows>false</cast_shadows>
      <geometry><plane><normal>0 0 1</normal><size>100 100</size></plane></geometry>
      <material>
        <ambient>0.5 0.5 0.5 1</ambient><diffuse>0.5 0.5 0.5 1</diffuse>
        <specular>0.1 0.1 0.1 1</specular>
      </material>
    </visual>
  </link>
</model>"""


class Report:

    def __init__(self):
        self.changes = {}
        self.warnings = []

    def count(self, what):
        self.changes[what] = self.changes.get(what, 0) + 1

    def warn(self, message):
        if message not in self.warnings:
            self.warnings.append(message)

    def summary(self):
        lines = [f'  {what}: {n}' for what, n in sorted(self.changes.items())]
        lines += [f'  warning: {w}' for w in self.warnings]
        return '\n'.join(lines) if lines else '  nothing to change'


def needs_conversion(path):
    """Return True if the file looks like Gazebo Classic content."""
    with open(path, errors='replace') as f:
        text = f.read()
    return ('<script>' in text or 'libgazebo' in text or 'file://media' in text
            or 'model://sun' in text or 'model://ground_plane' in text
            or re.search(r'<gui[\s>]', text) is not None)


# -- Ogre material scripts ------------------------------------------------------------------------

def parse_material_scripts(folder):
    """Return {name: {'texture': file, 'diffuse'/'ambient'/'specular': rgba}} of a folder."""
    materials = {}
    for script in sorted(glob.glob(os.path.join(folder, '*.material'))):
        with open(script, errors='replace') as f:
            lines = [line.split('//')[0].strip() for line in f]
        current, depth = None, 0
        for line in lines:
            if not line:
                continue
            if depth == 0:
                match = re.match(r'material\s+([^\s:{]+)', line)
                if match:
                    current = match.group(1)
                    materials.setdefault(current, {})
            depth += line.count('{') - line.count('}')
            if current is not None and depth > 0:
                _parse_material_line(line.replace('{', ' ').split(), materials[current])
            if depth <= 0:
                depth = 0
                if '}' in line:
                    current = None
    return materials


def _parse_material_line(words, definition):
    if not words:
        return
    key = words[0]
    if key == 'texture' and len(words) > 1 and 'texture' not in definition:
        definition['texture'] = words[1]
    elif key in ('diffuse', 'ambient', 'specular') and key not in definition:
        try:
            values = [float(v) for v in words[1:5]]
        except ValueError:
            return
        if len(values) == 3:
            values.append(1.0)
        if len(values) == 4:
            definition[key] = tuple(values)


class UriResolver:
    """
    Map model:// and file://media URIs.

    To local folders (to read material scripts) and to the URIs written in the output.
    """

    def __init__(self, model_dirs=(), media_dir=None, media_as=None):
        self.model_dirs = [d for d in model_dirs if d]
        self.media_dir = media_dir
        self.media_as = media_as

    def output_uri(self, uri):
        if uri.startswith('file://media') and self.media_as:
            return 'model://' + self.media_as + uri[len('file://media'):]
        return uri

    def local_path(self, uri):
        uri = self.output_uri(uri)
        if uri.startswith('model://'):
            rest = uri[len('model://'):]
            model, _, sub = rest.partition('/')
            for folder in self.model_dirs:
                candidate = os.path.join(folder, model, sub)
                if os.path.exists(candidate):
                    return candidate
        elif uri.startswith('file://media') and self.media_dir:
            candidate = os.path.join(self.media_dir, uri[len('file://media/'):])
            if os.path.exists(candidate):
                return candidate
        elif uri.startswith('file://'):
            candidate = uri[len('file://'):]
            if os.path.exists(candidate):
                return candidate
        return None


def _set_text(parent, tag, text, overwrite=True):
    element = parent.find(tag)
    if element is None:
        element = ET.SubElement(parent, tag)
    elif not overwrite:
        return element
    element.text = text
    return element


def _rgba(values):
    return ' '.join(f'{v:g}' for v in values)


def _convert_script(material, parent_visual, resolver, cache, report):
    script = material.find('script')
    name = (script.findtext('name') or '').strip()
    uris = [(u.text or '').strip() for u in script.findall('uri')]
    material.remove(script)
    report.count('material scripts converted')

    if name in GAZEBO_COLOURS or name.startswith('Gazebo/'):
        ambient, diffuse = GAZEBO_COLOURS.get(name, FALLBACK_COLOUR)
        if name not in GAZEBO_COLOURS:
            report.warn(f'unknown Classic colour {name}: using grey')
        _set_text(material, 'ambient', _rgba(ambient), overwrite=False)
        _set_text(material, 'diffuse', _rgba(diffuse), overwrite=False)
        _set_text(material, 'specular', _rgba(SPECULAR), overwrite=False)
        transparent = diffuse[3] < 1 and parent_visual is not None
        if transparent and parent_visual.find('transparency') is None:
            ET.SubElement(parent_visual, 'transparency').text = f'{1 - diffuse[3]:g}'
        return

    # Custom script: find the .material file next to (or under) the script URIs
    definition, texture_uri_base = None, None
    for uri in uris:
        folder = resolver.local_path(uri)
        if folder is None:
            continue
        if os.path.isfile(folder):
            folder = os.path.dirname(folder)
        if folder not in cache:
            cache[folder] = parse_material_scripts(folder)
        if name in cache[folder] and definition is None:
            definition = cache[folder][name]
    for uri in uris:
        if 'textures' in uri:
            texture_uri_base = resolver.output_uri(uri).rstrip('/')
    if texture_uri_base is None and uris:
        texture_uri_base = resolver.output_uri(uris[0]).rstrip('/').rsplit('/', 1)[0] + '/textures'

    if definition is None:
        report.warn(f'material script {name} not found in {uris}: using grey '
                    '(fetch the models first, or pass --models-dir / --media-dir)')
        ambient, diffuse = FALLBACK_COLOUR
        _set_text(material, 'ambient', _rgba(ambient), overwrite=False)
        _set_text(material, 'diffuse', _rgba(diffuse), overwrite=False)
        return

    texture = definition.get('texture')
    _set_text(material, 'ambient', _rgba(definition.get('ambient', (1, 1, 1, 1))), overwrite=False)
    _set_text(material, 'diffuse', _rgba(definition.get('diffuse', (1, 1, 1, 1))), overwrite=False)
    _set_text(material, 'specular', _rgba(definition.get('specular', SPECULAR)), overwrite=False)
    if texture:
        # (an Element without children is falsy, so no `find(...) or SubElement(...)` here)
        pbr = material.find('pbr')
        if pbr is None:
            pbr = ET.SubElement(material, 'pbr')
        metal = pbr.find('metal')
        if metal is None:
            metal = ET.SubElement(pbr, 'metal')
        _set_text(metal, 'albedo_map', f'{texture_uri_base}/{texture}')
        _set_text(metal, 'metalness', '0', overwrite=False)
        _set_text(metal, 'roughness', '0.8', overwrite=False)
        report.count('textures mapped to PBR albedo')


FALLEN_Z = -5.0      # a saved pose below this means the model had fallen out of the world


def _parse_pose(text):
    try:
        values = [float(v) for v in (text or '').split()]
    except ValueError:
        return None
    values += [0.0] * (6 - len(values))
    return values[:6] if all(math.isfinite(v) for v in values) else None


def _apply_state(world, report):
    """Move models and lights to the poses saved in Classic's <state> (what Classic loads)."""
    state = world.find('state')
    if state is None:
        return
    models = {m.get('name'): m for m in world.findall('model')}
    lights = {light.get('name'): light for light in world.findall('light')}
    for saved in state.findall('model'):
        name = saved.get('name')
        model = models.get(name)
        if model is None:
            continue
        pose = _parse_pose(saved.findtext('pose'))
        if pose is None or pose[2] < FALLEN_Z or max(abs(pose[0]), abs(pose[1])) > 1e4:
            world.remove(model)
            report.count('models that had fallen out of the world removed')
            continue
        scale = (saved.findtext('scale') or '1 1 1').split()
        if any(abs(float(v) - 1.0) > 1e-6 for v in scale):
            report.warn(f'model {name}: saved scale {" ".join(scale)} not applied '
                        '(scale its geometry by hand if it matters)')
        current = _parse_pose(model.findtext('pose')) or [0.0] * 6
        if max(abs(a - b) for a, b in zip(pose, current)) > 1e-6:
            element = model.find('pose')
            if element is None:
                element = ET.Element('pose')
                model.insert(0, element)
            element.text = ' '.join(f'{v:g}' for v in pose)
            report.count('model poses taken from the saved <state>')
    for saved in state.findall('light'):
        light = lights.get(saved.get('name'))
        pose = _parse_pose(saved.findtext('pose'))
        if light is not None and pose is not None:
            element = light.find('pose')
            if element is None:
                element = ET.SubElement(light, 'pose')
            if _parse_pose(element.text) != pose:
                element.text = ' '.join(f'{v:g}' for v in pose)
                report.count('light poses taken from the saved <state>')


def _make_props_static(world, report):
    for model in world.findall('model'):
        if (model.findtext('static') or '').strip().lower() in ('1', 'true'):
            continue
        static = model.find('static')
        if static is None:
            static = ET.Element('static')
            model.insert(0, static)
        static.text = 'true'
        report.count('dynamic props made static')


def convert_tree(root, resolver, report, add_systems=False, static_props=False):
    """Convert an SDF element tree in place."""
    parents = {child: parent for parent in root.iter() for child in parent}
    cache = {}

    # Classic plugins
    for plugin in list(root.iter('plugin')):
        if (plugin.get('filename') or '').startswith('libgazebo'):
            parents[plugin].remove(plugin)
            report.count('Classic plugins removed')
            report.warn(f'removed Classic plugin {plugin.get("filename")}: re-add its Harmonic '
                        'equivalent by hand if you need it')

    # Materials
    for material in list(root.iter('material')):
        if material.find('script') is not None:
            visual = parents.get(material)
            _convert_script(material, visual if visual is not None and visual.tag == 'visual'
                            else None, resolver, cache, report)

    # URIs
    for element in root.iter():
        if element.tag in ('uri', 'albedo_map', 'normal_map', 'filename') and element.text:
            text = element.text.strip()
            new = resolver.output_uri(text)
            if new != text:
                element.text = new
                report.count('file://media URIs rewritten')
            elif text.startswith('file://') and not os.path.isabs(text[len('file://'):]):
                report.warn(f'relative file:// URI left as is: {text}')

    for world in root.iter('world'):
        # <include> of Classic built-in models
        for include in list(world.findall('include')):
            uri = (include.findtext('uri') or '').strip()
            if uri == 'model://sun':
                world.remove(include)
                world.append(ET.fromstring(SUN_XML))
                report.count('model://sun replaced by a light')
            elif uri == 'model://ground_plane':
                world.remove(include)
                world.append(ET.fromstring(GROUND_PLANE_XML))
                report.count('model://ground_plane replaced inline')
        _apply_state(world, report)      # before renaming: <state> refers to the old names
        names = {m.get('name') for m in world.findall('model')}
        for model in world.findall('model'):
            name = model.get('name', '')
            if name == 'world' or (name.startswith('__') and name.endswith('__')):
                new_name = name.strip('_') + '_model'
                while new_name in names:
                    new_name += '_'
                model.set('name', new_name)
                names.add(new_name)
                report.count('models with reserved names renamed')
        for tag in ('gui', 'state'):
            for element in list(world.findall(tag)):
                world.remove(element)
                report.count(f'Classic <{tag}> removed')
        if static_props:
            _make_props_static(world, report)
        if add_systems:
            present = {p.get('filename', '') for p in world.findall('plugin')}
            for index, (filename, name, option) in enumerate(HARMONIC_SYSTEMS):
                if any(filename in p for p in present):
                    continue
                plugin = ET.Element('plugin', {'filename': filename, 'name': name})
                if option:
                    ET.SubElement(plugin, option[0]).text = option[1]
                world.insert(index, plugin)
                report.count('Harmonic systems added')
    return root


def _indent(tree):
    if hasattr(ET, 'indent'):
        ET.indent(tree, space='  ')


def convert_file(src, dst=None, resolver=None, add_systems=False, header=None,
                 static_props=False):
    """Convert one SDF file. Returns a Report. dst=None converts in place."""
    resolver = resolver or UriResolver()
    report = Report()
    tree = ET.parse(src)
    convert_tree(tree.getroot(), resolver, report, add_systems=add_systems,
                 static_props=static_props)
    _indent(tree)
    dst = dst or src
    os.makedirs(os.path.dirname(os.path.abspath(dst)), exist_ok=True)
    body = ET.tostring(tree.getroot(), encoding='unicode')
    with open(dst, 'w') as f:
        f.write('<?xml version="1.0"?>\n')
        if header:
            f.write(f'<!--\n{header.rstrip()}\n-->\n')
        f.write(body + '\n')
    return report


IMAGE_SUFFIXES = ('.png', '.jpg', '.jpeg', '.tga', '.bmp', '.dds')
COLLADA_IMAGE = re.compile(r'(<init_from>\s*)([^<]+?)(\s*</init_from>)')
MTL_MAP = re.compile(r'^(\s*(?:map_\w+|bump|disp|decal|refl)\b.*?\s)(\S+)(\s*)$', re.MULTILINE)


def fix_mesh_texture_paths(model_dir):
    """
    Point the textures of Collada (.dae) and OBJ (.mtl) files at materials/textures/.

    Classic also looked for a mesh's images in ../materials/textures/; Harmonic's mesh loaders
    only look next to the mesh, so bare names ("Floor.png") and model://<self>/... paths are
    rewritten to "../materials/textures/<file>" when that file exists. Returns the number of
    fixed references.
    """
    textures = os.path.join(model_dir, 'materials', 'textures')
    fixed = 0
    for pattern, regex in (('*.dae', COLLADA_IMAGE), ('*.mtl', MTL_MAP)):
        for mesh in glob.glob(os.path.join(model_dir, '**', pattern), recursive=True):
            folder = os.path.dirname(mesh)
            relative = os.path.relpath(textures, folder)

            def repl(match):
                nonlocal fixed
                ref = match.group(2).strip()
                name = os.path.basename(ref)
                if (not name.lower().endswith(IMAGE_SUFFIXES)
                        or os.path.isfile(os.path.join(folder, ref))
                        or not os.path.isfile(os.path.join(textures, name))):
                    return match.group(0)
                fixed += 1
                return f'{match.group(1)}{relative}/{name}{match.group(3)}'

            with open(mesh, errors='replace') as f:
                text = f.read()
            new_text = regex.sub(repl, text)
            if new_text != text:
                with open(mesh, 'w') as f:
                    f.write(new_text)
    return fixed


def convert_model_dir(model_dir, resolver):
    """
    Convert a Classic model folder in place: every .sdf, and the mesh texture paths.

    Returns {file: Report}.
    """
    reports = {}
    for sdf in sorted(glob.glob(os.path.join(model_dir, '*.sdf'))):
        if needs_conversion(sdf):
            reports[sdf] = convert_file(sdf, resolver=resolver)
    fixed = fix_mesh_texture_paths(model_dir)
    if fixed:
        report = Report()
        report.changes['mesh texture paths fixed'] = fixed
        reports[os.path.join(model_dir, 'meshes')] = report
    return reports
