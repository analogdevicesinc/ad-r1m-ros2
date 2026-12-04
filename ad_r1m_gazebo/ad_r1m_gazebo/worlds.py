"""
World registry, world resolution and Gazebo resource paths for the AD-R1M simulation.

Shared by the launch files and scripts/sim_worlds.py, so a world name always resolves the same
way. A world can be given as:

  - a registry name ("empty", "factory"), looked up in <config_dir>/worlds.yaml first and then
    in the package's config/worlds.yaml;
  - a path to an .sdf/.world file, or a file:// URI;
  - a Fuel URL (https://fuel.gazebosim.org/...), passed straight to gz sim.
"""

from dataclasses import dataclass, field
import os
from urllib.parse import unquote
import xml.etree.ElementTree as ET

from ament_index_python.packages import get_package_share_directory
import yaml

PACKAGE = 'ad_r1m_gazebo'
SPAWN_KEYS = ('x', 'y', 'z', 'R', 'P', 'Y')
WORLD_SUFFIXES = ('.sdf', '.world')

# Systems the robot's sensors need. Worlds without any <plugin> get them from
# config/gz_server.config instead (Gazebo only applies the server config to such worlds).
SENSOR_SYSTEMS = {
    'gz-sim-sensors-system': 'Sensors (cameras, lidar)',
    'gz-sim-imu-system': 'Imu',
}


@dataclass
class World:
    name: str
    uri: str                      # what gz sim loads: a file path or a Fuel URL
    spawn: dict
    entry: dict = field(default_factory=dict)

    @property
    def is_file(self):
        return not self.uri.startswith(('http://', 'https://'))


def share_dir():
    return get_package_share_directory(PACKAGE)


def _read_registry(path):
    try:
        with open(path) as f:
            data = yaml.safe_load(f) or {}
    except FileNotFoundError:
        return {}
    return data.get('worlds') or {}


def registry(config_dir=''):
    """
    Return the package registry with <config_dir>/worlds.yaml merged on top.

    Each entry gets a '_base' key: the folder its relative 'file' is resolved against.
    """
    worlds = {}
    sources = [(os.path.join(share_dir(), 'config', 'worlds.yaml'),
                os.path.join(share_dir(), 'worlds'))]
    if config_dir:
        sources.append((os.path.join(config_dir, 'worlds.yaml'),
                        os.path.join(config_dir, 'worlds')))
    for path, base in sources:
        for name, entry in _read_registry(path).items():
            worlds[name] = dict(entry or {}, _base=base)
    return worlds


def spawn_pose(entry):
    """Spawn pose of a registry entry. Also accepts the old flat format (x/y/z/R/P/Y keys)."""
    pose = dict.fromkeys(SPAWN_KEYS, 0.0)
    source = entry.get('spawn')
    if source is None:
        source = {k: entry[k] for k in SPAWN_KEYS if k in entry}
    pose.update({k: float(v) for k, v in source.items() if k in SPAWN_KEYS})
    return pose


def _entry_uri(name, entry):
    if entry.get('url'):
        return entry['url']
    world_file = entry.get('file') or f'{name}.sdf'
    if os.path.isabs(world_file):
        return world_file
    return os.path.join(entry['_base'], world_file)


def _candidate_files(name, config_dir):
    folders = []
    if config_dir:
        folders += [os.path.join(config_dir, 'worlds', name), os.path.join(config_dir, 'worlds')]
    folders.append(os.path.join(share_dir(), 'worlds'))
    for folder in folders:
        for suffix in WORLD_SUFFIXES:
            yield os.path.join(folder, name + suffix)


def resolve_world(value, config_dir=''):
    """Turn the `world` launch argument into a World, or raise ValueError."""
    value = (value or 'empty').strip()
    worlds = registry(config_dir)

    if value.startswith(('http://', 'https://')):
        name = unquote(value.rstrip('/').split('/')[-1])
        entry = worlds.get(name, {})
        return World(name, value, spawn_pose(entry), entry)

    if value.startswith('file://'):
        value = value[len('file://'):]

    if os.sep in value or value.endswith(WORLD_SUFFIXES):
        path = os.path.abspath(os.path.expanduser(value))
        name = os.path.splitext(os.path.basename(path))[0]
        if not os.path.isfile(path):
            # A bare file name ("factory.sdf"): try it as a registry name
            if os.sep not in value and name in worlds:
                return resolve_world(name, config_dir)
            raise ValueError(f"World file '{value}' does not exist")
        entry = worlds.get(name, {})
        return World(name, path, spawn_pose(entry), entry)

    if value in worlds:
        entry = worlds[value]
        world = World(value, _entry_uri(value, entry), spawn_pose(entry), entry)
        if world.is_file and not os.path.isfile(world.uri):
            raise ValueError(f"World '{value}' is registered but its file is missing: {world.uri}")
        return world

    for path in _candidate_files(value, config_dir):
        if os.path.isfile(path):
            return World(value, path, spawn_pose({}), {})

    raise ValueError(
        f"Unknown world '{value}'. Registered worlds: {', '.join(sorted(worlds)) or 'none'}. "
        'You can also pass a path to an .sdf file or a Fuel URL.')


def resource_paths(config_dir='', extra=''):
    """
    GZ_SIM_RESOURCE_PATH entries, highest priority first.

    model:// URIs are searched in these folders. Every <prefix>/share is included so that
    model://<ros_package>/... (what sdformat makes of package:// URIs) resolves too.
    """
    paths = []
    if config_dir:
        paths += [os.path.join(config_dir, 'models'),
                  os.path.join(config_dir, 'worlds'),
                  os.path.join(config_dir, 'assets', 'models')]
    paths += [os.path.join(share_dir(), 'models'), os.path.join(share_dir(), 'worlds')]
    for prefix in os.environ.get('AMENT_PREFIX_PATH', '').split(os.pathsep):
        if prefix:
            paths.append(os.path.join(prefix, 'share'))
    paths += [p for p in extra.split(os.pathsep) if p]
    paths += [p for p in os.environ.get('GZ_SIM_RESOURCE_PATH', '').split(os.pathsep) if p]

    unique = []
    for p in paths:
        if p not in unique:
            unique.append(p)
    return unique


def find_model(name, search_paths):
    for folder in search_paths:
        if os.path.isdir(os.path.join(folder, name)):
            return os.path.join(folder, name)
    return None


def is_lfs_pointer(path):
    """Return True if the file is a Git LFS pointer (repository cloned without git-lfs)."""
    try:
        with open(path, 'rb') as f:
            return f.read(64).startswith(b'version https://git-lfs')
    except OSError:
        return False


def missing_models(world, search_paths):
    """Return the model:// names a local world uses that are not in search_paths."""
    if not world.is_file or is_lfs_pointer(world.uri):
        return []
    try:
        root = ET.parse(world.uri).getroot()
    except (ET.ParseError, OSError):
        return []
    missing = set()
    for uri in root.iter('uri'):
        text = (uri.text or '').strip()
        if text.startswith('model://'):
            model = text[len('model://'):].split('/')[0]
            if not find_model(model, search_paths):
                missing.add(model)
    return sorted(missing)


def load_errors(world, search_paths):
    """
    Return the problems that stop Gazebo from loading the world, each with its fix.

    Gazebo refuses a world with an unresolved model:// URI ("Failed to load a world"), so these
    are worth failing early for, with a message instead of one error line per mesh.
    """
    if not world.is_file:
        return []
    if is_lfs_pointer(world.uri):
        return [f'{world.uri} is a Git LFS pointer, not the world itself: install git-lfs, then '
                'run `git lfs install && git lfs pull` in the repository and rebuild']
    missing = missing_models(world, search_paths)
    if not missing:
        return []
    if world.entry.get('assets'):
        fix = (f'They are third-party models, not part of the repository'
               f' or the image. Download them once with:\n'
               f'    ./sim.sh worlds fetch {world.name}   (Docker)\n'
               f'    ros2 run ad_r1m_gazebo sim_worlds.py --data-dir <config_dir> '
               f'fetch {world.name}')
    else:
        fix = ('Put them in the models folder of your config_dir (ros_data/models in Docker), '
               'or import the world with its models: sim_worlds.py import <world> --models <dir>')
    return [f'World "{world.name}" uses {len(missing)} model(s) that are not installed: '
            f'{", ".join(missing)}.\n{fix}']


def check_world(world, search_paths):
    """
    Warnings for a local world file: missing sensor systems, Classic leftovers, missing models.

    Fuel worlds are not checked (they are downloaded by gz sim itself).
    """
    if not world.is_file:
        return []
    if is_lfs_pointer(world.uri):
        return load_errors(world, search_paths)
    try:
        root = ET.parse(world.uri).getroot()
    except (ET.ParseError, OSError) as e:
        return [f'{world.uri}: cannot parse ({e})']

    warnings = []
    plugins = {p.get('filename', '') for p in root.iter('plugin')}
    if plugins:
        for filename, label in SENSOR_SYSTEMS.items():
            if not any(filename in p for p in plugins):
                warnings.append(
                    f'the world lists plugins but no {label} system ({filename}): the robot '
                    'sensors will not publish. Add it, or remove all <plugin> elements so '
                    'config/gz_server.config is used.')
    classic = sorted(p for p in plugins if p.startswith('libgazebo'))
    if classic:
        warnings.append(f'Gazebo Classic plugins are ignored by Harmonic: {", ".join(classic)}')
    if any(True for _ in root.iter('script')):
        warnings.append('the world uses Classic <material><script> materials, which render '
                        'without colour in Harmonic. Convert it with port_classic_world.py.')

    missing = missing_models(world, search_paths)
    if missing:
        hint = (f'run `sim_worlds.py fetch {world.name}`' if world.entry.get('assets')
                else 'add them to the models folder')
        warnings.append(f'models not found: {", ".join(missing)} ({hint})')
    return warnings
